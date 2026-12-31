"""Rebuild Julia's guard replay, including the unserved and unknown outcomes."""
import argparse
from collections import defaultdict
import gzip
import json
from pathlib import Path

import numpy as np

from scripts import v22_motion_revisions as motion, v22_revision_trials as trials
from scripts.v21_collect import save
from scripts.v22_operational import require
from tests.bench.v22_guard_forks import file_digest, identity, inspect_arm, prefixes
from tests.bench.v22_motion_audit import check_equal


def proposals(prefix, horizon):
    prior = anchor = None
    serial, review = 0, motion.MotionReview()
    for item in prefix:
        command, reply = tuple(item["action"]), item["response"]
        serial += int(command[0] != 0)
        if (command[0] not in (0, 7) and not reply["full_reset"] and
                prior["levels_completed"] == reply["levels_completed"] and
                prior["state"] == reply["state"] == "NOT_FINISHED"):
            review.observe(str(serial), command, np.asarray(prior["frame"][-1], dtype=np.uint8),
                           np.asarray(reply["frame"][-1], dtype=np.uint8))
        else:
            anchor = str(serial)+("/reset" if command[0] == 0 else "")
            review = motion.MotionReview()
        prior = reply
    groups = {e: e for e in review.events}
    commands = sorted({tuple(s.command) for s in review.samples if s.command[0] in prior["available_actions"]})
    request = dict(mode="full", protection=dict(remaining=horizon-serial),
                   before=review.events[-1], anchor=anchor, reads=[anchor, *review.events])
    route = dict(rebind=None, offer=None)

    def run(rank):
        review.rank_guards = rank
        return trials.propose(review, {}, request, review.samples, review.frame, commands, route, groups)

    old, new = run(False), run(True)
    initial = (old or {}).get("trial")
    chosen = (new or {}).get("trial")
    require(bool(initial) == bool(chosen), "new or removed eligibility")
    if initial:
        for field in ("id", "sources", "origins", "proof_paths", "guaranteed", "kind", "evidence"):
            require(initial[field] == chosen[field], "replaced trial or support")
        if initial["command"] != chosen["command"]:
            diag = chosen["choice"]
            require(tuple(initial["command"]) == tuple(diag["original"]) and
                    tuple(diag["worst"]) < tuple(diag["initial"]), "not a strict reduction")
    return commands, initial, new, request, groups, review.frame


def compare(long, short, out, proof, payments):
    value, meta = identity(long, short, out, proof)
    root = out/"arms"
    frozen, end = root/"frozen.json", root/"closed.json"
    seal, receipt = file_digest(frozen), json.loads(end.read_bytes())
    labels = json.loads(frozen.read_bytes())
    since = labels.pop("started_ns")
    require(receipt["seal"] == seal and meta == labels, "changed menu")
    groups = defaultdict(list)
    for arm, game, prefix in prefixes(long, short, value):
        e = value["entries"][arm["index"]]
        groups[game, len(prefix)].append((arm, prefix, e["horizon"]))
    result = []
    with payments.open("rb") as stream:
        for row in map(json.loads, stream):
            key = row["game"], row["index"]
            items = groups.pop(key)
            expected = {arm["id"] for arm, _, _ in items}
            _, prefix, horizon = items[0]
            commands, old, preview, plan, origins, frame = proposals(prefix, horizon)
            check_equal(commands, row["commands"], "menu")
            check_equal(preview, row["preview"], "unsealed preview")
            trial = (preview or {}).get("trial")
            report = dict(game=key[0], index=key[1], number=row["number"],
                          original=old and old["command"], selected=trial and trial["command"],
                          choice=trial and trial.get("choice"), outcomes=[])
            for item in row["payments"]:
                i = item["arm"]
                expected.remove(i)
                arm, = [a for a, _, _ in items if a["id"] == i]
                path = root/f"{i}.jsonl.gz"
                require(file_digest(path) == receipt["captures"][path.name], "changed physical response")
                order = item["order"]
                r = order["revision"]
                require(order["before"] == plan["before"] and order["reads"] == plan["reads"] and
                        order["selected"] == arm["command"] and r["seal"] == preview["seal"] and
                        not r["admission"]["ranked"] and not r["admission"]["changed"], "different ballot")
                served = tuple(order["selected"]) == tuple(trial["command"])
                require(served == r["admission"]["served"], "different companion")
                check_equal(trial, r["trial"], "candidate")
                check_equal(preview["model"] if served else None, r["model"], "unserved model")
                prediction = next((p for p in preview["predictions"] if list(p["command"]) == order["selected"]), None)
                check_equal(prediction, r["prediction"], "other command")
                with gzip.open(path, "rb") as responses:
                    info, reply = inspect_arm(map(json.loads, responses), arm, key[0], prefix, seal,
                                              since, receipt["finished_ns"])
                require(info["status"] == "aligned", "unmeasured branch")
                actual = trials.measure(order, f"fork/{i}", "continuous", reply, origins, frame)
                check_equal(actual, item["payment"], "wrong resulting observation")
                obs = actual["trial"]["observation"]
                report["outcomes"].append(dict(id=i, status=actual["trial"]["status"],
                                               residual=obs and obs["comparison"].get("residual")))
            require(not expected or trial is None, "missing paid menu")
            result.append(report)
            print(key, report["original"], report["selected"], report["outcomes"])
    require(not groups, "omitted menu")
    save(payments.with_suffix(".json"), dict(seal=seal, sha256=file_digest(payments), groups="event labels only",
                                           results=result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("long", "short", "out", "proof", "payments"):
        parser.add_argument(name, type=Path)
    compare(**vars(parser.parse_args()))
