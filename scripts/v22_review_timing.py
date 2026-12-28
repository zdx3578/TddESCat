"""Same-host observation times. Never feed wall-clock data back into the solver."""
from bisect import bisect_right
from collections import Counter
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
from statistics import median
from time import time_ns

from scripts.v14_public_prefix import open_public_file, read_public_file
from scripts.v22_health import identity, require
from scripts.v22_timing import distribution


STAGES = ("diagnosed", "adjudicated", "reviewed")


def _clock(root, path):
    with open_public_file(root, path) as (_, info):
        return info.st_mtime_ns


class ReviewTimes:
    """Record the end of each independent check, before the next receipt is opened."""
    def __init__(self):
        self.markers = {}

    def mark(self, event, chain):
        if event["action"]["id"]:
            key = event["event_id"]
            require(key not in self.markers, "duplicate review timestamp")
            self.markers[key] = dict(at=time_ns(), chain=chain)


def _population(rows, stage):
    known = [r[stage] for r in rows if r[stage].get("ns") is not None]
    lags = sorted(v["steps"] for v in known if v["steps"] is not None)
    reasons = Counter(v["reason"] for r in rows if "reason" in (v := r[stage]))
    return dict(due=len(rows), unknown=len(rows)-len(known), reasons=dict(reasons),
                elapsed=distribution([v["ns"] for v in known]),
                lag=dict(count=len(lags), median=median(lags), p95=lags[ceil(.95*len(lags))-1],
                         maximum=lags[-1]) if lags else None)


def intervals(rows):
    """A lag counts later ordinary receipts already on disk, never RESETs."""
    starts = [r["receipt"] for r in rows]
    ordered = all(a < b for a, b in zip(starts, starts[1:]))
    result = []
    for i, row in enumerate(rows, 1):
        start = row["receipt"]
        require(row["step"] == i and type(start) is int and start > 0, "bad receipt clock")
        sampling = dict(step=i, event=row["event"], action=row["action"])
        for stage in STAGES:
            end = row[stage]
            if end is None:
                sampling[stage] = dict(reason="awaiting_"+stage)
            elif type(end) is not int or end < start:
                sampling[stage] = dict(reason="clock_inversion")
            else:
                reading = dict(ns=end-start, steps=bisect_right(starts, end)-i if ordered else None)
                if not ordered:
                    reading["reason"] = "ambiguous_receipt_order"
                sampling[stage] = reading
        result.append(sampling)
    return result


def summarize(samples):
    return {stage: _population(samples, stage) for stage in STAGES}


def linked_dispositions(feedback, rows):
    """One obligation per original service or submitted window attempt."""
    by_event = {r["event"]: r for r in rows}
    output, seen = [], set()
    for issue in feedback.get("problems", []):
        owner, key = issue["owner"], issue["id"]
        require(key not in seen and by_event[issue["origin"]]["step"] == issue["start"],
                "different or repeated feedback origin")
        seen.add(key)
        attempts = issue["attempts"]
        if owner == "service":
            require(attempts and attempts[0] == issue["origin"], "detached service retry")
            first = None
            if len(attempts) > 1:
                paid = by_event[attempts[1]]
                first = dict(event=paid["event"], step=paid["step"], window=False, status="reissued")
            attempts = [dict(id=key, submitted_at=issue["start"], first_disposition=first)]
        for attempt in attempts:
            start = attempt["submitted_at"]
            require(type(start) is int and issue["start"] <= start <= len(rows), "foreign submission time")
            first = attempt.get("first_disposition")
            if first is not None:
                require(start < first["step"] == by_event[first["event"]]["step"] and first["status"]
                        and type(first["window"]) is bool, "unrelated or premature disposition")
            output.append(dict(problem=key, attempt=attempt["id"], owner=owner, start=start,
                               origin=rows[start-1]["event"], first=first))
    require(len({r["attempt"] for r in output}) == len(output), "duplicate timed attempt")
    return output


def dispositions(public, feedback, events, rows):
    """Time to first recorded disposition. A wait or retry never implies repair."""
    requests = linked_dispositions(feedback, rows)
    index = {e["event"]: e for e in events}
    stamps = {}
    for request in requests:
        first = request["first"]
        request["at"] = None
        if first is not None:
            ref = first["event"]
            path = (f"learning/cognitive-journal/{ref}-settled.json" if first["window"]
                    else "decisions/"+index[ref]["command"]+".json")
            if path not in stamps:
                stamps[path] = _clock(public, path)
            request["at"] = stamps[path]
    return requests


