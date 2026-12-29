"""Public pre-action records and raw replies only. No state from hidden game objects."""
from collections import Counter

import numpy as np

from scripts.v14_public_prefix import receipt_boundary
from scripts.v21_scoped_claims import final_programs
from scripts.v22_commitment import comparison_ticket
from scripts.v22_foundation import contact_effects, observe_foundation
from scripts.v22_health import checked_changes, forecast_metrics, identity, observe, require
from scripts.v22_object_history import classify_law, sufficient_readings
from scripts.v22_operational import action, legal


def endpoint(forecast, before):
    values = [item[1:] for item in forecast["edits"] if item[0] == 0]
    return checked_changes(values, before)


def layers(ticket, before):
    """Invert only signed deltas, in reverse composition order. Never inspect a reply here."""
    final = endpoint(ticket["forecast"], before)
    generation = ticket["generation"]
    transfer = checked_changes((ticket["transport"] or {}).get("extra", ()), before)
    require(transfer <= final, "unbound transfer")
    registered = final-transfer
    output = {change[:2]: change for change in registered}
    changed = set()
    for column, row, earlier, later in (ticket["registration"] or {}).get("changes", ()):
        key = (column, row)
        require(0 <= row < before.shape[0] and 0 <= column < before.shape[1] and key not in changed,
                "unbound registration")
        old = int(before[row, column])
        current = output.pop(key, None)
        require((current[-1] if current else old) == later and earlier != later and 0 <= earlier <= 255,
                "registration not reversible")
        if earlier != old:
            output[key] = (column, row, old, earlier)
        changed.add(key)
    members = set(output.values())
    overlay = generation.get("operational") or {}
    extra = checked_changes(overlay.get("extra", ()), before)
    require(extra <= members, "unbound group additions")
    generated = members-extra
    proposed = endpoint({"edits": generation["proposed"]}, before)
    removed = endpoint({"edits": generation["removed"]}, before)
    require(proposed <= generated and not removed & generated, "unbound generation")
    local = checked_changes(list((generated-proposed) | removed), before)
    outputs = dict(local=local, generated=generated, members=members, registered=registered, final=final)
    pairs = [("local", "generated"), ("generated", "members"), ("members", "registered"),
             ("registered", "final"), ("local", "final")]
    other = comparison_ticket(ticket)
    if other is not None:
        outputs["without_members"] = endpoint(other["forecast"], before)
        pairs.append(("without_members", "final"))
    return outputs, pairs


def boundary(event, prior, current, ticket):
    status = receipt_boundary(event, prior, current)
    if status != "continuous":
        return status
    if event["action"]["id"] == 7:
        return "isolated"
    if current["state"] != "NOT_FINISHED":
        return "terminal"
    if any(np.shape(frame) != np.shape(prior["frame"][-1]) for frame in current["frame"]):
        return "frame_domain_changed"
    return "continuous" if ticket else "isolated_probe"


def law_for(claim, report, command, previous):
    offer = report["offers"][claim["slot"]-1]
    require(offer["supplier"] == claim["supplier"] and offer["admitted"]
            and offer["command"] == command and offer["target"] == identity(claim["targets"]),
            "role not admitted or changed")
    program = report["programs"][offer["program"]-1]
    use = dict(readings=program["axes"], members=program["pattern"], alternatives=program["alternatives"],
               origin=offer["origin"], goals=claim["targets"], action=command)
    if "axis_agreement" in program:
        use["axis_agreement"] = program["axis_agreement"]
    if any("generated" in axes for axes in sufficient_readings(use)):
        reader = program["reader"]
        codes = [item["code"] for item in reader["policies"]]
        if reader.get("agreement") == 1:
            use["reader_codes"] = codes
        else:
            use["reader_code"] = codes[0]
    return classify_law(use, previous), offer, program


