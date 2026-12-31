"""Compare the Julia replay to an independent, chronological Python execution."""
from collections import Counter
import gzip
import json
from pathlib import Path
import sys

import numpy as np

from scripts import v22_motion_revisions as motion
from scripts.v22_operational import digest, require


def check_equal(expected, recorded, name):
    if digest(expected) == digest(recorded):
        return

    def trace(a, b, path):
        if a == b:
            return
        if isinstance(a, dict) and isinstance(b, dict) and a.keys() == b.keys():
            for k in a:
                trace(a[k], b[k], path + [k])
        if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
            for j, (x, y) in enumerate(zip(a, b, strict=True)):
                trace(x, y, path + [j])
        raise ValueError((name, path, str(a)[:140], str(b)[:140]))
    trace(json.loads(json.dumps(expected)), recorded, [])
    raise ValueError(name)


def audit(stream, evidence, mode, limit=300):
    serial, previous, anchor, last = 0, None, None, None
    stats = Counter()
    review = motion.MotionReview()
    for dispatch in stream:
        if dispatch["kind"] == "window":
            continue
        reset = dispatch["kind"] == "reset"
        require(reset or dispatch["kind"] == "dispatch", "unexpected action entry")
        serial += int(not reset)
        if not reset:
            command = tuple(dispatch["value"]["action"])
            require(command[0] in previous["available_actions"], "invalid command")
            before = np.asarray(previous["frame"][-1], dtype=np.uint8)
            plan = (review.plan(anchor, last, before, [command], {}, mode=mode, remaining=301 - serial)
                    if command[0] != 7 else None)
            seal = digest(plan) if plan else None
        receipt, settlement = next(stream), next(stream)
        require(dispatch["number"] == serial == receipt["number"] == settlement["number"] and
                dispatch["time_ns"] < receipt["time_ns"] < settlement["time_ns"] and
                receipt["kind"] == "receipt" and settlement["kind"] == "settlement", "bad receipt order")
        current = receipt["value"]
        last = str(serial) + ("/reset" if reset else "")
        continuous = not reset and command[0] != 7 and not current["full_reset"] and (
            previous["levels_completed"] == current["levels_completed"] and
            previous["state"] == current["state"] == "NOT_FINISHED")
        if not reset:
            require(settlement["value"]["continuous"] is continuous, "wrong boundary")
            values = dict(x=command[1], y=command[2]) if command[0] == 6 else {}
            require(current["action_input"] == dict(id=command[0], data=values), "wrong full command")
            frames = np.asarray(current["frame"], dtype=np.uint8)
            result = motion.measure(plan, command, before, frames) if continuous else None
            record = dict(total=serial, command=command, ok=continuous, plan=plan, seal=seal, result=result,
                          measured=digest(result) if result else None)
            check_equal(record, next(evidence), serial)
            stats["dispatches"] += 1
        if continuous:
            review.observe(last, command, before, frames[-1])
            stats.update(continuous=1, windows=len(frames))
            for row, outcome in zip(plan["models"], result["details"], strict=True):
                stats["models"] += 1
                if row["predictions"]:
                    stats["queries"] += 1
                    stats["guaranteed"] += row["predictions"][0]["guaranteed"]
                    for field in ("correct", "moves", "assigned", "rigid", "repeat", "cross"):
                        stats[field + "_" + str(outcome[field])] += 1
                    if outcome["failed"]:
                        stats["failed_" + outcome["failed"]] += 1
            for key in {(o["arity"], o["restored"]) for o in result["bridges"]}:
                stats["bridge_%s_%s" % key] += 1
        else:
            anchor = last
            review = motion.MotionReview()
        previous = current
        if serial == limit:
            break
    require(serial == limit and next(evidence, None) is None, "truncated or trailing stream")
    return stats


def main(root, destination, mode="full", *selected):
    stats = Counter()
    files = [p for p in sorted(Path(root).glob("*.jsonl.gz")) if not selected or p.name[:4] in selected]
    require(len(files) == (len(selected) if selected else 25), "missing source")
    for path in files:
        with gzip.open(path, "rt") as source, gzip.open(Path(destination) / path.name, "rt") as issued:
            summary = audit(map(json.loads, source), map(json.loads, issued), mode)
        stats.update(summary)
        print(path.name[:4], json.dumps(summary, sort_keys=True), flush=True)
    print("total", json.dumps(stats, sort_keys=True))
    if not selected:
        require((stats["dispatches"], stats["continuous"], stats["windows"]) == (7500, 6954, 19381),
                "incomplete historical comparison")


if __name__ == "__main__":
    main(*sys.argv[1:])
