"""Verify shared click experiments against the pre-dispatch public prefix."""

from collections import Counter, defaultdict
from math import factorial, prod

import numpy as np


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def mask(cells):
    x, y = zip(*cells, strict=True)
    return np.array(y), np.array(x)


def neighbors(cell):
    x, y = cell
    return ((x-1, y), (x+1, y), (x, y-1), (x, y+1))


def component(frame, anchor):
    height, width = frame.shape
    x, y = anchor
    require(0 <= x < width and 0 <= y < height, "coordinate outside the image")
    ink = frame[y, x]
    points = [tuple(anchor)]
    seen = set(points)
    for p in points:
        for a, b in neighbors(p):
            if 0 <= a < width and 0 <= b < height and (a, b) not in seen and frame[b, a] == ink:
                seen.add((a, b))
                points.append((a, b))
    return sorted(seen)


def center(button):
    xs, ys = map(set, zip(*button, strict=True))
    east, south = min(xs)+max(xs), min(ys)+max(ys)
    return min(button, key=lambda q: ((2*q[0]-east)**2 + (2*q[1]-south)**2, *q))


def binding_scope(claim, frame, history, *, continued=False):
    """Every click in the projected support is evidence, including uncoloured holes."""
    cmd = tuple(claim["command"])
    aliases = list(map(tuple, claim["aliases"]))
    button = list(map(tuple, claim["button"]))
    repeated = claim.get("evidence") == "repeated_coordinate"
    require((len(aliases) == 1 if repeated else len(aliases) > 1) and aliases == sorted(set(aliases)) and
            cmd in aliases and cmd[1:] in button, "missing measured member")
    require(component(frame, cmd[1:]) == button, "changed trigger")
    representative = (6, *center(button))
    actual = representative if representative in aliases else min(
        c for c in aliases if c[1:] in button)
    mode = "representative" if actual == representative else "coordinate"
    xs, ys = map(set, zip(*button, strict=True))
    require(tuple(claim["representative"]) == representative and cmd == actual and claim["mode"] == mode and
            all(k == 6 and x in xs and y in ys for k, x, y in aliases), "unjustified click permission")
    sources = claim["sources"]
    require(not repeated or (mode == "coordinate" and len(sources) > 1), "not a measured repeat")
    require(len(sources) >= len(aliases) and len(set(sources)) == len(sources), "missing alias evidence")
    if history is None:
        return
    selected = [name for name, ((k, x, y), _, _) in history.items() if k == 6 and x in xs and y in ys]
    prefix = selected[:len(sources)] if continued else selected
    require(prefix == sources and sorted({tuple(history[t][0]) for t in sources}) == aliases,
            "incomplete click history")
    ids = set(selected)
    clicks = {tuple(history[t][0][1:]) for t in selected}
    cells = mask([*button, *clicks])
    previous = None
    for t, ((key, _, _), before, after) in history.items():
        require(1 <= key <= 6 and frame.shape == before.shape == after.shape and
                (previous is None or np.array_equal(previous, before)), "crossed a history boundary")
        require(np.array_equal(before[cells], after[cells]), "moving trigger")
        if t in ids:
            require(not np.array_equal(before, after) and component(before, cmd[1:]) == button,
                    "counterexample in the click class")
        previous = after
    require(np.array_equal(previous, frame), "stale pre-dispatch frame")


def footprint(group):
    x, y = group[0]
    return tuple((a-x, b-y) for a, b in group)


def member_domain(history, sources):
    """Rebuild the maximal balanced support independently of the Julia partition."""
    active = set()
    for name in sources:
        _, a, b = history[name]
        y, x = np.nonzero(a != b)
        active.update(zip(map(int, x), map(int, y)))
    require(active, "empty support")
    points = sorted(active)
    coords = mask(points)
    # Two neighbours can be read together only when their whole endpoint
    # histories coincide. This also accounts for splits by other commands.
    first = next(iter(history.values()))[1]
    data = np.stack([first[coords], *(b[coords] for _, _, b in history.values())], axis=1)
    labels = {p: row.tobytes() for p, row in zip(points, data, strict=True)}
    groups = []
    for p in points:
        if p not in active:
            continue
        active.remove(p)
        group = [p]
        for q in group:
            for n in neighbors(q):
                if n in active and labels[p] == labels[n]:
                    group.append(n)
                    active.remove(n)
        groups.append(sorted(group))

    def side(g, at):
        x, y = g[0]
        return footprint(g), tuple(int(history[t][at][y, x]) for t in sources)

    edges = [(side(g, 1), side(g, 2)) for g in groups]
    adjacent = defaultdict(set)
    balance = Counter()
    for a, b in edges:
        balance[a] += 1
        balance[b] -= 1
        adjacent[a].add(b)
        adjacent[b].add(a)
    stack = [a for a, n in balance.items() if n]
    excluded = set(stack)
    for a in stack:
        for b in adjacent[a] - excluded:
            excluded.add(b)
            stack.append(b)
    return [g for g, (a, _) in zip(groups, edges, strict=True) if a not in excluded]


