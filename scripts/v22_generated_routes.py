"""Check experiment and handoff receipts from the sealed public prefix."""

from scripts.v22_operational import action, digest, require


def scope_of(offer):
    e, plan = offer["effect"], offer["plan"]
    return digest([offer["kind"], offer["command"], e["members"], e["guards"], e["phase"],
                   e["prior"], e["value"], None if plan is None else plan["caller"]])


def probe_for(before, offer):
    effect, plan = offer["effect"], offer["plan"]
    scope = scope_of(offer)
    proof = digest([scope, effect["sources"], None if plan is None else plan["sources"]])
    require(offer["scope"] == scope and offer["proof"] == proof and type(offer["fresh"]) is bool,
            "changed generated purpose, command, or evidence")
    question = digest(["effect_discrimination", ["generated_route", offer["command"], scope]])
    return dict(question=question, before=before, command=offer["command"], kind=offer["kind"],
                scope=scope, proof=proof, fresh=offer["fresh"])


def verify_service(decision, contract, event, check):
    issue, paid = decision["generated_route"], check["generated_route"]
    probe = probe_for(issue["before"], issue["offer"])
    require(issue["version"] == 1 and issue["served"] is True and paid["served"] is True
            and contract["source"] == "effect_discrimination" and contract["reason"] == "test_generated_route"
            and contract["subject"] == [probe["scope"]] and contract["queries"] == []
            and contract["before_ref"] == issue["before"] == paid["before"] == event["before_ref"]
            and contract["question"] == paid["question"] == issue["question"] == probe["question"]
            and contract["generated_probe"] == probe
            and contract["action"] == decision["action"] == event["action"]
            and list(action(event["action"])) == issue["selected"] == paid["selected"] == probe["command"]
            and paid["event"] == event["event_id"], "unpaid generated question")
    return (("resolved", "generated_response") if paid["boundary"] == "continuous"
            else ("pending", "generated_boundary"))
