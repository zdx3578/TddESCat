"""Cross-batch accounting on verified pre-dispatch composition replays.

Run v22_motion_audit.py first. Never give these aggregates to the solver.
"""
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np

from scripts.v22_operational import digest, require


def packed(frame):
    return sha256(np.asarray(frame, dtype=np.uint8).tobytes()).hexdigest()


def actions(root, length):
    files = sorted(root.glob("*.jsonl.gz"))
    require(len(files) == 25, "missing history")
    for f in files:
        game = f.name[:4]
        previous = None
        serial = 0
        with gzip.open(f, "rt") as stream:
            for item in map(json.loads, stream):
                if item["kind"] == "receipt":
                    previous = packed(item["value"]["frame"][-1])
                if item["kind"] == "dispatch":
                    serial += 1
                    require(previous and serial == item["number"], "invalid public prefix")
                    yield (game, serial), (game, tuple(item["value"]["action"]), previous)
        require(serial == length, "incomplete public history")


def inspect_rows(root, length, table, mode, covered):
    folder = root / (str(length) + ("" if mode == "consensus" else "-rate"))
    summaries = defaultdict(Counter)
    seen, keys, claims, opportunities = set(), set(), {}, set()
    for f in sorted(folder.glob("*.jsonl.gz")):
        game = f.name[:4]
        with gzip.open(f, "rt") as source:
            for row in map(json.loads, source):
                identity = game, row["total"]
                require(identity not in keys and identity in table, "duplicate or unsolicited dispatch")
                keys.add(identity)
                key = table[identity]
                require(tuple(row["command"]) == key[1], "wrong command or coordinates")
                plan, image = row["plan"], row["image"]
                if plan:
                    require(row["seal"] == digest([plan, image]), "changed pre-dispatch seal")
                if not row["ok"]:
                    continue
                require(digest(row["result"]) == row["measured"], "unbound receipt")
                measured = {o["id"]: o["composition"] for o in row["result"]["details"] if "composition" in o}
                if not measured:
                    require(image is None, "unsigned composition")
                    continue
                opportunities.add(identity)
                labels = ["all", "game_"+game, "action_"+str(key[1][0])]
                if key not in covered and key not in seen:
                    labels.append("fresh")
                seen.add(key)
                for label in labels:
                    summaries[label].update(opportunities=1, paths=len(measured))
                if image is None:
                    continue
                answers = [measured[w["id"]] for w in image["witnesses"]]
                require(answers and all(a["complete"] == answers[0]["complete"] for a in answers),
                        "multiple full-image verdicts")
                answer = answers[0]
                claims[identity] = digest(image["forecast"]), answer["complete"]
                for label in labels:
                    s = summaries[label]
                    s.update(issued=1, correct=int(answer["complete"]))
                    # Skip comparisons with competing or undefined baselines.
                    scopes = [(a["baseline"] and a["baseline"]["complete"],
                               a["corrected"]["complete"], a["old_joined"]) for a in answers]
                    if len(set(scopes)) != 1 or None in scopes[0]:
                        s["unpaired"] += 1
                        continue
                    base, conditional, outside = scopes[0]
                    full = answer["complete"]
                    s.update(common=1, base=int(base), conditional=int(conditional),
                             outside=int(outside), full=int(full), gained=int(full and not base),
                             lost=int(base and not full), damage=int(conditional and not full))
    if mode == "consensus":
        require(keys == set(table), "incomplete full replay")
    return dict(summaries), claims, opportunities


def compare(root, long, short):
    covered = set()
    batches = {}
    for length, where in ((300, long), (50, short)):
        table = dict(actions(where, length))
        narrow, confirmed, primary = inspect_rows(root, length, table, "consensus", covered)
        broad, offered, secondary = inspect_rows(root, length, table, "rate", covered)
        require(primary == secondary and confirmed.items() <= offered.items(),
                "clock change also changed a common answer or domain")
        lost = set(offered) - set(confirmed)
        batches[length] = dict(consensus=narrow, rate=broad, opportunities=len(primary),
                               withheld=len(lost), withheld_correct=sum(offered[i][1] for i in lost),
                               retained_digest=digest(sorted(confirmed.items())))
        covered.update(table.values())
    return dict(authority=False, inputs=len(covered), batches=batches)


if __name__ == "__main__":
    print(json.dumps(compare(*map(Path, sys.argv[1:])), sort_keys=True))
