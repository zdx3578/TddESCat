"""Rebuild moving supports by flow conservation and independent union-find.

No component labels, shifts, support subsets or cached classifications from
the Julia implementation are used as input to the reconstruction.
"""

from collections import defaultdict
from itertools import combinations

from scripts import v21_effect_boundary as boundary_reader
from scripts.v21_effect_tasks import require
from scripts.v21_effect_transport import colour, fibre, flow


def components(sites, arity):
    require(arity in (4, 8), "Incorrect connectivity")
    parent = {p: p for p in sites}

    def root(p):
        while parent[p] != p:
            parent[p] = parent[parent[p]]
            p = parent[p]
        return p

    steps = [(1, 0), (0, 1)] + ([(1, 1), (1, -1)] if arity == 8 else [])
    for x, y in sites:
        for u, v in steps:
            q = (x + u, y + v)
            if q in sites:
                parent[root(q)] = root((x, y))
    groups = defaultdict(set)
    for p in sites:
        groups[root(p)].add(p)
    return sorted(groups.values(), key=min)


def read(part, k):
    require(1 <= k <= 3, "Invalid component fold")
    return len(part) if k == 1 else len({p[k-2] for p in part})


def separate(records, arity):
    ambiguity = None

    def key(part, indices):
        return tuple(read(part, k) for k in indices)

    def clash(indices):
        seen = {}
        for i, (_, group, bit) in enumerate(records, 1):
            j, other = seen.setdefault(key(group, indices), (i, bit))
            if other != bit:
                return [j, i]
        return None

    for width in (1, 3):
        domain = range(1, width + 1)
        alias = clash(domain)
        if alias:
            if ambiguity is not None:
                return dict(status="unseparated_components", arity=arity, ambiguity=ambiguity, alias=alias)
            ambiguity = alias
            continue
        witnesses = []
        # All subsets, ordered by size and then lexicographically. The
        # producer solves a general minimum read cover over the same cuts.
        while True:
            selected = next(values for n in range(width+1) for values in combinations(domain, n)
                            if all(not set(values).isdisjoint(w["cut"]) for w in witnesses))
            pair = clash(selected)
            if not pair:
                break
            a, b = (records[i-1] for i in pair)
            cut = [k for k in domain if read(a[1], k) != read(b[1], k)]
            require(cut, "Empty cut in separated partition")
            witnesses.append(dict(conflict=pair, selected=list(selected), cut=cut,
                                  deletion=[dict(omitted=1, assignment=[a[2], b[2]])]))
        fixed = set()
        guards = defaultdict(set)
        for j, group, bit in records:
            vector = key(group, selected)
            if bit:
                guards[vector].add(j)
            else:
                fixed.add(vector)
        if not fixed:
            return dict(status="uniform_motion", arity=arity)
        if not guards:
            return dict(status="no_motion", arity=arity)
        if any(len(ids) < 2 for ids in guards.values()):
            return dict(status="sparse_motion", arity=arity)
        positive = [dict(g=[list(g)], origins=sorted(guards[g])) for g in sorted(guards)]
        return dict(status="candidate", arity=arity, selected=list(selected), guards=positive,
                    fixed=list(map(list, sorted(fixed))), ambiguity=ambiguity, witnesses=witnesses)
    raise ValueError("Missing component classifier")


def partitions(samples, direction, frames=None):
    result, unresolved = [], []

    def retry():
        for prior, parts in unresolved:
            candidate = boundary_reader.extend(parts, prior, frames, direction)
            result.append(candidate)
            if candidate["status"] == "candidate":
                break
        return result

    for arity in (4, 8):
        records = []
        for j, (x, y) in enumerate(samples, 1):
            moving = flow(x, y, direction)
            require(moving is not None, "Direction fails independent flow equation")
            for group in components(x, arity):
                left = min(group)
                conflicts = {p for p in group if (p in moving) != (left in moving)}
                if conflicts:
                    result.append(dict(status="mixed_component", arity=arity, j=j,
                                       left=list(left), right=list(min(conflicts))))
                    return retry()
                records.append((j, group, left in moving))
        fit = separate(records, arity)
        result.append(dict(fit, groups=len(records)))
        if fit["status"] == "candidate":
            return result
        if frames is not None and fit["status"] == "unseparated_components":
            unresolved.append((fit, records))
    return retry()


