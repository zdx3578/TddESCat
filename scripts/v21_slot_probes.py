"""Check scaled slot experiments from earlier local advancement, never from the new reply."""
from math import gcd

from scripts.v20_target_audit import require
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


def slot_probes(sources, prior, history):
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
        for c, cells in groups:
            if c != ink or (target := representative(cells)) in tried:
                continue
            scale, mask = silhouette(cells)
            if mask != support:
                continue
            seats = sorted(b for b in boxes if b[4] == color
                           and (b[2]*unit, b[3]*unit) == (extent[0]*scale, extent[1]*scale)
                           and b[axis] <= target[axis] < b[axis]+b[axis+2])
            if seats:
                probes.setdefault(target, []).append(dict(record, target=target, seats=seats, scale=(scale, unit)))
    return probes


def verify_slot_probes(session, decision, sources, prior, history):
    version = session.get("slot_probe_version", 0)
    require(type(version) is int and version in (0, 1), "Unsupported slot probe version")
    offers = (decision.get("task_arbitration") or {}).get("candidates", ())
    probes = (slot_probes(sources, prior, history)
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
