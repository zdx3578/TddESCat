"""Check an unanswered input against its frozen empirical history and the ordinary public prefix."""

from scripts.v20_target_audit import require


def pending_history_input(contract, decision, check, event, ledger, blob):
    """An unanswered input to an incomplete history table has no trajectory verdict to borrow."""
    from scripts.v14_public_validation import semantic_digest
    from tests.bench.v14_computation_process import (
        action_key, check_temporal_episodes, digest, historical_output,
        history_matrix, response_context, temporal_refs,
    )

    if (contract.get("source") != "relation" or contract.get("reason") != "test_history_response"
            or contract.get("model") is not None or contract.get("queries") != []
            or decision.get("history_prediction") is not None or check.get("history_prediction_feedback") is not None
            or set(contract) != {"source", "question", "subject", "reason", "before_ref", "action", "queries", "model"}):
        return None
    subject = contract["subject"]
    if not isinstance(subject, list) or len(subject) != 5 or not isinstance(subject[-1], dict):
        return None
    obligation = subject[-1]
    history = obligation.get("history")
    if (set(obligation) != {"action", "history", "prefix", "baseline"} or not isinstance(history, dict)
            or set(history) != {"scope", "state", "answer", "changed_action"} or history["state"] is not None):
        return None
    action, before = event["action"], event["before_ref"]
    previous, prior = ledger[before]
    scope = history["scope"]
    arb = decision["task_arbitration"]
    ordered = decision.get("circuit_relation_order") or {}
    base = obligation["baseline"]
    command = action_key(action)
    intent = "test_history_response"
    domain = [intent, command, [], subject[3], [["action", previous["action"]]], [scope, None], None]
    key = semantic_digest(["relation", domain])
    offers = [r for r in arb["candidates"] if r["question"] == key]
    require(previous["event_id"] == before == obligation["prefix"] == contract["before_ref"]
            and previous["sequence"] + 1 == event["sequence"] and previous["action"] == obligation["action"]
            and contract["action"] == action and subject[:3] == [intent, command, []]
            and isinstance(subject[3], list) and subject[3] == sorted(set(subject[3]))
            and all(isinstance(ref, str) and len(ref) == 64 for ref in subject[3])
            and history["answer"] == "unknown" and history["changed_action"] is (action != ordered.get("circuit", base))
            and isinstance(scope, str) and len(scope) == 64 and key == contract["question"]
            and arb["served"].count(key) == 1 and len(offers) == 1 and offers[0]["ready"] is True
            and offers[0]["control"] is False and all(offers[0][k] == contract[k]
                                                       for k in ("subject", "action", "source", "reason"))
            and not any(p.get("question") == key for p in decision.get("adopted_proofs", ())),
            "History question lost its original offer, ordinary prefix or absence of prediction")
    siblings = [p["subject"][-1] for p in arb["candidates"]
                if p["source"] == "relation" and p["reason"] == "test_delayed_effect"
                and p["action"] == action and isinstance(p["subject"][-1], dict)
                and p["subject"][-1].get("prefix") == before]
    require(all(r["action"] == previous["action"] and r["baseline"] == base for r in siblings)
            and (not ordered or ordered["baseline"] == base and ordered["history_active"]
                 and any(r["action"] == action and r["unseen"] is True for r in ordered["rows"])),
            "History input differs from the original experiment order")

    model = blob(scope)
    spec = model.get("spectral") or {}
    if model.get("format") != "response-history/v3" or spec.get("status") != "incomplete" or model.get("model"):
        return None
    scopes = model["scopes"]
    snapshot = ledger[model["snapshot"]][0]
    require(snapshot["event_id"] == model["snapshot"], "Foreign history snapshot")
    cutoff = snapshot["sequence"]
    require(cutoff < event["sequence"] and model["level"] == prior["levels_completed"] and model["episodes"]
            and spec["output_scopes"] == scopes and spec["output_scope_digest"] == digest(scopes),
            "Unsealed history output scope or future snapshot")
    check_temporal_episodes(ledger, model)
    visited, sources = set(), set()
    training, validation = set(spec["training_events"]), set(spec["validation_events"])
    for episode in model["episodes"]:
        node = spec["prefix_root"]
        for step in episode["steps"]:
            ref = step["event"]
            source = ledger[ref][0]
            sources.add(ref)
            if ref in training:
                visited.add(node)
                node = digest([node, step["input"], step["output"]])
            require(source["sequence"] <= cutoff and source["event_id"] == ref
                    and step["input"] == ":".join(map(str, action_key(source["action"])))
                    and step["output"] == historical_output(ledger, ref, scopes),
                    "Historical episode is not the actual earlier command and output")
    require(sources == training | validation and len(visited) == len(spec["matrix"])
            and visited == {r["prefix_id"] for r in spec["matrix"]},
            "A missing or repeated training row cannot certify an unseen prefix")
    matrix = history_matrix(model)
    require(matrix and matrix["status"] == "incomplete" and spec["prefix_root"] ==
            digest(["controlled-history-prefix", spec["origin"]]), "Unproved history matrix or prefix root")
    past = temporal_refs(ledger, before)
    require(past and past[-1] == before, "Unanswered history input crossed an intervention boundary")
    origin = response_context(ledger[ledger[past[0]][0]["before_ref"]][1])
    node = spec["prefix_root"]
    for ref in past:
        symbol = ":".join(map(str, action_key(ledger[ref][0]["action"])))
        node = digest([node, symbol, historical_output(ledger, ref, scopes)])
    if origin == spec["origin"] and node in visited:
        return None
    return "pending", "needs_observation"
