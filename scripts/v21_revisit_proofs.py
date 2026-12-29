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


def _program_port_offer(task, question, action):
    """Return the issued plan, which may share the primary experiment's command."""
    from tests.bench.check_real_public import planning_service

    choice = task["choice"]
    if choice["question"] == question and "goal_ticket_question" not in task:
        return choice  # Prior to separate goal tickets only a primary offer could be proved.
    primary = choice["question"]
    candidates = task.get("candidates", ())
    plans = [p for p in candidates if p["question"] == question]
    leaders = [p for p in candidates if p["question"] == primary]
    served = task["served"]
    if (task.get("goal_ticket_question") != question or len(plans) != 1 or leaders != [choice]
            or choice["action"] != action or plans[0]["action"] != action
            or choice.get("ready") is not True or plans[0].get("ready") is not True
            or served.count(question) != 1 or served.count(primary) != 1):
        raise ValueError("Missing or ambiguous program observation ticket")
    plan = plans[0]
    service = plan.get("planning_service") or {}
    ranked = set(task.get("ranking_ready", ()))
    if (question not in ranked or not ranked <= set(task["ready"])
            or set(service) != {"linked", "binding"} or service["linked"] is not False
            or service["binding"] is not False):
        raise ValueError("Unqualified program observation ticket")
    group = [p for p in candidates if p["action"] == action and p.get("ready") is True]
    expected = planning_service(group, choice, ranked)
    awarded = {p["question"] for p in group if "planning_service" in p} & set(served)
    if question not in expected or expected != awarded:
        raise ValueError("Incompatible program observation service")
    return plan


