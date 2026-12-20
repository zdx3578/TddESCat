"""Independent settlement of the pre-dispatch list of required outputs."""
from scripts.v14_public_prefix import receipt_boundary
from tests.bench.v14_computation_process import canonical


def binding_status(use, answer, rows):
    req = use.get("object_requirement")
    if not req:
        if use["definition"]["owner"] == "spatial":
            return "unread" if answer["result"].get("final") is None else "located"
        return "not_required"
    selected = [r for r in rows if r["question"] == use["question"]]
    if req["missing"] or len(selected) != 1:
        return "unread"
    row, = selected
    if (row["event"] != answer["event"] or req["before_ref"] != use["before_ref"]
            or any(row[k] != req[k] for k in ("version", "source", "scope", "action"))):
        raise ValueError("Control read another object")
    return (row["result"] if row["source_outside"] and not row["missing"]
            and row["result"] in ("supported", "refuted") else "unread")


def checked_control_components(decision, check, event, prior, response):
    version = decision.get("control_components_version", 0)
    if type(version) is not int or version not in (0, 1):
        raise ValueError("Unknown control component contract")
    controls = check.get("control_qualifications", ())
    if not version or not controls:
        if "control_components" in check:
            raise ValueError("Control components without dispatch")
        return
    contracts = {c["question"]: c["control_use"] for c in decision["question_contracts"] if "control_use" in c}
    if sorted(contracts) != [a["question"] for a in controls]:
        raise ValueError("Required control set changed")
    boundary = receipt_boundary(event, prior, response)
    progress = "unread"
    if boundary in ("continuous", "level_boundary"):
        progress = ("advanced" if response["state"] == "WIN"
                    or prior["levels_completed"] < response["levels_completed"] else "unchanged")
    stability = ((check.get("action_object_unit") or {}).get("stability") or {}).get("rows", ())
    endpoints = ((check.get("public_relation_feedback") or {}).get("feedback") or {}).get("transition_checks", ())
    readings = {}
    for kind, rows in (("effect", check.get("effect_query_checks", ())),
                       ("endpoint", (q for t in endpoints for q in t.get("queries", ())))):
        for r in rows:
            if (not r.get("observable") or not r.get("independent") or not r.get("query_ref")
                    or r.get("event") != event["event_id"]):
                continue
            if kind == "effect":
                if r.get("applicability") != "applicable" or r["status"] not in ("supported", "refuted"):
                    continue
            elif (r.get("agreement") not in ("established", "refuted")
                  or r["status"] not in ("established", "refuted")):
                continue
            readings.setdefault((kind, r["query_ref"]), set()).add(
                "refuted" if r["status"] == "refuted" else "supported")
    expected = []
    for a in controls:
        u = contracts[a["question"]]
        if (u["before_ref"] != event["before_ref"] or a["event"] != event["event_id"]
                or u["definition"]["action"] != event["action"] or u["scope"] != a["scope"]):
            raise ValueError("Control was bound to a different receipt")
        ports = u["ports"]
        active = a["result"].get("indices", range(1, 1+len(ports)))
        if len(set(active)) != len(active) or any(type(i) is not int or i < 1 or i > len(ports) for i in active):
            raise ValueError("Invalid branch indices")
        unit = []
        for i, p in enumerate(ports, 1):
            values = readings.get((p["kind"], p["query"]), set())
            status = next(iter(values)) if len(values) == 1 else "unread"
            unit.append(dict(index=i, query=p["query"], kind=p["kind"],
                             status=status if i in active else "outside_branch"))
        requests = [ports[i-1]["query"] for i in active]
        complete = (bool(requests) and None not in requests and len(set(requests)) == len(requests)
                    and len(requests) == len(a["ports"]) and set(requests) == {p["query"] for p in a["ports"]})
        statuses = [p["status"] for p in [*unit, *a["ports"]] if p["status"] != "outside_branch"]
        joint = ("not_required" if not ports else "refuted" if "refuted" in statuses else
                 "supported" if complete and not a["scope_conflict"] and set(statuses) == {"supported"} else "unread")
        future = a["result"].get("next_action")
        expected.append(dict(version=1, event=a["event"], before_ref=u["before_ref"], action=event["action"],
                             question=a["question"], scope=u["scope"], participation=a["participation"],
                             group=a["group"], source_outside=a["source_outside"], binding=binding_status(u, a, stability),
                             ports=unit, joint=joint, progress=progress, preparation=a["result"].get("preparation"),
                             continuation=future, continuation_status="not_requested" if future is None else "pending",
                             authorization=a["admitted"] is not None, revoked=a["withdrawal"] is not None))
    if canonical(check.get("control_components")) != canonical(expected):
        raise ValueError("Control evidence merges independent outputs, applicability or progress")
