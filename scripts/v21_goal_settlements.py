"""Recompute pending public goals from the selected ticket, components and paid responses.

Only checked services and the separately reconstructed follow-up enter this module.
No stored scoped verdict is an input.
"""
from scripts.v14_effect_alternatives import outside_confirmation_sources, source_group
from scripts.v21_scoped_claims import digest


def service_scope(reader, target):
    return digest(["control-service", reader, target])


def _primary(decision, check, controls):
    rows = [c["control_use"] for c in decision["question_contracts"]
            if c.get("control_use", {}).get("participation") == "dispatch"]
    if not rows:
        return None
    use, = rows
    reader = use["question"]
    component, = [r for r in check["control_components"] if r["question"] == reader]
    answer = controls[reader]["receipt"]
    if (component["scope"] != use["scope"] or answer["grant"] != use["grant"]
            or component["participation"] != "dispatch" or answer["participation"] != "dispatch"
            or decision["task_arbitration"]["choice"]["question"] != reader):
        raise ValueError("Changed original primary service")
    return use, component, answer


def _issue(step, decision, check, event, root, groups, outcomes, facts):
    plan = (decision.get("policy") or {}).get("goal_plan")
    if not step:
        if plan:
            raise ValueError("Plan without a primary reader")
        return None
    use, component, answer = step
    reader = use["question"]
    grant = use["grant"]
    ref = event["event_id"]
    group = source_group(groups, ref)
    if (component["event"] != ref or component["group"] != group or answer["event"] != ref
            or use["before_ref"] != event["before_ref"] or use["definition"]["action"] != event["action"]):
        raise ValueError("Paid service is outside the frozen prefix")
    valid = (component["binding"] in ("not_required", "supported", "located")
             and component["joint"] in ("supported", "not_required")
             and not answer["scope_conflict"] and answer["source_outside"] and bool(answer["proof_paths"]))
    if grant:
        proof = digest([grant["id"], root, reader])
        scope = service_scope(reader, use["scope"])
        outcome = outcomes[reader, "control"]
        if outcome == "immediate_target_supported":
            outcome = "supported" if valid else "unread"
        facts.append(dict(id="scoped-fact/" + digest([ref, digest([proof, scope])]),
                          event=ref, sequence=event["sequence"], scope=scope, proof=proof,
                          question=reader, purpose="control", reader=reader, group=group, eligible=valid,
                          outcome=outcome))
    if bool(plan) != bool(component.get("request")):
        raise ValueError("Mismatch between the original plan and successor declaration")
    if not plan:
        return None
    policy = decision["policy"]
    target = use["definition"]["target"]
    if (use["definition"]["owner"] != "public_goal" or policy["goal"]["definition"] != target["goal"]
            or policy["goal"]["goal_action"] != target["goal_action"]):
        raise ValueError("Goal producer did not address the frozen purpose")
    purpose = "control" if grant else "control_validation"
    key = digest([root, plan["root_command"], reader, use["scope"], target["goal"], purpose])
    link = dict(event=ref, root_command=plan["root_command"], state=policy["projected_state"],
                goal=target["goal"], scope=use["scope"], status=answer["status"], feedback=check["policy"]["feedback"],
                next_action=component["continuation"])
    sources = {ref} | {v for path in answer["proof_paths"] for v in path["sources"]}
    if grant:
        sources.add(grant["event"])
    edges = sorted(f["id"] for f in facts if f["reader"] == reader and f["purpose"] == "control"
                   and f["outcome"] == "awaiting_successor")
    status = component["continuation_status"]
    if decision.get("scoped_use_version", 0) >= 4 and status == "pending" and component["progress"] != "unchanged":
        status = "boundary"
    return dict(id=key, root=root, reader=reader, purpose=purpose, link=link, goal_action=target["goal_action"],
                group=group, grant=grant and grant["id"], command=event["command_ref"],
                status=status, valid=valid, sources=sorted(sources), edges=edges)


def _result(request, paid, step, following):
    if paid["disposition"] != "issued":
        return paid["disposition"]
    link = request["link"]
    if (link["status"] != "supported" or link["feedback"] not in ("achieved", "supported")
            or paid["action"] != link["next_action"] or request["status"] != "pending"
            or not paid["offer"] or paid["question"] != paid["offer"]["question"]
            or not paid["offer"]["ready"] or not paid["offer"]["voting"]):
        raise ValueError("Claimed payment without a selected continuation")
    if not step or step[0]["question"] != paid["question"]:
        return "unread"
    use, component, answer = step
    endpoint = link["feedback"] == "achieved"
    definition = use["definition"]
    target = definition["target"]
    operation = "apply_public_goal_producer" if endpoint else "regress_public_goal"
    if (definition["owner"] != "public_goal" or target["goal"] != link["goal"]
            or target["goal_action"] != request["goal_action"] or target["operation"] != operation
            or paid["progress"] != component["progress"]):
        raise ValueError("Goal or its protection changed during payment")
    if endpoint:
        if following or paid["action"] != request["goal_action"]:
            raise ValueError("Unexpected terminal command")
        if paid["progress"] == "unread":
            return "unread"
        if (answer["result"]["advanced"] is not (paid["progress"] == "advanced")
                or answer["status"] == "supported" and paid["progress"] != "advanced"):
            raise ValueError("Goal outcome disagrees with the measured progress")
    elif not following or following["link"]["root_command"] != link["root_command"]:
        raise ValueError("Lost suffix of the selected plan")
    if answer["scope_conflict"]:
        return "conflict"
    if "refuted" in (answer["status"], component["binding"], component["joint"]):
        return "refuted"
    if (answer["status"] != "supported" or component["binding"] not in ("supported", "located", "not_required")
            or component["joint"] not in ("supported", "not_required")):
        return "unread"
    return "supported" if endpoint else "continued"


