"""Replay contextual separation from bound supports and public command prefixes."""
import json
from itertools import product

from tests.bench.v14_computation_process import canonical


def require(test):
    if not test:
        raise ValueError("Lost contextual projection, original binding or deletion witness")


def original_context(frame, atoms, origin):
    if not atoms:
        require(origin is None)
        return [None]*4
    x, y = origin
    require(type(x) is int and type(y) is int)
    pixels = {(x+dx, y+dy): c for _, _, dx, dy, c in map(json.loads, atoms)}
    h, w = len(frame), len(frame[0])
    require(len(pixels) == len(atoms) and all(0 <= a < w and 0 <= b < h and frame[b][a] == c
                                            for (a, b), c in pixels.items()))
    profiles = []
    for dx, dy in ((-1, 0), (0, -1), (0, 1), (1, 0)):
        landing = {(a+dx, b+dy) for a, b in pixels} - pixels.keys()
        if any(not 0 <= a < w or not 0 <= b < h for a, b in landing):
            profiles.append(None)
            continue
        counts = [0]*16
        for a, b in landing:
            counts[frame[b][a]] += 1
        profiles.append(counts)
    return profiles


def original_peers(frame, atoms, origin):
    """Rebuild the relative locations for whole-component motion bindings."""
    if not atoms:
        return None
    x, y = origin
    parts = {(x+a, y+b): c for _, _, a, b, c in map(json.loads, atoms)}
    pigments = set(parts.values())
    require(min(a for a, _ in parts) == x and min(b for _, b in parts) == y)
    pending = {(a, b) for b, row in enumerate(frame) for a, c in enumerate(row) if c in pigments}
    require(pending.issuperset(parts))
    locations = set()
    while pending:
        todo = [pending.pop()]
        component = set(todo)
        while todo:
            a, b = todo.pop()
            for u, v in ((a+1, b), (a-1, b), (a, b+1), (a, b-1)):
                if (u, v) in pending and frame[b][a] == frame[v][u]:
                    todo.append((u, v))
                    component.add((u, v))
                    pending.remove((u, v))
        if component.isdisjoint(parts):
            locations.add(min(component))
        elif not component.issubset(parts):
            return None
    locations.add(min(parts))
    return sorted(json.dumps([a-x, b-y], separators=(",", ":")) for a, b in locations)


def original_regions(frame):
    """Four-neighbour regions in row-major discovery order and their adjacency."""
    at, components = {}, []
    for y, row in enumerate(frame):
        for x, value in enumerate(row):
            if (x, y) in at:
                continue
            todo = [(x, y)]
            index = len(components)
            at[x, y] = index
            pixels = []
            while todo:
                a, b = todo.pop()
                pixels.append((a, b, value))
                for u, v in ((a-1, b), (a+1, b), (a, b-1), (a, b+1)):
                    if ((u, v) not in at and 0 <= v < len(frame) and 0 <= u < len(row)
                            and frame[v][u] == value):
                        at[u, v] = index
                        todo.append((u, v))
            components.append(sorted(pixels))
    edges = set()
    for (x, y), i in at.items():
        for p in ((x+1, y), (x, y+1)):
            if p in at and at[p] != i:
                edges.add((i, at[p]))
    return components, at, edges


def original_hints(regions, row):
    """Read the support and its two rounds of neighbours from the original motion frame."""
    from scripts.v22_health import identity

    binding = row["bindings"]
    if binding["subject"] is None:
        return ()
    components, at, edges = regions
    subject = int(binding["subject"].removeprefix("role-"))-1
    atoms = sorted((x, y, c) for _, _, x, y, c in map(json.loads, row["value"]["known"]))
    require(0 <= subject <= len(components) and atoms)

    def matches(cells):
        encoded = json.dumps(cells, separators=(",", ":"))
        return binding["instance"] == binding["event"]+"/"+identity(encoded)

    joined = set()
    if subject == len(components):
        # A composite binds whole components. Locate its translation by
        # the immutable event/instance id before merging their neighbours.
        dx, dy, c = atoms[0]
        for (x, y), k in at.items():
            if components[k][0][2] != c:
                continue
            cells = [(a+x-dx, b+y-dy, v) for a, b, v in atoms]
            if matches(cells):
                joined = {at[a, b] for a, b, _ in cells}
                require(len(joined) > 1 and cells == sorted(p for i in joined for p in components[i]))
                components = [*components, cells]
                break
        require(joined)
    require(matches(components[subject]))
    neighbours = [set() for _ in components]
    for i, j in edges:
        i, j = (subject if i in joined else i), (subject if j in joined else j)
        if i != j:
            neighbours[i].add(j)
            neighbours[j].add(i)
    labels = []
    for i, cells in enumerate(components):
        x, y = min(a for a, _, _ in cells), min(b for _, b, _ in cells)
        template = [(a-x, b-y, c) for a, b, c in cells]
        require(i != subject or template == atoms)
        labels.append(identity(["support", 4, template]))
    shape = labels[subject]
    for _ in range(2):
        labels = [identity([labels[i], sorted(labels[k] for k in peers)]) for i, peers in enumerate(neighbours)]
    return shape, labels[subject]


