"""Validate experiments inside a repeated transient from earlier public observations."""
from collections import defaultdict

from scripts.v20_target_audit import require
from scripts.v21_receipt_dimensions import encoded
from scripts.v21_response_clocks import section, trace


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


def repaint_rule(history):
    """Require exact coverage of every observed edit since the first successful test."""
    for i in range(2, len(history)):
        _, cmd, old, new = history[i]
        if cmd[0] != 6 or old.pixels == new.pixels or history[i-1][1][0] != 6:
            continue
        probes = pulse_probes(history[:i])
        if not (experiment := probes.get(cmd[1:])):
            continue
        hit = experiment["target"]
        color = new.single(hit)
        if color is None or color == hit[-1]:
            continue
        remaining = {pt: p["target"] for pt, p in probes.items() if p["peers"] == experiment["peers"]}
        support = []
        tick = None
        for event, action, a, b in history[i:]:
            box = remaining.pop(action[1:], None) if action[0] == 6 else None
            if not box:
                if a.pixels != b.pixels:
                    return None
                continue
            if box not in a.boxes or (*box[:4], color) not in b.boxes:
                return None
            changes = {(x, y, v, b.pixels[y][x]) for y, line in enumerate(a.pixels)
                       for x, v in enumerate(line) if v != b.pixels[y][x]}
            paint = set(a.paint(box, color))
            if not paint <= changes:
                return None
            rest = changes - paint
            measured = None
            if rest:
                matches = [(k, n, ink) for k, (n, ink) in trace(a, b).items()
                           if set(a.paint(section(a.faces[k], k[0], n), ink)) == rest]
                if len(matches) != 1:
                    return None
                measured, = matches
            if support and measured != tick:
                return None
            tick = measured
            support.append(event)
        if not remaining or not set(remaining.values()) <= set(history[-1][3].boxes):
            return None
        return remaining, experiment, dict(color=color, sources=support), tick


def repaint_probes(history):
    rule = repaint_rule(history)
    if not rule:
        return pulse_probes(history)
    remaining, experiment, transform, _ = rule
    return {pt: dict(experiment, target=box, transform=transform) for pt, box in remaining.items()}


def repaint_response(parts, history, screen, command):
    if command[0] != 6 or any(p["kind"] not in {"strip", "clock", "same_image"} for p in parts):
        return
    if not (rule := repaint_rule(history)):
        return
    remaining, experiment, transform, tick = rule
    if (target := remaining.get(command[1:])) not in screen.boxes:
        return
    program = [dict(kind="recolor", mode="replace", box=target, writes=screen.paint(target, transform["color"]),
                    **transform)]
    if tick:
        key, n, ink = tick
        k = key[0]
        b = screen.faces.get(key)
        if b is None or b[2 if k <= 2 else 3] < n:
            return
        program.append(dict(kind="strip", mode="advance", box=b, edge=k, size=n, color=ink,
                            writes=screen.paint(section(b, k, n), ink)))
    parts[:] = program
    return [*experiment["sources"], *transform["sources"]]


def verify_pulse_probes(session, decision, prior, history):
    enabled = (session.get("response_operator_version", 0) >= 4 and not session["frozen"]
               and 6 in prior["available_actions"] and prior["state"] == "NOT_FINISHED" and "query_batch" in decision)
    recover = repaint_probes if session.get("response_operator_version", 0) >= 20 else pulse_probes
    probes = recover(history) if enabled else {}
    for offer in (decision.get("task_arbitration") or {}).get("candidates", ()):
        cmd = offer["action"]
        allowed = (offer["source"] == "intervention" and offer["reason"] == "probe_visible_object"
                   and cmd["id"] == 6 and not offer["control"])
        row = probes.get((cmd.get("x"), cmd.get("y"))) if allowed else None
        require(("pulse_probe" in offer) == bool(row) and encoded(row) == encoded(offer.get("pulse_probe")),
                "Changed pulse contacts, shape class or source events")
