"""Independent proofs for interrupted repeats and unread local pigment effects."""
from scripts.v14_public_prefix import receipt_boundary
from tests.bench.check_effect_confirmation import (
    boundary, dispatch_confirmation_window, legal, next_question, projected_response,
)
from tests.bench.v14_computation_process import frame_identity


def _context(before, digest):
    shape, pixels = frame_identity(before["frame"][-1])
    return digest([shape, pixels, before["state"], before["levels_completed"], sorted(before["available_actions"])])


def _observation(row, event, before, after, window, digest):
    context = _context(before, digest)
    observed = projected_response(before, after, window)
    if (row["event"] != event["event_id"] or row["before_ref"] != event["before_ref"]
            or row["action"] != event["action"] or not legal(event["action"], before)
            or row["before_digest"] != context or row["response_window"] != window
            or row["response_projections"][window] != observed):
        raise ValueError("Revisit changed a frozen action, public input or ordered response")
    return context, observed if window == "public_result" else observed["pattern"]


def _failed_in_same_domain(before, after):
    if after["state"] != "GAME_OVER" or after.get("full_reset"):
        return False
    frame = before["frame"][-1]
    return (all(before[k] == after[k] for k in ("guid", "game_id", "levels_completed"))
            and bool(after["frame"]) and all(len(f) == len(frame) and all(len(r) == len(frame[0]) for r in f)
                                             for f in after["frame"]))


def _restart(before, action, after):
    """An observed session-preserving restart is a gap, never a repeat."""
    return (action == {"id": 0} and before["state"] == "GAME_OVER" and after["state"] == "NOT_FINISHED"
            and after.get("full_reset") is False and not boundary(before, after))


def interrupted_revisit(contract, decision, check, event, receipt, decision_at, check_at, digest):
    """A later observation cannot close or extend an interrupted sequential chain."""
    plan = decision.get("repeat_confirmation") or {}
    group = check.get("repeat_confirmation") or {}
    if (plan.get("mode") != "revisit" or group.get("schema_version") != 2
            or plan.get("forecast") is not None or group.get("history_test") is not None
            or decision_at is None or check_at is None):
        return None
    origin = plan["origin"]
    last = group["last_event"]
    action = event["action"]
    followups = group["followups"]
    if (contract["subject"] != [origin, plan["question"], "revisit"]
            or any(row["action"] != action for row in (plan, group, contract))
            or group["origin"] != origin or group["group"] != origin or plan["group"] != origin
            or contract["before_ref"] != event["before_ref"] or contract["queries"] or contract["model"] is not None
            or plan["before_ref"] != event["before_ref"] or last == event["before_ref"]
            or not followups or plan["ordinal"] != len(followups)
            or followups[-1]["event"] != event["event_id"]):
        raise ValueError("Revisit changed group, sequence or action")
    saved = check_at(last).get("repeat_confirmation") or {}
    if saved.get("status") != "pending":
        return None
    keys = ("origin", "group", "before_ref", "action", "trigger", "question", "receipts",
            "observations", "last_event", "confirmed_repeats", "remaining")
    if (any(group[k] != saved[k] for k in keys) or group["status"] != "interrupted"
            or group["reason"] != "intervening_public_event" or saved["followups"]
            or group["effect_stability"] != "not_inferred" or group["blocked_command"] is not None
            or group["evidence_unit"] != "one_sequential_confirmation_group"):
        raise ValueError("Revisit altered the original confirmation group")
    events = [origin, *group["receipts"]]
    if (events[-1] != last or len(events) != len(group["observations"]) or len(events) != len(set(events))
            or group["confirmed_repeats"] != len(events)-1 or group["remaining"] != 1):
        raise ValueError("Invalid interrupted receipt count")
    sequence = []
    for index, ref in enumerate(events):
        e, after = receipt(ref)
        _, before = receipt(e["before_ref"])
        if (e["action"] != action or e["event_id"] != ref or boundary(before, after)
                or not legal(action, after) or e["before_ref"] != (events[index-1] if index else group["before_ref"])):
            raise ValueError("Revisit source is not a continuous pending confirmation")
        if index == 0:
            window = dispatch_confirmation_window(decision_at(origin), before, after)
        sequence.append(_observation(group["observations"][index], e, before, after, window, digest))
    question = next_question(sequence)
    if question is None or question != group["question"]:
        raise ValueError("Revisit no longer has its original pending question")

    chain = []
    seen = set()
    ref = event["event_id"]
    while ref != last:
        if not ref or ref in seen:
            raise ValueError("Revisit does not descend from the recorded action")
        seen.add(ref)
        e, after = receipt(ref)
        if e["event_id"] != ref or not e.get("before_ref"):
            raise ValueError("Non-contiguous revisit history")
        chain.append((e, after))
        ref = e["before_ref"]
    if len(chain) < 2 or chain[0][0]["before_ref"] != event["before_ref"] or chain[0][0]["action"] != action:
        raise ValueError("Missing intervening receipt")
    gap = decision_at(chain[-1][0]["event_id"])
    offers = (gap.get("task_arbitration") or {}).get("candidates", [])
    if (gap.get("repeat_confirmation") or chain[-1][0]["action"] == action
            or not any(c["source"] == "repeat_confirmation" and c["action"] == action for c in offers)):
        raise ValueError("Pending confirmation was not interrupted by arbitration")
    start = sequence[0][0]
    values = [v for key, v in sequence if key == start and v is not None]
    current = 0
    before = receipt(last)[1]
    for e, after in reversed(chain):
        if before["state"] == "GAME_OVER":
            if not _restart(before, e["action"], after):
                return None
            before = after
            continue
        if before["state"] != "NOT_FINISHED" or not legal(e["action"], before):
            return None
        if boundary(before, after):
            # A completed failed episode may intervene before a new binding.
            # Keep checking the same session, level and frame domain. Do not
            # count the failure or its RESET as a sequential observation.
            if (not _failed_in_same_domain(before, after)
                    or (e["action"] == action and _context(before, digest) == start)):
                return None
            before = after
            continue
        if question and e["action"] == action and _context(before, digest) == start:
            if current >= len(followups):
                raise ValueError("Unreported matching public revisit")
            if e["event_id"] == event["event_id"] and plan["question"] != question:
                raise ValueError("Revisit uses a stale open question")
            _, value = _observation(followups[current], e, before, after, window, digest)
            current += 1
            if value is not None:
                values.append(value)
                question = None if all(v == values[0] for v in values) else "distinguish_history_response"
        before = after
    if current != len(followups) or group["revisit"] != question:
        raise ValueError("Unmatched follow-up or incorrect revisit outcome")
    return "pending", "needs_observation"


