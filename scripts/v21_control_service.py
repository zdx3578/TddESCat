"""Reconstruct extra motion experiments or exact re-encounters before selection."""

from scripts.v19_spatial_replication import exposed
from tests.bench.v14_computation_process import canonical, digest

REVISIT = "revisit_authorized_spatial_transition"
MEASURE = "validate_measured_spatial_transition"


def require(condition, reason):
    if not condition:
        raise ValueError("Spatial service " + reason)


def patch(frame, role, point):
    positions = [(point[0]+x, point[1]+y) for x, y, _ in role]
    require(all(0 <= y < len(frame) and 0 <= x < len(frame[y]) for x, y in positions), "left the public display")
    return [frame[y][x] for x, y in positions]


def checked_spatial_service(offer, registry, reads, prior, context, cutoff, receipt):
    from scripts.v14_control_qualification import visual_value
    from scripts.v14_public_validation import checked_spatial_templates, spatial_role_binding, transition_condition_continuous

    service = offer.get("spatial_service")
    require(isinstance(service, dict) and type(service["version"]) is int and service["version"] == 1,
            "has no frozen witness")
    verb = service["origin"]
    d = service["definition"]
    target = d["target"]
    action, reason = d["action"], verb["reason"]
    claim = offer["control_use"]
    scope = digest(d)
    binding = target["binding"]
    templates = [target["role"], *target["orientations"]]
    frame = prior["frame"][-1]
    owner = registry.get(scope)
    signal = target["signal"]
    shown = verb["expected"]
    subject = [reason, target["destination"]]
    require(d["owner"] == offer["source"] == "spatial" and not d["ports"] and d["context"] == context
            and context["history"] is None and context["previous"][0] not in (0, 7)
            and action == offer["action"] == dict(id=verb["id"]) and action["id"] in range(1, 6)
            and action["id"] in prior["available_actions"] and binding["point"] == verb["role"]
            and reason == offer["reason"] and offer["subject"] == subject
            and canonical(["spatial", [subject, scope]]) == offer["question"] and scope == claim["scope"]
            and verb["frontier"] == verb["destination"] == target["destination"]
            and spatial_role_binding(frame, templates)[1] == binding
            and target["orientation"] == (verb.get("pose") or {}).get("after")
            and (None if shown is None else dict(shown, mask=str(shown["mask"]))) == (signal or {}).get("expected")
            and (signal is None or visual_value(frame, signal["field"]) is not None)
            and not any(verb.get(k) for k in ("survey", "region_probe", "executes_contact", "contact")),
            "changed its role, public command or companion output")
    landing = patch(frame, templates[0], target["destination"])
    witness = service["witness"]
    training = verb["reads"]
    require(training == sorted(set(training)) and len(training) >= 2 and set(training) | {witness} <= reads,
            "lost source observations")
    sources = {ref: receipt(ref) for ref in set(training) | {witness}}
    require(all(e["event_id"] == ref and e["completion"] == "confirmed" and e["sequence"] <= cutoff
                for ref, (e, _) in sources.items()), "read an unpaid or future response")
    ordered = sorted(training, key=lambda ref: sources[ref][0]["sequence"])
    checked_spatial_templates(templates, {ref: sources[ref] for ref in ordered})
    if reason == REVISIT:
        require(owner and not owner["withdrawn"] and owner["grant"] and owner["grant"]["event"] == witness
                and owner["definition"] == d and owner["grant"]["id"] == claim["grant"]
                and owner.get("control_training") == training
                and claim["mode"] == "adopt" and offer["control"] is True, "has no exact live grant")
        return
    require(reason == MEASURE and owner is None and offer["control"] is False and claim["mode"] == "validate"
            and claim["grant"] is None and not target["orientations"] and target["orientation"] is None,
            "promoted an experiment to control")
    event, after = sources[witness]
    require(witness in training and event["before_ref"] in training, "lost a displacement endpoint")
    parent, before = sources[event["before_ref"]]
    a, b = before["frame"][-1], after["frame"][-1]
    require(parent["sequence"] < event["sequence"] and parent["action"]["id"] != 7
            and event["action"] == action and action["id"] in before["available_actions"]
            and transition_condition_continuous(event, before, after) and after["state"] == "NOT_FINISHED"
            and all(after[k] == prior[k] for k in ("levels_completed", "game_id", "guid"))
            and all(list(map(len, f)) == list(map(len, frame)) for f in [a, *after["frame"]]),
            "crossed a public boundary")
    start = spatial_role_binding(a, templates)[1]
    require(start, "lost the earlier mover")
    origin = start["point"]
    delta = [q-p for p, q in zip(binding["point"], target["destination"], strict=True)]
    end = [p+x for p, x in zip(origin, delta, strict=True)]
    poses = [spatial_role_binding(f, templates)[1] for f in after["frame"]]
    require(all(p and p["point"] in (origin, end) for p in poses) and poses[-1]["point"] == end
            and patch(a, templates[0], end) == landing and exposed(a, b, templates[0], origin, end)
            and (signal is None or all(visual_value(f, signal["field"]) == signal["expected"] for f in (a, b, frame))),
            "substituted an unsupported movement or terrain")
