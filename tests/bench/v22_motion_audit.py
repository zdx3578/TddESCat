"""Compare the Julia replay to an independent, chronological Python execution."""
from collections import Counter
import gzip
import json
import os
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


def audit(stream, evidence, mode, limit=300, policy="consensus", *, relations=False):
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
            plan = (review.plan(anchor, last, before, [command], {}, mode=mode, remaining=limit+1-serial, clock=policy)
                    if command[0] != 7 else None)
            image = motion.commitment(plan, command) if plan else None
            seal = digest([plan, image]) if plan else None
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
            if limit == 300 or "continuous" in settlement["value"]:
                require(settlement["value"]["continuous"] is continuous, "wrong boundary")
            values = dict(x=command[1], y=command[2]) if command[0] == 6 else {}
            require(current["action_input"] == dict(id=command[0], data=values), "wrong full command")
            frames = np.asarray(current["frame"], dtype=np.uint8)
            result = motion.measure(plan, command, before, frames) if continuous else None
            record = dict(total=serial, command=command, ok=continuous, plan=plan, image=image, seal=seal, result=result,
                          measured=digest(result) if result else None)
            if relations and continuous:
                from scripts.v22_motion_relations import relation_revision
                extra = []
                for model, measured in zip(plan["models"], result["details"], strict=True):
                    if (model["state"] != "ready" or model["seed"]["kind"] != "union"
                            or measured["group"] == "rigid"):
                        continue
                    entry = relation_revision(model["seed"]["colors"], model["id"], model["evidence"]["ref"],
                                              last, command, before, frames[-1])
                    if entry:
                        extra.append(entry)
                        split, join = entry["split"], entry["join"]
                        stats.update(relation_rows=1, separate=int(bool(split)), join=int(bool(join)),
                                     both=int(bool(join and split)), missing_parts=int(None in entry["parts"]))
                        if join:
                            stats["join_limited"] += sum(b["status"] == "limited" for b in join["blocks"])
                        if (measured["coupling"] or {}).get("same") is False:
                            stats["shared_counterexample"] += 1
                            stats["preserved_union"] += int(bool(join))
                if extra:
                    record["relations"] = extra
                    stats["relation_events"] += 1
            check_equal(record, next(evidence), serial)
            stats["dispatches"] += 1
        if continuous:
            if image is not None:
                predicted = before.copy()
                seen = set()
                for phase, x, y, a, b in image["forecast"]:
                    require(phase == 0 and (x, y) not in seen and 0 <= x < before.shape[1]
                            and 0 <= y < before.shape[0] and before[y, x] == a and a != b,
                            "invalid replay edit")
                    seen.add((x, y))
                    predicted[y, x] = b
                hit = np.array_equal(predicted, frames[-1])
                for witness in image["witnesses"]:
                    item, = [v["composition"] for v in result["details"] if v["id"] == witness["id"]]
                    require(item["ref"] == witness["ref"] and item["complete"] == hit, "unbound image verdict")
                stats.update(issued=1, hits=int(hit))
            review.observe(last, command, before, frames[-1])
            stats.update(continuous=1, windows=len(frames))
            for row, outcome in zip(plan["models"], result["details"], strict=True):
                stats["models"] += 1
                claim = outcome.get("composition")
                if claim:
                    stats.update(opportunities=1)
                    stats["image_" + claim["status"]] += 1
                    if claim["corrected"]:
                        stats.update(local_answers=1, local_hits=int(claim["corrected"]["local_match"]))
                    if claim["complete"] is not None and claim["old_joined"] is not None:
                        base = claim["baseline"]["complete"]
                        local = claim["corrected"]["complete"]
                        joint = claim["complete"]
                        stats.update(common=1, base=int(base), conditional=int(local),
                                     exterior=int(claim["old_joined"]), joined=int(joint),
                                     gains=int(not base and joint), losses=int(base and not joint),
                                     damaged=int(local and not joint))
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
    limit = int(os.environ.get("TDDE_REPLAY_LIMIT", 300))
    policy = os.environ.get("TDDE_REPLAY_CLOCK", "consensus")
    files = [p for p in sorted(Path(root).glob("*.jsonl.gz")) if not selected or p.name[:4] in selected]
    require(len(files) == (len(selected) if selected else 25), "missing source")
    for path in files:
        with gzip.open(path, "rt") as source, gzip.open(Path(destination) / path.name, "rt") as issued:
            summary = audit(map(json.loads, source), map(json.loads, issued), mode, limit, policy,
                            relations=os.environ.get("TDDE_REPLAY_RELATIONS") == "1")
        stats.update(summary)
        print(path.name[:4], json.dumps(summary, sort_keys=True), flush=True)
    print("total", json.dumps(stats, sort_keys=True))
    if not selected:
        target = {300: (7500, 6954, 19381), 50: (1250, 1235, 4576)}[limit]
        require((stats["dispatches"], stats["continuous"], stats["windows"]) == target,
                "incomplete historical comparison")


if __name__ == "__main__":
    main(*sys.argv[1:])
