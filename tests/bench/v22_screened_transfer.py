"""Recompute all projections and pair the physical cost with prior signed runs."""
from argparse import ArgumentParser
from collections import Counter
from hashlib import sha256
from itertools import accumulate
import json
from pathlib import Path
from time import perf_counter_ns

from scripts.v22_cancellations import join, lower, permitted
from scripts.v22_finite_methods import validate
from scripts.v22_operational import digest, require
from scripts.v22_program_bounds import inequalities, recipes

ARMS = ("parent_only", "latest_only", "parent_rebind", "active")


def screened(program, counts):
    word = program["word"]
    code = recipes(word)
    require(code == program["code"], "changed compiler")
    indices = program["eliminate"]
    slot, left, right = (indices[k]-1 for k in ("slot", "left", "right"))
    sums = list(accumulate(counts, initial=0))
    xs = range(1, len(counts)+1) if program["port"] == 1 else sums[:-1]
    ys = counts if program["goal"] == 1 else sums[1:]
    equations = [inequalities(word, code, x, y) for x, y in zip(xs, ys, strict=True)]
    minimum = permitted(word)
    result = Counter(ordered=0, scalar=0, expanded=0, combined=0)
    for i in range(len(equations)-1, 0, -1):
        a, b = equations[i-1][left], equations[i][right]
        # Independently materialize even those rows the proposed algorithm
        # did not need. Necessity is checked by an unbounded integer oracle.
        full = join(a, b, slot)
        if full is None:
            continue
        result["combined"] += 1
        params = [1 if op == "plus" else 2 for op in word]
        params[slot] = 0
        if len(params) > 1:
            params[int(slot == 0)] = minimum

        def value(row):
            const, coeff = row
            return const+sum(x*y for x, y in zip(coeff, params, strict=True))

        u, v = abs(b[1][slot]), abs(a[1][slot])
        p, q = value(a), value(b)
        if min(p, q) >= 0 or p+q >= 0 and (p >= 0 and u >= v or q >= 0 and v >= u):
            kind = "ordered"
        elif value(full) >= 0:
            kind = "scalar"
        else:
            kind = "expanded"
        result[kind] += 1
        bound = lower(full, word)
        require(kind == "expanded" or bound <= minimum, "lost stronger bound")
        minimum = max(minimum, bound)
    return dict(result, minimum=minimum, examined=max(0, len(counts)-1))


def check(row, original, methods):
    for key in ("id", "packet", "retired", "result"):
        require(digest(row[key]) == digest(original[key]), "changed "+key)
    packet = row["packet"]
    validate(packet)
    projection = row["projection"]
    usage = packet["usage"]
    logical = (usage or {}).get("projection")
    if logical and logical["minimum"]:
        program = methods[packet["used"]]["program"]
        needed = screened(program, packet["counts"])
        require(digest(needed) == digest(projection), "unproved avoided arithmetic")
        require(all(needed[k] == logical[k] for k in ("minimum", "combined", "examined")),
                "changed logical coverage")
    else:
        require(projection is None, "unearned shortcut")
    learned = row["result"]["learned"]
    if learned:
        validate(learned)
        methods[learned["seal"]] = learned


def charge(costs, total, epoch):
    order = [1, 2, 3, 4] if epoch % 2 else [2, 1, 4, 3]
    require(costs["order"] == order, "unpaired order")
    timings = Counter()
    for kind in ("issue", "settlement"):
        require(len(costs[kind]) == 4, "incomplete repeats")
        for run, name in zip(costs[kind], ("original", "tested", "tested", "original"), strict=True):
            require(set(run) == {"wall_ns", "gc_ns", "compile_ns", "allocated"} and
                    all(type(n) is int and n >= 0 for n in run.values()), "missing costs")
            timings.update({name+"_"+key: num for key, num in run.items()})
            timings[name+"_"+kind+"_ns"] += run["wall_ns"]
    timings.update(events=1, faster=timings["tested_wall_ns"] < timings["original_wall_ns"])
    total.update(timings)
    return timings


def audit(measured, archives):
    results = {}
    with measured.open() as file:
        seen = map(json.loads, file)
        for name in ARMS:
            methods, parents, proofs, keys = {}, set(), [], set()
            all_cost, warm, active, first, physical, independent = (Counter() for _ in range(6))
            with archives[name].open() as stale:
                for epoch, original in enumerate(map(json.loads, stale), 1):
                    row = next(seen)
                    key = tuple(row["id"])
                    require(row["name"] == name and key not in keys, "wrong comparison arm")
                    keys.add(key)
                    check(row, original, methods)
                    packet = row["packet"]
                    proofs.append(digest([key, packet["seal"], original["ordinary"], row["result"]]))
                    times = charge(row["costs"], all_cost, epoch)
                    for control in ("withdrawn", "inspection"):
                        cost = row["costs"][control]
                        if cost:
                            independent.update({control+"_"+k: n for k, n in cost.items()})
                    if not times["tested_compile_ns"] and not times["original_compile_ns"]:
                        warm.update(times)
                    if row["projection"]:
                        active.update(times)
                        if row["result"]["first"]:
                            parents.add(packet["parent"])
                            first.update(times)
                            physical.update({k: n for k, n in row["projection"].items() if k != "minimum"})
                            physical.update(generated=packet["usage"]["generated"],
                                            inequalities=packet["usage"]["inequalities"])
            require(proofs, "empty comparison")
            results[name] = dict(proofs=digest(proofs), all=all_cost, warm=warm, activated=active,
                                 first=first, first_work=physical, parents=sorted(parents), checks=independent)
        require(next(seen, None) is None, "unexpected tail")
    return dict(arms=results, input_sha256=sha256(measured.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("measured", type=Path)
    for name in ARMS:
        parser.add_argument("--"+name.replace("_", "-"), type=Path, required=True)
    args = vars(parser.parse_args())
    started = perf_counter_ns()
    report = audit(args.pop("measured"), args)
    print(json.dumps(dict(**report, verification_ns=perf_counter_ns()-started), sort_keys=True))
