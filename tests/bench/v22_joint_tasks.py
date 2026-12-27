"""Recover pure preimage calls, with all inverse bindings, from an audited public replay."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import sys
from unittest.mock import patch

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root), str(root/"python/src")]

from scripts.v22_operational import audit_domain, digest, verify_joint_images
from scripts.v22_projection import Projections
from tests.bench.v22_role_prefix import EXPERIMENT, records, require


def matrices(rows, joint, counts):
    """Keep source indices outside the pure relation and restore even colliding programs."""
    verify_joint_images(rows, joint, counts)
    scopes, writers = defaultdict(list), defaultdict(set)
    for i, (proposal, proof) in enumerate(rows):
        scopes[tuple(t[:3] for t in proof["targets"])].append(i)
        for x, y, _, color in proof["targets"]:
            writers[tuple(proposal["command"]), x, y].add(color)
    work = {}
    for scope, group in scopes.items():
        goals, rivals = defaultdict(list), set()
        for i in group:
            goals[tuple(t[3] for t in rows[i][1]["targets"])].append(i)
            rivals.update(tuple(cmd) for _, cmd in rows[i][1]["negative"])
        for target, owners in goals.items():
            columns = []
            for (x, y, original), value in zip(scope, target, strict=True):
                readings = [3 if writers[tuple(rows[i][0]["command"]), x, y] == {value} else 1 for i in group]
                columns.append(tuple(readings + [3 if original == value else 1]*len(rivals)))
            key = tuple(sorted(dict.fromkeys(columns), key=lambda c: c.count(3)))
            bindings = {column: j for j, column in enumerate(key, 1)}
            work.setdefault(key, []).append(dict(rows=group, owners=owners, rivals=sorted(rivals),
                                                  obligations=[bindings[c] for c in columns]))
    require(len(work) == counts["joint_computations"] and sum(map(len, work.values())) == counts["joint_uses"],
            "lost joint command or occurrence")
    return work


def replay(lines, output):
    source = EXPERIMENT/"final"
    games = json.loads((source/"summary.json").read_bytes())["captures"]
    totals = Counter()
    for game, checksum in sorted(games.items()):
        events = records(source/"public"/(game+".jsonl.gz"), checksum)
        for issue in events:
            if issue["kind"] == "reset":
                before = next(events)["value"]
                require(next(events)["kind"] == "settlement", "incomplete reset")
                current, known, attempts = None, [], Counter()
                projections = Projections()
                continue
            totals["steps"] += 1
            step = totals["steps"]
            data = json.loads(next(lines))
            require(data["number"] == step and data["game"] == game, "changed history order")
            report = data["report"]
            current = current or f"root-{step}"
            work = {}

            def collect(rows, joint, counts):
                require(not work, "repeated joint dispatch")
                work.update(matrices(rows, joint, counts))

            with patch("scripts.v22_operational.verify_joint_images", collect):
                audit_domain(report, known, before["frame"][-1], data["candidates"], before=current,
                             menu=before["available_actions"], attempts=attempts)
            projections.verify(report, known, before["frame"][-1], data["projection"])
            require(bool(work) == ("joint" in report), "unseen preimage")
            if work:
                key = digest(report)
                for index, (columns, uses) in enumerate(work.items(), 1):
                    output.write(json.dumps(dict(game=game, number=step, report=key, call=index, columns=columns,
                                                 access=[2]*len(columns[0]), uses=uses), separators=(",", ":"))+"\n")
                    totals.update(calls=1, uses=len(uses), columns=len(columns), commands=len(columns[0]))
            action = issue["value"]["action"]
            result = next(events)["value"]
            if next(events)["value"]["aligned"]:
                totals["eligible"] += 1
                frames = result["frame"]
                known.append(dict(before=current, event=str(step), command=action,
                                  prior=before["frame"][-1], after=frames[-1], frames=frames))
                current = str(step)
                attempts[tuple(action)] += 1
            else:
                current = None
            before = result
        print(game, dict(totals), flush=True)
    require(next(lines, None) is None and totals["steps"] == 1250 and totals["eligible"] == 1235,
            "partial replay")
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with gzip.open(args.trace, "rb") as stream, gzip.open(args.output, "xt") as log:
        print(json.dumps(replay(stream, log)))
