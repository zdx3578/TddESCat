"""Independent finite questions and release checks for generated point pullbacks."""
from collections import Counter
import gzip
import json
from pathlib import Path
from statistics import median
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.v22_operational import digest, require
from tests.bench.v22_joint_audit import reference

PARENT = "cd8d582734889406854c254512cbe1b9134af1f5"
PHASES = ("discovery", "review", "reuse")


def inputs(history, live):
    """Separate program questions by actual inputs, not just report or source ids."""
    def rows(path, signed):
        seen = set()
        with gzip.open(path, "rb") as stream:
            for line in stream:
                r = json.loads(line)
                source = r["game"], r["number"], r["call"]
                require(source not in seen and len(r["report"]) == 64 and r["uses"], "invalid source")
                seen.add(source)
                if signed:
                    require(all(len(r[k]) == 64 for k in ("decision", "receipt", "prefix"))
                            and r["event"] != r["parent"] and len(r["commit"]) == 40, "missing actual origin")
                yield r

    current = list(rows(live, True))
    held = {r["game"] for r in current}
    original = list(rows(history, False))
    games = sorted({r["game"] for r in original} - held, key=lambda g: digest(["fibre", g]))
    stages = [[], [], []]
    used, counts = set(), Counter()
    lineage = [[], [], []]

    def add(stage, kind, payload, source):
        key = digest([kind, payload])
        counts[kind] += 1
        if stage is not None:
            lineage[stage].append([key, source])
        if key in used:
            return
        used.add(key)
        if stage is not None:
            stages[stage].append((kind, payload, source, key))

    def recover(stage, r):
        a, cols = r["access"], r["columns"]
        require(a and cols and all(len(c) == len(a) and set(c) <= {1, 2, 3} for c in cols)
                and set(a) <= {1, 2}, "incomplete finite carrier")
        source = [r["game"], r["number"], r["call"], digest(r)]
        add(stage, "goal", [a, cols], source)
        for k, use in enumerate(r["uses"], 1):
            # Join the ordered scope rows to the rows owning this target.
            # This problem is reconstructed from genuine inverse bindings,
            # not counted as an additional native call made during play.
            group, owners = use["rows"], use["owners"]
            ids = {row: index for index, row in enumerate(group, 1)}
            require(len(group) == len(ids) and len(owners) == len(set(owners)) > 0 and set(owners) <= ids.keys()
                    and set(use["obligations"]) == set(range(1, len(cols)+1))
                    and len(group)+len(use["rivals"]) == len(a), "lost binding or target")
            add(stage, "join", [len(group), [ids[row] for row in owners]], source+[k])

    for stage in range(2):
        for r in original:
            if r["game"] in games[stage::2]:
                recover(stage, r)
    # Do not award novelty for old tasks in games later used for transfer.
    for r in original:
        if r["game"] in held:
            recover(None, r)
    for r in current:
        recover(2, r)
    for block in stages:
        require({x[0] for x in block} == {"join", "goal"}, "missing task family")
    return stages, dict(historical=len(original), live=len(current), held=sorted(held), games=games,
                        occurrences=dict(counts), origins=list(map(digest, lineage)), distinct=len(used))


def answer(kind, data):
    if kind == "goal":
        return reference(*data)
    require(kind == "join", "unrecognised pullback")
    n, right = data
    locations = {v: j for j, v in enumerate(right, 1)}
    left = [i for i in range(1, n+1) if i in locations]
    return left+[locations[i] for i in left]


def channel(shape):
    width, ports = shape
    require(type(width) is int and width > 0 and ports and all(type(x) is int and 1 <= x <= width for x in ports),
            "invalid shape")
    outputs = [tuple(k for k, label in enumerate(ports, 1) if label == x) for x in range(1, width+1)]
    image = sorted(set(outputs))
    return [width, len(ports), *ports, *(image.index(s)+1 for s in outputs), len(image),
            *(x for word in image for x in (len(word), *word))]


def adaptations(kind, data):
    if kind == "goal":
        access, cols = data
        yield [1, *access[1:]], cols
        yield access, [[2, *cols[0][1:]], *cols[1:]]
        if len(cols) > 1:
            yield access, cols[1:]
            yield access, cols[::-1]
        for grant in (1, 2):
            yield [*access, grant], [[*c, c[0]] for c in cols]
    else:
        n, right = data
        yield n, right[::-1]
        yield n, [n+1]
        if len(right) > 1:
            yield n, right[1:]
        yield n+1, [*right, n+1]


def receipt(cases):
    return dict(keys=[c[3] for c in cases], origins=[c[2] for c in cases],
                answers=digest([answer(k, d) for k, d, *_ in cases]),
                revised=sum(1 for k, d, *_ in cases for _ in adaptations(k, d)))

def seal(history, live, observations, report):
    stages, population = inputs(history, live)
    require(report["population"] == population and report["parent"] == PARENT
            and report["control"] is False and report["observations"] == digest(observations),
            "missing or unrelated family comparison")
    # Reconstruct the actual point families at the two uses independently.
    expected = [[3, [3, 2]] if k == "goal" else [2, [2]] for k, *_ in stages[0]]
    require(observations == expected, "unverified projection sites")
    shapes = sorted({(w, tuple(ports)) for w, ports in expected if expected.count([w, ports]) > 1})
    require(report["shapes"] == [[w, list(p)] for w, p in shapes] and len(shapes) >= 2, "missing shared question")
    lines = [[len(shapes)], *map(channel, shapes)]
    records = iter(report["records"])
    for phase, tasks in zip(PHASES, stages, strict=True):
        for kind in ("goal", "join"):
            group = [t for t in tasks if t[0] == kind]
            proof = receipt(group)
            stage = next(records, None)
            require(stage and stage["count"] == len(group) > 0 and stage["phase"] == phase
                    and stage["kind"] == kind and stage["source"] == digest(proof)
                    and stage["changed"] == proof["revised"] > 0, "lost task or missing alteration")
            costs = stage["results"]
            require(len(costs) == 2 and all(len(runs) == 4 for runs in costs)
                    and all(all(type(x[k]) is int and x[k] > 0 for k in
                                ("total_ns", "runtime_ns", "sent", "received")) and x["total_ns"] >= x["runtime_ns"]
                            for runs in costs for x in runs), "missing service times")
            full, native = ([median(x[k] for x in runs) for runs in costs] for k in ("total_ns", "runtime_ns"))
            require(stage["median_ns"] == full and full[0] > full[1] and native[0] > native[1],
                    "no marginal time saving")
            lines.append([len(group), proof["revised"], *(int(x*2) for x in (*full, *native)), int(digest(stage), 16)])
    require(next(records, None) is None, "unexplained computation")
    return "".join(" ".join(map(str, row))+"\n" for row in lines).encode()


def proof(history, live, folder):
    return seal(history, live, json.loads((folder/"observations.json").read_bytes()),
                json.loads((folder/"comparison.json").read_bytes()))


if __name__ == "__main__":
    sys.stdout.buffer.write(proof(*map(Path, sys.argv[1:])))
