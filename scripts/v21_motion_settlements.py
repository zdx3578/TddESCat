"""Re-read deferred restoration from both raw frames and the issued service."""
from scripts.v14_effect_alternatives import outside_confirmation_sources, source_group
from scripts.v21_metered_motion import motion_scene, transition
from scripts.v21_motion_experiments import require
from scripts.v21_scoped_claims import digest


def activation(old):
    intent = old.get("motion_experiment")
    if not intent or intent["version"] < 2:
        return None
    p = old.get("motion_payment")
    g = old["grant"]
    require(p and g and not old["withdrawn"] and p["independent"] and p["outcome"] == "supported"
            and p["grant"] == g["id"] and p["previous"] == g["event"] and p["authority"] == g["scope"]
            and p["scope"] == digest(["motion-return", g["id"]]), "has no completed restoration")
    return dict(scope=p["scope"], grant=p["grant"], request=p["request"], previous=p["previous"],
                event=p["event"], resolution=p["id"])


def check_activation(row, old, reads):
    expected = activation(old)
    require(row.get("return_receipt") == expected and (not expected or
            {expected["event"], expected["previous"]} <= set(reads)), "lost its deferred payment")


def start(use, c, answer, event, root, facts, request):
    grant, ref = answer.get("admitted"), event["event_id"]
    if not grant:
        return None
    require(grant["event"] == c["event"] == ref and grant["before"] == request["turn"] == event["before_ref"]
            and grant["scope"] == use["scope"] == answer["scope"] and grant["group"] == c["group"]
            and use["participation"] == c["participation"] == answer["participation"] == "dispatch"
            and use["definition"]["action"] == event["action"] and answer["source_outside"]
            and answer["status"] == "supported" and not answer["scope_conflict"] and answer["proof_paths"]
            and all(p["mode"] == "replication" for p in answer["proof_paths"]), "has no paid validation")
    if c["binding"] not in ("supported", "located") or c["joint"] != "not_required":
        return None
    proof, reader = grant["id"], use["question"]
    scope = digest(["motion-return", proof])
    key = "scoped-fact/" + digest([ref, digest([root, scope, reader])])
    sources = sorted({ref} | {s for path in answer["proof_paths"] for s in path["sources"]})
    facts.append(dict(id=key, event=ref, sequence=event["sequence"], scope=scope, proof=proof, question=reader,
                      reader=reader, purpose="motion_return", group=c["group"], eligible=True, outcome="awaiting_successor"))
    return dict(id=key, scope=scope, authority=grant["scope"], grant=proof, reader=reader, event=ref, root=root,
                group=c["group"], sources=sources, intent=request)


def judge(pending, use, c, answer, parent, event, frames):
    from scripts.v14_public_validation import transition_condition_continuous
    original = parent["definition"]
    t = original["target"]
    m, intent = t["meter_motion"], pending["intent"]
    current = use["definition"]
    pair = use["origin"]["motion_experiment"]
    require(pair["scope"] == pending["authority"] and pair["grant"] == pending["grant"]
            and pair["request"] == intent and pair["event"] == pending["event"] == use["before_ref"]
            and current["action"] == event["action"] == intent["reverse"] and current["target"]["role"] == t["role"]
            and current["target"]["destination"] == t["binding"]["point"]
            and current["target"]["binding"]["point"] == t["destination"]
            and pair["expected"] == intent["input"] - 2*m["cost"], "substituted the return action")
    before, after = frames
    if not transition_condition_continuous(event, before, after) or after["state"] != "NOT_FINISHED":
        return "interrupted", None
    raw = transition(t["role"], t["destination"], t["binding"]["point"], m, before, after)
    if (not raw or len(after["frame"]) != 1 or raw["observed"] is None or answer["scope_conflict"]
            or c["binding"] == "unread" or answer["status"] == "unread"):
        return "unread", raw
    success = (c["binding"] in ("supported", "located") and c["joint"] == "not_required"
               and answer["status"] == "supported" and raw["complete"] and raw["observed"] == pair["expected"]
               and motion_scene(after, m) == original["context"]["scene"])
    return "supported" if success else "refuted", raw


def resolve(audit, pending, event, root, groups, facts, result, measurement, question):
    ref = event["event_id"]
    prior = audit.history[pending["scope"]][pending["id"]]
    require(prior["event"] == event["before_ref"] == pending["event"] and prior["sequence"] < event["sequence"]
            and prior["outcome"] == "awaiting_successor" and prior["purpose"] == "motion_return"
            and pending["event"] not in audit.motion_paid, "used the wrong or already paid predecessor")
    independent = (result in ("supported", "refuted") and
                   outside_confirmation_sources(groups, ref, pending["sources"]))
    outcome = "dependent" if not independent and result in ("supported", "refuted") else result
    key = "scoped-fact/" + digest([ref, digest([root, pending["id"], pending["scope"]])])
    group = None if groups is None else source_group(groups, ref)
    facts.append(dict(prior, id=key, event=ref, sequence=event["sequence"], group=group, eligible=independent,
                      outcome=outcome, resolves=pending["id"]))
    return dict(id=key, request=pending["id"], scope=pending["scope"], authority=pending["authority"],
                grant=pending["grant"], previous=pending["event"], event=ref, question=question, measurement=measurement,
                result=result, independent=independent, outcome=outcome)


def reconstruct(audit, decision, check, event, root, groups, controls, facts, registry, frames):
    from scripts.v21_goal_settlements import _primary
    ticket = _primary(decision, check, controls)
    use, part, answer = ticket or (None, None, None)
    proposal = (use["origin"] or {}).get("motion_experiment") if use and use["definition"]["owner"] == "spatial" else None
    extra = {}
    if proposal and proposal["phase"] == "validate_return":
        issued = start(use, part, answer, event, root, facts, proposal)
        if issued:
            extra["motion_request"] = issued
    previous = audit.motion_requests.get(event["before_ref"])
    restoring = proposal and proposal["phase"] == "restore_input"
    if not previous:
        require(not restoring, "has no original motion request")
        return extra
    parent = registry.get(previous["authority"])
    if restoring:
        result, measurement = judge(previous, use, part, answer, parent, event, frames)
    elif not parent or parent["withdrawn"] or (parent.get("grant") or {}).get("id") != previous["grant"]:
        result, measurement = "withdrawn", None
    else:
        result = "suspended" if event["action"] == previous["intent"]["reverse"] else "switched"
        measurement = None
    extra["motion_payment"] = resolve(audit, previous, event, root, groups, facts, result, measurement,
                                      use["question"] if use else None)
    return extra


def check_boundary(audit, event, recorded):
    from scripts.v21_scoped_claims import adjudicate, receipt_root
    parent = audit.motion_requests.get(event["before_ref"])
    if not parent:
        require(recorded is None, "invented RESET")
        return
    facts = []
    paid = resolve(audit, parent, event, receipt_root(event), None, facts, "interrupted", None, None)
    fact, = facts
    rows = audit.history[parent["scope"]]
    update = dict(scope=parent["scope"], **adjudicate([*rows.values(), fact]))
    require(digest(recorded) == digest(dict(payment=paid, fact=fact, updates=[update])), "lost a RESET")
    rows[fact["id"]] = fact
    audit.motion_paid[parent["event"]] = paid