def disposition_samples(rows, requests):
    samples = []
    for request in requests:
        start, end = request["start"], request["at"]
        source = rows[start-1]
        require(request["origin"] == source["event"], "unrelated feedback timing")
        if end is None:
            result = dict(reason="awaiting_disposition")
        elif type(end) is not int or end < source["receipt"]:
            result = dict(reason="clock_inversion")
        else:
            result = dict(ns=end-source["receipt"], steps=request["first"]["step"]-start)
        samples.append(dict(disposition=result, action=source["action"]))
    return samples


def combined(samples, requests):
    def totals(group, selected):
        return dict(summarize(group), disposition=_population(selected, "disposition"))
    return dict(totals=totals(samples, requests),
                by_action={str(a): totals([s for s in samples if s["action"][0] == a],
                                          [s for s in requests if s["action"][0] == a]) for a in range(1, 8)})


def measure(public, evidence, chain, markers, *, feedback=None):
    """File publication times are local filesystem proxies, never SDK latencies.

    The ordinary action verdict belongs to the given dispatch. A decision,
    a new trial or a later success on an unrelated question cannot supply it.
    """
    from scripts.v22_live_health import root_for

    steps = [e for e in evidence["events"] if e["action"][0]]
    require(len(steps) == len(markers) == evidence["actions"] and
            {e["event"] for e in steps} == markers.keys(), "missing or foreign review times")
    rows, link = [], None
    for i, e in enumerate(steps, 1):
        ref = e["event"]
        marker = markers[ref]
        receipt = _clock(public, "events/"+ref+".json")
        body, info = read_public_file(root_for(public), f"step-{i:06d}.json")
        diagnostic = json.loads(body)
        require(e["step"] == i == diagnostic["step"] and diagnostic["event"] == ref
                and diagnostic["response"] == e["response"] and diagnostic["action"] == e["action"]
                and diagnostic["game"] == evidence["game"] and (i == 1 or diagnostic["parent"] == link),
                "unrelated step diagnosis")
        link = identity(diagnostic)
        require(marker["chain"] == link and type(marker["at"]) is int and marker["at"] > 0,
                "unrelated independent check")
        paid = None
        if e.get("verdict") is not None:
            require(e.get("proof") and e["settled_at"] >= e["sequence"], "unbound review payment")
            paid = _clock(public, f"learning/cognitive-journal/{ref}-adjudication.json")
        rows.append(dict(event=ref, step=i, action=e["action"], receipt=receipt, diagnosed=info.st_mtime_ns,
                         adjudicated=paid, reviewed=marker["at"], chain=link))
    require(not steps or link == chain, "changed review timing tail")
    if feedback is not None:
        require(feedback["game"] == evidence["game"] and feedback["ordinary"] == len(rows),
                "foreign feedback timing scope")
    requests = dispositions(public, feedback or {}, steps, rows)
    return report(evidence["game"], chain, rows, requests)


def report(game, chain, rows, requests):
    return dict(version=1, game=game, chain=chain, clock="receipt_file_mtime_ns",
                rows=rows, requests=requests, **combined(intervals(rows), disposition_samples(rows, requests)))


def checked(file, digest, health):
    raw = file.read_bytes()
    require(sha256(raw).hexdigest() == digest, "changed review timing file")
    data = json.loads(raw)
    events = [e for e in health["evidence"]["events"] if e["action"][0]]
    rows = data["rows"]
    require(len(rows) == len(events) == health["actions"] and
            all((r["event"], r["step"], r["action"]) == (e["event"], e["step"], e["action"])
                and (r["adjudicated"] is not None) == (e.get("verdict") is not None)
                for r, e in zip(rows, events, strict=True))
            and (not rows or rows[-1]["chain"] == health["chain"]), "foreign timing receipt")
    require(identity(data) == identity(report(health["game"], health["chain"], rows, data["requests"])), "changed latency summary")
    return data


def batch(folder, attempts):
    """Read every stored measurement again. Pool observations, not game medians."""
    samples, requests, games = [], [], {}
    for attempt in attempts:
        game, health = attempt["game"], attempt["health"]
        require(game == health["game"] and game not in games, "wrong review latency game")
        data = checked(folder/game/"review-latency.json", attempt["review_latency"], health)
        markers = {r["event"]: dict(at=r["reviewed"], chain=r["chain"]) for r in data["rows"]}
        feedback = None
        if "feedback_effects" in attempt.get("reflection", {}):
            feedback = json.loads((folder/game/"reflection.json").read_bytes())["feedback_effects"]
            require(identity(feedback) == attempt["reflection"]["feedback_effects"]["effects"],
                    "feedback timing proof changed")
        require(data == measure(Path(attempt["public"]), health["evidence"], health["chain"], markers,
                                feedback=feedback),
                "review latency no longer matches original files")
        games[game] = attempt["review_latency"]
        samples.extend(intervals(data["rows"]))
        requests.extend(disposition_samples(data["rows"], data["requests"]))
    return dict(version=1, games=games, **combined(samples, requests))
