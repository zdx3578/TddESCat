"""Independent finite subset checks on a bound pair of observed supports."""
from collections import defaultdict
from hashlib import sha256
from itertools import combinations

from scripts.v22_member_quotients import solve
from scripts.v22_operational import digest, require


def spans(edges, members):
    connected = {members[0]}
    while True:
        prior = len(connected)
        for a, b in edges:
            if a in connected or b in connected:
                connected.update((a, b))
        if prior == len(connected):
            return connected == set(members)


def selection_constraints(before, after, source, target, limit):
    from scripts.v22_motion_revisions import delta, plus

    require(source["offsets"] == target["offsets"] and limit > 0, "different member footprints")
    # Read back every aligned pair in the raw frames. One equation covers
    # both orientations. Every witness address is one-based, in raster order.
    occurrences = defaultdict(list)
    alphabet = set()
    for p in source["offsets"]:
        x, y = plus(p, source["origin"])
        a, b = plus(p, target["origin"])
        c, d = int(before[y, x]), int(after[b, a])
        alphabet.update([c, d])
        if c != d:
            occurrences[tuple(sorted((c, d)))].append(
                (1 + x + before.shape[1]*y, 1 + a + after.shape[1]*b))
    if not occurrences:
        return None
    alphabet = sorted(alphabet)
    equations, rows = [], []
    for (c, d), seen in sorted(occurrences.items()):
        equations.append((alphabet.index(c)+1, alphabet.index(d)+1))
        rows.append([*seen[0], len(seen)])
    q = solve(len(alphabet), equations, [])
    labels = q["projection"]
    representatives = [labels.index(k)+1 for k in q["allowed"]]
    blocks = []
    for label in q["allowed"]:
        members = [i for i, value in enumerate(labels, 1) if value == label]
        if len(members) == 1:
            continue
        guards = [i for i, (a, b) in enumerate(equations, 1) if a in members and b in members]
        together = [equations[i-1] for i in guards]
        independent = [(members[0], j) for j in representatives if j not in members]
        basis = [i for i in q["forest"] if i in guards]
        require(len(basis) == len(members)-1 and spans([equations[i-1] for i in basis], members),
                "unsupported membership class")
        deletion = [(v, next(i for i in basis if v in equations[i-1])) for v in members]
        solutions = []
        if len(guards) == len(basis) or 2**len(guards) <= limit:
            # Independent check: connected subsets of tree rank, in row order.
            for candidate in combinations(guards, len(members)-1):
                if spans([equations[i-1] for i in candidate], members):
                    solutions.append(list(candidate))
            require(basis in solutions, "lost preferred basis")
        blocks.append(dict(members=members, guards=guards, together=together, independent=independent, basis=basis,
                           deletion=deletion, status="complete" if solutions else "limited", solutions=solutions))
    return dict(step=delta(target["origin"], source["origin"]), alphabet=alphabet, equations=equations,
                rows=rows, projection=labels, blocks=blocks)


def relation_revision(colors, identity, ref, event, command, before, after, *, limit=4096):
    from scripts.v22_motion_revisions import displacement, footprint, sites, split_problem

    if len(colors) < 2:
        return None
    a, x, y = command
    require(before.shape == after.shape and before.size and limit > 0 and len(set(colors)) == len(colors)
            and all((identity, ref, event)) and ((1 <= a <= 5 and x == y == -1)
            or (a == 6 and min(x, y) >= 0 and max(x, y) < 64)), "unbound member revision")
    left, right = sites(before), sites(after)
    source, target = footprint(before, left, colors), footprint(after, right, colors)
    if not source:
        return None
    same = bool(target and source["offsets"] == target["offsets"])
    if same and source["paint"] == target["paint"]:
        return None
    join = selection_constraints(before, after, source, target, limit) if same else None
    parts = tuple(displacement(left, right, c) for c in colors)
    known = [i for i, step in enumerate(parts, 1) if step is not None]
    split = split_problem(dict(colors=[colors[i-1] for i in known]), tuple(parts[i-1] for i in known))
    if join is None and split is None:
        return None
    body = dict(version=1, authority=False, event=event, command=command, id=identity, ref=ref,
                colors=colors, extent=before.shape, prior=sha256(before.tobytes()).hexdigest(),
                received=sha256(after.tobytes()).hexdigest(), same=same, parts=parts, known=known,
                split=split, join=join)
    return dict(body, seal=digest(body))
