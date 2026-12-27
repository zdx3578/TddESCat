"""Reconstruct the raw single-cell case without GAP, Julia, or a stored model.

Inputs are two exports of verified paired attempts. A family of correlated
reads yields one joint decision. No branch is issued or authorized here.
"""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from scripts.v22_operational import digest, require


def image(row, width, height):
    f = row["frame"]
    require(len(f) == height and all(len(line) == width for line in f)
            and digest(f) == row["frame_digest"], "Invalid public image")
    return tuple(map(tuple, f))


def binding(row, frame):
    cells = {(x, y) for g in row["programs"] for x, y, _ in g["cells"]}
    require(cells and len(cells) == sum(len(g["cells"]) for g in row["programs"]), "Overlapping cells")
    left, top = min(x for x, _ in cells), min(y for _, y in cells)
    shapes = {}
    for g in row["programs"]:
        phase = g["phase"]
        index = phase["index"] if phase["index"] is not None else -1
        sites = []
        for x, y, _ in g["cells"]:
            require(0 <= y < len(frame) and 0 <= x < len(frame[y]) and frame[y][x] == g["old"],
                    "Wrong source cell")
            sites.append((x - left, y - top))
        require(sites and g["definition"] and g["definition"] not in shapes.values(), "Empty or duplicate role")
        shapes[phase["kind"], index, g["old"], g["value"], tuple(sorted(sites))] = g["definition"]
    order = sorted(shapes)
    return (left, top), order, [shapes[k] for k in order]


def supported(examples, width, height):
    """All sufficient raw pixels with at least two distinct screens per answer cell."""
    sites = {}
    for y in range(height):
        for x in range(width):
            labels = defaultdict(list)
            for f, result in examples.items():
                labels[f[y][x]].append(result)
            if all(len(group) >= 2 and len(set(group)) == 1 for group in labels.values()):
                sites[x, y] = {value: group[0] for value, group in labels.items()}
    require(sites, "No sufficient raw singleton")
    return sites


def verdict(sites, frame, dx=0, dy=0):
    votes = Counter()
    for (x, y), table in sites.items():
        if 0 <= y + dy < len(frame) and 0 <= x + dx < len(frame[0]):
            answer = table.get(frame[y + dy][x + dx])
            if answer is not None:
                votes[answer] += 1
    missing = len(sites) - votes.total()
    answer = next(iter(votes)) if len(votes) == 1 and not missing else None
    return dict(opinion=answer, conflict=len(votes) > 1, unbound=str(missing),
                votes={str(label): str(n) for label, n in votes.items()})


def replay(source, target):
    require(source["game"] == target["game"] and source["seal"] != target["seal"], "Mismatched panels")
    for panel in source, target:
        steps = [r["step"] for r in panel["rows"]]
        require(steps and steps == sorted(set(steps)), "Invalid paired order")
    start = source["rows"][0]
    width, height = len(start["frame"][0]), len(start["frame"])
    (left, top), shapes, owners = binding(start, start["frame"])
    train, known = {}, set()
    cutoff = None
    for row in source["rows"]:
        f = image(row, width, height)
        known.add(f)
        if cutoff is not None:
            continue
        require(row["programs"] == start["programs"] and row["probe"] == start["probe"],
                "Training obligation changed")
        label = 2 if row["complete"]["probe"] else 1
        require(train.setdefault(f, label) == label, "Conflicting training frame")
        counts = Counter(train.values())
        if min(counts[1], counts[2]) >= 2:
            cutoff = row["step"]
    require(cutoff is not None, "No frozen training boundary")
    sites = supported(train, width, height)
    seen, observations = set(), []
    summary = {k: dict(right=0, unknown=0, wrong=0) for k in ("raw", "moved", "consensus")}
    for row in target["rows"]:
        f = image(row, width, height)
        (x, y), parts, names = binding(row, f)
        require(parts == shapes and row["probe"] == start["probe"], "Changed target")
        mode = "source" if f in known else "repeat" if f in seen else "new"
        seen.add(f)
        shift = [x - left, y - top]
        raw, moved = verdict(sites, f), verdict(sites, f, *shift)
        both = raw["opinion"] if raw["opinion"] == moved["opinion"] else None
        label = 2 if row["complete"]["probe"] else 1
        result = dict(step=row["step"], before=row["before"], arms=row["arms"], mode=mode, shift=shift,
                      owners=names, raw=raw, moved=moved, consensus=both, label=label)
        observations.append(result)
        if mode == "new":
            for name in summary:
                answer = both if name == "consensus" else result[name]["opinion"]
                summary[name]["unknown" if answer is None else "right" if answer == label else "wrong"] += 1
    return dict(game=source["game"], source=source["seal"], target=target["seal"], owners=owners,
                training=len(train), cutoff=cutoff, roots=len(sites), fresh=len(seen - known),
                observations=observations, summary=summary)


def audit(source, target, report):
    expected = replay(source, target)
    require(digest(expected) == digest(report), "Different per-branch binding, vote or settlement")
    errors = [r["step"] for r in expected["observations"]
              if r["mode"] == "new" and r["moved"]["opinion"] not in (None, r["label"])]
    return dict(digest=digest(expected), summary=expected["summary"], errors=errors, sites=expected["roots"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "target", "report"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(audit(*(json.loads(f.read_bytes()) for f in (args.source, args.target, args.report)))))
