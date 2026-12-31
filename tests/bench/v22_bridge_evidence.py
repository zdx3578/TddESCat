"""Compare phase receipts on the same original occurrences and frozen forecasts."""
from collections import Counter
from itertools import product
from pathlib import Path
import gzip
import json
import sys

import numpy as np

from scripts.v22_motion_revisions import bridges
from scripts.v22_operational import digest, require


def small_components(cells, width, arity):
    """Tiny reference by merging the endpoints of each undirected edge."""
    groups = {j: {j} for j in cells}
    for i, j in product(cells, repeat=2):
        if i >= j or j in groups[i]:
            continue
        dx = abs((i-1) % width - (j-1) % width)
        dy = abs((i-1) // width - (j-1) // width)
        if (dx + dy if arity == 4 else max(dx, dy)) == 1:
            union = groups[i] | groups[j]
            for member in union:
                groups[member] = union
    return {tuple(sorted(v)) for v in groups.values()}


def exhaustive():
    counts = Counter()
    for height, width, size in ((1, 3, 3), (2, 2, 2)):
        domain = list(product(range(size), repeat=width*height))
        screens = {x: np.asarray(x, dtype=np.uint8).reshape(height, width) for x in domain}
        groups = {(a, c, x): small_components([i for i, v in enumerate(x, 1) if c == v], width, a)
                  for a, c, x in product((4, 8), range(size), domain)}
        for left, mid, right in product(domain, repeat=3):
            expected = []
            for c, a in product(range(size), (4, 8)):
                ends = groups[a, c, left] & groups[a, c, right]
                for component in sorted(groups[a, c, mid]):
                    legs = sorted(x for x in ends if set(x) <= set(component))
                    if len(legs) < 2:
                        continue
                    added = sorted(set(component).difference(*legs))
                    fresh = [i for i in added if left[i-1] != c]
                    absent = [i for i in fresh if left[i-1] != right[i-1]]
                    expected.append(dict(color=c, arity=a, phase=1, groups=[list(x) for x in legs], added=added,
                                         fresh=fresh, unrestored=absent, restored=not absent))
            got = bridges(screens[left], [screens[mid], screens[right]])
            require(got == expected, "missed or extra temporary component")
            counts.update(triples=1, rows=len(got), incomplete=sum(not b["restored"] for b in got))
    return counts


def index(row):
    return row["arity"], row["color"], row["phase"], tuple(map(tuple, row["groups"])), tuple(row["added"])


def compare(base, new, n):
    counts = Counter()
    files = sorted(base.glob("*.jsonl.gz"))
    require(len(files) == 25 and {p.name for p in files} == {p.name for p in new.glob("*.jsonl.gz")}, "different games")
    events = []
    for file in files:
        with gzip.open(file, "rt") as old, gzip.open(new/file.name, "rt") as issued:
            for serial in range(1, n+1):
                a, b = (json.loads(next(it)) for it in (old, issued))
                require(serial == a["total"] == b["total"] and a["ok"] == b["ok"] and
                        a["command"] == b["command"] and a["plan"] == b["plan"],
                        "changed prefix or proposal")
                # Earlier image witnesses lack the later frozen decomposition.
                for row in (a, b):
                    if row["plan"] is not None:
                        require(row["seal"] == digest([row["plan"], row["image"]]), "changed commitment")
                    require(row["measured"] == (digest(row["result"]) if row["ok"] else None), "changed measurement")
                if b["image"] is None:
                    require(a["image"] is None, "lost image")
                else:
                    cleaned = []
                    for item in b["image"]["witnesses"]:
                        require("decomposition" in item, "new witness lacks decomposition")
                        cleaned.append({k: v for k, v in item.items() if k != "decomposition"})
                    require(a["image"] == dict(b["image"], witnesses=cleaned), "changed image beyond decomposition")
                counts.update(dispatch=1)
                if not a["ok"]:
                    continue
                x, y = a["result"], b["result"]
                require(x["details"] == y["details"], "changed local response")
                counts.update(continuous=1)
                original = {index(r): r for r in x["bridges"]}
                current = {index(r): r for r in y["bridges"]}
                require(len(original) == len(x["bridges"]) and len(current) == len(y["bridges"]) and
                        original.keys() <= current.keys(), "lost or duplicate occurrence")
                if not current:
                    require("recovery" not in y, "spurious bridge evidence")
                    continue
                require(y["recovery"]["version"] == 2 and y["recovery"]["control"] is False, "unauthorized recovery")
                implied = Counter()
                for e in y["recovery"]["episodes"]:
                    for t in e["phases"]:
                        implied[index(dict(e, phase=t))] += 1
                    members = sorted(p for g in e["groups"] for p in g) + e["added"]
                    roles = {p: r for r in e["ports"] for p in r["sites"]}
                    require(len(set(members)) == len(members) == sum(len(r["sites"]) for r in e["ports"])
                            and set(members) == set(roles), "wrong decomposition")
                    require(set.intersection(*(set(r["present"]) for r in e["ports"])) == set(e["common"])
                            and set.intersection(*(set(r["returned"]) for r in e["ports"])) == set(e["original"])
                            and set(e["phases"]) <= set(e["common"]), "incorrect common windows")
                    missing = [p for p in e["fresh"] if roles[p]["initial"] != roles[p]["final"]]
                    require(e["unrestored"] == missing and e["restored"] == (not missing)
                            and e["complete"] == all(r["initial"] == r["final"] for r in e["ports"]),
                            "changed endpoint roles")
                require(implied == Counter(current.keys()), "incomplete bridge coverage")
                kinds = Counter()
                for key, row in current.items():
                    previous = original.get(key)
                    tag = ("new" if previous is None else
                           "same" if previous["restored"] == row["restored"] else "recovered" if row["restored"] else "lost")
                    kinds[tag] += 1
                    counts[tag] += 1
                    counts["rows"] += 1
                    counts["restored"] += int(row["restored"])
                counts["events"] += 1
                counts["complete_events"] += int(any(r["restored"] for r in current.values()))
                events.append([file.name[:4], serial, b["command"], kinds])
            require(next(old, None) is next(issued, None) is None, "trailing occurrence")
    require(counts["continuous"] == {300: 6954, 50: 1235}[n], "incomplete batch")
    return dict(counts=counts, events=events)


if __name__ == "__main__":
    if len(sys.argv) == 1:
        print(json.dumps(exhaustive(), sort_keys=True))
    else:
        print(json.dumps(compare(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])), sort_keys=True))