def pending_program_port(contract, decision, check, prediction, event, receipt, decision_at, check_at):
    """Rebuild an experiment caused by competing predicates, without awarding a role.

    The program asked for information about its next input. A disagreement
    is sufficient to ask. A confirmed click without a command-role query
    cannot identify that input, even if its other predictions were measured.
    """
    from scripts.v14_public_validation import semantic_digest
    from scripts.v18_revision_readings import query_disagreement

    task = decision["task_arbitration"]
    note = decision.get("policy") or {}
    question, action = contract["question"], event["action"]
    if (note.get("operation") != "observe_program_binding"
            or note.get("observes_selection") is not False or "command_role_query" in note
            or contract.get("program_binding") or contract.get("queries") or contract.get("model") is not None):
        return None
    status = check.get("policy") or {}
    observation = status.get("observation_receipt")
    goal = semantic_digest([note["program"], note["origin"], note["step"], "required_port_binding"])
    subject = [goal, note["operation"], [action["id"], action.get("x", -1), action.get("y", -1)]]
    offer = _program_port_offer(task, question, action)
    if (note.get("status") != "experimental" or note["goal"] != dict(definition=goal, relation="required_program_binding")
            or contract["source"] != "public_goal" or contract["subject"] != subject
            or contract["reason"] != note["operation"] or contract["action"] != action
            or contract["before_ref"] != event["before_ref"] or decision["before_ref"] != event["before_ref"]
            or decision["action"] != action or event["completion"] != "confirmed" or check["event_ref"] != event["event_id"]
            or question != semantic_digest(["public_goal", subject]) or question not in task["served"]
            or offer.get("control") is not False or offer.get("contrast") is not True
            or any(offer.get(k) != contract[k] for k in ("source", "subject", "reason", "action"))
            or offer.get("program_binding_scope") is not None or question in task.get("program_binding_questions", ())
            or any(r["question"] == question for r in check.get("program_binding_observations", ()))
            or prediction["predicted_values"].get("question-"+question) != contract
            or observation is None or status != dict(note, observation_receipt=observation)
            or any(k in note for k in ("command_role_receipt", "public_goal_feedback", "observation_receipt"))):
        raise ValueError("Retargeted pending program port")
    reads = set(note["event_reads"])
    if (len(reads) != len(note["event_reads"]) or not reads <= set(prediction["event_reads"])
            or any(receipt(ref)[0]["event_id"] != ref or receipt(ref)[0]["sequence"] >= event["sequence"] for ref in reads)):
        raise ValueError("Unfrozen or future program source")
    starts = [ref for ref in reads if semantic_digest([note["publication"], note["program"], ref]) == note["origin"]]
    if len(starts) != 1 or type(note["step"]) is not int or note["step"] <= 1:
        raise ValueError("Unbound program observation")
    start, = starts
    index = 1
    for ref in sorted(reads):
        if ref < start:
            continue
        prior = decision_at(ref)
        issued = prior.get("program")
        if not issued or issued.get("definition") != note["program"] or issued.get("publication") != note["publication"]:
            continue
        source = receipt(ref)[0]
        settled = check_at(ref)
        result = settled.get("program") or {}
        # The ordinary action is the alternative. A program can be served
        # jointly with a different primary experiment on the issued action.
        service = issued["service_question"]
        matches = {r["question"] for r in prior["question_contracts"] if r["source"] == "program"
                   and r["subject"] and r["subject"][0] == service and r["action"] == source["action"]
                   and r["before_ref"] == source["before_ref"] and r["question"] in prior["task_arbitration"]["served"]}
        paid = [r for r in settled["question_settlement"]["questions"] if r["question"] in matches
                and r["source"] == "program" and r["event"] == ref and r["before_ref"] == source["before_ref"]
                and r["action"] == source["action"] and r["attempted"] is True and r["status"] == "resolved"]
        if (source["completion"] != "confirmed" or source["action"] != prior["action"] or len(paid) != 1
                or service[:2] != [note["publication"], note["program"]] or service[3] != index
                or index == 1 and ref != start or issued["index"] != index or note["step"] > issued["length"]
                or not set(issued["training_events"]) <= reads or settled["event_ref"] != ref
                or result.get("feedback") != "advance" or any(result.get(k) != v for k, v in issued.items())):
            raise ValueError("Missing confirmed predecessor of program observation")
        index += 1
        if index == note["step"]:
            break
    if index != note["step"]:
        raise ValueError("Missing program step before binding request")
    definitions = set(note["definitions"])
    claims = [q for q in decision["effect_declarations"] if q["definition"] in definitions]
    if (note["definitions"] != sorted({q["definition"] for q in claims})
            or any(q["action"] != action or q["before_ref"] != event["before_ref"] or not set(q["reads"]) <= reads
                   for q in claims)):
        raise ValueError("Foreign program observation declaration")
    if not query_disagreement(dict(q, definition=(q["definition"], q["context"])) for q in claims)["separation"]:
        raise ValueError("No competing definitions in program observation")
    judgments = [r for r in check["effect_query_checks"] if r["definition"] in definitions]
    if (len(claims) != len(judgments)
            or any(r["event"] != event["event_id"] or any(q[k] != r[k] for k in (
                "query_ref", "definition", "definition_version", "context", "qualification", "semantic_digest", "channel"))
                for q, r in zip(claims, judgments, strict=True))
            or observation != dict(event=event["event_id"], action=action, judgments=judgments, selections=[])):
        raise ValueError("Changed audience of program observation")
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


