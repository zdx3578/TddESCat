"""Check scaled slot experiments from earlier local advancement, never from the new reply."""
from math import gcd

from scripts.v20_target_audit import require
from scripts.v21_reopening import history_blocks
from scripts.v21_receipt_dimensions import encoded
from scripts.v21_slot_routes import slot_preparation
from tests.bench.v14_numeric_process import components


def silhouette(cells):
    """Recover the largest uniform replication by exact square tiling."""
    left, top = map(min, zip(*cells))
    right, bottom = map(max, zip(*cells))
    divisor = gcd(right-left+1, bottom-top+1)
    for unit in range(divisor, 0, -1):
        if divisor % unit or len(cells) % (unit*unit):
            continue
        shape = {((x-left)//unit, (y-top)//unit) for x, y in cells}
        if len(shape)*unit*unit == len(cells):
            return unit, shape
    raise ValueError("Empty slot control support")


def representative(cells):
    x, y = map(min, zip(*cells))
    u, v = map(max, zip(*cells))
    return min(cells, key=lambda p: ((2*p[0]-x-u)**2+(2*p[1]-y-v)**2, p))


def displaced_cue(record, proof, source, boxes, shape, roles, *, goal_projection=False):
    from scripts.v21_permutation_plans import corners, inferred_cue

    cue = inferred_cue(proof, source)
    if not cue:
        return None
    witness, old, _ = cue
    color = witness["color"]
    group = {b for b in boxes if b[2:4] == shape}
    occupied = {b[:2] for b in group if b[-1] == color}
    targets = []
    for b in group:
        mark = corners(boxes, b[:2], shape, color)
        if mark and all(mark[i]*old[i] == witness["cue"]["marker"][i]*shape[i] for i in range(2)):
            targets.append(b[:2])
    if len(occupied) != len(targets) or occupied == set(targets):
        return None
    axis = 2-record["axis"]
    def projections(seats):
        return {q[axis]+k for q in seats for k in range(shape[axis])}

    coords = {p[axis] for p in roles}
    result = dict(cue=witness["cue"], targets=sorted(targets))
    if coords & projections(targets):
        if not goal_projection or coords & projections(occupied):
            return None
        return {p: dict(result, matched=sorted(q for q in targets if p[axis] in projections([q])))
                for p in roles if p[axis] in projections(targets)}
    return {p: result for p in roles}


def slot_reopen(arb, offers, ready, priority, resumed, *, repaint=False):
    if (not ready or not resumed or priority or history_blocks(arb)
            or arb.get("branch_continuations") or arb.get("service_vote_version") != 1
            or not arb.get("action_comparison_version")):
        return []
    ordinary = {("intervention", "probe_visible_object"), ("intervention", "distinguish_uncovered_coordinate"),
                ("experiment", "distinguish_public_experiment")}
    live = [p for p in offers if p["question"] in ready]
    if any(p["control"] or {"slot_probes", "pulse_probe", "permutation_probe", "common_probe", "operational_probe"} & p.keys() for p in live):
        return []
    contrasts = [p for p in live if (p["source"], p["reason"]) not in ordinary]
    if contrasts and (not repaint or any((p["source"], p["reason"], p.get("unit")) !=
                                         ("endpoint", "test_endpoint_transform", "controlled_contrast")
                                         or "endpoint_repetition" in p for p in contrasts)):
        return []
    if repaint:
        def eligible(probe):
            if not isinstance(probe, dict):
                return False
            if contrasts:
                return (probe.get("joint_slot") or {}).get("previous") is not None
            return "transform" in probe or "joint_slot" in probe

        return sorted({p["question"] for p in offers if p["question"] not in ready and not p["control"]
                       and "permutation_probe" not in p and "slot_probes" not in p and eligible(p.get("pulse_probe"))})
    return sorted({p["question"] for p in offers if p["question"] not in ready and "permutation_probe" not in p
                   and any("displaced" in r for r in p.get("slot_probes", ()))})


def slot_probes(sources, prior, history, *, version=1):
    if 6 not in prior["available_actions"] or prior["state"] != "NOT_FINISHED":
        return {}
    tried = {key[1:] for _, key, _, _ in history if key[0] == 6}
    witnesses = []
    for uid, (proof, origin, obs) in sorted(sources.items()):
        cmd = proof["action"]
        if (origin != "local" or proof["level"] >= prior["levels_completed"] or cmd["id"] != 6
                or obs["guid"] != prior["guid"] or proof["game"] != prior["game_id"]):
            continue
        anchor = slot_preparation(proof)
        require(anchor and uid == proof["id"], "Slot probe has no advancement evidence")
        a, b = anchor["from"], anchor["to"]
        axis = [i for i in (0, 1) if a[i] != b[i]]
        extent = b[2]-b[0]+1, b[3]-b[1]+1
        if len(axis) != 1 or extent != (a[2]-a[0]+1, a[3]-a[1]+1):
            continue
        point = cmd["x"], cmd["y"]
        c, group = next((c, s) for c, s in components(obs["frame"][-1]) if point in s)
        unit, support = silhouette(group)
        if len(support) == (max(x for x, y in support)+1)*(max(y for x, y in support)+1):
            continue
        record = dict(proof=uid, origin=proof["refs"][-2], advance=proof["refs"][-1],
                      level=proof["level"], source=[6, *point], axis=axis[0]+1)
        witnesses.append((record, support, unit, c, extent, anchor["color"]))
    if not witnesses:
        return {}
    groups = components(prior["frame"][-1])
    boxes = []
    for c, cells in groups:
        x, y = map(min, zip(*cells))
        r, b = map(max, zip(*cells))
        w, h = r-x+1, b-y+1
        if len(cells) == w*h:
            boxes.append((x, y, w, h, c))
    probes = {}
    for record, support, unit, ink, extent, color in witnesses:
        axis = 2-record["axis"]
        roles = {}
        for c, cells in groups:
            if c == ink:
                scale, mask = silhouette(cells)
                if mask == support:
                    roles.setdefault(scale, []).append(representative(cells))
        for scale, points in roles.items():
            if any(n*scale % unit for n in extent):
                continue
            shape = tuple(n*scale//unit for n in extent)
            seats = sorted(b for b in boxes if b[4] == color and b[2:4] == shape)
            alternatives = {}
            if version >= 2:
                proof, _, source = sources[record["proof"]]
                alternatives = displaced_cue(record, proof, source, set(boxes), shape, points,
                                             goal_projection=version >= 3) or {}
            for target in points:
                if target in tried:
                    continue
                aligned = [b for b in seats if b[axis] <= target[axis] < b[axis]+b[axis+2]]
                displaced = alternatives.get(target)
                if aligned or displaced:
                    row = dict(record, target=target, seats=aligned or seats, scale=(scale, unit))
                    if not aligned:
                        row["displaced"] = displaced
                    probes.setdefault(target, []).append(row)
    return probes


def verify_slot_probes(session, decision, sources, prior, history):
    version = session.get("slot_probe_version", 0)
    require(type(version) is int and version in (0, 1, 2, 3), "Unsupported slot probe version")
    offers = (decision.get("task_arbitration") or {}).get("candidates", ())
    probes = (slot_probes(sources, prior, history, version=version)
              if version and not session["frozen"] and sources and "query_batch" in decision else {})
    if not probes and not any("slot_probes" in p for p in offers):
        return
    for offer in offers:
        cmd = offer["action"]
        allowed = (offer["source"] == "intervention" and offer["reason"] == "probe_visible_object"
                   and cmd["id"] == 6 and not offer["control"])
        rows = probes.get((cmd.get("x"), cmd.get("y"))) if allowed else None
        require(("slot_probes" in offer) == bool(rows) and encoded(rows) == encoded(offer.get("slot_probes")),
                "Slot analogy lost its source, rebinding, clock or scope")