def minimal_contexts(exclusions, budget=2048):
    # Enumerate uncovered obligations in a fixed order. Check irredundancy
    # against the full original rival list, including supersets.
    clauses = sorted({tuple(s) for s in exclusions.values()}, key=lambda x: (len(x), x))
    reduced = [s for s in clauses if not any(set(t) < set(s) for t in clauses)]
    work, solutions = set(), []

    def visit(columns):
        if columns in work:
            return True
        if len(work) >= budget:
            return False
        work.add(columns)
        if any(columns.issuperset(a["selected"]) for a in solutions):
            return True
        missed = next((s for s in reduced if columns.isdisjoint(s)), None)
        if missed is not None:
            return all(visit(columns | {v}) for v in missed)
        deletion = []
        for col in sorted(columns):
            private = next((i for i, row in exclusions.items() if columns.intersection(row) == {col}), None)
            if private is None:
                return True
            deletion.append(dict(column=col, row=private))
        solutions.append(dict(selected=sorted(columns), deletion=deletion, inputs=sorted(columns), cost=len(columns)))
        return True

    complete = visit(frozenset())
    return ("covered" if complete else "work_limit", len(work),
            sorted(solutions, key=lambda r: (r["cost"], r["selected"])))


def endpoint_conflicts(info, bound):
    ref = info["contrasts"]["ref"]
    proof = info["spatial"]
    target = bound(ref, "mechanism") if ref in info["eligible"] else None
    if not target:
        require(proof is None)
        return []
    rows = list(map(json.loads, target))
    hues = {c for _, c, _ in rows if len({v for _, h, v in rows if h == c}) > 1}
    support = bound(ref, "object")
    ties = sorted(i for i in info["eligible"] if bound(i, "mechanism") == target and bound(i, "object") == support)
    if not hues or support is None or len(ties) < 2:
        require(proof is None)
        return []
    require(proof and [s["id"] for s in proof["sources"]] == ties)
    basis = sorted((x, y, c) for _, _, x, y, c in map(json.loads, support) if c in hues)
    index = {}
    for source in proof["sources"]:
        values = source["pixels"]
        require([(x, y, c) for x, y, c, _ in values] == basis
                and all(type(v) is int for pixel in values for v in pixel)
                and {(c, v) for x, y, c, v in values} == {(c, v) for _, c, v in rows if c in hues})
        index[source["id"]] = values
    conflicts = [i for i in ties if index[i] != index[ref]]
    require(conflicts == proof["conflicts"])
    return conflicts