def _visible_trace(evidence, prior, response):
    frames = [prior["frame"][-1], *response["frame"]]
    if len(frames) <= 2:
        return False
    trace = []
    for index, (a, b) in enumerate(zip(frames, frames[1:])):
        if len(a) != len(b) or any(len(r) != len(s) for r, s in zip(a, b)):
            return False
        count = sum(p != q for r, s in zip(a, b) for p, q in zip(r, s))
        trace.append(dict(changed_pixels=count, response_frame=index))
    return (sum(r["changed_pixels"] > 0 for r in trace) > 1
            and not evidence["complete"] and evidence["public_delta"].get("response_trace") == trace
            and "intermediate_frames_require_separate_interpretation" in evidence["alternatives"])


def missing_pigment_votes(missing, declarations, check, prediction, event, prior, response):
    """Confirm abstention for a stationary visible member in a multi-transition receipt."""
    from scripts.v21_question_readings import check_numeric_identity, count_owner, joint_count_owners
    from tests.bench.v14_numeric_process import components

    if not missing or receipt_boundary(event, prior, response) != "continuous":
        return {}
    refs = {k for k in missing if isinstance(declarations[k].get("channel"), str)
            and declarations[k]["channel"].startswith("pigment-")
            and declarations[k]["window"] == "final" and declarations[k]["phase"] == -1}
    if not refs or len(response["frame"]) <= 1:
        return {}
    evidence = check["evidence"]
    if not _visible_trace(evidence, prior, response):
        return {}
    qualified = joint_count_owners(declarations.values())
    # Require the entire connected member to persist through every frame.
    stable = set(components(prior["frame"][-1]))
    for frame in response["frame"]:
        stable.intersection_update(components(frame))
    pigments = [e["before"] for e in evidence["effects"] if e["family"] == "pigment"]
    scope = set(prediction["query_scope"])
    reads = set(prediction["event_reads"])
    verified = {}
    for row in check["effect_query_checks"]:
        key = row["query_ref"]
        if key not in refs or row.get("observation_reason") != "local_receipt_incomplete":
            continue
        q = declarations[key]
        if (q["semantics"] not in ("sufficient", "total") or q.get("port") != 1 or count_owner(q) in qualified or q.get("expression") is not None
                or any(q.get(k) is not None for k in ("numeric_scope", "source_slice", "binding", "joint_prediction"))):
            continue
        points = q["operand"]
        if not points or points in pigments:
            continue
        x0, y0, color = points[0]
        cells = frozenset((x, y) for x, y, _ in points)
        if (len(cells) != len(points) or any(c != color for x, y, c in points)
                or (color, cells) not in stable or (x0, y0) != min(cells)
                or q["channel"] != f"pigment-{x0}-{y0}"):
            continue
        active = q["guard"] == "proven" and q["holds"] is True
        negative = q["guard"] == "disproven" and q["holds"] is False and q["semantics"] == "total"
        if not (active or negative):
            continue
        pre = prediction["predicted_values"]["claim-"+key]
        check_numeric_identity(q, pre, row, event, scope, reads)
        if (q["action"] != event["action"] or row["independent"] is not True
                or row["observable"] is not False or row["status"] != "unknown"
                or row["applicability"] != ("applicable" if active else "inapplicable")
                or row["agreement"] != "unknown" or row["joint_status"] != "unresolved"
                or any(row[k] is not None for k in ("actual", "raw_value", "raw_effect"))):
            raise ValueError("Unobserved local pigment asserted a measured value")
        verified[key] = "unknown"
    return verified
