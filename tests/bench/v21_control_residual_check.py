"""Independently expand CAP classes and check connected components before measuring any residual."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from tests.bench import v21_control_residual_freeze as freeze
from tests.bench.v21_control_cap_inputs import read, records, stamp
from tests.bench.v21_control_protocol import digest, require, save


def merged(groups, entries):
    """Recover components by transitive closure over shared positions."""
    pools = []
    for part in groups:
        sites = {tuple(entries[i][:2]) for i in part}
        combined = set(part)
        retained = []
        for prior, members in pools:
            if sites.isdisjoint(prior):
                retained.append((prior, members))
            else:
                sites.update(prior)
                combined.update(members)
        retained.append((sites, combined))
        pools = retained
    return {tuple(sorted(v)) for _, v in pools}


def partition(indices, entries):
    address = {tuple(entries[i][:2]): i for i in indices}
    changes = defaultdict(set)
    detached = []
    for (x, y), i in address.items():
        changes[tuple(entries[i][2:4])].add((x, y))
        detached.append({address[k] for k in ((x, y), (x+1, y), (x, y+1)) if k in address})
    for (a, b), first in changes.items():
        second = changes.get((b, a))
        if a >= b or not second or len(first) != len(second):
            continue
        p, q = min(first), min(second)
        if {(x+q[0]-p[0], y+q[1]-p[1]) for x, y in first} == second:
            detached.append({address[k] for k in first | second})
    return merged(detached, entries)


def expected(role, q, choice, models, proof, used):
    i, goal, binding = choice
    c = tuple(binding["command"])
    base = sorted(binding["writes"])
    held = sorted(e[1:] for f in q["local"]["forecasts"] if f["command"] == list(c) for e in f["held"])
    base_table = {(x, y): b for x, y, a, b in base+held}
    require(len(base_table) == len(base)+len(held) and set(map(tuple, goal["target"])) <= set(map(tuple, base))
            and role["index"] == i and role["kind"] == goal["kind"] and role["historical"] == stamp(binding)
            and role["target"] == stamp(goal["target"])
            and list(map(list, role["original"])) == base and list(map(list, role["held"])) == held
            and tuple(role["command"]) == c, "changed incumbent or target")
    commands = [c, *(tuple(cmd) for cmd in q["commands"] if tuple(cmd) != c and 1 <= cmd[0] <= 6)]
    require(list(map(tuple, role["models"])) == commands, "different peer set")
    direct, *others = [models[cmd] for cmd in commands]
    all_changes = sorted(set().union(*(models[cmd].edits for cmd in commands)))
    cells = role["cells"]
    require([tuple(e[:4]) for e in cells] == all_changes, "missing or repeated assignment")
    readers = []
    for cmd in commands:
        predictor = models[cmd]
        explicit = {(x, y): b for x, y, a, b in predictor.edits | predictor.held}
        readers.append((predictor.status, explicit))
    primary, shared, unsafe, already = set(), set(), set(), set()
    for k, (x, y, a, b, ref) in enumerate(cells):
        key = (x, y)
        signed = base_table.get(key, -1)
        answers = [reader.get(key, a if status == "hold" else -1) for status, reader in readers]
        require(0 <= ref < len(proof["inputs"]) and proof["inputs"][ref] == [b, signed, *answers],
                "incorrect residual reading")
        used.add(ref)
        if (x, y, a, b) in direct.edits:
            primary.add(k)
        if len(others) >= 2 and all((x, y, a, b) in m.edits for m in others):
            shared.add(k)
        allow_old = signed == -1 or signed == b
        allow_direct = answers[0] == -1 or answers[0] == b
        if not (allow_old and allow_direct):
            unsafe.add(k)
        if signed == b:
            already.add(k)
        flags = [allow_old, allow_direct, k in primary, k in shared, k in already,
                 k not in unsafe and k in shared, k not in unsafe and k in primary]
        require(proof["codes"][ref] == sum(1 << j for j, on in enumerate(flags) if on),
                "incorrect compatible intersection")
    layers = dict(direct=partition(primary, cells), shared=partition(shared, cells))
    layers["combined"] = merged(layers["direct"] | layers["shared"], cells)
    for key, group in layers.items():
        require(sorted(map(tuple, role["groups"][key])) == sorted(group), "clipped a component")
    layers.update(old=set(), agreed=layers["combined"])
    require(role["arms"].keys() == layers.keys(), "different comparison arms")
    for arm, parts in layers.items():
        accepted = set()
        for part in parts:
            if unsafe.isdisjoint(part) and (arm != "agreed" or set(part) <= primary & shared):
                accepted.update(part)
        require(role["arms"][arm]["extra"] == sorted(accepted-already), "different supplemental decision")
    return len(cells)


def aliases(roles):
    """Physical duplicate branches retain distinct questions but may not assign incompatible values."""
    counters = Counter()
    buckets = defaultdict(list)
    for r in roles:
        buckets[tuple(r["command"])].append(r)
    for group in buckets.values():
        if len(group) < 2:
            continue
        counters["aliases"] += len(group)-1
        for name in group[0]["arms"]:
            explicit = {}
            full = set()
            for r in group:
                added = [r["cells"][i][:4] for i in r["arms"][name]["extra"]]
                full.add(stamp(sorted(map(tuple, r["original"]+added))))
                for x, y, _, b in r["original"]+r["held"]+added:
                    require(explicit.setdefault((x, y), b) == b, "opposed aliases")
            counters[name+"_different_full"] += int(len(full) > 1)
    return counters


def contract(folder):
    result = read(folder/"frozen.json")
    require(result["schema"] == "residual.freeze.v1" and result["order_checked"] and result["code"] == freeze.code()
            and result["proof"] == digest(folder/"readings.json")
            and result["proposals"] == digest(folder/"supplements.jsonl.gz"), "changed frozen proposal")
    return result


def check(args):
    output = contract(args.result)
    require(output["readers"] == digest(args.direct/"issued.json"), "changed supplemental model")
    freeze.signed(args.direct)
    data = read(args.result/"readings.json")
    inputs = data["inputs"]
    require(len(data["codes"]) == output["atoms"] == len(set(map(tuple, inputs))) == len(inputs)
            and data["versions"] == output["versions"], "binding proof incomplete")
    used, totals = set(), Counter()
    sequence = freeze.compile_inputs(args.public, args.queries, args.frozen, args.direct)
    for (q, plans, models, signed), binding in zip(sequence, records(args.result/"supplements.jsonl.gz"), strict=True):
        require(all(q[k] == binding[k] for k in ("game", "step", "prefix", "extent"))
                and stamp(signed) == binding["models"], "wrong supplemental frame")
        totals.update(openings=1, selected=len(plans), queried=bool(plans))
        totals.update(aliases(binding["roles"]))
        for role, claim in zip(binding["roles"], plans, strict=True):
            totals["readings"] += expected(role, q, claim, models, data, used)
    require(len(used) == len(inputs) and all(output["counts"][k] == v for k, v in totals.items()
                                                        if not k.endswith("_different_full")),
            "incomplete expansion")
    save(args.output, dict(checker=digest(Path(__file__)), frozen=digest(args.result/"frozen.json"),
                           atoms=len(used), counts=totals))
    print(digest(args.output), totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("public", "queries", "frozen", "direct", "result", "output"):
        parser.add_argument(name, type=Path)
    check(parser.parse_args())