def assess_claims(report, proof, command, previous, before, after, truth, exact, laws, step):
    """Keep supplier payments, deduplicated role observations and paid commands distinct."""
    counts, signals, results = Counter(), {}, []
    repeated, control, unique = [], [], {}
    for claim in proof.get("claims", ()):
        targets = checked_changes(claim["targets"], before, holds=True)
        require(targets and claim["command"] == command, "foreign claim")
        hit = all(after[row, column] == new for column, row, _, new in targets)
        primary = claim["supplier"] == proof["primary"]
        changed = bool(primary and proof["changed_by_supplier"])
        row = dict(supplier=claim["supplier"], kind=claim["kind"], hit=hit, primary=primary,
                   changed=changed, targets=len(targets), question=claim["question"])
        results.append(row)
        if claim["kind"] == "adjacent" or changed:
            control.append(hit)
        if claim["kind"] != "operational":
            continue
        key, offer, program = law_for(claim, report, command, previous)
        held = all(after[row, column] == old for column, row, old, _ in targets)
        sites = {target[:2] for target in targets}
        row.update(law=key, origin=offer["origin"], basis=offer["basis"], program=program["version"],
                   all_held=held, actual_outside=sum(item[:2] not in sites for item in truth))
        counts.update(object_compared=1, object_hits=int(hit), object_all_held=int(not hit and held),
                      object_changed=int(changed), object_changed_hits=int(changed and hit))
        if offer["basis"] == "translated":
            counts.update(translated_compared=1, translated_hits=int(hit))
        binding = key, tuple(offer["origin"])
        require(binding not in unique or unique[binding]["hit"] == hit, "contradictory aliases")
        unique[binding] = row
    # Two aliases, or two origins in a single payment, cannot create a later use.
    for binding, row in unique.items():
        prior = laws.get(binding)
        if prior:
            row.update(previous_step=prior["step"], previous_hit=prior["hit"])
            repeated.append(row["hit"])
            counts.update(repeat_compared=1, repeat_hits=int(row["hit"]))
            if prior["hit"]:
                counts.update(stable_compared=1, stable_hits=int(row["hit"]))
            else:
                counts.update(retest_compared=1, retest_hits=int(row["hit"]))
        laws[binding] = dict(step=step, hit=row["hit"])
    counts["unique_groups"] = len(unique)
    if unique:
        signals["groups"] = all(group["hit"] for group in unique.values())
    if repeated:
        signals["repeat_group"] = all(repeated)
    if control:
        hit = all(control)
        signals.update(control=hit, control_and_frame=hit and exact)
        counts.update(control_compared=1, control_hits=int(hit), control_full=int(hit and exact),
                      control_frame_compared=1, local_hit_frame_missed=int(hit and not exact))
    return counts, signals, results


def growth(decision, report, applications):
    """Measured work and active sizes use different units. Missing producers stay unknown."""
    programs = report.get("programs", ())
    counts, census = report.get("counts") or {}, report.get("census") or {}
    offers = report.get("offers", ())
    domain = report.get("domain")
    inventory = decision.get("capacity_reading")
    if inventory is not None:
        require(inventory["version"] == 1 and inventory["before"] == decision["before_ref"]
                and inventory["command"] == list(action(decision["action"])), "wrong capacity scope")
    axes = {name for program in programs for family in sufficient_readings(program, "axes") for name in family}
    bindings = decision.get("quotient_bindings", ())
    use = decision.get("scoped_uses") or {}
    menu = (decision.get("effect_invention") or {}).get("menu")
    return dict(
        evidence=dict(support_events=len(report["events"]) if report else None, response=census or None,
                      references=len((decision.get("adjacent_effect") or {}).get("reads", ()))),
        dimensions=dict(axes=sorted(axes) if report else None, distinct_programs=len(
            {program["version"] for program in programs}) if report else None,
            unresolved=sum(program["unresolved"] for program in programs) if report else None,
            conflicts=sum(len(program["conflicts"]) for program in programs) if report else None),
        hierarchy=dict(quotient_bindings=len(bindings) if applications is not None else None,
                       active_definitions=sum(len(group["active"]) for group in bindings)
                       if applications is not None else None),
        composition=dict(offers=len(offers) if report else None, accepted=sum(item["admitted"] for item in offers)
                         if report else None, click_capacity=report.get("capacity") if domain else None,
                         dropped_clicks=len(domain["dropped"]) if domain else None, work=counts or None,
                         constructed=len(use["constructed"]) if "constructed" in use else None,
                         services=len(use["services"]) if "services" in use else None),
        operators=dict(applications=len(applications) if applications is not None else None,
                       replaced=sum(item["role"] == "replaced" for item in applications)
                       if applications is not None else None),
        methods=dict(phase_calls=len(menu["calls"]) if menu is not None else None,
                     binding_review=decision.get("binding_method") is not None,
                     joint_review=decision.get("joint_role_method") is not None),
        before_action=inventory)