def reconstructed_goals(audit, decision, check, event, root, groups, controls, outcomes, facts, paid):
    step = _primary(decision, check, controls)
    request = _issue(step, decision, check, event, root, groups, outcomes, facts)
    extra = {"request": request} if request else {}
    ref = event["event_id"]
    parent = event["before_ref"]
    if (parent in audit.pending_goals) != (paid is not None) or check.get("control_followup") != paid:
        raise ValueError("Omitted or orphaned goal payment")
    if not paid:
        return extra
    if parent in audit.paid_goals:
        raise ValueError("Goal payment was already settled")
    original = audit.pending_goals[parent]
    link = original["link"]
    if (link != decision["public_goal_recheck"]["link"] or link["event"] != paid["previous"]
            or link["next_action"] != paid["next_action"] or link["scope"] != paid["scope"]
            or link["root_command"] != paid["root_command"] or paid["event"] != ref
            or paid["action"] != event["action"] or audit.goal_sequences[parent] >= event["sequence"]):
        raise ValueError("Control used another predecessor, reader, or command")
    outcome = _result(original, paid, step, request)
    group = source_group(groups, ref)
    independent = bool(paid["disposition"] == "issued" and original["valid"] and group is not None
                       and outside_confirmation_sources(groups, ref, original["sources"])
                       and paid["question"] in controls and controls[paid["question"]]["receipt"]["source_outside"])
    items = resolve_chain(audit, facts, groups, event, link, outcome, independent, group)
    extra["payment"] = dict(id=digest([original["id"], parent, link["scope"], ref, root]),
                            request=original["id"], previous=parent, event=ref, reader=original["reader"],
                            scope=link["scope"], question=paid["question"], disposition=paid["disposition"],
                            progress=paid["progress"], result=outcome, independent=independent, resolutions=items)
    return extra


def resolve_chain(audit, facts, groups, event, link, outcome, independent, group):
    ref, parent = event["event_id"], event["before_ref"]
    items = []
    separate = independent
    origin = parent
    while outcome != "continued":
        old = audit.pending_goals[origin]
        separate = separate and outside_confirmation_sources(groups, ref, old["sources"])
        if old["purpose"] == "control" and old["edges"]:
            targets = []
            for k in old["edges"]:
                f = audit.waiting_facts[k]
                if (f["event"] != origin or f["outcome"] != "awaiting_successor"
                        or f["purpose"] != "control" or f["reader"] != old["reader"]):
                    raise ValueError("Goal replaced a different use")
                eligible = f["eligible"] and separate
                key = "scoped-fact/" + digest([ref, digest([old["id"], k, f["scope"], ref])])
                value = "dependent" if outcome == "supported" and not eligible else outcome
                facts.append(dict(f, id=key, event=ref, sequence=event["sequence"], group=group,
                                  eligible=eligible, outcome=value, resolves=k))
                targets.append(key)
            items.append(dict(request=old["id"], event=origin, reader=old["reader"], scope=old["link"]["scope"],
                              grant=old["grant"], independent=separate, stop=outcome == "refuted", affected=targets))
        earlier = audit.goal_payments.get(origin)
        if not earlier or earlier["result"] != "continued":
            break
        separate &= earlier["independent"]
        origin = earlier["previous"]
        if audit.pending_goals[origin]["link"]["root_command"] != link["root_command"]:
            raise ValueError("Discontinuous control suffix")
    return items


def reset_settlement(audit, event, root):
    from scripts.v21_scoped_claims import adjudicate

    parent = event["before_ref"]
    ref = event["event_id"]
    request = audit.pending_goals[parent]
    link = request["link"]
    if (link["event"] != parent or audit.goal_sequences[parent] >= event["sequence"]
            or parent in audit.paid_goals or ref in audit.events):
        raise ValueError("Repeated or unrelated interruption")
    facts = []
    interrupted = resolve_chain(audit, facts, None, event, link, "interrupted", False, None)
    boundary = dict(id=digest([request["id"], parent, link["scope"], ref, root]), root=root,
                    request=request["id"], previous=parent, event=ref, reader=request["reader"],
                    scope=link["scope"], result="interrupted", resolutions=interrupted, facts=facts)
    updates = []
    for scope in sorted({f["scope"] for f in facts}):
        live = [r for r in audit.history[scope].values() if r["id"] not in audit.removed]
        live.extend(f for f in facts if f["scope"] == scope and f["resolves"] not in audit.removed)
        updates.append(dict(scope=scope, **adjudicate(live)))
    return dict(boundary=boundary, updates=updates)
