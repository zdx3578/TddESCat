"""Independent reconstruction of a strip-conditioned, whole-display transition."""
from tests.bench import measurement_audit as meter
from tests.bench.v14_computation_process import response_context


def description(motion):
    binding, cost = motion["binding"], motion["cost"]
    face = binding["face"]
    box = tuple(face["box"][k] for k in ("x", "y", "width", "height"))
    if (type(cost) is not int or cost <= 0 or type(binding["from_end"]) is not bool
            or not all(type(c) is int and c > 0 for c in box)
            or max(box[2:]) < 4 * min(box[2:]) or len({face["rim"], face["fill"], binding["blank"]}) != 3):
        raise ValueError("Uncalibrated strip motion")
    return binding, face, box


def reading(frame, motion):
    b, f, box = description(motion)
    return meter.value(meter.read_colors(frame, box, f["rim"]), f["fill"], b["blank"], b["from_end"])


def motion_scene(raw, motion):
    _, f, box = description(motion)
    frame = [row[:] for row in raw["frame"][-1]]
    value = reading(frame, motion)
    if value is None or value <= motion["cost"]:
        raise ValueError("A strip motion cannot cross an unreadable or exhausted input")
    for stripe in meter.stripes(box):
        for x, y in stripe:
            frame[y][x] = f["fill"]
    return response_context(dict(raw, frame=[frame]))


def transition(role, start, finish, motion, before, after):
    from scripts.v19_spatial_replication import exposed

    b, f, box = description(motion)
    frame, result = before["frame"][-1], after["frame"][-1]
    value = reading(frame, motion)
    if not role or value is None or value <= motion["cost"] or start == finish:
        return None
    old = {(start[0]+i, start[1]+j): c for i, j, c in role}
    new = {(finish[0]+i, finish[1]+j): c for i, j, c in role}
    u, v, w, h = box
    if (len(old) != len(role) or old.keys() & new.keys()
            or any(not (0 <= y < len(frame) and 0 <= x < len(frame[y]))
                   or (u-1 <= x <= u+w and v-1 <= y <= v+h) for x, y in old.keys() | new.keys())
            or any(frame[y][x] != c for (x, y), c in old.items())):
        return None
    terrain = {frame[y][x] for x, y in new}
    if len(terrain) != 1 or not terrain.isdisjoint(old.values()):
        return None
    expected = value - motion["cost"]
    floor, = terrain
    changed = {p: floor for p in old} | new
    stripes = meter.stripes(box)
    for stripe in (stripes[::-1] if b["from_end"] else stripes)[expected:value]:
        changed.update({p: b["blank"] for p in stripe})
    observed = reading(result, motion)
    complete = (len(after["frame"]) == 1 and before["state"] == after["state"] == "NOT_FINISHED"
                and all(before[k] == after[k] for k in ("game_id", "guid", "levels_completed"))
                and sorted(before["available_actions"]) == sorted(after["available_actions"])
                and list(map(len, frame)) == list(map(len, result)) and observed == expected
                and all(pixel == changed.get((x, y), frame[y][x])
                        for y, row in enumerate(result) for x, pixel in enumerate(row))
                and exposed(frame, result, role, start, finish))
    return dict(input=value, expected=expected, observed=observed, complete=complete)


def calibration(rows, motion):
    b, f, box = description(motion)
    refs = [event["event_id"] for event, _ in rows]
    if f["source"] not in refs or b["calibrated_at"] not in refs:
        return False
    i, j = refs.index(f["source"]), refs.index(b["calibrated_at"])
    if i >= j or (box, f["fill"], f["rim"]) not in meter.full_faces(rows[i][1]["frame"][-1]):
        return False
    for k in range(i+1, j+1):
        frames = [rows[k-1][1]["frame"][-1], *rows[k][1]["frame"]]
        readings = [meter.read_colors(frame, box, f["rim"]) for frame in frames]
        if None in readings:
            continue
        blanks = {ink for row in readings for ink in row if ink != f["fill"]}
        if len(blanks) != 1 or f["rim"] in blanks:
            continue
        blank, = blanks
        directions = [d for d in (True, False)
                      if all(meter.value(row, f["fill"], blank, d) is not None for row in readings)]
        if len(directions) == 1:
            return k == j and blank == b["blank"] and directions == [b["from_end"]]
    return False