def score_programs(decision, applications, before, after, truth):
    """Score distinct issued endpoint and member slots. Phase verdicts require the paid check."""
    counts, slots = Counter(), {}
    for item in applications or ():
        counts["applications"] += 1
        if item["role"] == "replaced":
            counts["replaced"] += 1
            continue
        if item["role"] == "settlement":
            counts["capability_pending"] += 1
            continue
        if item["reader"] == "phase":
            counts["phase_pending"] += 1
            continue
        slot = item["slot"]
        if slot in slots:
            slots[slot]["definitions"].append(item["definition"])
            continue
        targets = decision["quotient_bindings"][slot-1]["targets"]
        wanted = checked_changes(targets, before, holds=True)
        hit = truth == wanted if item["reader"] == "endpoint" else all(
            after[row, column] == target for column, row, _, target in wanted)
        slots[slot] = dict(slot=slot, reader=item["reader"], hit=hit, definitions=[item["definition"]],
                           question=item["question"])
        counts.update(program_compared=1, program_hits=int(hit))
    return counts, list(slots.values())


def revisit_programs(programs, previous, counts, signals, step):
    # One vote per bound set of definitions and question, never per alias.
    groups = {}
    for slot in programs:
        key = identity([slot["question"], sorted(set(slot["definitions"]))])
        groups.setdefault(key, []).append(slot)
    for key, group in groups.items():
        hit = all(row["hit"] for row in group)
        if key in previous:
            old = previous[key]
            for slot in group:
                slot.update(previous_step=old["step"], previous_hit=old["hit"])
            counts.update(use_again=1, use_again_hits=int(hit))
            if not old["hit"]:
                counts.update(use_retry=1, use_retry_hits=int(hit))
        previous[key] = dict(step=step, hit=hit)
    for name in ("use_again", "use_retry"):
        if counts[name]:
            signals[name] = counts[name] == counts[name+"_hits"]


def menu_reading(record, menu, cmd, counts, by_action):
    if not record:
        counts["menu_missing"] = 1
        for number in menu:
            by_action[number]["unreported"] += 1
        return
    actions = record["actions"]
    require(record["command"] == cmd and sorted(item["id"] for item in actions) == sorted(menu),
            "opportunities not bound to menu")
    counts["menu_reported"] = 1
    for item in actions:
        legal, proposed, ready = item["legal"], item["offered"], item["ready"]
        selected = item["id"] == cmd[0]
        require(0 <= ready <= proposed <= legal and item["selected"] == int(selected), "impossible menu")
        by_action[item["id"]].update(legal=legal, offered=proposed, ready=ready,
                                     no_offer=int(not proposed), ready_unused=int(ready > 0 and not selected))
        counts.update(parameter_legal=legal, parameter_offered=proposed, parameter_ready=ready)


def assess_plan(control, command, after, counts, signals):
    """Separate the current prefix obligation from a goal due only at the final step."""
    if not control or control["status"] != "offered":
        return None
    counts["plan_offered"] = 1
    if not control["adopted"]:
        return None
    counts["plan_adopted"] = 1
    now = control.get("current")
    if not now:
        counts["measurement_only"] = 1
        return None
    require(now["command"] == command == control["issued"] and now["step"] == control["step"]
            and 1 <= now["step"] <= now["length"] and list(after.shape) == now["extent"],
            "wrong plan audience")
    expected = np.asarray(now["expected"]).reshape(after.shape, order="F")
    failed = 0
    complete = True
    for members, value in zip(now["members"], now["values"], strict=True):
        require(members and all(expected[y, x] == value for x, y in members), "inconsistent member")
        actual = [int(after[y, x]) for x, y in members]
        failed += sum(item != value for item in actual)
        complete &= len(set(actual)) == 1
    question = now["question"]
    roles = question.get("components", [question])
    observed = [[i for i, (x, y) in enumerate(now["sites"], 1) if after[y, x] == role["color"]]
                for role in roles]
    assigned = all(len(indices) == len(role["start"]) for indices, role in zip(observed, roles, strict=True))
    positions = [i for group in observed for i in group]
    refs = all(after[y, x] == ref.get("color", role["color"]) for role in roles
               for ref in role["refs"] for x, y in ref["pixels"])
    projected = assigned and positions == now["positions"]
    goal = complete and refs and assigned and positions == question["targets"]
    screen = int(np.count_nonzero(after != expected))
    covered = now["side"] != "unknown"
    counts.update(prefix_compared=1, prefix_intact=int(complete), prefix_members=int(not failed),
                  prefix_valid=int(not failed and projected and refs), prefix_known=int(covered),
                  prefix_exact=int(covered and not screen), prefix_reached=int(goal))
    signals.update(prefix_intact=complete, prefix_valid=not failed and projected and refs)
    if covered:
        signals["prefix_exact"] = not screen
    if now["step"] == now["length"]:
        counts.update(planned_end=1, goal_reached=int(goal))
        signals["goal_due"] = goal
    return dict(id=control["id"], step=now["step"], length=now["length"], missed=failed,
                complete=complete, references=refs, projected=projected, goal=goal, screen=screen,
                covered=covered, outside=screen-failed)


