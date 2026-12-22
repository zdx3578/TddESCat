"""Rebuild the hypothesized target and a shortest path from pre-action pixels only."""
from collections import defaultdict, deque

from scripts.v20_target_audit import require
from scripts.v21_permutation_effects import matched, witnessed
from scripts.v21_receipt_dimensions import encoded
from scripts.v21_slot_probes import representative, silhouette
from scripts.v21_slot_routes import slot_preparation
from tests.bench.v14_numeric_process import components


def corners(boxes, pos, extent, color):
    x, y = pos
    w, h = extent
    matches = [(u, v) for i, j, u, v, c in boxes if c == color and u < w and v < h and i + u == x and j + v == y
               and {(x+w, j, u, v, c), (i, y+h, u, v, c), (x+w, y+h, u, v, c)} <= boxes]
    return matches[0] if len(matches) == 1 else None


def inferred_cue(proof, source):
    from scripts.v21_response_operator import Screen

    anchor = slot_preparation(proof)
    if not anchor:
        return None
    successors = [f["box"] for f in proof["fields"] if f["sources"] == [anchor["column"]]]
    if len(successors) != 1:
        return None
    successor, = successors

    def extent(box):
        return box[2]-box[0]+1, box[3]-box[1]+1

    old = anchor["to"]
    size = extent(old)
    if extent(successor) != size or extent(anchor["from"]) != size:
        return None
    screen = Screen(source["frame"][-1])
    boxes = set(screen.boxes)
    color = anchor["color"]
    marker = corners(boxes, successor[:2], size, color)
    if not marker or any(corners(boxes, f["box"][:2], size, color) == marker
                         for f in proof["fields"] if f["box"] != successor):
        return None
    axes = [i for i in (0, 1) if old[i] != anchor["from"][i]]
    cmd = proof["action"]
    if len(axes) != 1:
        return None
    point = cmd["x"], cmd["y"]
    actuator = next(((c, s) for c, s in components(screen.pixels) if point in s), None)
    if not actuator:
        return None
    unit, mask = silhouette(actuator[1])
    if len(mask) == (max(x for x, _ in mask)+1)*(max(y for _, y in mask)+1):
        return None
    witness = dict(proof=proof["id"], advance=proof["refs"][-1], origin=proof["refs"][-2],
                   cue=dict(point=successor[:2], marker=marker), color=color)
    return witness, size, (actuator[0], unit, mask, 1-axes[0])


def shortest(start, targets, laws, limit=65536, *, classes=None):
    require(len(set(start)) == len(start) == len(set(targets)) == len(targets), "Duplicate slot binding")
    if classes is not None:
        require(all(len(c["start"]) == len(c["targets"]) > 0 for c in classes)
                and [p for c in classes for p in c["start"]] == list(start)
                and [p for c in classes for p in c["targets"]] == list(targets)
                and len({c["color"] for c in classes}) == len(classes), "Invalid slot partition")
    maps = []
    for law in laws:
        delta, ring = law["shift"], law["ring"]
        maps.append(dict(zip(ring, ring[delta:] + ring[:delta], strict=True)))
    groups = classes if classes is not None else [dict(start=start, targets=targets)]
    root = tuple(frozenset(g["start"]) for g in groups)
    goal = tuple(frozenset(g["targets"]) for g in groups)
    pending = deque([root])
    parent = {root: None}
    while pending:
        node = pending.popleft()
        if node == goal:
            path = []
            while parent[node] is not None:
                node, choice = parent[node]
                path.append(choice)
            return dict(status="reached", path=path[::-1], states=len(parent))
        for i, moves in enumerate(maps, 1):
            dest = tuple(frozenset(moves.get(p, p) for p in group) for group in node)
            if dest in parent:
                continue
            if len(parent) >= limit:
                return dict(status="limited", path=[], states=len(parent))
            parent[dest] = node, i
            pending.append(dest)
    return dict(status="unreachable", path=[], states=len(parent))


def available_laws(history, screen, *, independent=False, lattice=False, parallel=False, chain=False):
    previous = defaultdict(list)
    for row in history:
        if row[1][0] == 6:
            previous[row[1]].append(row)
    motions = defaultdict(list)
    for key, rows in sorted(previous.items()):
        candidate = witnessed(rows, screen, independent=independent, lattice=lattice, parallel=parallel, chain=chain)
        if not candidate:
            continue
        current = matched(screen, key[1:])
        if not current or any(matched(r[2], key[1:]) != current for r in rows):
            continue
        shape, ring, delta, _ = candidate
        motions[shape].append(dict(command=key, shape=shape, ring=ring, shift=delta, sources=[r[0] for r in rows]))
    return motions


def joint_classes(tiles, boxes, shape, color, size, marker):
    # Independently group a complete set of same-scale, four-corner
    # observations by their visible ink. Joint occupancy protects even
    # classes that already meet their own condition.
    marked = defaultdict(list)
    for x, y, w, h, c in boxes:
        if (x+w, y+h) not in tiles or any(q*r != u*v for q, r, u, v in zip((w, h), size, marker, shape, strict=True)):
            continue
        if corners(boxes, (x+w, y+h), shape, c) == (w, h):
            marked[c].append((x+w, y+h))
    if color not in marked:
        return []
    classes = []
    for ink, targets in sorted(marked.items()):
        start = sorted(p for p in tiles if tiles[p] == ink)
        if len(start) != len(targets):
            return []
        classes.append(dict(color=ink, start=start, targets=sorted(targets)))
    return classes