def refine(rows, n, old, value, prior, *, boundary=False):
    if prior["status"] != "departure_conflict":
        return prior
    incoming = prior["arrival"].get("refinement", {}).get("status") == "partial_disagreement"
    if not incoming and prior["samples"][-1]["status"] not in ("fractional", "no_cover", "unmoved_source"):
        return prior
    source = value if incoming else old
    pairs = [(colour(before, source), colour(frames[n], source)) for _, _, before, frames in rows]
    if not incoming and any(len(x) != len(y) or any(r[3][n][v][u] != value for u, v in x-y)
                            for (x, y), r in zip(pairs, rows, strict=True)):
        return prior
    samples = []
    live = None
    for _, _, frame, frames in rows:
        trial = fibre(frame, frames[n], source)
        samples.append(trial)
        if trial["status"] == "stationary":
            continue
        choices = set(map(tuple, trial["choices"]))
        live = choices if live is None else live & choices
        if not live:
            break
    if not live or len(live) != 1:
        return dict(prior, selection=dict(status="unresolved_direction", source=source, samples=samples))
    direction, = live
    trials = partitions(pairs, direction, [r[2] for r in rows] if boundary else None)
    origins = [i for i, (_, _, frame, frames) in enumerate(rows, 1)
               if not colour(frame, old).isdisjoint(colour(frames[n], value))]
    status = trials[-1]["status"] if len(origins) >= 2 else "unconfirmed_motion"
    selection = dict(status=status, source=source, arrival=incoming, trials=trials)
    if status != "candidate":
        return dict(prior, selection=dict(selection, samples=samples))
    return dict(samples=samples, origins=origins, good=[list(direction)], status=status,
                base=prior, selection=selection)


def reader(proof):
    fit = proof["selection"]
    last = fit["trials"][-1]
    fields = []
    for i in last["selected"]:
        if i > 3:
            fields.append(last["boundary"][i-4])
            continue
        algebra = (dict(leaf="unit", summary="number", merge="add", view="result", output="number") if i == 1 else
                   dict(leaf="singleton", summary="set", merge="union", view="length", output="number"))
        fields.append(dict(axis=i-1, algebra=algebra))
    result = dict(kind="motion", direction=proof["good"][0], source=fit["source"], arrival=fit["arrival"],
                  arity=last["arity"], fields=fields, fixed=last["fixed"])
    if "code" in last:
        result["code"] = last["code"]
    return result


def evaluate(frame, program, meter=None):
    r, = program["readers"]
    if "code" in r:
        require(isinstance(meter, dict) and not meter, "Missing independent destination meter")
        meter.update(existence=0, numeric=0, positions=0, examined=0, replies=0, short=0)
    sites = colour(frame, r["source"])
    active = {}
    updates = 0
    fixed = set(map(tuple, r["fixed"]))
    guards = {tuple(g["g"][0]): j for j, g in enumerate(program["guards"], 1)}
    require(fixed.isdisjoint(guards), "Ambiguous moving signature")
    for part in components(sites, r["arity"]):
        if "code" in r:
            key, steps = boundary_reader.signature(frame, part, r, meter)
            updates += steps
        else:
            key = tuple(read(part, field["axis"]+1) for field in r["fields"])
            updates += len(part)*len(key)
        if key not in fixed:
            if key not in guards:
                return sites, [], 0, updates
            active.update(dict.fromkeys(part, guards[key]))
    dx, dy = r["direction"]
    stable = sites - active.keys()
    land = {}
    for j, (x, y) in enumerate(sorted(active), 1):
        a, b = x+dx, y+dy
        if not (0 <= a < len(frame[0]) and 0 <= b < len(frame)) or (a, b) in stable:
            return sites, [], j, updates
        land[a, b] = active[x, y]
    if r["arrival"]:
        target = land.keys() & colour(frame, program["old"])
        cells = [[x, y, land[x, y]] for x, y in sorted(target)]
    else:
        cells = [[x, y, active[x, y]] for x, y in sorted(active.keys() - land.keys())]
    return sites, cells, len(active), updates
