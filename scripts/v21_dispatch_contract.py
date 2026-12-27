"""Check an interleaved public measurement against the original session and unresolved fits."""

from scripts.v20_target_audit import require


UNREAD = (
    "binding_method", "context_coverage", "joint_role_method", "family_proofs",
    "scalar_work", "scalar_supplement", "count_settlement", "discovery_offers", "discovery_obligations",
    "query_batch", "receipt_dimensions", "response_operator", "operator_judgment", "primitive_menu",
    "goal_producers", "window_history_request", "window_construction_request", "window_preservation",
)
ASSUMPTION = "verify_public_parameter_in_isolated_cognitive_scope"


def check_isolated_probe(proof, before):
    pending = proof.get("unfinished") if isinstance(proof, dict) else None
    require(isinstance(pending, list) and pending and all(isinstance(s, str) and s for s in pending)
            and sorted(set(pending)) == pending and type(proof.get("version")) is int
            and proof == dict(version=1, before=before, unfinished=pending, input="public_legal_actions_and_binding",
                              reason="unfinished_endpoint_fit", unread=list(UNREAD)),
            "Changed open work, read scope or public prefix")


def raw_measurement(session, decision, prediction):
    """A dispatch version binds a protocol, never permission to skip an ordinary model check."""
    raw = ASSUMPTION in prediction.get("assumptions", ())
    key = "dispatch_registration_version"
    if key not in session:
        require(key not in decision and "isolated_probe" not in decision, "Unregistered public measurement")
        return raw
    require(type(session[key]) is int and type(decision.get(key)) is int and session[key] == decision[key] == 1
            and raw == ("isolated_probe" in decision), "Changed public dispatch mode")
    if not raw:
        return False
    proof = decision["isolated_probe"]
    before = decision["before_ref"]
    check_isolated_probe(proof, before)
    require(prediction.get("assumptions") == [ASSUMPTION] and prediction.get("event_reads") == [before]
            and prediction.get("model_version") == "public-question" and prediction.get("action") == decision["action"]
            and prediction.get("guard_truth") == "unknown" and prediction.get("enumeration_complete") is False
            and prediction.get("binding") == [] and not any(name in decision for name in UNREAD),
            "Independent measurement read an excluded model or claimed a prediction")
    if not session["frozen"]:
        if session.get("family_audit_version"):
            require(decision.get("family_searches") == [], "Independent measurement started family planning")
        if session.get("role_binding_version", 0) >= 4:
            require(decision.get("role_readout_scopes") == [], "Independent measurement started a role readout")
    return True


def checked_probe_origin(session, decision, progress, event):
    """Only a real checkpoint exception may authorize a probe, including during recovery."""
    if "dispatch_registration_version" not in session:
        return
    proof = decision.get("isolated_probe")
    if progress["completed"] == event and not progress["open"]:
        require("isolated_probe" not in decision and not progress.get("independent"),
                "Public measurement has no pending optimizer")
    else:
        require(proof and progress.get("independent") and progress["open"]
                and proof["unfinished"] == sorted(progress["open"]) and proof["before"] == event,
                "Unbound public measurement at checkpoint")
