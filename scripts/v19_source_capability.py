"""Independently replay the frozen declaration-to-source mapping of each paid receipt.

No grant, scope or causal confidence is inferred from distinct source sets.
The projected column on an older capture is a read-only counterfactual.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.v14_effect_alternatives import (
    ConfirmationGroups, record_confirmation_group, source_assessment,
)

_STEPS = [
    dict(name="read_confirmation_origins", output="origins", inputs=["groups", "event", "sources"],
         kind="executable_algorithm", effect="pure", version=1),
    dict(name="assess_source_independence", output="source_independence", inputs=["origins", "event", "sources"],
         kind="executable_algorithm", effect="pure", version=1),
]


def _natural(n):
    return type(n) is int and n >= 0


def _assessment(groups, event, reads):
    answer = source_assessment(groups, event, reads)
    return dict(reads=sorted(set(reads)), status=answer["source_status"], group=groups[event],
                missing=answer["missing_sources"], overlap=answer["overlapping_sources"],
                source_groups=answer["source_groups"])


def check_source_capability(version, groups, event, decision, check):
    """One occupied ordinal per declaration, with exact witness and missing-source identities."""
    if (type(version) is not int or version not in (0, 1)
            or type(decision.get("source_capability_version", 0)) is not int
            or decision.get("source_capability_version", 0) != version
            or bool(version) != ("source_independence" in check)):
        raise ValueError("Source capability changed between launch, dispatch and settlement")
    if not version:
        return None
    record = check["source_independence"]
    if (not isinstance(groups, ConfirmationGroups) or event not in groups
            or not isinstance(record, dict) or record.get("version") != 1 or type(record["version"]) is not int
            or record["steps"] != _STEPS or any(type(s["version"]) is not int for s in record["steps"])
            or check["event_ref"] != event or record["event"] != event
            or record["group"] != groups[event] or record["group"] != check["coverage"]["confirmation_group"]):
        raise ValueError("Wrong source capability, version, group or receipt")
    proofs, uses = record["proofs"], record["eligibility"]
    declarations = decision.get("effect_declarations", ())
    requests, executions = record["requests"], record["executions"]
    if (not all(_natural(record[k]) for k in ("setup_ns", "execution_ns", "service_ns",
                                             "construction_count", "executions", "requests"))
            or not all(map(_natural, uses)) or len(proofs) != len(uses) or executions != len(proofs)
            or record["execution_ns"] > record["service_ns"] or requests != len(declarations)
            or requests != len(check["effect_query_checks"])
            or not executions <= record["construction_count"] <= requests + sum(uses)
            or record["consumers"] != ({"eligibility": sum(uses)} if sum(uses) else {})
            or not all(map(_natural, record["consumers"].values()))):
        raise ValueError("Inconsistent physical source work or declaration coverage")
    seen = set()
    for proof in proofs:
        refs = tuple(proof["reads"])
        if refs in seen or proof != _assessment(groups, event, refs):
            raise ValueError("Duplicate or inaccurate source witness")
        seen.add(refs)
    answers, direct = Counter(), set()
    position = previous = 0
    for slot, count in record["runs"]:
        if (type(slot) is not int or type(count) is not int or slot == previous or not 1 <= slot <= executions
                or not 0 < count <= requests - position):
            raise ValueError("Invalid source-to-declaration interval")
        previous = slot
        direct.add(slot)
        proof = proofs[slot - 1]
        answers[proof["status"]] += count
        for i in range(position, position + count):
            q = declarations[i]
            if (q["query_ref"] != check["effect_query_checks"][i]["query_ref"]
                    or proof["reads"] != sorted(set(q["reads"]))):
                raise ValueError("Source witness belongs to another declaration")
        position += count
    if position != requests or any(not n and i not in direct for i, n in enumerate(uses, 1)):
        raise ValueError("Missing or unclaimed source evidence")
    return dict(requests=requests, executions=executions, read_sets=len(direct),
                constructions=record["construction_count"], eligibility=sum(uses),
                shared_eligibility=sum(uses[i - 1] for i in direct), direct=dict(answers),
                setup_ns=record["setup_ns"], service_ns=record["service_ns"], execution_ns=record["execution_ns"])


def review_source_capability(public: Path, *, legacy=False):
    """Verify original per-formula inputs, including incidental calibration and all dual-role events."""
    from scripts.v14_public_prefix import effect_declaration_rows, expand_effect_verdicts, live_cognitive_progress
    from scripts.v19_query_cost import channel_family, verified_bytes
    from tests.bench.v19_count_sources import readers, source_label

    progress = live_cognitive_progress(public, verify_receipts=True)
    actions = progress["confirmed_actions"]
    if not progress["committed_counts_match"] or any(r["source"] != "committed_verdict" for r in actions):
        raise ValueError("Incomplete public source ledger")
    session = json.loads((public / "learning" / "session.json").read_bytes())
    version = session.get("source_capability_version", 0)
    if not legacy and not version:
        raise ValueError("No ordinary source capability in this build")
    groups, events = ConfirmationGroups(), {}
    resets = {r["event"] for r in progress["confirmed_resets"]}
    rows = []
    for i, action in enumerate(actions, 1):
        event, evidence = action["event"], action["evidence"]
        name = action["command"] + ".json"
        decision = json.loads(verified_bytes(public, Path("decisions") / name, evidence["decision_sha256"]))
        check = json.loads(verified_bytes(public, Path("checks") / name, evidence["check_sha256"]))
        if (decision.get("count_expression_reads_version") != 1 or decision["command_id"] != action["command"]
                or decision["before_ref"] != action["before"] or decision["action"] != evidence["action"]
                or check["event_ref"] != event or event in events or event in resets):
            raise ValueError("Wrong count ledger, receipt or public assignment")
        current = dict(event_id=event, action=evidence["action"], before_ref=action["before"])
        events[event] = current
        record_confirmation_group(groups, current, decision, check, lambda ref: (events[ref], None))
        result = None
        if version:
            declared = list(effect_declaration_rows(public, decision))
            check = expand_effect_verdicts(check, declared, evidence["decision_sha256"])
            result = check_source_capability(version, groups, event, dict(decision, effect_declarations=declared), check)
        actual, broad, projected, unresolved, changes = (Counter() for _ in range(5))
        with_output = with_origin = 0
        projections, cache = {}, {}
        unknown_sets, direct_sets = set(), set()

        def classify(refs):
            identity = frozenset(refs)
            if identity not in cache:
                cache[identity] = _assessment(groups, event, identity)
            return cache[identity]

        for q, _, origins in readers(public, action, decision, projections=projections):
            # A separated declaration alone does not trigger a control
            # reader. Count its frozen prerequisites independently of uses.
            with_output += bool(q.get("output_reads"))
            with_origin += q.get("qualification_origin") is not None
            refs = frozenset(q["reads"])
            direct_sets.add(refs)
            proof = classify(refs)
            actual[proof["status"]] += 1
            if proof["status"] == "unknown":
                unknown_sets.add(refs)
                absent = set(proof["missing"])
                if not absent <= resets:
                    unresolved["non_reset_missing"] += 1
                else:
                    unresolved[source_label(origins, absent, channel_family(q["channel"]))] += 1
            prior, candidate = projections.pop(q["query_ref"], (refs, refs))
            a, b = classify(prior)["status"], classify(candidate)["status"]
            broad[a] += 1
            projected[b] += 1
            if a != b:
                changes[f"{a}_to_{b}"] += 1
        if projections or (result and (result["direct"] != actual or result["read_sets"] != len(direct_sets))):
            raise ValueError("Reported source pressure differs from independent per-claim replay")
        rows.append(dict(step=i, event=event, group=groups[event], ordinary=result, actual=dict(actual),
                         before_projection=dict(broad), projected=dict(projected), transitions=dict(changes),
                         declarations_with_output_reads=with_output, declarations_with_qualification_origin=with_origin,
                         unknown_origins=dict(unresolved), read_sets=len(direct_sets), unknown_sets=len(unknown_sets)))
    totals = {k: dict(sum((Counter(r[k]) for r in rows), Counter()))
              for k in ("actual", "before_projection", "projected", "transitions", "unknown_origins")}
    totals.update({k: sum(r[k] for r in rows) for k in (
        "read_sets", "unknown_sets", "declarations_with_output_reads", "declarations_with_qualification_origin")})
    if version:
        totals["ordinary"] = {k: sum(r["ordinary"][k] for r in rows) for k in
                              ("requests", "executions", "constructions", "eligibility", "shared_eligibility",
                               "service_ns", "setup_ns", "execution_ns")}
    return dict(version=version, actions=len(rows), totals=totals, steps=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--legacy", action="store_true")
    args = parser.parse_args()
    args.output.write_text(json.dumps(review_source_capability(args.public, legacy=args.legacy), indent=2) + "\n")
