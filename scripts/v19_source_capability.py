"""Independently replay the frozen declaration-to-source mapping of each paid receipt.

No grant, scope or causal confidence is inferred from distinct source sets.
The projected column on an older capture is a read-only counterfactual.
"""
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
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


_SOURCE_STAGES = ("probe", "construction", "evaluation", "recovery")


def _check_source_stages(record, direct, uses):
    """Reconcile disjoint timers without expanding claims again.

    Only a sealed declaration can hit the identity index. Eligibility readers
    always pay for their own canonical keys, even on a shared proof.
    """
    stages = record["stages"]
    requests = record["requests"]
    total = requests + uses
    built, solved = record["construction_count"], record["executions"]
    counts = dict(probe=dict(requests=total, identity_hits=total-built, key_hits=built-solved),
                  construction=dict(requests=built), evaluation=dict(requests=solved),
                  recovery=dict(requests=total, declarations=requests, eligibility=uses))
    if (not isinstance(stages, dict) or set(stages) != {"version", *_SOURCE_STAGES}
            or type(stages["version"]) is not int or stages["version"] != 1 or built < direct + uses):
        raise ValueError("Invalid source stage contract or identity reuse")
    elapsed = 0
    for phase, required in counts.items():
        item = stages[phase]
        if (not isinstance(item, dict) or set(item) != {"ns", *required}
                or not all(map(_natural, item.values()))
                or any(item[key] != n for key, n in required.items())
                or not item["requests"] and item["ns"]):
            raise ValueError("Inconsistent source stage count or timing")
        elapsed += item["ns"]
    if elapsed != record["service_ns"] or stages["evaluation"]["ns"] != record["execution_ns"]:
        raise ValueError("Source stage timers do not reconcile")
    return stages


def _stage_totals(rows):
    # Legacy receipts have no stage measurement, not four zero costs.
    measured = [row["ordinary"]["stages"] for row in rows if "stages" in row["ordinary"]]
    if not measured:
        return {}
    totals = {phase: {k: sum(record[phase][k] for record in measured) for k in measured[0][phase]}
              for phase in _SOURCE_STAGES}
    return dict(stages=dict(version=1, measured=len(measured), unmeasured=len(rows)-len(measured), **totals))