def process_result(ticket, command, event, phases, counts, signals, details):
    """Compare a frozen question to all public changes, including the order of returns."""
    proposal = ticket.get("coverage")
    if proposal:
        selected = proposal["alternative"] == command
        require(proposal["issued"] is selected and 1 < proposal["index"] <= len(ticket["route"]["commands"]) and
                ticket["route"]["commands"][proposal["index"]-1] == proposal["alternative"] and
                set(proposal["sources"]) <= set(ticket["reads"]), "unbound coverage proposal")
        counts.update(coverage_offered=1, coverage_dispatched=int(selected))
        details["coverage"] = dict(index=proposal["index"], alternative=proposal["alternative"],
                                   issued=selected, sources=proposal["sources"])
    test = ticket.get("information")
    order = ticket["generation"]["ordered"]
    used = order["status"] == "process"
    require(used == bool(test and test["applied"]), "unsigned process use")
    if not test:
        return
    mode, support, expected = test["mode"], test["support"], test["expected"]
    sources = test["sources"]
    require(mode in ("unseen", "ambiguous", "candidate", "repeated")
            and len(set(sources)) == len(sources) > 0 and event not in sources
            and set(sources) <= set(ticket["reads"]) and len(set(support)) == len(support)
            and set(support) <= set(sources) and bool(support) == (mode != "unseen")
            and (expected is not None) == (mode in ("candidate", "repeated")), "invalid process evidence")
    counts.update(process_questions=1, process_supported=int(expected is not None))
    details["process"] = row = dict(mode=mode, mask=test["mask"], key=test["current"],
                                    support=support, separate=test["separate"], applied=used)
    if expected is None:
        require(not used, "unresolved process applied")
        return
    actual = identity([sorted(phase) for phase in phases])
    matched = actual == expected
    row.update(actual=actual, expected=expected, hit=matched)
    if test["separate"]:
        counts.update(process_retested=1, process_confirmed=int(matched))
        signals["process_retest"] = matched
    if used:
        require(mode == "repeated" and len(support) >= 2 and order["sources"] == support
                and expected == identity([sorted(window) for window in order["windows"]]),
                "different ordered program at commitment")
        counts.update(process_used=1, process_hits=int(matched))
        signals["process_reuse"] = matched


def order_result(generation, phases, counts, signals, details):
    order = generation["ordered"]
    windows = order["windows"]
    counts["ordered_available"] = 1
    details["order"] = dict(status=order["status"], received=len(phases), predicted=len(windows))
    if windows:
        expected = [set(map(tuple, window)) for window in windows]
        first = next((index for index, pair in enumerate(zip(expected, phases), 1) if pair[0] != pair[1]), None)
        if first is None and len(expected) != len(phases):
            first = min(len(expected), len(phases))+1
        details["order"]["first_error"] = first
        counts.update(ordered_known=1, ordered_exact=int(first is None))
        signals["ordered"] = first is None


