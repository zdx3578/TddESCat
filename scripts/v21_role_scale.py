"""Verify a change of role geometry by reading only the current predecessor."""
from collections import defaultdict

from scripts.v21_group_translation import verify_translation_syntax


def layout(roles, digest):
    cores = [r for r in roles if r["area"] == 1]
    members = [r for r in roles if r["area"] > 1]
    if len(cores) != 1 or len(cores[0]["offsets"]) != 1 or not members:
        return None
    core = cores[0]
    cx, cy = core["offsets"][0]
    width, color = members[0]["area"], members[0]["color"]
    if not 1 < width <= 64 or core["color"] == color or core["template"] != digest([[0, 0, core["color"]]]):
        return None
    directions = []
    for member in members:
        if member["area"] != width or member["color"] != color:
            return None
        for x, y in member["offsets"]:
            u, v = x-cx, y-cy
            if (u == 0) == (v == 0):
                return None
            dx, dy = (u > 0)-(u < 0), (v > 0)-(v < 0)
            if abs(u+v) != (width if u+v < 0 else 1):
                return None
            if member["template"] != digest([[i*abs(dx), i*abs(dy), color] for i in range(width)]):
                return None
            directions.append([dx, dy])
    if len(directions) <= 1 or len(directions) != len(set(map(tuple, directions))):
        return None
    return dict(core=core["color"], color=color, directions=sorted(directions), width=width)


def scaled_syntax(parts, scene, frame, digest):
    """Derive the new role set and expected relation independently of the ticket."""
    verify_translation_syntax(parts)
    head = parts[0][2][0]
    prior = layout(head["roles"], digest)
    if prior is None:
        return None
    groups = scene[1]
    cores = [g for g in groups if g[0] == prior["core"] and len(g[1]) == 1]
    if len(cores) != 1:
        return None
    x, y = next(iter(cores[0][1]))
    points = {(x+u, y+v) for u, v in prior["directions"]} | {(x, y)}
    selected = [g for g in groups if not points.isdisjoint(g[1])]
    if len(selected) != len(points):
        return None
    pixels = {p: c for c, cells, _, _ in selected for p in cells}
    xs, ys = zip(*pixels)
    ox, oy = min(xs), min(ys)
    classes = defaultdict(list)
    for c, cells, (x, y, *_), prototype in selected:
        classes[digest(prototype), len(cells), c].append([x-ox, y-oy])
    roles = [dict(template=key[0], area=key[1], color=key[2], offsets=sorted(offsets))
             for key, offsets in sorted(classes.items())]
    target = layout(roles, digest)
    if (target is None or roles == head["roles"] or target["directions"] != prior["directions"]
            or target["core"] != prior["core"] or target["color"] == head["fill_color"]):
        return None
    # Match all instances of every role on this frame, including distractors.
    if sum(digest(s) in {r["template"] for r in roles} for _, _, _, s in groups) != len(selected):
        return None
    dx, dy, fill = head["dx"], head["dy"], head["fill_color"]
    image = {(x+dx, y+dy): c for (x, y), c in pixels.items()}
    for x, y in image.keys() - pixels.keys():
        if not 0 <= y < len(frame) or not 0 <= x < len(frame[y]) or frame[y][x] != fill:
            return None
    writes = sorted(map(list, {(frame[y][x], image.get((x, y), fill)) for x, y in image.keys() | pixels.keys()}))
    syntax = ["joint", [[a, b, [dict(head, roles=roles, writes=writes, pair=[a, b])],
                         ["constant", 0, 0] if b == fill else ["copy", -dx, -dy], False] for a, b in writes]]
    return dict(binding=[dict(kind="radial_layout", layout=prior, target=target), digest(syntax)], syntax=syntax)


def verify_scaled_trial(ticket, prior, event, scene, digest):
    transfer = ticket["transfer"]
    rebound = ticket["rebound"]
    source = rebound["definition"]
    domain = ticket["domain_definition"]
    level = prior["levels_completed"]
    keys = ("input_color", "query_color", "selectors", "operation", "total")
    parts = [[p[k] for k in keys] for p in source["rule"]["parts"]]
    result = scaled_syntax(parts, scene, prior["frame"][-1], digest)
    current = [[p[k] for k in keys] for p in domain["rule"]["parts"]]
    action = event["action"]["id"]
    if (not result or result["binding"] != transfer["binding"] or transfer["layout"] != result["binding"][0]
            or transfer["source_level"] != level or rebound["level"] != level or action not in range(1, 6)
            or transfer["trigger"] != [level, action, str(action)]
            or source["key"] != rebound["source"] or transfer["source"] != source["key"]
            or digest(source) != rebound["domain_ref"] or source["restricted"]
            or source["key"] != digest([transfer["trigger"], 0, "support-expression", ["joint", parts]])
            or source["phase"] != 0 or domain["phase"] != 0
            or transfer["rule"] != domain["rule"] or result["syntax"] != ["joint", current]
            or not transfer["source_reads"] or not set(transfer["source_reads"]) <= set(ticket["reads"])
            or ticket["key"] != digest(["rebound-intension", source["key"], level, transfer["binding"]])):
        raise ValueError("Invalid set translation across role sizes")