def distance(a, b):
    return sum((x-y)**2 for x, y in zip(a, b, strict=True))


def price(positions, move):
    return sum(distance(positions[i], positions[j-1]) for i, j in enumerate(move))


def minimum(groups, basis, left, right):
    """Check all alternating cycles in the matching by their difference costs."""
    move = basis["move"]
    n = len(move)
    require(sorted(move) == list(range(1, n+1)) and all(
        i != j and left[i-1] == right[j-1] for i, j in enumerate(move, 1)), "unsupported raw map")
    points = [g[0] for g in groups]
    require(price(points, move) == basis["cost"], "displacement cost mismatch")
    blocks = defaultdict(list)
    for i in range(n):
        blocks[left[i]].append(i)
    for block in blocks.values():
        if len(block) > 1:
            start = np.asarray([points[i] for i in block], dtype=np.int64)
            end = np.asarray([points[move[i]-1] for i in block], dtype=np.int64)
            d = ((start[:, None, :]-end[None, :, :])**2).sum(axis=2)
            d = d-d.diagonal()[:, None]
            np.fill_diagonal(d, np.iinfo(np.int64).max//4)
            for k in range(len(block)):
                d = np.minimum(d, d[:, k, None]+d[None, k, :])
                require((d.diagonal() > 0).all(), "nonminimal or tied assignment")
    count = prod(factorial(len(v)) for v in blocks.values())
    require(basis["alternatives"] == str(count) and basis["preference"] == (
        "unique" if count == 1 else "minimum"), "wrong raw ambiguity")


def subdivision(original, move, history, sources, frame):
    role = [g[0] for g in original]
    offsets = [(role[j-1][0]-p[0], role[j-1][1]-p[1]) for p, j in zip(role, move, strict=True)]
    increments = [d for d, count in Counter(offsets).items() if count > 1]
    members, result = list(original), list(move)
    occupied = {p for g in original for p in g}
    for i, (dx, dy) in enumerate(offsets):
        candidates = []
        for x, y in increments:
            n = dx//x if x else dy//y
            if n > 1 and (n*x, n*y) == (dx, dy):
                candidates.append((n, x, y))
        if len(candidates) != 1:
            continue
        n, x, y = candidates[0]
        extra = [[(a+k*x, b+k*y) for a, b in original[i]] for k in range(1, n)]
        if any(p in occupied for g in extra for p in g):
            continue
        if any(component(f, g[0]) != g for g in extra for f in (frame, *(history[t][1] for t in sources))):
            continue
        prev = i
        for g in extra:
            occupied.update(g)
            members.append(g)
            result[prev] = len(members)
            result.append(move[i])
            prev = len(members)-1
    return members, result


def check_measurements(claim, rule, frame, history):
    groups = [list(map(tuple, g)) for g in rule["members"]]
    require(rule["condition"] is None and rule["sources"] == claim["sources"] and
            rule["sites"] == [g[0] for g in rule["members"]] and
            len(set(footprint(g) for g in groups)) == 1 and len(groups[0]) > 1,
            "inconsistent shared rule")
    source = claim["sources"]
    basis = claim["basis"]
    n = len(basis["move"])
    require(1 < n <= len(groups) and all(component(frame, g[0]) == g for g in groups),
            "unreadable members")
    proof = claim["proof"]
    blocks = rule["blocks"]
    sizes = [len(block["sources"]) for block in blocks]
    expected = prod(factorial(k) for k in sizes)
    require(proof["method"] in ("callback", "direct") and proof["pairs"] == sum(v*v for v in sizes)
            and proof["agreement"] == len(groups) and proof["classes"] == len(sizes)
            and str(expected) == rule["alternatives"], "incorrect compatibility certificate")
    require(rule["preference"] == (basis["preference"] if n == len(groups) else "subdivision")
            and price([g[0] for g in groups], rule["move"]) == rule["cost"], "unreported extension")
    if history is None:
        return
    original = member_domain(history, source)
    require(original == groups[:n], "omitted or invented measured member")
    sites = mask([g[0] for g in groups])
    labels = [()] * len(groups)
    before, after = labels, labels
    counts = []
    for t in source:
        _, a, b = history[t]
        prior, new = a[sites], b[sites]
        require(np.any(prior != new), "no observable transfer")
        before = [(*old, int(value)) for old, value in zip(before, prior, strict=True)]
        after = [(*old, int(value)) for old, value in zip(after, new, strict=True)]
        require(Counter(before) == Counter(after), "unbalanced historical signatures")
        counts.append(str(prod(factorial(k) for k in Counter(before).values())))
    if claim.get("evidence") == "repeated_coordinate":
        require(any(len(set(labels)) > 1 for labels in before), "duplicated input")
    require(counts == rule["counts"], "incorrect running ambiguity")
    expected_blocks = [dict(sources=[i for i, x in enumerate(before, 1) if x == label],
                            targets=[i for i, x in enumerate(after, 1) if x == label])
                       for label in dict.fromkeys(before)]
    require(expected_blocks == blocks, "changed compatibility partition")
    minimum(groups[:n], basis, before, after)
    extended, move = subdivision(original, basis["move"], history, source, frame)
    require(extended == groups and move == rule["move"], "unwitnessed extension")


def verify_shared_bindings(plan, history):
    claims = {tuple(row["command"]): row for row in plan.get("shared_bindings", ())}
    require(len(claims) == len(plan.get("shared_bindings", ())), "duplicate binding")
    rules = plan.get("rules", ())
    for rule in rules:
        key = tuple(rule["command"])
        if key not in claims:
            require(rule.get("preference") != "subdivision", "undeclared subdivision")
            if history is not None:
                require(all(t in history and tuple(history[t][0]) == key for t in rule["sources"]),
                        "undeclared alias")
    if not claims:
        return
    frame = np.array(plan["reference"], dtype=np.uint8).reshape(plan["extent"], order="F")
    groups = [list(map(tuple, g)) for g in plan["members"]]
    pts = [p for g in groups for p in g]
    slots = {tuple(g): i for i, g in enumerate(groups, 1)}
    require(6 in plan["menu"] and len(slots) == len(groups) and len(pts) == len(set(pts)) and
            all(0 <= x < frame.shape[1] and 0 <= y < frame.shape[0] for x, y in pts) and
            plan["sites"] == [g[0] for g in plan["members"]] and
            all(np.all(frame[mask(g)] == frame[g[0][1], g[0][0]]) for g in groups),
            "invalid shared pixel domain")
    keys = list(map(tuple, plan["bindings"]))
    require([tuple(r["command"]) for r in rules] == keys == sorted(set(keys)) and set(claims) <= set(keys),
            "missing shared operation")
    blocked = set()
    for key, claim in claims.items():
        binding_scope(claim, frame, history)
        aliases = set(map(tuple, claim["aliases"]))
        require(not blocked.intersection(aliases) and aliases.intersection(keys) == {key} and
                not set(pts).intersection(map(tuple, claim["button"])) and
                not set(pts).intersection(cmd[1:] for cmd in aliases) and
                set(claim["sources"]) <= set(plan["sources"]), "borrowed support")
        blocked.update(aliases)
        check_measurements(claim, rules[keys.index(key)], frame, history)
    used = set()
    all_pixels = mask(pts)
    for key, rule, move in zip(keys, rules, plan["moves"], strict=True):
        require(sorted(move) == list(range(1, len(groups)+1)), "invalid joint permutation")
        ids = [slots.get(tuple(map(tuple, g))) for g in rule["members"]]
        require(None not in ids and len(ids) == len(set(ids)), "incompatible member partitions")
        used.update(ids)
        require(all(i in ids or j == i for i, j in enumerate(move, 1)), "changed an inactive member")
        if key in claims:
            require([move[i-1] for i in ids] == [ids[j-1] for j in rule["move"]], "detached shared operator")
        require(all(footprint(g) == footprint(groups[j-1]) for g, j in zip(groups, move, strict=True)),
                "changed member structure")
        if history is None:
            continue
        target = mask([p for j in move for p in groups[j-1]])
        for t in rule["sources"]:
            _, a, b = history[t]
            require(np.array_equal(a[all_pixels], b[target]), "joint replay conflict")
    require(used == set(slots.values()), "extra joint member")
    for role in plan["question"].get("components", [plan["question"]]):
        require(not set(pts).intersection(tuple(p) for ref in role["refs"] for p in ref["pixels"]),
                "moving reference")


def verify_shared_selection(control, option, history):
    """Other audits can check the wire alone. Online audit supplies the whole prefix."""
    claim = control["probe"].get("binding")
    selected = (claim or {}).get("mode") == "coordinate"
    require((option["reason"] == "retest_observed_coordinate") is selected, "incorrect coordinate purpose")
    if claim:
        require(claim["command"] == control["command"] and (control["plan"] or control.get("current"))
                and set(claim["sources"]) <= set(control["sources"]), "unbound selected alias")
    plan = control["plan"]
    if plan:
        verify_shared_bindings(plan, history)
        claims = plan.get("shared_bindings", ())
        expected = next((c for c in claims if c["command"] == control["command"]), None)
        require(expected == claim, "changed selected binding")
        if claims:
            review = control["binding_review"]
            require(review["accepted"] == len(claims) and review["coordinates"] ==
                    sum(c["mode"] == "coordinate" for c in claims), "inconsistent candidate audit")
    elif claim:
        require(control["step"] > 1 and control["purpose"] == "continue", "alias without commitment")
        if history is not None:
            require(history, "missing revalidation history")
            binding_scope(claim, next(reversed(history.values()))[2], history, continued=True)
