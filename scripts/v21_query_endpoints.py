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


def read_endpoint(probe, decision, check, event, prior, response, *, optional=False):
    obs = probe["observation"]
    task = decision.get("public_relation_task") or {}
    wanted = {p["query_ref"] for p in obs["predictions"]}
    feedback = (check.get("public_relation_feedback") or {}).get("feedback") or {}
    checks = [q for trial in feedback.get("transition_checks", ()) for q in trial.get("queries", ())
              if q.get("query_ref") in wanted]
    results = {q["query_ref"]: q for q in checks}
    if optional:
        require(len(checks) == len(results), "Duplicate same-command endpoint")
        if results.keys() != wanted:
            return None
    require(task.get("action") == event["action"], "Endpoint probe has no original transition task")
    ports = {q["query_ref"]: (t, q) for t in task["transitions"] for q in t["query_refs"]
             if q["query_ref"] in wanted}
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
        if optional and variable[0] == "edge" and result["applicability"] == "applicable" and measured is not None:
            require(type(result["observed_value"]) is int and result.get("agreement") ==
                    ("established" if measured == prediction["value"] else "refuted"),
                    "Changed same-command endpoint verdict")
        value = (None if raw is None else raw == variable[3]) if variable[0] == "support" else measured
        observed.add(value if result["applicability"] == "applicable" else None)
    require(reads == set(obs["reads"]) and len(observed - {None}) <= 1, "Inconsistent endpoint readings or sources")
    if None in observed:
        return dict(status="unread", value=None, excluded=[])
    value, = observed
    excluded = sorted(p["definition"] for p in obs["predictions"] if p["value"] != value)
    return dict(status="neither" if len(excluded) == len(wanted) else "separated", value=value, excluded=excluded)


def evidence_version(record):
    if "endpoint_evidence_version" not in record:
        return 0
    version = record["endpoint_evidence_version"]
    require(type(version) is int and version == 1, "Unsupported endpoint evidence protocol")
    return version


def endpoint_scope(request, reader):
    from tests.bench.v14_computation_process import digest as wire_hash

    probe = reader["probe"]
    obs = probe["observation"]
    models = [{k: p[k] for k in ("definition", "version", "value")} for p in obs["predictions"]]
    return wire_hash(dict(request=request, action=reader["action"], question=probe["question"],
                          context=obs["context"], variable=obs["variable"], predicate=obs["predicate"],
                          attempt=obs["attempt"], models=models, reads=sorted(set(obs["reads"]))))


def checked_reentry(row, binding, batch, readers, previous, candidates):
    """Retire exactly the same comparison, while allowing a different live port."""
    from tests.bench.v14_computation_process import digest as wire_hash

    earlier = previous.get("endpoint_answer")
    if "endpoint_recheck" not in binding:
        if earlier and earlier["event"] == batch["before"]:
            require(not any(readers[key]["probe"]["kind"] == "endpoint" and
                            earlier["scope"] == endpoint_scope(row["id"], readers[key])
                            for key in binding["readers"]), "Repeated an already measured endpoint")
        return binding
    saved = binding["endpoint_recheck"]
    require(evidence_version(batch) and earlier and set(saved) == {"reader", "answer"} and
            wire_hash(saved["answer"]) == wire_hash(earlier) and earlier["event"] == batch["before"]
            and earlier["request"] == row["id"]
            and wire_hash({k: v for k, v in earlier.items() if k != "seal"}) == earlier["seal"]
            and saved["reader"] in readers and saved["reader"] not in binding["readers"],
            "Reopened endpoint lacks its original measurement")
    reader = readers[saved["reader"]]
    require(reader["probe"]["kind"] == "endpoint" and
            endpoint_scope(row["id"], reader) == earlier["scope"], "Changed the measured endpoint scope")
    original_reads = sorted(set(reader["probe"]["observation"]["reads"]))
    verify_source(row, dict(binding, readers=[reader["id"]], reads=original_reads), reader, batch, candidates)
    predictions = reader["probe"]["observation"]["predictions"]
    excluded = sorted(p["definition"] for p in predictions if p["value"] != earlier["value"])
    require(earlier["value"] is not None and earlier["excluded"] == excluded and earlier["status"] ==
            ("neither" if len(excluded) == len(predictions) else "separated"), "Recheck changed excluded models")
    active = binding["readers"]
    extra = []
    if active:
        require(len(active) == 1 and active[0] in readers, "Rechecked endpoint mixed unrelated readers")
        probe = readers[active[0]]["probe"]
        if probe["kind"] == "endpoint":
            require(earlier["scope"] != endpoint_scope(row["id"], readers[active[0]]),
                    "Retired comparison was reactivated")
            extra = sorted(set(probe["observation"]["reads"]))
        else:
            require(probe["kind"] == "support" and "frontier" in probe, "Unrelated recheck fallback")
            extra = sorted(probe["frontier"][k] for k in ("priorevent", "source_event"))
    require(binding["reads"] == sorted({earlier["event"], *original_reads, *extra}),
            "Recheck changed its source dependencies")
    return dict(binding, reads=extra)


def check_same_command(decision, check, event, prior, response, continuous, attempts, readers, heads):
    """An answer needs the original, independently checked receipt even when no service was paid."""
    from tests.bench.v14_computation_process import digest as wire_hash

    batch = decision["query_batch"]
    answers = []
    if evidence_version(batch) and continuous and not batch["transfer"]:
        for proposal in batch["proposals"]:
            if proposal["served"] or proposal["action"] != event["action"]:
                continue
            require(not proposal["selected"], "Unserved endpoint claimed selection")
            for request in proposal["requests"]:
                row = attempts[request]
                if row["request"]["use"] != "local_effect" or row["reason"] != "missing_target_producer":
                    continue
                binding, = (b for b in row["bindings"] if b["action"] == event["action"])
                if len(binding["readers"]) != 1:
                    continue
                reader = readers[binding["readers"][0]]
                if reader["probe"]["kind"] != "endpoint":
                    continue
                result = read_endpoint(reader["probe"], decision, check, event, prior, response, optional=True)
                if result is None or result["value"] is None:
                    continue
                item = dict(request=request, scope=endpoint_scope(request, reader), reader=reader["id"],
                            event=event["event_id"], intervention_group=event.get("intervention_group"), **result)
                answers.append(dict(item, seal=wire_hash(item)))
    field = "query_endpoint_evidence"
    require((field in check) == bool(answers) and wire_hash(check.get(field, [])) == wire_hash(answers)
            and len({r["request"] for r in answers}) == len(answers),
            "Same-command endpoint evidence omitted, duplicated or changed")
    if heads is not None:
        for item in answers:
            heads[item["request"]]["endpoint_answer"] = item
