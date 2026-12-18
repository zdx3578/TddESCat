"""Check local effect probes against their original endpoint models and public pixels."""

from scripts.v20_target_audit import require
from tests.bench.v14_numeric_process import (
    components, digest, endpoint_port_matches, read_endpoint_port, rectangles,
)


def verify_source(row, binding, reader, batch, candidates):
    probe = reader["probe"]
    obs = probe["observation"]
    action = reader["action"]
    expected = dict(
        use="local_effect", level=row["request"]["level"], action=action, window="final")
    if action["id"] == 6:
        site = row["request"].get("site")
        require(batch.get("click_query_version") == 1 and site and site["kind"] == "object"
                and set(action) == {"id", "x", "y"} and site["point"] == [action["x"], action["y"]]
                and all(type(v) is int and 0 <= v < 64 for v in site["point"]), "Unproved click endpoint")
        expected["site"] = site
    else:
        require(action == {"id": action["id"]} and 1 <= action["id"] <= 5, "Invalid endpoint command")
    require(not batch["transfer"] and row["request"] == expected
        and binding["action"] == action
        and row["reason"] == binding["reason"] == "missing_target_producer" and not binding["producers"]
        and not binding["rejections"] and binding["readers"] == [reader["id"]]
        and row["attempt"] > 1 and row["previous"] and row["pending_since"]
        and row["pending_since"] != batch["before"], "Endpoint probe requires a waiting local effect")
    variable = obs["variable"]
    models = [dict(definition=p["definition"], version=p["version"], value=p["value"])
              for p in obs["predictions"]]
    ids = [m["definition"] for m in models]
    domain = ["test_endpoint_transform", [action["id"], action.get("x", -1), action.get("y", -1)], variable, "distinguish", ids]
    require(len(variable) == 6 and variable[0] in ("edge", "support") and variable[-2:] == ["final", -1]
            and obs["predicate"] == "distinguish" and obs["context"] == batch["context"]
            and obs["attempt"] == digest([batch["context"], models])
            and obs["reads"] and sorted(set(obs["reads"])) == binding["reads"]
            and len(set(ids)) == len(ids) == len({p["query_ref"] for p in obs["predictions"]})
            and all(type(m["value"]) is (int if variable[0] == "edge" else bool) for m in models)
            and len({m["value"] for m in models}) >= 2 and probe["question"] == digest(["endpoint", domain]),
            "Endpoint probe changed its port or model versions")
    expected = dict(endpoint_variable=variable, predicate="distinguish", models=models, context=batch["context"])
    require(any(c["question"] == probe["question"] and c["source"] == "endpoint" and
                c["reason"] == domain[0] and c["action"] == action and c["ready"] is True
                and c.get("endpoint_ready") is True and c["subject"][:2] == domain[:2]
                and set(ids) <= set(c["subject"][2]) and digest(c["subject"][-1]) == digest(expected)
                for c in candidates), "Endpoint probe has no serviceable contrast for its command")


def _project(variable, frozen, trial):
    if variable[0] == "edge":
        require(frozen.get("variable") == variable, "Endpoint probe changed its edge")
        return frozen["predicted_value"]
    op = frozen["operand"]
    if op[0] == "part":
        claim = trial["expected"]
        index = op[1] - 1
        part = claim["claims"][index]
        op = op[2]
        require(op[1:3] not in claim["overlap"] and not any(
            i != index and peer["unbound"] and peer["source_color"] == part["source_color"]
            for i, peer in enumerate(claim["claims"])), "Ambiguous joint support")
    expected = frozen["expected"]
    require(op[0] == "pixel" and op[1:3] == variable[1:3] and expected is not None and
            (op[4] if op[3] == 1 else expected) == variable[3], "Endpoint probe changed its support")
    return op[3] == 1 and expected == variable[3]


def read_endpoint(probe, decision, check, event, prior, response):
    obs = probe["observation"]
    task = decision.get("public_relation_task") or {}
    require(task.get("action") == event["action"], "Endpoint probe has no original transition task")
    wanted = {p["query_ref"] for p in obs["predictions"]}
    ports = {q["query_ref"]: (t, q) for t in task["transitions"] for q in t["query_refs"]
             if q["query_ref"] in wanted}
    feedback = (check.get("public_relation_feedback") or {}).get("feedback") or {}
    results = {q["query_ref"]: q for t in feedback.get("transition_checks", ()) for q in t["queries"]
               if q.get("query_ref") in wanted}
    require(ports.keys() == results.keys() == wanted, "Missing original blocked-query endpoint")
    before, after = prior["frame"][-1], response["frame"][-1]
    variable = obs["variable"]
    boxes = (rectangles(components(before)), rectangles(components(after))) if variable[0] == "edge" else ({}, {})
    observed, reads = set(), set()
    for prediction in obs["predictions"]:
        ref = prediction["query_ref"]
        trial, q = ports[ref]
        result = results[ref]
        reads.update(trial["reads"])
        key = dict(definition_version=trial["version"], obligation=[trial["key"], q["operand"], q["expected"]],
                   binding=[trial["signature"], q["operand"]], before_ref=event["before_ref"],
                   action=event["action"], context=obs["context"], window="final", phase=-1)
        require(ref == digest(key) and prediction["definition"] == q["semantic_digest"] == trial["key"]
                and prediction["version"] == q["definition_version"] == trial["version"]
                and not trial["transfer"] and trial["numeric_applicability"] == "proven"
                and trial["expected"].get("frame_index", -1) == -1 and q["independent"] is True
                and all(q[k] == key[k] for k in ("before_ref", "context", "window", "phase"))
                and endpoint_port_matches(trial["expected"], q, trial.get("edge", 0))
                and _project(variable, q, trial) == prediction["value"]
                and all(result.get(k) == v for k, v in q.items()) and result["event"] == event["event_id"],
                "Endpoint probe lost its frozen command, model or output port")
        raw, measured = read_endpoint_port(q, before, after, *boxes)
        if result["applicability"] == "applicable" or result["observable"]:
            require(raw == result["raw_value"] and result["observable"] is (raw is not None)
                    and (variable[0] != "edge" or result["observed_value"] == measured),
                    "Endpoint probe disagrees with the confirmed frame")
        value = (None if raw is None else raw == variable[3]) if variable[0] == "support" else measured
        observed.add(value if result["applicability"] == "applicable" else None)
    require(reads == set(obs["reads"]) and len(observed - {None}) <= 1, "Inconsistent endpoint readings or sources")
    if None in observed:
        return dict(status="unread", value=None, excluded=[])
    value, = observed
    excluded = sorted(p["definition"] for p in obs["predictions"] if p["value"] != value)
    return dict(status="neither" if len(excluded) == len(wanted) else "separated", value=value, excluded=excluded)
