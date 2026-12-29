"""Precommitted archival terminal test. New forecasts never select commands."""
import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import gzip
import json
from pathlib import Path
from resource import RUSAGE_SELF, getrusage
import subprocess
from time import perf_counter

import numpy as np

from scripts.v21_capture_identity import ROOT, action_category_identity
from scripts.v22_generated_reads import Prefix, original
from scripts.v22_operational import digest, require
from scripts.v22_rebind_trials import settlement, validate_binding
from scripts.v22_whole_trials import seal
from tests.bench.v21_unseen_protocol import canonical
from tests.bench.v22_generated_reads import SOURCE, check_binding, checksum, classify, receipt_of
from tests.bench.v22_phase_holdout import ENROLLMENT, INTENT, enrollment
from tests.bench.v22_phase_menu_withdrawal import stream

SOURCE_PLAN = ENROLLMENT.with_name("29-rebind-intent.json")
STAMP = "6d36a103381c97de50d1a2ef16827d54dce247a84a15b9537463e17653a0ffa0"


def material(plan):
    if plan is None:
        return None
    rows = []
    for r in plan["rows"]:
        if r["status"] in ("unseen", "inapplicable"):
            atom = {k: r[k] for k in ("id", "status", "value", "prior", "sites", "path", "support", "causes")}
            rows.append(dict(atom, withdrawn=r.get("withdrawn", []),
                             projection=None if r["projection"] is None else True))
    return dict(rows=rows, **{k: plan[k] for k in ("anchor", "before", "extent", "image", "reads", "seal")})


def surface(frames):
    data = np.asarray(frames, dtype=np.uint8)
    require(data.ndim == 3 and len(data) > 0, "unmeasured original window")
    return dict(extent=list(data.shape[1:]), pixels=data.tobytes().hex())


def probe(claim, paid):
    if not paid or not paid["uses"] or paid["uses"][0]["status"] == "unknown":
        return []
    refs = {paid["event"]}
    for r in claim["rows"]:
        refs.update((r["caller"], r["program"]))
        refs.update(claim["reads"][i] for i in r["support"])
    return sorted(refs)


def challenge(prefix, plan, claim):
    def deny(candidate, retired=()):
        candidate["id"] = "generated-read/rebind/" + digest({k: v for k, v in candidate.items() if k != "id"})
        try:
            validate_binding(prefix, plan, candidate, retired)
        except ValueError:
            return 1
        raise ValueError("forged terminal use was accepted")

    failed = 0
    for i, row in enumerate(claim["rows"]):
        # Swap the original member for another position, preferentially
        # one of the same colour. Never let the fake caller reach the driver.
        altered = deepcopy(claim)
        sites = altered["rows"][i]["sites"]
        other = next((k+1 for k in np.flatnonzero(prefix.current == row["prior"]).tolist()
                      if k+1 not in sites), None)
        if other is None:
            sites.pop()
        else:
            sites[0] = other
            sites.sort()
        failed += deny(altered)
        forced = deepcopy(claim)
        forced["rows"][i]["value"] = row["prior"]
        failed += deny(forced)
        failed += deny(dict(claim, source="changed"))
        failed += deny(dict(claim), [claim["reads"][row["support"][0]]])
    return failed


