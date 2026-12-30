"""Read-only comparison of a reduced count dispatch against its own frozen scalar images.

This audit targets complete predicate x semantics products, without prior
withdrawals. Refuse partial or ambiguous products rather than guessing.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from scripts.v22_ranking_attempts import expand_ranking_attempts
from scripts.v14_public_prefix import effect_declaration_rows, live_cognitive_progress, public_blob
from scripts.v18_numeric_dispatch import DispatchGraph
from scripts.v18_scalar_work import action_key
from scripts.v19_meter_roles import meter_input_sources
from scripts.v19_query_cost import verified_bytes, wire


def require(test, message):
    if not test:
        raise ValueError(message)


def count_domains(public, row):
    evidence = row["evidence"]
    epoch = json.loads(public_blob(public, evidence["dispatch"]))
    require(epoch["event"] == row["before"] and epoch["changes"]["phase"] == "dispatch" and
            epoch["response"] == evidence["seal"]["before_response"], "Expected this command's pre-action dispatch")
    graph = DispatchGraph(epoch["graph"], lambda key: public_blob(public, key))
    domains = {}
    event = dict(before_ref=row["before"], action=evidence["action"])
    for forecast in graph.forecasts(event, evidence["decision_sha256"]):
        choice = graph.named(graph.named(forecast)["choice"])
        rule = graph.struct(choice["model"], "JointMechanism", 11)
        effects, parts = graph.vector(rule[2]), graph.vector(choice["fragments"])
        for slot, (model, part) in enumerate(zip(effects, parts, strict=True), 1):
            effect = graph.struct(model, "EffectModel", 11)
            if not part or graph.value(effect[0]) != "count" or not effect[9] or effect[10]:
                continue
            fragment = graph.named(part)
            if "images" not in fragment:
                continue
            channel = "count-" + fragment["instance"]
            require(channel not in domains, "Multiple owners for a count domain")
            images = {}
            for ref in graph.vector(fragment["images"]):
                image = graph.named(ref)
                expression = graph.value(image["expression"])
                key = wire(expression)
                require(key not in images, "Duplicate frozen count expression")
                app = image["applicable"]
                require(app[0] == "enum" and graph.type_name(app[1]) == "Truth", "No applicability proof")
                images[key] = (expression["ports"], image["value"], app[2] == 0)
            slots = graph.value(fragment["numeric_state"])["slots"]
            domains[channel] = (slot, slots, images, defaultdict(dict))
    return domains


def check_partition(images, slots, retained, usage):
    """Verify one port, predicate and semantic, including distinct outcomes."""
    missing = images.keys() - retained.keys()
    if not missing:
        return 0
    def absent_ports(ports):
        return tuple(n for n in ports if n and n.startswith("definition-role/") and slots.get(n) == 0)

    available = set()
    for key in retained:
        ports, value, proven = images[key]
        if not absent_ports(ports) and type(value) is int and proven:
            available.add(value)
    mixed = 0
    for key in missing:
        ports, value, proven = images[key]
        refs = absent_ports(ports)
        require(refs and len(refs) == sum(bool(n) for n in ports), "Dropped live or unreadable input")
        require(proven and type(value) is int and value in available, "No independent same-value prediction")
        mixed += int("" in ports)
        usage[refs] += 1
    return mixed


def retained_reasons(images, slots, retained, absent):
    """Classify residual named inputs without treating an outside zero as a meter."""
    available = {value for key in retained for ports, value, proven in [images[key]]
                 if proven and type(value) is int and not absent.intersection(ports)}
    reasons = Counter()
    for key in retained:
        ports, value, proven = images[key]
        roles = {name for name in ports if name.startswith("definition-role/")}
        if not roles or not roles <= absent:
            continue
        if any(type(slots.get(k)) is not int or slots[k] != 0 for k in roles):
            reason = "unread_or_nonzero_slot"
        elif any(k and k not in absent for k in ports):
            reason = "other_named_operand"
        elif not proven or type(value) is not int:
            reason = "unproven_value"
        elif value not in available:
            reason = "no_same_value_in_partition"
        else:
            reason = "same_value_requires_eligibility_review"
        reasons[reason] += 1
    return reasons


def audit_action(public, row, decision, notice, predecessors):
    domains = count_domains(public, row)
    retained = 0
    used = Counter()
    for q in effect_declaration_rows(public, decision):
        if not q["channel"].startswith("count-"):
            continue
        slot, _, images, groups = domains[q["channel"]]
        key = wire(q["expression"])
        require(q["port"] == slot and key in images and q["value"] == images[key][1],
                "Altered forecast expression or slot")
        bucket = groups[q["predicate"], q["semantics"]]
        require(key not in bucket, "Repeated expression in one predicate and semantic")
        bucket[key] = q["value"]
        roles = tuple(n for n in images[key][0] if n.startswith("definition-role/"))
        if roles:
            used[roles] += 1
        retained += 1
    usage = Counter()
    origins = meter_input_sources(public, row, used, predecessors, include_absent=True) or {}
    absent = set(origins.get("absent_role_ids", []))
    reasons = Counter()
    mixed = expected = 0
    for _, slots, images, groups in domains.values():
        predicates = {p for p, _ in groups}
        require(groups and set(groups) == {(p, s) for p in predicates for s in ("sufficient", "total")},
                "Unrepresented count port or semantic")
        expected += len(images) * len(groups)
        for bucket in groups.values():
            mixed += check_partition(images, slots, bucket, usage)
            if absent:
                reasons.update(retained_reasons(images, slots, bucket, absent))
    require(sum(reasons.values()) == origins.get("absent_display_queries", 0),
            "Missing retained meter input")
    sources = meter_input_sources(public, row, usage, predecessors)
    omitted = sum(usage.values())
    require(sources and sources["manifest"] == row["evidence"]["dispatch"] and
            sources["absent_display_queries"] == omitted == expected-retained == notice["dormant"] and
            retained == decision["query_composition"]["count_queries"] and mixed == notice["mixed"] and
            notice["before_filter"] == decision["query_composition"]["queries"] + omitted,
            "Omissions disagree with the actual frame, source or frozen port product")
    return dict(event=row["event"], decision_sha256=row["evidence"]["decision_sha256"], domains=len(domains),
                expected_count=expected, retained_count=retained, omitted=omitted, mixed=mixed,
                role_sources=sources, notice=notice, retained_absent=dict(reasons))


def audit(public):
    progress = live_cognitive_progress(public, verify_receipts=True)
    require(progress and progress["committed_counts_match"], "Unsettled prefix")
    checked, predecessors = [], {}
    for step, row in enumerate(progress["confirmed_actions"], 1):
        require(row["source"] == "committed_verdict", "Open action")
        if predecessors and row["before"] != next(reversed(predecessors)):
            predecessors.clear()
        evidence = row["evidence"]
        raw = verified_bytes(public, Path("decisions") / (row["command"] + ".json"), evidence["decision_sha256"])
        decision = expand_ranking_attempts(json.loads(raw))
        work = (decision.get("scalar_supplement") or {}).get("work", decision["scalar_work"])
        votes = [v for v in work["competition"] if tuple(v["action"]) == action_key(evidence["action"])]
        require(len(votes) == 1, "No unique selected candidate")
        notice = votes[0].get("meter_activation")
        if notice and notice["version"] in (2, 3) and notice["dormant"]:
            require(not any(g["withdrawn"] for g in votes[0].get("attempts", ())),
                    "Complete-product audit needs an original port product without withdrawals")
            checked.append(dict(step=step, **audit_action(public, row, decision, notice, predecessors)))
        predecessors[row["event"]] = row["before"]
    require(checked, "No reduced v2 or v3 dispatch")
    return dict(manifest=progress["receipt_verification"]["manifest"], checked=checked,
                omitted=sum(a["omitted"] for a in checked))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = audit(args.public)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(len(result["checked"]), result["omitted"])
