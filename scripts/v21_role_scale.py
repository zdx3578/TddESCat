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


def scaled_syntax(parts, scene, frame, digest, *, contact=False):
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
    if (target is None or (not contact and roles == head["roles"]) or target["directions"] != prior["directions"]
            or target["core"] != prior["core"] or target["color"] == head["fill_color"]):
        return None
    # Match all instances of every role on this frame, including distractors.
    templates = {r["template"] for r in roles}
    classes = {(r["color"], r["area"]) for r in roles}
    if sum(digest(s) in templates for c, g, _, s in groups if (c, len(g)) in classes) != len(selected):
        return None
    dx, dy, fill = head["dx"], head["dy"], head["fill_color"]
    image = {(x+dx, y+dy): c for (x, y), c in pixels.items()}
    entered = []
    for x, y in image.keys() - pixels.keys():
        if not 0 <= y < len(frame) or not 0 <= x < len(frame[y]):
            return None
        if frame[y][x] != fill:
            entered.append([x, y, frame[y][x]])
    if contact:
        if not entered or all(frame[y][x] == c for (x, y), c in image.items()):
            return None
        source = sorted([x, y, c] for (x, y), c in pixels.items())
        return source, [[x+dx, y+dy, c] for x, y, c in source], sorted(entered)
    if entered:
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


def verify_frontier(row, binding, reader, prior, local, receipt, digest):
    """Check that the proposed movement was fitted before encountering this frontier."""
    from scripts.v14_public_validation import independent_support_condition_ports, transition_condition_scene

    probe = reader["probe"]
    proof = probe["frontier"]
    syntax = proof["syntax"]
    action = reader["action"]
    level = prior["levels_completed"]
    trigger = [level, action["id"], str(action["id"])]
    refs = [proof["priorevent"], proof["source_event"]]
    if (row["request"] != dict(use="local_effect", level=level, action=action, window="final")
            or row["reason"] != binding["reason"] or row["reason"] != "missing_target_producer"
            or binding["action"] != action or binding["producers"] or binding["readers"] != [reader["id"]]
            or action["id"] not in range(1, 6) or probe["kind"] != "support"
            or binding["reads"] != sorted(refs) or local is None or not set(refs) <= local
            or syntax[0] != "joint" or syntax[1][0][2][0]["kind"] != "group_translation"
            or proof["key"] != digest([trigger, 0, "support-expression", syntax]) or proof["trigger"] != trigger
            or receipt is None):
        raise ValueError("Missing original movement source for frontier query")
    (a, before), (b, after) = (receipt(ref) for ref in refs)
    if ([a["event_id"], b["event_id"]] != refs or b["before_ref"] != refs[0]
            or b["action"] != action or b["completion"] != "confirmed"
            or not before["guid"] == after["guid"] == prior["guid"] or after.get("full_reset")
            or not before["levels_completed"] == after["levels_completed"] == level
            or before["state"] != "NOT_FINISHED" or action["id"] not in before["available_actions"]):
        raise ValueError("Frontier source is not a comparable public transition")
    keys = ("input_color", "query_color", "selectors", "operation", "total")
    domain = dict(rule_type="JointSupportTransform", rule=dict(parts=[dict(zip(keys, p, strict=True))
                                                                    for p in syntax[1]]))
    old = before["frame"][-1]
    ports = list(independent_support_condition_ports(domain, old, transition_condition_scene(old, action)))
    if not ports or any(after["frame"][-1][p[2]][p[1]] != v for (_, _, p), v in ports):
        raise ValueError("Earlier receipt did not support the declared movement")
    frame = prior["frame"][-1]
    read = scaled_syntax(syntax[1], transition_condition_scene(frame, action), frame, digest, contact=True)
    if not read or read != (probe["source"], probe["target"], proof["contact"]):
        raise ValueError("Unverified contact or displacement")