class Effects:
    def __init__(self):
        self.roles = defaultdict(Counter)
        self.positions, self.programs = defaultdict(set), defaultdict(set)
        self.frames = Counter()

    def add(self, prefix, plan, claim, paid, actual):
        self.frames["attempted"] += 1
        if claim is None:
            self.frames["excluded"] += 1
            return dict(excluded=1)
        if actual is None:
            self.frames["boundary"] += 1
            for r, u in zip(claim["rows"], paid["uses"], strict=True):
                require(u["status"] == "unknown", "boundary treated as an answer")
                self.roles[r["mode"]]["unknown"] += 1
            return dict(boundary=1)
        hold = prefix.current
        plain = hold.copy()
        for row in plan["rows"]:
            if row["projection"] is not None:
                plain[np.asarray(row["sites"])-1] = row["projection"]["value"]
        _, latest = prefix.predictions()
        recent = np.asarray(latest)
        strict, combined = plain.copy(), plain.copy()
        seen = set()
        for r, u in zip(claim["rows"], paid["uses"], strict=True):
            mode, value = r["mode"], r["value"]
            require(seen.isdisjoint(r["sites"]) and len(set(r["sites"])) == len(r["sites"]) and
                    mode in ("strict", "diagnostic"), "overlapping substitution")
            seen.update(r["sites"])
            counts = self.roles[mode]
            counts[u["status"]] += 1
            counts[r["status"]] += 1
            counts["cells"] += len(r["sites"])
            self.positions[mode].update(r["sites"])
            self.programs[mode].add(r["program"])
            for site in r["sites"]:
                k = site-1
                require(plain[k] == hold[k] == r["prior"] != value, "unearned change")
                old = "right" if actual[k] == plain[k] else "wrong"
                last = "right" if actual[k] == recent[k] else "wrong"
                new = "right" if actual[k] == value else "wrong"
                counts[old+"_"+new] += 1
                counts["last_"+last+"_"+new] += 1
                if mode == "strict":
                    strict[k] = value
                combined[k] = value
        result = dict(continuous=1, positions=actual.size, substitutions=len(seen))
        for k, arm in (("hold", hold), ("plain", plain), ("latest", recent), ("strict", strict), ("combined", combined)):
            result[k] = int(np.count_nonzero(arm != actual))
        self.frames.update(result)
        return result

    def report(self):
        roles = {}
        total = self.frames["plain"]
        for mode, arm in (("strict", "strict"), ("diagnostic", "combined")):
            row = self.roles[mode]
            total += row["right_wrong"]-row["wrong_right"]
            require(total == self.frames[arm] and row["cells"] ==
                    row["wrong_right"]+row["right_wrong"]+row["wrong_wrong"], "lost substitution")
            roles[mode] = dict(row, sites=len(self.positions[mode]), programs=len(self.programs[mode]))
        return dict(roles=roles, frames=self.frames)


def charge(totals, stage, costs):
    if costs is not None:
        require(set(costs) == {"ns", "bytes", "calls"} and
                all(type(v) is int and v >= 0 for v in costs.values()), "unbound native charges")
        totals.update({stage+"_"+k: v for k, v in costs.items()})


def case(config, directory, native, worker, *, inspecting):
    source, = SOURCE.glob(config["game"]+"-*.jsonl.gz")
    trace = directory/("events-"+source.name)
    report = directory/"review-02"/config["game"]/"summary.json"
    require(checksum(source) == config["source"] and checksum(trace) == config["trace"] and
            checksum(report) == config["report"], "changed enrolled material")
    historical = json.loads(report.read_bytes())
    original_steps = json.loads(report.with_name("steps.json").read_bytes())
    require(digest(original_steps) == historical["commitments"] and len(original_steps) == config["events"],
            "changed original step seals")
    samples, receipts, examples = [], [], {}
    costs, decisions = Counter(), Counter()
    effects = Effects()
    before = previous = None
    with gzip.open(source, "rb") as inputs, gzip.open(trace, "rb") as tickets:
        for line in inputs:
            packet = json.loads(line)
            if packet["kind"] == "reset":
                before, previous = receipt_of(packet, next(inputs))
                samples.clear()
                opened = worker(op="open", event=before, surface=surface(previous["frame"]))
                require(opened == dict(anchor=before, native=native), "changed native session")
                continue
            if packet["kind"] != "dispatch":
                continue
            n = len(receipts)+1
            issued = json.loads(next(tickets))
            command = packet["value"]["action"]
            old = issued["issue"]
            expected = original_steps[n-1]
            require(n == packet["number"] == issued["number"] and expected["before"] == before and
                    expected["action"] == command == issued["command"] and
                    (expected.get("generated_reads") or {}).get("seal") == (old or {}).get("seal") and
                    ((old is not None and old["before"] == before) or (old is None and command[0] == 7)),
                    "different signed question")
            frame = np.asarray(previous["frame"][-1], dtype=np.uint8)
            prefix = Prefix(samples, frame, command)
            request = material(old)
            committed = worker(op="ask", command=command, source=request)
            claim = committed["claim"]
            charge(costs, "issue", committed["cost"])
            if old is None:
                require(claim is None, "isolated use")
            else:
                validate_binding(prefix, old, claim)
                decisions.update(claim["counts"])
                costs.update(source_bytes=len(canonical(request)), claim_bytes=len(canonical(claim)))
                if inspecting:
                    require(challenge(prefix, old, claim) == 4*len(claim["rows"]), "partial corruption test")
            # Do not open the historical response before both implementations
            # have fixed the exact answer on the original prefix.
            paid = json.loads(next(tickets))
            event, reply = check_binding(packet, issued, paid, before, next(inputs))
            boundary = classify(previous, paid["event"], reply)
            require(expected["event"] == event and expected["boundary"] == boundary, "wrong raw response")
            active = boundary == "continuous"
            closed = worker(op="close", event=event, surface=surface(reply["frame"]), continuous=active)
            actual = None
            if active:
                windows = [np.asarray(f, dtype=np.uint8).ravel() for f in reply["frame"]]
                actual = windows[-1]
                samples.append(original(paid["event"], command, frame.ravel(), windows))
            else:
                samples.clear()
            result = None if claim is None else settlement(claim, actual, event)
            require(digest(result) == digest(closed["result"]) and closed["revoked"] == probe(claim, result),
                    "changed payment, caller or revocation")
            costs.update(revoked=len(closed["revoked"]), result_bytes=len(canonical(result)))
            charge(costs, "settle", closed["cost"])
            charge(costs, "probe", closed["probe"])
            comparison = effects.add(prefix, old, claim, result, actual)
            binding = dict(step=n, before=before, event=event, command=command, boundary=boundary,
                           claim=claim and claim["id"], result=digest(result), comparison=comparison)
            if result:
                for r, u in zip(claim["rows"], result["uses"], strict=True):
                    key = r["mode"]+"."+u["status"]
                    if key not in examples:
                        examples[key] = dict(binding, row=r, use=u,
                                             support=[claim["reads"][k] for k in r["support"]])
            receipts.append(binding)
            before, previous = event, reply
        require(not tickets.read(1) and len(receipts) == len(original_steps), "missing archival answers")
    require(checksum(source) == config["source"] and checksum(trace) == config["trace"], "changed during replay")
    return dict(game=config["game"], source=config["source"], old=config["trace"], answers=digest(receipts),
                costs=costs, decisions=decisions, **effects.report(), examples=examples)


