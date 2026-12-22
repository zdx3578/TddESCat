"""Reconstruct one spatial prediction on ordinary public frame pairs."""

from scripts.v14_control_qualification import visual_value


def exposed(frame, result, role, start, finish):
    """The erased region must recover exactly the requested coloured footprint."""
    if start == finish:
        return False
    x, y = start
    u, v = finish
    patch = {(x+i, y+j) for i, j, _ in role}
    pigment = {result[b][a] for a, b in patch}
    if len(pigment) != 1 or len(patch) != len(role):
        return False
    ink, = pigment
    if any(c == ink or frame[v+j][u+i] != ink for i, j, c in role):
        return False
    # Independent of the producer's flood fill: check connectedness and
    # the outer boundary of the entire set of supplied points.
    reached = {next(iter(patch))}
    stack = list(reached)
    while stack:
        a, b = stack.pop()
        for p, q in ((a+1, b), (a-1, b), (a, b+1), (a, b-1)):
            if (p, q) in patch:
                if (p, q) not in reached:
                    reached.add((p, q))
                    stack.append((p, q))
            elif (0 <= q < len(frame) and 0 <= p < len(frame[q])
                  and frame[q][p] != ink and result[q][p] == ink):
                return False
    return reached == patch


def spatial_replication(use, receipt):
    from scripts.v14_public_validation import spatial_role_binding, transition_condition_continuous

    d = use["definition"]
    target, action = d["target"], d["action"]
    if (d["owner"] != "spatial" or d["ports"] or target["orientations"] or not target["role"]
            or target["orientation"] is not None or action["id"] in (0, 6, 7)
            or target["destination"] == target["binding"]["point"] or len(use["training"]) < 3):
        return None
    role, companion = target["role"], target["signal"]
    events = sorted((receipt(r)[0] for r in use["training"]), key=lambda e: e["sequence"])
    if (events[0]["action"]["id"] != 0 or events[-1]["event_id"] != use["before_ref"]
            or events[-1]["sequence"] != use["cutoff"]
            or any(a["event_id"] != b["before_ref"] or a["sequence"] >= b["sequence"]
                   or b["action"]["id"] in (0, 7) for a, b in zip(events, events[1:]))):
        return None
    rows = [receipt(e["event_id"]) for e in events[1:]]
    if not any(e["action"] == action for e, _ in rows[1:]):
        return None
    current = rows[-1][1]
    if (any(r.get("full_reset") is True or r["state"] != "NOT_FINISHED" for _, r in rows)
            or any(not transition_condition_continuous(e, old, new)
                   or any(list(map(len, f)) != list(map(len, old["frame"][-1])) for f in new["frame"])
                   for (_, old), (e, new) in zip(rows, rows[1:]))):
        return None
    expected = companion and companion["expected"]
    delta = [b-a for a, b in zip(target["binding"]["point"], target["destination"], strict=True)]

    def site(f, point):
        cells = [(point[0]+delta[0]+i, point[1]+delta[1]+j) for i, j, _ in role]
        if any(y < 0 or x < 0 or y >= len(f) or x >= len(f[y]) for x, y in cells):
            return None
        return [f[y][x] for x, y in cells]

    def signal(f):
        return companion and visual_value(f, companion["field"])

    frame = current["frame"][-1]
    if spatial_role_binding(frame, [role])[1] != target["binding"] or signal(frame) != expected:
        return None
    landing = site(frame, target["binding"]["point"])
    if landing is None:
        return None
    witnesses = []
    for (_, before), (event, after) in zip(rows, rows[1:]):
        if event["action"] != action:
            continue
        a, b = before["frame"][-1], after["frame"][-1]
        origin = spatial_role_binding(a, [role])[1]
        if not origin:
            return None
        start = origin["point"]
        if site(a, start) != landing or signal(a) != expected:
            continue
        end = [p+v for p, v in zip(start, delta, strict=True)]
        poses = [spatial_role_binding(f, [role])[1] for f in after["frame"]]
        if (not all(poses) or poses[-1]["point"] != end or signal(b) != expected
                or not exposed(a, b, role, start, end)):
            return None
        witnesses.append(event["event_id"])
    if not witnesses:
        return None
    if "meter_motion" in target:
        from scripts.v21_metered_motion import verify_motion
        if not verify_motion(d, [receipt(events[0]["event_id"]), *rows], witnesses):
            return None
    return dict(version=1, scope=use["scope"], boundary=events[0]["event_id"],
                reads=[e["event_id"] for e, _ in rows], witnesses=witnesses, delta=delta)


def checked_replication(use, version, receipt):
    from tests.bench.v14_computation_process import digest

    required = version == 1 and use["definition"]["owner"] == "spatial"
    if required != ("replication" in use):
        raise ValueError("Spatial replication outside its frozen protocol")
    if not required:
        return {}
    expected = spatial_replication(use, receipt)
    if digest(use["replication"]) != digest(expected):
        raise ValueError("Spatial replication is inconsistent with the ordinary frame pairs")
    return dict(replication_proof=None if expected is None else digest(expected))
