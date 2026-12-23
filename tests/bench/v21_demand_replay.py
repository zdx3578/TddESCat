"""Independently check producer-side membership, proof paths and accounting."""
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from statistics import mean, median
import argparse
import json

from scripts.check_v13_process import public_response
from scripts.v20_target_audit import require
from tests.bench.v21_handler_replay import check_code
from tests.bench.v21_join_replay import source_table
from tests.bench.v21_recursive_references.reference import rebuild


def check_arm(arm, paths, closure, target, source, first):
    reply = "yes" if paths else "no" if closure else "unknown"
    require(arm["candidate_first"] is first and arm["reply"] == reply, "Wrong order or verdict")
    roots = tuple(arm["roots"])
    require(roots in paths if paths else roots == closure, "Wrong or incomplete proof")
    full, pull = arm["full"], arm["pull"]
    for cost in full, pull:
        require(all(type(v) is int and v >= 0 for k, v in cost.items() if k != "first")
                and cost["ns"] > 0 and cost["probes"] > 0, "Missing measurement")
    require(pull["first"] == dict(name=source, pattern=[target, None]), "Wrong first producer range")
    require(pull["produced"] == int(bool(paths)) and pull["waits"] == 0 and pull["deliveries"] == 1,
            "Wrong delivery multiplicity")
    require(pull["probes"] >= pull["examined"] + pull["closure_rows"] + pull["reused"]
            and pull["examined"] >= pull["grouped"] and pull["positions"] >= 3, "Impossible producer counters")
    return reply


def summarize(groups):
    # One first invocation of each arm is reported separately. Later JIT,
    # GC, and all other same-process costs remain in the measured pairs.
    first = groups[0][1]
    by_event, work = defaultdict(list), Counter()
    for event, pair in groups[1:]:
        diff = pair["full"]["ns"] - pair["pull"]["ns"]
        by_event[event].append(diff)
        work["faster"] += diff > 0
        for arm in ("full", "pull"):
            for name, value in pair[arm].items():
                if name != "first":
                    work[arm+"_"+name] += value
    return dict(first_ns=[first[k]["ns"] for k in ("full", "pull")],
                measured=len(groups)-1, events=len(by_event), work=work,
                median_ns=[median(pair[k]["ns"] for _, pair in groups[1:]) for k in ("full", "pull")],
                equal_event_saving_ns=round(mean(mean(x) for x in by_event.values())))


def verify(public, source, learned, data):
    require(data["source"] == learned["source"] == sha256(source.read_bytes()).hexdigest(),
            "Mismatched input ledger")
    check_code(learned["evidence"])
    require(data["definition"] == learned["evidence"]["program"]["definition"], "Unbound handler")
    inputs = iter(rebuild(public, source))
    stats, cold, hot = Counter(), [], []
    for index, (case, row) in enumerate(zip(json.loads(source.read_bytes())["cases"], data["results"], strict=True)):
        ref, target = case["event"], case["subject"]
        require((row["event"], row["request"], row["target"]) == (ref, case["request"], target), "Wrong binding")
        event = json.loads((public / "events" / (ref+".json")).read_bytes())
        frame = public_response(public, event)["frame"][-1]
        _, edges, colors = source_table(frame, case["scope"], case["connectivity"])
        require(len(row["results"]) == 8, "Incomplete challenge")
        for k, stage in enumerate(row["results"]):
            rec, keys = next(inputs)
            if k == 0:
                next(inputs)  # The separate bounded consumer-prefix test has no producer equivalent.
            require(rec["stage"] == stage["stage"] and rec["request"] == row["request"], "Wrong cut")
            paths = {tuple(sorted(set(r["parents"]))) for key, r in zip(keys, rec["reads"], strict=True)
                     if key == target}
            closure = tuple(sorted((edges[1], colors[1]))) if rec["complete"] else ()
            source_name = "adjacent-" + str(case["connectivity"])
            for name, history in (("cold", cold), ("hot", hot)):
                arm = stage[name]
                reply = check_arm(arm, paths, closure, target, source_name, (index+k) % 2 == (name == "cold"))
                history.append((ref, arm))
            require(stage["cold"]["roots"] == stage["hot"]["roots"], "Repetition changed proof")
            require(stage["resumed"] == (stage["cold"]["pull"]["probes"] + 15) // 17
                    and stage["reused"] > 0, "Unearned continuation or reuse")
            stats[reply] += 1
            stats["resumed"] += stage["resumed"]
    require(next(inputs, None) is None and cold, "Missing challenge")
    return dict(total=stats, cold=summarize(cold), hot=summarize(hot))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("public", "source", "learned", "result"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.public, args.source, json.loads(args.learned.read_bytes()),
                            json.loads(args.result.read_bytes())), sort_keys=True))