def aggregate(games):
    frames, counts, costs, roles = Counter(), Counter(), Counter(), defaultdict(Counter)
    for g in games:
        frames.update(g["frames"])
        costs.update(g["costs"])
        counts.update(g["decisions"])
        for mode, row in g["roles"].items():
            roles[mode].update(row)
    impact = {}
    for arm in ("strict", "combined"):
        changes = {g["game"]: g["frames"].get("plain", 0)-g["frames"].get(arm, 0) for g in games}
        best = max(changes, key=changes.get)
        impact[arm] = dict(by_game=changes, net=sum(changes.values()), best=best,
                           without_best=sum(changes.values())-changes[best])
    return dict(frames=frames, roles=roles, decisions=counts, costs=costs, impact=impact)


def run(root, output, *, inspect=False):
    require(checksum(SOURCE_PLAN) == STAMP, "changed preregistration")
    spec = json.loads(SOURCE_PLAN.read_bytes())
    cases = [r for r in enrollment()["cases"] if r["case"] == spec["cohort"]]
    require(spec["source_sha256"] == INTENT and len(cases) == spec["all_archived_games"] and
            sum(r["events"] for r in cases) == spec["original_steps"], "incomplete enrolled schedule")
    producer = (json.loads((output/"intent.json").read_bytes())["producer"] if inspect else
                subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip())
    if not inspect:
        require(not subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT), "dirty producer")
    reference = action_category_identity()
    start = perf_counter()
    rows = []
    with stream(output, inspect, program=Path(__file__).with_suffix(".jl")) as worker:
        intent = seal(output/"intent.json", dict(producer=producer, plan=STAMP, native=reference,
                                               control=False, ordinary_credit=False), not inspect)
        for config in cases:
            began = perf_counter()
            row = case(config, root, reference, worker, inspecting=inspect)
            seal(output/(config["game"]+".json"), row, not inspect)
            rows.append(row)
            print(json.dumps(dict(game=config["game"], seconds=round(perf_counter()-began, 2),
                                  peak_kib=getrusage(RUSAGE_SELF).ru_maxrss,
                                  steps=row["frames"]["attempted"])), flush=True)
        require(worker(op="done") == dict(steps=spec["original_steps"]), "incomplete replay")
    summary = dict(intent=intent, trace=checksum(output/"responses.jsonl.gz"), producer=producer,
                   games=digest(rows), **aggregate(rows))
    seal(output/"summary.json", summary, not inspect)
    print(json.dumps(dict(seconds=round(perf_counter()-start, 2), steps=summary["frames"]["attempted"])))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="original archive-r05 directory")
    parser.add_argument("output", type=Path)
    parser.add_argument("--inspect", action="store_true")
    args = parser.parse_args()
    run(args.root, args.output, inspect=args.inspect)
