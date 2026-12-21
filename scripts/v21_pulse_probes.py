"""Validate experiments inside a repeated transient from earlier public observations."""
from collections import defaultdict

from scripts.v20_target_audit import require
from scripts.v21_receipt_dimensions import encoded


def pulse_bounds(prior, response):
    """An intermediate value differs from the initial one iff its site changed at least once."""
    first = prior["frame"][-1]
    sites = {(x, y) for image in response["frame"] for y, row in enumerate(image)
             for x, v in enumerate(row) if first[y][x] != v}
    if sites:
        xs, ys = zip(*sites)
        return min(xs), min(ys), max(xs), max(ys)


def inside(bounds, x, y):
    return bounds and bounds[0] < x < bounds[2] and bounds[1] < y < bounds[3]


def pulse_probes(history):
    if len(history) < 2 or not history[-1][3].phases or history[-1][2].pixels != history[-1][3].pixels:
        return {}
    screen = history[-1][3]
    bounds = screen.pulse
    if not bounds:
        return {}
    group = [r for r in history if r[1][0] == 6 and r[2].pixels == screen.pixels]
    if len({row[1] for row in group}) < 2 or any(
            inside(bounds, *cmd[1:]) or b.pixels != screen.pixels or b.phases != screen.phases
            for _, cmd, _, b in group):
        return {}
    classes = defaultdict(list)
    for box in screen.boxes:
        x, y, w, h, ink = box
        if inside(bounds, x, y) and inside(bounds, x+w-1, y+h-1):
            classes[w, h, ink].append(box)
    largest = max(map(len, classes.values()), default=0)
    if largest < 2:
        return {}
    result = {}
    for peers in classes.values():
        if len(peers) == largest:
            for target in peers:
                x, y, w, h, _ = target
                point = x + (w-1)//2, y + (h-1)//2
                result[point] = dict(bounds=bounds, sources=[r[0] for r in group], peers=sorted(peers), target=target)
    return result


def verify_pulse_probes(session, decision, prior, history):
    enabled = (session.get("response_operator_version", 0) >= 4 and not session["frozen"]
               and 6 in prior["available_actions"] and prior["state"] == "NOT_FINISHED" and "query_batch" in decision)
    probes = pulse_probes(history) if enabled else {}
    for offer in (decision.get("task_arbitration") or {}).get("candidates", ()):
        cmd = offer["action"]
        allowed = (offer["source"] == "intervention" and offer["reason"] == "probe_visible_object"
                   and cmd["id"] == 6 and not offer["control"])
        row = probes.get((cmd.get("x"), cmd.get("y"))) if allowed else None
        require(("pulse_probe" in offer) == bool(row) and encoded(row) == encoded(offer.get("pulse_probe")),
                "Changed pulse contacts, shape class or source events")