def ranked_revisit(offer, last, prior, readers, digest):
    """Replay a protected click even when the selected task was unrelated."""
    from scripts.v18_scalar_work import action_key, require
    from tests.bench.check_effect_confirmation import changed

    receipt, decision_at, check_at = readers
    origin, question, mode = offer["subject"]
    action = offer["action"]
    require(mode == "revisit" and origin != last and question is not None
            and offer["source"] == "repeat_confirmation" and offer["reason"] == "confirm_changed_action"
            and offer["control"] is False and offer["contrast"] is True and set(action) == {"id", "x", "y"}
            and action["id"] == 6 and legal(action, prior)
            and offer["question"] == digest(["repeat_confirmation", offer["subject"]]),
            "Invalid scalar revisit candidate")
    # Follow only confirmed predecessors. A RESET has a response but does
    # not have an action check. Never ask for its nonexistent scalar proof.
    ref = last
    chain, seen = [], set()
    while True:
        require(ref and ref not in seen, "Revisit origin outside this prefix")
        seen.add(ref)
        row, response = receipt(ref)
        require(row["event_id"] == ref and row["completion"] == "confirmed", "Unconfirmed revisit input")
        chain.append((row, response))
        if ref == origin:
            break
        ref = row.get("before_ref")
    chain.reverse()
    first = chain[0][0]
    initial, start = receipt(first["before_ref"])
    require(initial["event_id"] == first["before_ref"] and first["before_ref"] not in seen
            and initial["completion"] == "confirmed", "Unconfirmed scalar revisit predecessor")
    context = _context(start, digest)
    require(prior == chain[-1][1] and context == _context(prior, digest) and not boundary(start, prior)
            and start["state"] == prior["state"] == "NOT_FINISHED", "Revisit changed the public input")
    before, sequence, values = start, [], []
    open_question = None
    separated = False
    for i, (event, after) in enumerate(chain):
        ref = event["event_id"]
        cmd = event["action"]
        if cmd["id"] == 0:
            require(i > 0 and _restart(before, cmd, after), "Unbound reset inside scalar revisit")
            separated = True
            before = after
            continue
        require(before["state"] == "NOT_FINISHED" and legal(cmd, before)
                and (not boundary(before, after) or _failed_in_same_domain(before, after)),
                "Scalar revisit escaped its observation domain")
        if not separated:
            issued = decision_at(ref)
            plan = issued.get("repeat_confirmation") or {}
            require(issued["action"] == cmd and issued["before_ref"] == event["before_ref"],
                    "Stale scalar revisit dispatch")
            if i == 0:
                require(not plan and cmd == action and (changed(start, after) or
                        (issued.get("effect_comparison") or {}).get("stage") == "one_condition"),
                        "Unsupported scalar revisit origin")
                trigger = "public_change" if changed(start, after) else "controlled_absence"
                window = dispatch_confirmation_window(issued, start, after)
            elif plan.get("mode") == "sequential" and plan.get("origin") == origin:
                require(plan["ordinal"] == i and plan["group"] == origin and plan["question"] == open_question
                        and cmd == plan["action"] == action and plan["before_ref"] == event["before_ref"],
                        "Changed sequential visit before interruption")
            else:
                pending = [r for r in issued["task_arbitration"]["candidates"] if r["source"] == "repeat_confirmation"]
                subject = [origin, open_question, "sequential"]
                require(not plan and len(pending) == 1 and pending[0]["subject"] == subject
                        and pending[0]["action"] == action and pending[0]["question"] ==
                        digest(["repeat_confirmation", subject]), "No interruption of the original confirmation")
                separated = True
        if not separated:
            group = check_at(ref).get("repeat_confirmation") or {}
            interrupted = after["state"] == "GAME_OVER" or not legal(action, after)
            reason = ("public_game_over" if after["state"] == "GAME_OVER" else "action_unavailable") if interrupted else None
            require(group.get("schema_version") == 2 and group["group"] == group["origin"] == origin
                    and group["trigger"] == trigger and group["evidence_unit"] == "one_sequential_confirmation_group"
                    and group["effect_stability"] == "not_inferred" and not group.get("followups")
                    and group["status"] == ("interrupted" if interrupted else "pending")
                    and group.get("reason") == reason and group.get("blocked_command") is None
                    and group["action"] == cmd and group["last_event"] == ref
                    and group["before_ref"] == first["before_ref"] and group["confirmed_repeats"] == i
                    and group["receipts"] == [e["event_id"] for e, _ in chain[1:i+1]]
                    and group["remaining"] == 1
                    and len(group["observations"]) == i+1 and not group.get("history_test"),
                    "Unverified scalar revisit group")
            item = _observation(group["observations"][i], event, before, after, window, digest)
            sequence.append(item)
            open_question = next_question(sequence)
            require(open_question and group["question"] == open_question, "Resolved sequential revisit")
            require(group.get("revisit") == (open_question if interrupted else None), "Stale revisit status")
            if interrupted:
                separated = True
            if item[0] == context and item[1] is not None:
                values.append(item[1])
        elif open_question and cmd == action and _context(before, digest) == context:
            value = projected_response(before, after, window)
            value = value if window == "public_result" else value["pattern"]
            if value is not None:
                values.append(value)
                open_question = None if all(v == values[0] for v in values) else "distinguish_history_response"
        before = after
    require(separated and open_question == question, "Missing or already settled scalar revisit")
    if chain[-1][0]["action"]["id"]:
        latest = check_at(last).get("repeat_confirmation") or {}
        require(latest.get("status") != "pending", "A sequential confirmation precedes a revisit")
    return action_key(action)
