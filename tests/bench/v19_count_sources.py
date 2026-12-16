"""Compare formula evidence with its own frozen portfolio on the same dispatch.

Counts are statements, never causal votes. Each unresolved statement receives
one composite label, including *all* roles by which the unknown event entered.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.v14_public_prefix import effect_declaration_rows, live_cognitive_progress, public_blob
from scripts.v18_numeric_dispatch import DispatchGraph, count_image_reads, check_count_sources
from scripts.v19_query_cost import GroupEvidence, channel_family, verified_bytes
from tests.bench.v14_numeric_process import digest


def source_label(origins, problematic, fallback):
    if not origins:
        return fallback
    labels = [name for name, refs in origins.items() if refs & problematic]
    if not labels or not problematic <= set().union(*origins.values()):
        raise ValueError("Unexplained source of a count statement")
    return "+".join(sorted(labels))


def readers(public, row, decision):
    evidence = row["evidence"]
    epoch = json.loads(public_blob(public, evidence["dispatch"]))
    if (epoch["event"] != row["before"] or epoch["changes"]["phase"] != "dispatch"
            or epoch["response"] != evidence["seal"]["before_response"]):
        raise ValueError("Count statement came from another dispatch")
    graph = DispatchGraph(epoch["graph"], lambda key: public_blob(public, key))
    event = dict(before_ref=row["before"], action=evidence["action"])
    declarations = iter(effect_declaration_rows(public, decision))
    for forecast in graph.forecasts(event, evidence["decision_sha256"]):
        group = graph.named(forecast)
        choice = graph.named(group["choice"])
        claims = []
        for ticket in graph.receipt_claims(group["claims"]):
            q = next(declarations, None)
            if (not q or ticket["query_ref"] != q["query_ref"]
                    or graph.value(ticket["reads"]) != q["reads"]):
                raise ValueError("Mismatched dispatch reader")
            claims.append(q)
        if "count_bases" not in choice:
            for q in claims:
                yield q, set(q["reads"]), None
            continue
        rule = graph.struct(choice["model"], "JointMechanism", 11)
        model, = graph.vector(rule[2])
        part, = graph.vector(choice["fragments"])
        effect = graph.struct(model, "EffectModel", 11)
        lineage = {}
        portfolio, images = count_image_reads(graph, effect, graph.named(part), lineage=lineage)
        bases = graph.value(choice["count_bases"])
        check_count_sources(rule[4], bases, claims, portfolio, images)
        outer = {r["predicate"]: set(r["reads"]) for r in bases}
        for q in claims:
            base = outer[q["predicate"]]
            yield q, base | portfolio, dict(lineage[digest(q["expression"])], outer=base)
    if next(declarations, None) is not None:
        raise ValueError("Unaccounted declarations")


def explain(public, actions, boundaries):
    groups = GroupEvidence()
    for r in boundaries:
        groups.register_reset(r["event"], r["kind"])
    result = []
    for i, action in enumerate(actions, 1):
        event, evidence = action["event"], action["evidence"]
        name = Path("decisions") / (action["command"] + ".json")
        decision = json.loads(verified_bytes(public, name, evidence["decision_sha256"]))
        if decision.get("count_expression_reads_version") != 1:
            raise ValueError("Formula-level evidence not recorded")
        group = (decision.get("repeat_confirmation") or {}).get("group", event)
        direct, broad, changes, unknown, overlaps = (Counter() for _ in range(5))
        read_sets, independent = set(), set()
        narrower = factored = 0
        for q, portfolio, origins in readers(public, action, decision):
            refs = frozenset(q["reads"])
            if not refs <= portfolio:
                raise ValueError("A direct read is outside the frozen portfolio")
            factored += origins is not None
            narrower += refs != portfolio
            before = groups.classify(group, portfolio)[0]
            after = groups.classify(group, refs)[0]
            read_sets.add(refs)
            direct[after] += 1
            broad[before] += 1
            if before != after:
                changes[before + "_to_" + after] += 1
            if after == "disjoint_recorded_reads":
                independent.add(refs)
            elif after == "unresolved":
                missing = {r for r in refs if groups.receipts.get(r) is None}
                unknown[source_label(origins, missing, channel_family(q["channel"]))] += 1
            elif after == "overlap":
                shared = {r for r in refs if groups.receipts.get(r) == group}
                overlaps[source_label(origins, shared, channel_family(q["channel"]))] += 1
        groups.register(event, group)
        result.append(dict(step=i, event=event, group=group, direct=direct, portfolio=broad, changes=changes,
                           unresolved=unknown, overlap=overlaps, read_sets=len(read_sets),
                           disjoint_read_sets=len(independent), factored=factored, narrower=narrower))
    totals = {k: dict(sum((r[k] for r in result), Counter())) for k in
              ("direct", "portfolio", "changes", "unresolved", "overlap")}
    for key in ("read_sets", "disjoint_read_sets", "factored", "narrower"):
        totals[key] = sum(r[key] for r in result)
    return dict(events=len(result), totals=totals, steps=result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("cost", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    progress = live_cognitive_progress(args.public, verify_receipts=True)
    rows = progress["confirmed_actions"]
    costs = json.loads(args.cost.read_bytes())
    if not progress["committed_counts_match"] or any(r["source"] != "committed_verdict" for r in rows):
        raise ValueError("Unsettled action in count audit")
    result = explain(args.public, rows, progress["confirmed_resets"])
    for r, c in zip(result["steps"], costs["actions"], strict=True):
        if r["event"] != c["event"] or r["group"] != c["confirmation_group"] or sum(r["direct"].values()) != c["queries"]:
            raise ValueError("Cost report covers different evidence")
    if result["totals"]["direct"] != costs["group_evidence"]["query_read_overlap"]:
        raise ValueError("Count audit and ordinary evidence disagree")
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
