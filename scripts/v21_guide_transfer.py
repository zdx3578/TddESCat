"""Rebind a completed pattern using a new visible marker, never a stored solution."""
from collections import defaultdict
from itertools import product

from scripts.v20_target_audit import require
from scripts.v21_receipt_dimensions import encoded


def _orders(shape, hole, symmetries):
    nx, ny = shape
    slots = [pt for pt in product(range(nx), range(ny)) if pt != hole]
    orders = []
    for flip, reverse_x, reverse_y in symmetries:
        order = []
        for u, v in slots:
            x, y = (v, u) if flip else (u, v)
            order.append(slots.index((nx-x-1 if reverse_x else x, ny-y-1 if reverse_y else y)))
        orders.append(order)
    return slots, orders


def guide_template(event, prior, response, decision):
    from scripts.v21_pulse_probes import guide_projection
    from scripts.v21_response_operator import Screen

    action = event["action"]
    if (action["id"] != 6 or len(response["frame"]) < 2 or prior["game_id"] != response["game_id"]
            or prior["guid"] != response["guid"] or response["levels_completed"] <= prior["levels_completed"]):
        return
    choice = (decision.get("task_arbitration") or {}).get("choice") or {}
    probe = choice.get("pulse_probe") or {}
    if not {"transform", "projection"} <= probe.keys():
        return
    require(decision["before_ref"] == event["before_ref"] and event["command_ref"] == decision["command_id"]
            and choice["action"] == decision["action"] == action, "Unbound advancing guide")
    peers = [tuple(b) for b in probe["peers"]]
    target = tuple(probe["target"])
    x, y, w, h, seed = target
    if (peers != sorted(peers) or target not in peers
            or (x+(w-1)//2, y+(h-1)//2) != (action["x"], action["y"])):
        return
    old = Screen(prior["frame"][-1])
    visible = response["frame"][0]
    projected = guide_projection(old, peers, probe["bounds"])
    if not projected:
        return
    require(encoded(projected) == encoded(probe["projection"]), "Inconsistent advancing guide")
    marked = probe["transform"]["color"]
    if (marked == seed or any(b[2:] != target[2:] for b in peers)
            or list(map(len, old.pixels)) != list(map(len, visible))):
        return
    expected = set(old.paint(target, marked))
    actual = {(u, v, color, visible[v][u]) for v, row in enumerate(old.pixels)
              for u, color in enumerate(row) if visible[v][u] != color}
    if actual != expected or len(actual) != w*h:
        return
    final = Screen(visible)
    if any(value not in (marked, seed) or final.single(box) != value for box, value in zip(peers, projected["colors"])):
        return
    shape, pitch, hole, symmetries = (tuple(projected[k]) for k in ("shape", "pitch", "hole", "symmetries"))
    sx, sy = w//shape[0], h//shape[1]
    anchors = [*projected["examples"], (min(b[0] for b in peers), min(b[1] for b in peers))]
    if any(old.single((u+hole[0]*(pitch[0]+sx), v+hole[1]*(pitch[1]+sy), sx, sy)) != marked for u, v in anchors):
        return
    _, orders = _orders(shape, hole, symmetries)
    colors = defaultdict(set)
    for order in orders:
        for i, out in zip(order, projected["colors"]):
            colors[out].add(projected["guide"][i])
    if len(colors[marked]) != 1 or len(colors[seed]) != 1 or colors[marked] == colors[seed]:
        return
    return dict(advance=event["event_id"], before=event["before_ref"], level=prior["levels_completed"],
                game=prior["game_id"], guid=prior["guid"], tile=(w, h), pitch=pitch, hole=hole, shape=shape,
                seed=seed, marked=marked, keep=colors[seed].pop(), fill=colors[marked].pop(), symmetries=symmetries)


def transfer_probes(templates, screen, *, same_command=False, shared_slots=False, history=()):
    constraints = defaultdict(list)
    for t in sorted(templates, key=lambda t: t["advance"]):
        slots, orders = _orders(t["shape"], t["hole"], t["symmetries"])
        tiles = {b[:2]: b for b in screen.boxes if b[2:4] == t["tile"]}
        if len(tiles) < len(slots):
            continue
        dx, dy = t["pitch"]
        sx, sy = (n//m for n, m in zip(t["tile"], t["shape"]))
        hx, hy = t["hole"]
        regions = {}
        anchors = defaultdict(list)
        for ax, ay in sorted(tiles):
            x, y = ax-slots[0][0]*dx, ay-slots[0][1]*dy
            peers = [tiles.get((x+i*dx, y+j*dy)) for i, j in slots]
            if None in peers:
                continue
            u, v = x+hx*dx, y+hy*dy
            marker = screen.single((u+hx*sx, v+hy*sy, sx, sy))
            if marker is None:
                continue
            guide = [screen.single((u+i*sx, v+j*sy, sx, sy)) for i, j in slots]
            if set(guide) != {t["keep"], t["fill"]}:
                continue
            codes = {box: {guide[o[k]] for o in orders} for k, box in enumerate(peers)}
            regions[u, v] = (x, y), marker, guide, codes
            if shared_slots:
                for box, roles in codes.items():
                    if roles == {t["fill"]}:
                        anchors[box].append(((u, v), marker))
        if any(len({ink for _, ink in marks}) > 1 for marks in anchors.values()):
            return {}
        dependencies, resolved = set(), set()
        for cue, (origin, marker, guide, codes) in regions.items():
            # Rebuild all forced equalities before emitting any target.
            proof = [(box[:2], other, ink) for box, roles in codes.items() if roles == {t["keep"]}
                     for other, ink in anchors.get(box, ()) if other != cue]
            if proof:
                colors = {ink for _, _, ink in proof}
                if len(colors) != 1 or marker in colors:
                    return {}
                base = colors.pop()
                if any(box[4] not in (base, marker) for box in codes):
                    return {}
            else:
                base = t["seed"]
                if marker == base or any(box[4] not in (base, marker) for box in codes):
                    continue
            resolved.add(cue)
            for box, roles in codes.items():
                if len(roles) != 1:
                    return {}
                item = dict(advance=t["advance"], origin=origin, cue=cue, marker=marker, guide=guide,
                            desired=base if t["keep"] in roles else marker)
                if proof:
                    slot, other, _ = min(proof)
                    item["contrast"] = dict(slot=slot, other=other, base=base)
                    dependencies.add(other)
                if item not in constraints[box]:
                    constraints[box].append(item)
        if not dependencies <= resolved:
            return {}
    result = {}
    progress = None
    touched = set()
    if shared_slots and history and any("contrast" in c for group in constraints.values() for c in group):
        from scripts.v21_pulse_probes import _paint_and_tick
        touched = {cmd[1:] for _, cmd, _, _ in history if cmd[0] == 6}
        event, cmd, before, after = history[-1]
        for box, claims in constraints.items():
            x, y, w, h, ink = box
            if (cmd != (6, x+(w-1)//2, y+(h-1)//2) or ink != claims[0]["desired"]
                    or not any("contrast" in c for c in claims)):
                continue
            old = before.single(box)
            if _paint_and_tick(before, after, (x, y, w, h, old), ink):
                progress = dict(event_id=event, box=box, ink=old)
                break
    for box, claims in constraints.items():
        values = {c["desired"] for c in claims}
        if len(values) != 1:
            return {}
        desired = values.pop()
        x, y, w, h, ink = box
        if ink != desired:
            probe = dict(target=box, transfer=claims, desired=desired)
            if same_command:
                probe["same_command"] = True
            point = x+(w-1)//2, y+(h-1)//2
            if point not in touched and any("contrast" in c for c in claims):
                previous = None
                if progress and progress["ink"] == ink and progress["box"][2:] == (w, h, desired):
                    previous = progress
                probe["joint_slot"] = dict(previous=previous)
            result[point] = probe
    return result
