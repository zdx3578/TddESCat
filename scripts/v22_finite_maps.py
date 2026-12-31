"""Independent finite projections and member-class certificates.

Rows are read as sets of observed tags at each public coordinate.
A surviving one-dimensional equality is necessary, never sufficient.
The independent verifier below uses set propagation and connected sets.
"""
from copy import deepcopy
from itertools import permutations, product

from scripts.v22_finite_discovery import Budget, Incomplete, number
from scripts.v22_operational import digest, require


def _classes(request):
    groups = {i: {i} for i in range(1, request["width"] + 1)}
    forest = []
    for i, (a, b) in enumerate(request["pairs"], 1):
        if groups[a] is groups[b]:
            continue
        union = groups[a] | groups[b]
        for item in union:
            groups[item] = union
        forest.append(i)
    reps = sorted({min(g) for g in groups.values()})
    projection = [reps.index(min(g)) + 1 for g in groups.values()]
    blocked, allowed = [], []
    for k, leader in enumerate(reps, 1):
        reasons = sorted(groups[leader].intersection(request["excluded"]))
        if reasons:
            blocked.append((k, reasons[0]))
        else:
            allowed.append(k)
    return dict(projection=projection, forest=forest, allowed=allowed, blocked=blocked)


def _permitted(left, right, delta, work):
    labels = set().union(*left, *right)
    while labels:
        old = labels.copy()
        for i in range(min(0, -delta), max(len(left), len(right) - delta)):
            work.rows += 1
            j = i + delta
            a = left[i] & labels if 0 <= i < len(left) else set()
            b = right[j] & labels if 0 <= j < len(right) else set()
            if not a or not b:
                labels -= a | b
            if not labels:
                break
        if labels == old:
            break
    return labels


def _axes(positions, extent, work):
    def projected(frame):
        vectors = [[set() for _ in range(dim)] for dim in extent]
        for p, value in frame.items():
            for axis, x in enumerate(p):
                vectors[axis][x].add(value)
        return vectors

    source, target = positions
    active = {source[p] for p in source if source[p] != target[p]}
    sides = {}
    for (i, left), (j, right) in product(enumerate(projected(source), 1),
                                        enumerate(projected(target), 1)):
        sides[i, j] = []
        for delta in range(1 - len(left), len(right)):
            work.charge()
            possible = _permitted(left, right, delta, work)
            if possible & active:
                sides[i, j].append((delta, possible))
    singles = work.calls
    plans = []
    for i, j in permutations(range(1, len(extent) + 1)):
        for (x, a), (y, b) in product(sides[i, 1], sides[j, 2]):
            work.charge()
            if a & b & active and (i, j, x, y) != (1, 2, 0, 0):
                plans.append(dict(ports=(i, j), step=(x, y)))
    return plans, dict(raw=2*len(source)**2, singles=singles,
                       survived=sum(map(len, sides.values())),
                       joined=work.calls - singles, full=len(plans))


def _incidence(plan, positions):
    source, target = positions
    mapped = {p: tuple(p[port - 1] + k for port, k in zip(plan["ports"], plan["step"], strict=True))
              for p in source}
    outside = {source[p] for p, q in mapped.items() if q not in target}
    outside.update(target[q] for q in target.keys() - set(mapped.values()))
    edges = {tuple(sorted((source[p], target[q]))) for p, q in mapped.items() if q in target}
    return mapped, (tuple(sorted(edges)), tuple(sorted(outside)))


def discover(before, after, *, origin="", solve=None, budget=65536):
    require(type(budget) is int and budget >= 0, "bad map allowance")
    require(isinstance(origin, str), "unbound occurrence")
    require(len(before) > 0 and len(before[0]) > 0 and len(after) == len(before), "bad source")
    w, h = len(before[0]), len(before)
    raw = [[[number(c) for c in line] for line in f] for f in (before, after)]
    require(all(len(line) == w for f in raw for line in f), "ragged map")
    colors = sorted({c for f in raw for line in f for c in line})
    labels = {c: i for i, c in enumerate(colors, 1)}
    source, target = positions = tuple({(x, y): labels[c] for y, row in enumerate(f)
                                        for x, c in enumerate(row)} for f in raw)
    evidence = digest([origin, raw])
    changed = sum(source[p] != target[p] for p in source)
    state, work, plans, counts = "unknown", Budget(budget), [], None
    if changed:
        try:
            plans, counts = _axes(positions, (w, h), work)
        except Incomplete:
            state = "pending"
    slots, requests, seen = [], [], {}
    for plan in plans:
        _, key = _incidence(plan, positions)
        if key not in seen:
            requests.append(dict(width=len(colors), pairs=key[0], excluded=key[1]))
            seen[key] = len(requests)
        slots.append(seen[key])
    answers = list(map(_classes, requests))
    binding = digest([evidence, plans, slots, requests])
    if solve is not None and requests:
        require(digest(solve(deepcopy(requests))) == digest(answers), "unproved coequalizer")
    candidates = []
    for ordinal, (slot, plan) in enumerate(zip(slots, plans, strict=True), 1):
        reply = answers[slot - 1]
        if not reply["allowed"]:
            continue
        mapped, _ = _incidence(plan, positions)
        for k in reply["allowed"]:
            members = {i for i, cls in enumerate(reply["projection"], 1) if cls == k}
            group = [colors[i - 1] for i in sorted(members)]
            old = [p for p in source if source[p] in members]
            new = [mapped[p] for p in old]
            require(set(new) == {q for q in target if target[q] in members}, "failed map")
            if set(old) == set(new):
                continue
            frozen = digest([binding, ordinal, reply, k, group, old, new])
            copies = all(source[p] == target[mapped[p]] for p in old)
            candidates.append(dict(colors=group, **plan, source=old, target=new, shared=len(old) > 1,
                                   copy=copies, request=ordinal, evidence=frozen))
    if candidates:
        state = "candidates"
    cert = dict(language="finite/projection/equality/v1", input=evidence, colors=colors, origin=origin,
                plans=plans, slots=slots, requests=requests, binding=binding, answers=answers,
                budget=budget, charged=work.calls, checked=work.rows, counts=counts,
                distinct=len(requests), changed=changed, output=digest(candidates))
    return dict(state=state, candidates=candidates, certificate=cert, authority=False)
