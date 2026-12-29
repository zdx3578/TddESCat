"""Compare frozen opening, feedback and balanced feedback on separate paid streams.

Open the summaries through the regular independent verifier before matching
trials. Once the actions diverge their returns are no longer paired.
"""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path

from scripts.v21_capture_identity import file_digest
from scripts.v22_operational import digest, require
from scripts.v22_phase_trials import collect, event_key


def describe(rows):
    commands = {tuple(r["command"]) for r in rows}
    require(len(commands) == len(rows), "a new experiment repeated an earlier command")
    questions = [r for r in rows if r["question"]]
    correct = [r for r in rows if r["result"] == "supported"]
    return dict(steps=len(rows), questions=len(questions), refuted=sum(r["result"] == "refuted" for r in rows),
                verified_additions=sum(r["added"] for r in correct),
                question_additions=sum(r["added"] for r in correct if r["question"]),
                statuses=dict(Counter(r["result"] for r in questions)),
                lengths=dict(Counter(str(r["actual"]) for r in questions)),
                horizontal=len({r["command"][1] for r in questions}), vertical=len({r["command"][2] for r in questions}))


def aligned(a, b, n):
    require(0 < n <= min(len(a), len(b)) and a[:n] == b[:n] and a[n-1]["result"] == "refuted" and
            all(r["result"] != "refuted" for r in a[:n-1]), "different or missing first paid refutation")
    size = n
    while size < min(len(a), len(b)) and a[size]["command"] == b[size]["command"]:
        require(a[size]["observation"] == b[size]["observation"], "different reply before intervention")
        size += 1
    return dict(trigger=n, matched=size, first_changed=size+1 if size < min(len(a), len(b)) else None,
                earlier=a[size]["command"] if size < len(a) else None, later=b[size]["command"] if size < len(b) else None)


def detail(path):
    """Label evidence by payment number, never compare unrelated event names."""
    prior, schedule, proposal, deferred, missing = None, None, None, None, None
    events, rows = {}, []
    with gzip.open(path, "rb") as stream:
        for line in stream:
            row = json.loads(line)
            n, value = row["step"], row["value"]
            if row["kind"] == "sample" and not n:
                schedule = value["commands"]
            if row["kind"] == "proposal":
                proposal, deferred, missing = value["proposal"], value.get("deferred"), value.get("lacking")
            if row["kind"] != "issued":
                continue
            raw, closure = json.loads(next(stream)), json.loads(next(stream))
            require(raw["kind"] == "reply" and closure["kind"] == "settled" and raw["step"] == closure["step"] == n,
                    "unpaired experimental action")
            response = raw["value"]
            event = event_key(raw["previous"], n, response)
            if n:
                plan = value["decision"]["generated_reads"]
                claim = plan.get("region")
                paid = closure["value"]["check"]["generated_reads"].get("region")
                options = [] if not claim else claim["options"]
                # Include all alternatives and the complete path in the digest.
                projection = [dict(kind=o["kind"], phases=o["phases"], edits=digest(o["words"]),
                                   evidence=[events[ref] for ref in o["proof"]], bounds=o["bounds"]) for o in options]
                rows.append(dict(step=n, command=value["command"], before=prior, observation=digest(response),
                                 endpoint=digest(response["frame"][-1]), actual=len(response["frame"]),
                                 result=paid["status"] if paid else None, planned=projection,
                                 reason=[r["mismatch"] for r in paid["outcomes"]] if paid else [],
                                 added=options[0]["added"] if len(options) == 1 else 0,
                                 question=bool(proposal), parents=[events[ref] for ref in proposal["parents"]]
                                 if proposal else [], waiting=events[missing["event"]] if missing else None,
                                 deferred=deferred["command"] if deferred else None,
                                 response=digest(response["frame"])))
            events[event], prior = n, digest(response["frame"][-1])
            proposal = deferred = missing = None
    return schedule, rows


def collisions(rows):
    paths = defaultdict(set)
    visits = Counter()
    for row in rows:
        if row["question"]:
            key = row["before"], row["endpoint"]
            paths[key].add(row["response"])
            visits[key] += 1
    return [dict(before=k[0], endpoint=k[1], paths=sorted(paths[k]), visits=visits[k]) for k in sorted(paths)]


def compare(game, through, questions, fixed, recovery, balanced):
    trials, schedules, steps = {}, [], {}
    for name, folder in (("fixed", fixed), ("recovery", recovery), ("balanced", balanced)):
        report = collect(game, through, folder, questions=questions, from_reset=True, recover=name != "fixed",
                         balanced=name == "balanced")
        trace = folder/"paid.jsonl.gz"
        schedule, rows = detail(trace)
        schedules.append(schedule)
        require(report["trace"] == file_digest(trace) and len(rows) == report["totals"]["attempted"],
                "changed after verification")
        stats = describe(rows)
        require(stats["questions"] == report["totals"].get("autonomous", 0) and
                stats["question_additions"] == report["totals"].get("autonomous_extra", 0),
                "changed verified observations")
        steps[name] = rows
        trials[name] = dict(producer=report["producer"], intent=report["intent"], trace=report["trace"],
                            totals=report["totals"], observed=stats, endpoints=collisions(rows),
                            trigger=report.get("trigger"), rows=rows)
    require(schedules[0] and schedules[0] == schedules[1] == schedules[2], "different initial requests")
    n = trials["recovery"]["totals"]["recovered_after_step"]
    for name in ("balanced", "recovery"):
        require(n == trials[name]["totals"]["recovered_after_step"] and
                trials[name]["trigger"]["next_fixed"] == steps["fixed"][n]["command"],
                "unpaid comparison or different trigger")
    return dict(authority=False, ordinary_credit=False, game=game, through=through, questions=questions,
                opening=digest(schedules[0]), trials=trials,
                response=aligned(steps["fixed"], steps["recovery"], n),
                coverage=aligned(steps["recovery"], steps["balanced"], n))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", required=True)
    parser.add_argument("--through", required=True, type=int)
    parser.add_argument("--questions", required=True, type=int)
    for field in ("fixed", "recovery", "balanced", "output"):
        parser.add_argument("--"+field, type=Path, required=True)
    args = parser.parse_args()
    result = compare(args.game, args.through, args.questions, args.fixed, args.recovery, args.balanced)
    with args.output.open("x") as target:
        json.dump(result, target, ensure_ascii=False, indent=2)