def verify_motion(d, rows, witnesses):
    from scripts.v14_public_validation import spatial_role_binding

    target = d["target"]
    m, role, origin = target["meter_motion"], target["role"], target["binding"]["point"]
    current = rows[-1][1]
    if (not calibration(rows, m) or motion_scene(current, m) != d["context"]["scene"]
            or not transition(role, origin, target["destination"], m, current, current)):
        return False
    input_value = reading(current["frame"][-1], m)
    delta = [q-p for p, q in zip(origin, target["destination"], strict=True)]
    here, elsewhere, levels = False, False, set()
    for (_, before), (event, after) in zip(rows[1:], rows[2:]):
        if event["event_id"] not in witnesses:
            continue
        start = spatial_role_binding(before["frame"][-1], [role])[1]["point"]
        finish = [p+x for p, x in zip(start, delta, strict=True)]
        outcome = transition(role, start, finish, m, before, after)
        if not outcome or not outcome["complete"]:
            return False
        levels.add(outcome["input"])
        if start == origin:
            here |= outcome["input"] != input_value and motion_scene(before, m) == d["context"]["scene"]
        else:
            elsewhere = True
    return here and elsewhere and len(levels) >= 2


def check_metered_offer(offer, previous, reads, context, receipt):
    from scripts.v19_spatial_replication import spatial_replication
    from scripts.v21_control_paths import spatial_replication_basis
    from tests.bench.v14_computation_process import digest

    saved = offer["metered_offer"]
    d, training, proof = saved["definition"], saved["training"], saved["proof"]
    scope = digest(d)
    if (not proof or d["owner"] != offer["source"] or d["action"] != offer["action"] or d["context"] != context
            or scope != offer["control_use"]["scope"] or "meter_motion" not in d["target"]
            or not training or training != sorted(set(training))):
        raise ValueError("A metered offer changed its declared motion")
    use = dict(scope=scope, definition=d, training=training, before_ref=previous["event_id"], cutoff=previous["sequence"])
    basis = spatial_replication_basis(use, receipt)
    if (not basis or not set(basis) <= reads or digest(spatial_replication(dict(use, training=basis), receipt))
            != digest(proof)):
        raise ValueError("A metered offer lost a required prefix or motion")


MASK = "withhold_motion_grant_sequence"
PRIORITY_MASK = "withhold_motion_priority_sequence"
EXCLUSIONS = frozenset((MASK, PRIORITY_MASK, "withdraw_scoped_use", "withdraw_click_sequence", "withhold_regulation_sequence"))


def check_motion_exclusion(execution, session):
    if MASK not in session and MASK not in execution:
        return
    target = execution.get(MASK)
    budget = execution.get("max_ordinary_actions")
    if (EXCLUSIONS.intersection(execution.keys() | session.keys()) != {MASK}
            or type(target) is not int or not 0 < target < 2**63 or type(session.get(MASK)) is not int
            or target != session[MASK] or type(budget) is not int or budget <= 0
            or session.get("frozen") is not False or execution.get("frozen_evaluation")
            or session.get("metered_motion_version") != 1):
        raise ValueError("Changed or unbounded motion grant exclusion")


def check_withheld_permissions(session, decision, event, prediction, registry, receipt):
    from scripts.v14_control_qualification import control_context
    from scripts.v19_spatial_replication import spatial_replication
    from scripts.v21_control_paths import spatial_replication_basis
    from tests.bench.v14_computation_process import digest

    omitted = decision.get("withheld_motions", [])
    sequence = session.get(MASK)
    if "withheld_motions" in decision and (not omitted or sequence is None):
        raise ValueError("Unexpected motion exclusion")
    candidates = (decision.get("task_arbitration") or {}).get("candidates", [])
    for candidate in candidates:
        use = candidate.get("control_use")
        if not use or use["mode"] != "adopt":
            continue
        old = registry[use["scope"]]
        if old["grant"]["sequence"] == sequence and "meter_motion" in old["definition"]["target"]:
            raise ValueError("A withheld motion grant entered the candidate inventory")
    seen = set()
    for row in omitted:
        scope, grant = row["scope"], row["grant"]
        old = registry.get(scope)
        if (scope in seen or not old or old["withdrawn"] or not grant or old["grant"] != grant
                or grant["sequence"] != sequence or "meter_motion" not in old["definition"]["target"]
                or scope != digest(old["definition"])):
            raise ValueError("A claimed exclusion has no corresponding metered permission")
        seen.add(scope)
        from scripts.v21_motion_settlements import check_activation
        check_activation(row, old, prediction["event_reads"])
        prev, prior = receipt(event["before_ref"])
        d = old["definition"]
        ctx = control_context(d, decision, event, prev, prior, receipt)
        use = dict(scope=scope, definition=d, training=old["control_training"],
                   before_ref=prev["event_id"], cutoff=prev["sequence"])
        basis = spatial_replication_basis(use, receipt)
        if (not basis or ctx != d["context"] or not (set(basis) | {grant["event"]}) <= set(prediction["event_reads"])
                or grant["event"] not in basis or not row["proof"]
                or digest(row["proof"]) != digest(spatial_replication(dict(use, training=basis), receipt))):
            raise ValueError("Excluded permission has no independent re-encounter")
