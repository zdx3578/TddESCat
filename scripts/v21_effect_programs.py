"""Audit learned set images at the dispatch and per-public-pixel level."""
from collections import Counter

from scripts.v14_public_validation import (
    independent_support_condition_ports, semantic_digest, transition_condition_scene,
)
from scripts.v14_public_prefix import receipt_boundary
from scripts.v20_target_audit import load, require
from tests.bench.v14_residual_process import verify_published_source


def program_kind(ticket):
    definition = ticket.get("domain_definition") or {}
    if definition.get("rule_type") != "JointSupportTransform":
        return None
    parts = definition["rule"]["parts"]
    kinds = {s["kind"] for p in parts for s in p["selectors"]}
    match = kinds & {"group_translation", "relative_partition"}
    if not match:
        return None
    require(len(kinds) == 1, "A set program was combined with an unrelated selector")
    return next(iter(match))


def checked_image(ticket, event, prior, response, check, prediction, scene):
    key = ticket["key"]
    domain = ticket["domain_definition"]
    before = prior["frame"][-1]
    expected = ticket["expected"]
    stage = domain["phase"] - 1
    require(domain["key"] == key and semantic_digest(domain) == ticket["domain_ref"]
            and expected == prediction["predicted_values"]["endpoint-" + key]
            and expected.get("frame_index", -1) == stage,
            "Set program differs from frozen definition or claim")
    require(event["before_ref"] in prediction["event_reads"] and prediction["action"] == event["action"]
            and prediction["created_before_command"] == dict(command_id=event["command_ref"], sequence=event["sequence"])
            and set(ticket["reads"]) <= set(prediction["event_reads"]) and event["event_id"] not in ticket["reads"],
            "Future or missing set source")
    ports = dict(independent_support_condition_ports(domain, before, scene, ticket["signature"]))
    coords = {(p[2][1], p[2][2]) for p in ports}
    require(len(coords) == len(ports) == expected["known"] and not expected["conflict"] and not expected["overlap"],
            "Changed coverage or overlapping set image")
    if not ports:
        require(all(part["unbound"] and not part["cells"] for part in expected["claims"]),
                "Unbound set image had known claims")
        return dict(status="unbound", pixels=0)
    require(len(ports) == expected["total"] and not expected["pending"], "Incomplete target partition")
    claims = {("part", i, ("pixel", x, y, flag, part["query_color"])): c
              for i, part in enumerate(expected["claims"], 1) for x, y, flag, c in part["cells"]}
    require(claims == ports and len(ports) == sum(len(p["cells"]) for p in expected["claims"]),
            "Incorrect per-position image")
    declarations = [q for q in ticket["query_refs"] if q["window"] != "recovery"]
    require(len(declarations) == len(ports), "Lost or duplicated set declaration")
    found = {}
    window = "final" if stage < 0 else "indexed"
    for q in declarations:
        tag, i, op = q["operand"]
        operand = (tag, i, tuple(op))
        ref = semantic_digest(dict(definition_version=ticket["version"], obligation=[key, operand, q["expected"]],
                                   binding=[ticket["signature"], operand], before_ref=event["before_ref"],
                                   action=event["action"], context=q["context"], window=window, phase=stage))
        require(ref == q["query_ref"] and q["independent"] and q["window"] == window and q["phase"] == stage
                and q["before_ref"] == event["before_ref"] and q["semantic_digest"] == key
                and q["domain_ref"] == ticket["domain_ref"] and q["definition_version"] == ticket["version"],
                "Wrong scope for frozen set pixel")
        found[operand] = q["expected"]
    require(found == ports, "Set ports do not match complete original input")
    if receipt_boundary(event, prior, response) != "continuous" or stage >= len(response["frame"]):
        return dict(status="boundary", pixels=len(ports))
    after = response["frame"][stage]
    if len(after) != len(before) or any(len(a) != len(b) for a, b in zip(before, after, strict=True)):
        return dict(status="unread", pixels=len(ports))
    results = {q["query_ref"]: q for q in check["queries"] if q["window"] != "recovery"}
    matches = 0
    writes = 0
    for q in declarations:
        _, x, y, _, _ = q["operand"][2]
        actual = after[y][x]
        status = "established" if actual == q["expected"] else "refuted"
        row = results.get(q["query_ref"])
        require(row and row["operand"] == q["operand"] and row["expected"] == q["expected"]
                and row["independent"] and row["observable"] and row["raw_value"] == actual
                and row["agreement"] == status and row["event"] == event["event_id"],
                "Confirmed set value or outcome differs")
        matches += int(status == "established")
        writes += int(before[y][x] != q["expected"])
    status = "established" if matches == len(ports) else "refuted"
    require(check["status"] == status, "Joint verdict differs from original observations")
    return dict(status=status, pixels=len(ports), matched=matches, changes=writes,
                preserved=len(ports)-writes, read_supported=ticket["supported_here"])


def dispatch_images(public, decision, check, event, prior, response):
    task = decision.get("public_relation_task") or {}
    tickets = [(t, program_kind(t)) for t in task.get("transitions", ())]
    if not any(kind for _, kind in tickets):
        return []
    name = event["command_ref"] + ".json"
    prediction = load(public / "predictions" / name, event["dispatch"]["prediction_sha256"])
    scene = transition_condition_scene(prior["frame"][-1], event["action"])
    feedback = (check["public_relation_feedback"] or {}).get("feedback") or {}
    settled = {(r["key"], r["version"]): r for r in feedback.get("transition_checks", ())}
    result = []
    for ticket, kind in tickets:
        if not kind:
            continue
        row = settled.get((ticket["key"], ticket["version"]))
        require(row is not None, "Missing joint image settlement")
        outcome = checked_image(ticket, event, prior, response, row, prediction, scene)
        gaps = Counter()
        for gap in row.get("residual_checks", ()):
            status = verify_published_source(public, event, gap, records=(prediction, decision, check))
            gaps[status] += len(gap["queries"])
        result.append(dict(kind=kind, key=ticket["key"], signature=ticket["signature"],
                           rebound=ticket.get("transfer") is not None, residual_pixels=gaps, **outcome))
    return result