def uncovered_projections(plan, axis):
    if plan["status"] != "unreachable":
        return set()
    axes = set()
    covered = set()
    for law in plan["laws"]:
        support = set(law["ring"])
        covered |= support
        across = {p[axis] for p in support}
        levels = {p[1-axis] for p in support}
        if len(levels) >= 2 and len(across) >= 3 and len(support) == len(across)*len(levels):
            axes |= across
    needed = {p for g in plan.get("classes", [plan]) for p in set(g["start"]) ^ set(g["targets"])}
    return {p[axis] for p in needed - covered} & axes


def transverse_masks(original):
    w, h = map(max, zip(*original))
    return {(h-y, x) for x, y in original}, {(y, w-x) for x, y in original}


def proposals(sources, prior, history, *, version=1):
    if not (sources and history and prior["state"] == "NOT_FINISHED" and 6 in prior["available_actions"]):
        return {}
    origins = []
    for uid, (proof, origin, source) in sorted(sources.items()):
        if (origin == "local" and proof["level"] < prior["levels_completed"] and proof["action"]["id"] == 6
                and source["guid"] == prior["guid"] and proof["game"] == prior["game_id"]):
            require(proof["id"] == uid, "Detached progress witness")
            if cue := inferred_cue(proof, source):
                origins.append(cue)
    if not origins:
        return {}
    screen = history[-1][3]
    require(screen.pixels == prior["frame"][-1], "Permutation plan borrowed a later screen")
    boxes = set(screen.boxes)
    routes, hints, tests = [], defaultdict(list), defaultdict(list)
    tried = {r[1][1:] for r in history if r[1][0] == 6}
    roles = components(screen.pixels)
    available = available_laws(history, screen, independent=version >= 2, lattice=version >= 3,
                               parallel=version >= 4, chain=version >= 5)
    for shape, laws in sorted(available.items()):
        tiles = {b[:2]: b[4] for b in boxes if b[2:4] == shape}
        for source, size, (ink, unit, silhouette0, axis) in origins:
            color, marker = source["color"], source["cue"]["marker"]
            classes = None
            if version >= 3:
                classes = joint_classes(tiles, boxes, shape, color, size, marker)
                start = [p for group in classes for p in group["start"]]
                targets = [p for group in classes for p in group["targets"]]
            else:
                start = sorted(p for p, c in tiles.items() if c == color)
                targets = sorted(p for p in tiles if (m := corners(boxes, p, shape, color))
                                 and all(m[i]*size[i] == shape[i]*marker[i] for i in (0, 1)))
            if len(start) != len(targets) or start == targets:
                continue
            plan = dict(source, shape=shape, start=start, targets=targets, laws=laws,
                        **shortest(start, targets, laws, classes=classes))
            if classes and len(classes) > 1:
                plan["classes"] = classes
            if plan["path"]:
                routes.append(plan)
                continue
            gaps = uncovered_projections(plan, 1-axis) if version >= 4 else set()
            if gaps:
                rotations = transverse_masks(silhouette0)
                for _, cells in roles:
                    pt = representative(cells)
                    if pt in tried or not any(x <= pt[1-axis] < x+shape[1-axis] for x in gaps):
                        continue
                    scale, mask = silhouette(cells)
                    if mask in rotations and all(shape[i]*unit == size[1-i]*scale for i in (0, 1)):
                        tests[pt].append(plan)
                continue
            for c, cells in roles:
                if c != ink or (p := representative(cells)) in tried:
                    continue
                scale, mask = silhouette(cells)
                if mask != silhouette0 or any(shape[i]*unit != size[i]*scale for i in (0, 1)):
                    continue
                if any(t[axis] <= p[axis] < t[axis]+shape[axis] for t in targets):
                    hints[p].append(plan)
    if routes:
        choices = {p["laws"][p["path"][0]-1]["command"][1:] for p in routes}
        return {next(iter(choices)): dict(purpose="test_composition", plans=routes)} if len(choices) == 1 else {}
    result = {pt: dict(purpose="seek_missing_permutation", plans=plans) for pt, plans in hints.items()}
    result.update({pt: dict(purpose="seek_uncovered_site", plans=plans) for pt, plans in tests.items()})
    return result


def verify_plans(session, decision, sources, prior, history):
    arb = decision.get("task_arbitration") or {}
    route = session.get("permutation_route_version", 0)
    exposed = any(p.get("ready") and "permutation_probe" in p for p in arb.get("candidates", ()))
    require(type(route) is int and route in (0, 1) and
            ("permutation_route" in arb) == bool(route and not session["frozen"] and exposed),
            "Permutation exposure lost its independent service and routing comparison")
    version = session.get("permutation_plan_version", 0)
    operator = session.get("response_operator_version", 0)
    require(type(version) is int and version in (0, 1, 2, 3, 4, 5) and
            (not version or version == 1 and 5 <= operator < 7 or version == 2 and 7 <= operator < 11
             or version == 3 and 11 <= operator < 17 or version == 4 and 17 <= operator < 35
             or version == 5 and operator >= 35),
            "Unsupported permutation planning version")
    expected = (proposals(sources, prior, history, version=version)
                if version and not session["frozen"] and "query_batch" in decision else {})
    for offer in (decision.get("task_arbitration") or {}).get("candidates", ()):
        action = offer["action"]
        legal = (offer["source"] == "intervention" and offer["reason"] == "probe_visible_object"
                 and action["id"] == 6 and not offer["control"])
        proof = expected.get((action.get("x"), action.get("y"))) if legal else None
        require(("permutation_probe" in offer) == bool(proof) and encoded(offer.get("permutation_probe")) == encoded(proof),
                "Composition used an untested permutation, changed the objective or crossed a receipt boundary")
