"""Reconstruct the finite goal generator's narrow computation grant from closed trials."""
import json
from itertools import chain, combinations
from pathlib import Path
from statistics import median
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.v22_operational import require, digest
from tests.bench.v22_joint_audit import BASE, split, alterations


def goal_program():
    # Independently describe the question over sets. In a joint goal a
    # violated member blocks the command even if another is unreadable.
    sets = sorted(chain.from_iterable(combinations((1, 2, 3), n) for n in range(4)))
    labels = [1 if 1 in s else 2 if 2 in s else 3 for s in sets]
    classes = sorted(set(labels))
    steps = []
    for symbol in (1, 2, 3):
        pairs = [(labels[i], labels[sets.index(tuple(sorted(set(s) | {symbol})))]) for i, s in enumerate(sets)]
        require(len(set(pairs)) == len(classes), "non-deterministic summary")
        steps.append(tuple(dict(pairs)[k] for k in classes))
    actions = sorted(set(steps))
    stable = [int(all(step[k-1] == k for step in actions)) for k in classes]
    return [len(classes), labels[0], len(actions), *classes, *(actions.index(t)+1 for t in steps),
            *chain.from_iterable(actions), *stable, *labels]


def seal(path, report):
    sets, population = split(path)
    require(report["corpus"] == population and report["control"] is False and report["parent"] == BASE,
            "unrelated closure or command credit")
    require(report["altered"] == sum(1 for case in sets for t in case for _ in alterations(t)) > 0,
            "missing change, duplicate or withdrawal")
    entries = [goal_program()]
    for label, tasks, verdict in zip(("discovery", "review", "reuse"), sets, report["records"], strict=True):
        source = dict(phase=label, keys=[t["key"] for t in tasks], events=[t["source"] for t in tasks],
                      answers=digest([t["expected"] for t in tasks]))
        require(verdict["source"] == digest(source) and verdict["phase"] == label and
                verdict["cases"] == len(tasks) > 0 and verdict["lower"] is True,
                "mismatched observations or stages")
        parent, child = verdict["results"]
        require(len(parent) == len(child) == 4 and all(all(type(r[k]) is int and r[k] > 0
                for k in ("sent", "received", "total_ns", "runtime_ns")) and r["runtime_ns"] <= r["total_ns"]
                for r in parent+child), "incomplete timing samples")
        costs = [median(r["total_ns"] for r in group) for group in (parent, child)]
        require(costs == verdict["median_ns"] and costs[1] < costs[0], "no full service improvement")
        require(median(r["runtime_ns"] for r in child) < median(r["runtime_ns"] for r in parent),
                "slower computation")
        entries.append([len(tasks), int(costs[0]*2), int(costs[1]*2), int(digest(verdict), 16)])
    return "".join(" ".join(map(str, row))+"\n" for row in entries).encode()


def proof(folder):
    return seal(folder/"pure.jsonl.gz", json.loads((folder/"verification.json").read_bytes()))


if __name__ == "__main__":
    sys.stdout.buffer.write(proof(Path(sys.argv[1])))