def replay_context(info, by_instance):
    context = info["context"]
    contrasts = info["contrasts"]
    ref = contrasts["ref"]
    rivals = {r["id"] for r in contrasts["unresolved"] if r["reason"] == "same_subject"}
    def bound(i, axis):
        v = by_instance[i][axis]["value"]
        return v["known"] if v["known"] == v["possible"] else None

    if "spatial" in info:
        rivals.update(endpoint_conflicts(info, bound))
    if not rivals:
        require(context is None)
        return {}
    group = [i for i in sorted(info["eligible"]) if bound(i, "object") == bound(ref, "object")
             and bound(i, "mechanism") is not None]
    version = context["version"]
    require(context["group"] == group and type(version) is int and version in (1, 2))
    if "order_schema" in info:
        require(version == (2 if info["order_schema"] >= 8 else 1))
    pos = [i for i in group if i not in rivals]
    profiles = {i: reading["entries"] for i, reading in zip(context["tested"], context["readings"], strict=True)}
    for entries in profiles.values():
        require(len(entries) == 4 and all(row is None or len(row) == 16 and
                                         all(type(n) is int and n >= 0 for n in row) for row in entries))
    history = {i: list(map(int, bound(i, "time"))) for i in profiles}
    predicates = []

    def measure(i, p):
        if p["op"] == "click_offset":
            entry = context["readings"][context["tested"].index(i)]
            if entry["origin"] is None or entry["click"] is None:
                return None
            axis = p["axis"] - 1
            return entry["click"][axis] - entry["origin"][axis]
        if p["op"] == "peer_edge":
            row = by_instance[i]["attribute"]["value"]
            locations = bound(i, "attribute")
            if not locations or row["definition"]["unit"] != "location":
                return None
            coords = [json.loads(v)[p["axis"]-1] for v in locations]
            return max(coords) if p["upper"] else min(coords)
        member = p["member"]
        if p["op"] == "entry_count":
            v = profiles[i][p["direction"]-1]
            return None if v is None else v[member]
        width = p["width"]
        return None if len(history[i]) < width else history[i][-width:].count(member)

    def add(**p):
        good = [measure(i, p) for i in pos]
        if None in good:
            return
        for sign, threshold in ((True, min(good)), (False, max(good)+1)):
            if any((n := measure(i, p)) is not None and (n >= threshold) != sign for i in rivals):
                predicates.append(dict(p, positive=sign, minimum=threshold))
        levels = sorted(set(good))
        for low, high in zip(levels, levels[1:]):
            if any((n := measure(i, p)) is not None and low < n < high for i in rivals):
                predicates.append(dict(p, positive=False, minimum=low+1, maximum=high-1))

    for axis in (1, 2):
        add(op="click_offset", axis=axis)
    for direction, member in product(range(1, 5), range(16)):
        if any(row is not None and row[member] for i in group for row in [profiles[i][direction-1]]):
            add(op="entry_count", direction=direction, member=member)
    suffixes = set()
    for rival in rivals:
        for width, (a, b) in enumerate(zip(reversed(history[ref]), reversed(history[rival])), 1):
            if a != b:
                suffixes.update(((width, a), (width, b)))
                break
    for width, member in sorted(suffixes):
        add(op="command_count", width=width, member=member)
    def test(i, p):
        n = measure(i, p)
        return None if n is None else (p["minimum"] <= n <= p.get("maximum", n)) == p["positive"]

    if any(not any(test(i, p) is False for p in predicates) for i in rivals):
        for axis, upper in product((1, 2), (False, True)):
            add(op="peer_edge", axis=axis, upper=upper)
    require(canonical(predicates) == canonical(context["predicates"]))

    exclusions = {j: [k for k, p in enumerate(predicates, 1) if test(i, p) is False]
                  for j, i in enumerate(group, 1) if i in rivals}
    indistinct = next((j for j in exclusions if all(test(group[j-1], p) is True for p in predicates)), None)
    pending = next((j for j in exclusions if not exclusions[j]), None)
    witness, work, solutions = None, 0, []
    if indistinct:
        status, witness = "missing_distinction", [group.index(pos[-1])+1, indistinct]
    elif pending:
        status, witness = "missing_read", [pending]
    else:
        status, work, solutions = minimal_contexts(exclusions)
    active = solutions if status == "covered" else []
    if version == 1:
        active = active[:1]
    used = sorted({j for a in active for j in a["selected"]})
    outsiders = sorted(set(info["eligible"]) - set(group))
    if version == 2:
        outsiders = [i for i in outsiders if bound(i, "time") is not None]
    tested = group + (outsiders if used else [])
    ranks, answers = {}, []
    for i in tested if used else ():
        votes = {j: test(i, predicates[j-1]) for j in used}
        distinct = set()
        for a in active:
            ballot = [votes[j] for j in a["selected"]]
            distinct.add(2 if False in ballot else 1 if None in ballot else 0)
        answers.append(sorted(distinct))
        ranks[i] = 2 if distinct == {2} else 0 if distinct == {0} else 1
    expected = dict(version=version, group=group, tested=tested, readings=context["readings"], predicates=predicates,
                    status=status, witness=witness, work=work, alternatives=solutions, used=used, ranks=ranks)
    if version == 2:
        expected["answers"] = answers
    require(canonical(expected) == canonical(context))
    return ranks