def check_source_capability(version, groups, event, decision, check, *, derivations=0):
    """One occupied ordinal per declaration, with exact witness and missing-source identities."""
    if (type(version) is not int or version not in (0, 1)
            or type(decision.get("source_capability_version", 0)) is not int
            or decision.get("source_capability_version", 0) != version
            or bool(version) != ("source_independence" in check)):
        raise ValueError("Source capability changed between launch, dispatch and settlement")
    if (type(derivations) is not int or derivations not in (0, 1, 2, 3) or (derivations and not version)
            or type(decision.get("origin_derivations_version", 0)) is not int
            or decision.get("origin_derivations_version", 0) != derivations):
        raise ValueError("Changed origin routing contract")
    if not version:
        return None
    record = check["source_independence"]
    if (not isinstance(groups, ConfirmationGroups) or event not in groups
            or not isinstance(record, dict) or record.get("version") != 1 or type(record["version"]) is not int
            or ("derivations" in record) != bool(derivations)
            or (not derivations and record["steps"] != _STEPS)
            or any(type(s["version"]) is not int for s in record["steps"])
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
    for slot, proof in enumerate(proofs, 1):
        refs = tuple(proof["reads"])
        if refs in seen or proof != _assessment(groups, event, refs):
            raise ValueError(f"Duplicate or inaccurate source witness at slot {slot}")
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
                raise ValueError(f"Source witness belongs to another declaration at slot {slot} claim {i+1}")
        position += count
    if position != requests or any(not n and i not in direct for i, n in enumerate(uses, 1)):
        raise ValueError("Missing or unclaimed source evidence")
    result = dict(requests=requests, executions=executions, read_sets=len(direct),
                  constructions=record["construction_count"], eligibility=sum(uses),
                  shared_eligibility=sum(uses[i - 1] for i in direct), direct=dict(answers),
                  setup_ns=record["setup_ns"], service_ns=record["service_ns"], execution_ns=record["execution_ns"])
    if derivations:
        from scripts.v21_origin_derivations import checked_calls
        prices = None
        if derivations in (2, 3):
            from scripts.v21_origin_prices import OriginPrices
            if not hasattr(groups, "origin_prices"):
                groups.origin_prices = OriginPrices(derivations)
            prices = groups.origin_prices
            if prices.version != derivations:
                raise ValueError("Changed origin price history")
        result["derivations"] = checked_calls(record, _STEPS, prices=prices)
    if "stages" in record or derivations:
        result["stages"] = _check_source_stages(record, len(direct), result["eligibility"])
    return result


def isolated_first_pair(rows, reset, first):
    """Only a unique, ordinary first training row may explain the RESET as its input."""
    affected = [row for row in rows if reset in row["reads"]]
    return (len(affected) == 1 and affected[0]["event"] == first
            and len(affected[0]["reads"]) == 2 and set(affected[0]["reads"]) == {reset, first})


def reduced_training_proof(rows, expr, attached, generated):
    """Counterfactual for one frozen scalar reader. Never changes its authorization."""
    from scripts.v18_numeric_cover import term_proofs
    from tests.bench.v14_numeric_process import digest, integer_program

    if not rows:
        return "no_remaining_row"
    positive = False
    for row in rows:
        features = row["state"]["features"]
        if any(name in features and features[name] != value for name, value in expr["guard"]):
            continue
        if any(name not in features for name, _ in expr["guard"]):
            return "unreadable"
        value = integer_program(int(expr["code"]), iter(expr["ports"]), row["before"], row["state"]["slots"])
        if value is None or row["after"] is None:
            return "unreadable"
        if value != row["after"]:
            return "counterexample"
        positive = True
    if not positive:
        return "no_positive"
    if not expr["guard"]:
        return "same_unconditional_rule"
    if attached is None:
        return "fits_without_original_cover"
    key = expr["code"], tuple(expr["ports"])
    if key not in generated:
        generated[key] = term_proofs(rows, expr["code"], expr["ports"])
    rebuilt = generated[key].get(digest(expr))
    if rebuilt is None:
        return "cover_not_derived"
    return "same_guard_proof" if digest(rebuilt) == digest(attached) else "same_guard_new_witness"


def record_reset_reader(stats, verdict, q, label, origins, missing, first_after_reset, candidates, formulas):
    """Distinguish an unknown group from an unreadable outcome and a missing authority."""
    from tests.bench.v14_numeric_process import digest

    status = verdict["status"]
    observation = "observed" if verdict["observable"] else "unreadable"
    stats["reset_verdict"][status] += 1
    stats["observation"][observation] += 1
    if status == "unknown":
        stats["unknown_verdict_observation"][observation] += 1
    stats["authorization_input"]["origin_present" if q.get("qualification_origin")
                                 else "no_qualification_origin"] += 1
    if not origins or len(missing) != 1 or not missing <= origins["training"]:
        stats["pair_scope"]["other_readers"] += 1
        return
    reset, = missing
    first = first_after_reset.get(reset)
    dependencies = sorted(k for k, reads in origins.items() if k != "training" and first in reads)
    references = "+".join(dependencies) if dependencies else "none_registered"
    scope = q["numeric_scope"]
    formula = digest(q["expression"])
    formulas[scope, formula] = q["expression"]
    candidates[scope][formula, reset, label, references, status, observation] += 1


def first_pair_review(public, action, declared, candidates, formulas, first_after_reset, stats):
    """Inspect only the direct count scopes citing an initial frame in training.

    The status counters use original declaration multiplicities. Rebuilding
    a scalar expression is charged just once within its exact dispatch scope.
    """
    if not candidates:
        return
    from scripts.check_v13_process import public_response
    from scripts.v14_public_prefix import public_blob, read_public_check
    from scripts.v18_numeric_cover import checked_rows, source_evidence_reader
    from scripts.v18_numeric_dispatch import DispatchGraph, check_frontier
    from scripts.v19_query_cost import verified_bytes
    from tests.bench.v14_numeric_process import components, digest

    @lru_cache(maxsize=None)
    def receipt(ref):
        packet = json.loads((public / "events" / (ref + ".json")).read_bytes())
        if packet["event_id"] != ref or packet["completion"] != "confirmed":
            raise ValueError("Unbound training receipt")
        return packet, public_response(public, packet)

    @lru_cache(maxsize=None)
    def components_at(ref):
        return components(receipt(ref)[1]["frame"][-1])

    evidence_at = source_evidence_reader(lambda ref: read_public_check(public, receipt(ref)[0]["command_ref"] + ".json",
                                                                     revision_headers=True))
    evidence, event = action["evidence"], receipt(action["event"])[0]
    file = action["command"] + ".json"
    prediction = json.loads(verified_bytes(public, Path("predictions") / file, evidence["seal"]["prediction_sha256"]))
    epoch = json.loads(public_blob(public, evidence["dispatch"]))
    graph = DispatchGraph(epoch["graph"], lambda key: public_blob(public, key))
    scopes, calibrated = defaultdict(list), {}
    for q in declared:
        if q.get("numeric_scope") in candidates:
            scopes[q["numeric_scope"]].append(q)
    for forecast in graph.forecasts(event, evidence["decision_sha256"]):
        group = graph.named(forecast)
        choice = graph.named(group["choice"])
        if "count_bases" not in choice:
            continue
        first = next(graph.receipt_claims(group["claims"]), None)
        if first is None:
            continue
        key = digest([first["definition_version"], first["port"], first["channel"]])
        if key not in candidates:
            continue
        batch = candidates.pop(key)
        scope = prediction["predicted_values"]["numeric-scope-" + key]
        rule = graph.struct(choice["model"], "JointMechanism", 11)
        model, = graph.vector(rule[2])
        fragment, = graph.vector(choice["fragments"])
        effect = graph.struct(model, "EffectModel", 11)
        rows, reason = check_frontier(graph, effect, graph.named(fragment), scopes[key], scope)
        if not rows:
            stats["pair_scope"][reason or "unreadable_scope"] += sum(batch.values())
            continue
        checked_rows(rows, scope, event, receipt, evidence_at, components_at, calibrated)
        proofs = {digest(p["expression"]): p for p in scope["guard_covers"]["proofs"]}
        reduced, results, generated = {}, {}, defaultdict(dict)
        for (formula, reset, label, references, verdict, observation), count in batch.items():
            origin = first_after_reset.get(reset)
            if not origin or not isolated_first_pair(rows, reset, origin):
                stats["pair_scope"]["not_unique_pair"] += count
                continue
            if origin not in reduced:
                if (receipt(reset)[0]["action"]["id"] != 0 or receipt(origin)[0]["before_ref"] != reset
                        or receipt(origin)[0]["action"] != event["action"]):
                    raise ValueError("A first training frame does not belong to its historical action")
                reduced[origin] = [r for r in rows if r["event"] != origin]
                stats["work"]["pair_scopes"] += 1
            expr = formulas[key, formula]
            if (origin, formula) not in results:
                results[origin, formula] = reduced_training_proof(
                    reduced[origin], expr, proofs.get(formula), generated[origin])
                stats["work"]["formula_replays"] += 1
                stats["formula_replay"][results[origin, formula]] += 1
            outcome = results[origin, formula]
            category = "pre_frame_only" if label == "training" else "also_other_inputs"
            stats["pair_scope"][category] += count
            stats[category + "_replay"][outcome] += count
            stats[category + "_observation"][observation] += count
            stats["pair_verdict"][verdict] += count
            stats["pair_replay"][outcome] += count
            stats["pair_remaining_dependencies"][references] += count
    if candidates:
        raise ValueError("A RESET training reader has no matching dispatch")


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
    groups.allow_empty = session.get("confirmation_source_version", 0) < 2
    resets = {r["event"] for r in progress["confirmed_resets"]}
    first_after_reset = {a["before"]: a["event"] for a in actions if a["before"] in resets}
    rows = []
    frame_totals = defaultdict(Counter)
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
        declared = list(effect_declaration_rows(public, decision))
        check = expand_effect_verdicts(check, declared, evidence["decision_sha256"])
        if version:
            result = check_source_capability(version, groups, event, dict(decision, effect_declarations=declared),
                                             check, derivations=session.get("origin_derivations_version", 0))
        actual, broad, projected, unresolved, changes = (Counter() for _ in range(5))
        with_output = with_origin = 0
        projections, cache = {}, {}
        frame_stats, candidates, formulas = defaultdict(Counter), defaultdict(Counter), {}
        unknown_sets, direct_sets = set(), set()

        def classify(refs):
            identity = frozenset(refs)
            if identity not in cache:
                cache[identity] = _assessment(groups, event, identity)
            return cache[identity]

        stream = readers(public, action, decision, projections=projections)
        for (q, _, origins), verdict in zip(stream, check["effect_query_checks"], strict=True):
            if q["query_ref"] != verdict["query_ref"]:
                raise ValueError("A source reader has a different effect verdict")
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
                    label = source_label(origins, absent, channel_family(q["channel"]))
                    unresolved[label] += 1
                    record_reset_reader(frame_stats, verdict, q, label, origins, absent,
                                        first_after_reset, candidates, formulas)
            prior, candidate = projections.pop(q["query_ref"], (refs, refs))
            a, b = classify(prior)["status"], classify(candidate)["status"]
            broad[a] += 1
            projected[b] += 1
            if a != b:
                changes[f"{a}_to_{b}"] += 1
        if projections or (result and (result["direct"] != actual or result["read_sets"] != len(direct_sets))):
            raise ValueError("Reported source pressure differs from independent per-claim replay")
        first_pair_review(public, action, declared, candidates, formulas, first_after_reset, frame_stats)
        if sum(frame_stats["pair_scope"].values()) + unresolved["non_reset_missing"] != actual["unknown"]:
            raise ValueError("Unaccounted unresolved source")
        for field, counts in frame_stats.items():
            frame_totals[field].update(counts)
        rows.append(dict(step=i, event=event, group=groups[event], ordinary=result, actual=dict(actual),
                         reset_training=dict(frame_stats),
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
        totals["ordinary"].update(_stage_totals(rows))
    totals["reset_training"] = dict(frame_totals)
    return dict(version=version, actions=len(rows), totals=totals, steps=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--legacy", action="store_true")
    args = parser.parse_args()
    args.output.write_text(json.dumps(review_source_capability(args.public, legacy=args.legacy), indent=2) + "\n")