def read_step(event, decision, prior, data, previous, laws, step):
    cmd = list(action(event["action"]))
    before = np.asarray(prior["frame"][-1], dtype=np.uint8)
    require(legal(cmd, before, prior["available_actions"]) and event["action"] == decision["action"]
            and decision["before_ref"] == event["before_ref"], "receipt identity")
    ticket = decision.get("adjacent_effect")
    require(ticket is not None or cmd[0] == 7 or decision.get("isolated_probe") is not None,
            "missing issued forecast")
    if ticket:
        require(ticket["before"] == event["before_ref"] and ticket["forecast"]["command"] == cmd,
                "foreign forecast")
    status = boundary(event, prior, data, ticket)
    report = decision.get("operational_domain") or {}
    proof = (ticket or {}).get("operational") or {}
    claims = proof.get("claims", ())
    applications = (decision.get("scoped_uses") or {}).get("applications")
    if applications is not None:
        require(applications == final_programs(decision), "application changed after dispatch")
    progress = data["levels_completed"] > prior["levels_completed"]
    choice = (decision.get("task_arbitration") or {}).get("choice", {})
    counts = Counter(progress=int(progress), wins=int(data["state"] == "WIN"), sealed=int(ticket is not None))
    counts.update(offers=len(report.get("offers", ())), admitted=sum(r["admitted"] for r in report.get("offers", ())),
                  object_issued=sum(c["kind"] == "operational" for c in claims),
                  pending_questions=len(decision.get("pending_before", ())))
    details = dict(before=event["before_ref"], decision=event["dispatch"]["decision_sha256"],
                   command=event["command_ref"], level=prior["levels_completed"], next_level=data["levels_completed"],
                   source=choice.get("source"), question=choice.get("question"), reason=choice.get("reason"),
                   decision_seconds=decision.get("decision_seconds"), timing=decision.get("timing_seconds"),
                   capacity=growth(decision, report, applications), attempts=len(proof.get("attempts", ())),
                   selected_action=cmd, menu=prior["available_actions"], opportunities=decision.get("action_opportunities"))
    paid = any(c["kind"] == "adjacent" or c["supplier"] == proof["primary"] and proof["changed_by_supplier"]
               for c in claims)
    counts.update(control_issued=int(paid), control_progress=int(paid and progress))
    for proof_row in (report.get("joint") or {}).get("proofs", []):
        counts.update(joint_questions=1, joint_supported=int(bool(proof_row["selected"])),
                      joint_conflicts=int(bool(proof_row["core"])))
    signals = {}
    if status != "continuous":
        # The first frame at promotion may still be the previous board. Never train across it.
        if status == "level_boundary" and ticket and np.shape(data["frame"][0]) == before.shape:
            details["promotion_prefix"] = assess_plan(ticket.get("control"), cmd, np.asarray(data["frame"][0]),
                                                       Counter(), {})
            if details["promotion_prefix"]:
                counts["plan_promotions"] = 1
        counts["object_unknown"] = counts["object_issued"]
        return status, counts, signals, details
    outputs, pairs = layers(ticket, before)
    frames = [np.asarray(frame, dtype=np.uint8) for frame in data["frame"]]
    truth, phases, restored = observe(before, frames)
    metrics, signals, scored = forecast_metrics(outputs, truth, final="final", pairs=pairs)
    # A later correction must not conceal an intermediate regression.
    for left, right in pairs:
        if right != "final" and truth and outputs[left] == truth:
            signals[left+"_to_"+right+"_preserved_"+scored["kind"]] = outputs[right] == truth
    counts.update(metrics)
    details.update(scored)
    exact = truth == outputs["final"]
    for baseline in ("local", "without_members"):
        if truth and outputs.get(baseline) == truth:
            counts["exact_"+baseline] = 1
            counts["retained_"+baseline] = int(exact)
    counts.update(phase_edits=sum(map(len, phases)), restored=restored,
                  transient_only=int(bool(restored) and not truth), static=int(not any(phases)))
    if ticket["forecast"]["expects_empty"]:
        counts.update(hold_promised=1, hold_correct=int(not truth))
        signals["hold"] = not truth
    elif not outputs["final"]:
        counts["abstained"] = 1
    order_result(ticket["generation"], phases, counts, signals, details)
    process_result(ticket, cmd, event["event_id"], phases, counts, signals, details)
    details["prefix"] = assess_plan(ticket.get("control"), cmd, frames[-1], counts, signals)
    supported_previous = previous if event["before_ref"] in report.get("events", ()) else 0
    measured, checks, details["claims"] = assess_claims(report, proof, cmd, supported_previous, before,
                                                       frames[-1], truth, exact, laws, step)
    counts.update(measured)
    signals.update(checks)
    details["foundation"] = observe_foundation(ticket, before, frames[-1], phases, truth, outputs,
                                                claims, counts, signals)
    contacts = contact_effects(report, cmd, before, frames[-1], counts, signals)
    if contacts is not None:
        details["foundation"]["contact"] = contacts
    if measured["stable_compared"]:
        signals["stable_group"] = measured["stable_compared"] == measured["stable_hits"]
    if measured["retest_compared"]:
        signals["retry_group"] = measured["retest_compared"] == measured["retest_hits"]
    if measured["translated_compared"]:
        signals["translated"] = measured["translated_compared"] == measured["translated_hits"]
    if cmd[0] == 6:
        for name in ("multi", "multi_exact", "control_hits", "control_compared"):
            counts["click_"+name] = counts[("final_" if name.startswith("multi") else "")+name]
    programs, details["programs"] = score_programs(decision, applications, before, frames[-1], truth)
    counts.update(programs)
    if programs["program_compared"]:
        signals["program"] = programs["program_compared"] == programs["program_hits"]
    return status, counts, signals, details
