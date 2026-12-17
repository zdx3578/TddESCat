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


def readers(public, row, decision, *, projections=None):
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
        isolated = {} if decision.get("source_capability_version") == 1 or projections is not None else None
        portfolio, images = count_image_reads(graph, effect, graph.named(part), lineage=lineage, singletons=isolated)
        bases = graph.value(choice["count_bases"])
        check_count_sources(rule[4], bases, claims, portfolio, images,
                            singletons=isolated if decision.get("source_capability_version") == 1 else None)
        outer = {r["predicate"]: set(r["reads"]) for r in bases}
        for q in claims:
            base = outer[q["predicate"]]
            key = digest(q["expression"])
            origin = dict(lineage[key], outer=base)
            if isolated is not None and key in isolated and not q["relation_reads"]:
                if projections is not None:
                    projections[q["query_ref"]] = (base | images[key], base | isolated[key])
                if decision.get("source_capability_version") == 1:
                    origin.pop("calibration", None)
            yield q, base | portfolio, origin
    if next(declarations, None) is not None:
        raise ValueError("Unaccounted declarations")


class ActionSources:
    """Reuse only the classification of a set in one frozen receipt prefix.

    Compare event-set and confirmation-group multiplicities. No two reset or
    missing references are interchangeable, even when both are unresolved.
    Raw query counts and per-formula attributions are still charged in explain.
    """
    def __init__(self, groups, group):
        self.groups, self.group = groups, group
        self.classes = {}
        self.direct = Counter()

    def classify(self, refs):
        if refs not in self.classes:
            self.classes[refs] = self.groups.classify(self.group, refs)[0]
        return self.classes[refs]

    def compare(self, refs, portfolio):
        if not refs <= portfolio:
            raise ValueError("A direct read is outside the frozen portfolio")
        self.direct[refs] += 1
        return self.classify(frozenset(portfolio)), self.classify(refs)

    def pressure(self):
        by_event, by_group = Counter(), Counter()
        for refs in self.direct:
            key = frozenset(("group", group) if (group := self.groups.receipts.get(ref)) is not None
                            else ("unresolved", ref) for ref in refs)
            status = self.classes[refs]
            by_event[status] += 1
            by_group[status, key] += self.direct[refs]
        return dict(read_sets=len(self.direct), disjoint_read_sets=by_event["disjoint_recorded_reads"],
                    event_sets_by_status=by_event, group_sets_by_status=Counter(status for status, _ in by_group),
                    source_requests=2 * self.direct.total(), source_classifications=len(self.classes),
                    largest_event_set_multiplicity=max(self.direct.values(), default=0))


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
        check = json.loads(verified_bytes(public, Path("checks") / name.name, evidence["check_sha256"]))
        group = check["coverage"]["confirmation_group"]
        direct, broad, changes, unknown, overlaps = (Counter() for _ in range(5))
        sources = ActionSources(groups, group)
        narrower = factored = 0
        for q, portfolio, origins in readers(public, action, decision):
            refs = frozenset(q["reads"])
            before, after = sources.compare(refs, portfolio)
            factored += origins is not None
            narrower += refs != portfolio
            direct[after] += 1
            broad[before] += 1
            if before != after:
                changes[before + "_to_" + after] += 1
            if after == "unresolved":
                missing = {r for r in refs if groups.receipts.get(r) is None}
                unknown[source_label(origins, missing, channel_family(q["channel"]))] += 1
            elif after == "overlap":
                shared = {r for r in refs if groups.receipts.get(r) == group}
                overlaps[source_label(origins, shared, channel_family(q["channel"]))] += 1
        result.append(dict(step=i, event=event, group=group, direct=direct, portfolio=broad, changes=changes,
                           unresolved=unknown, overlap=overlaps, factored=factored, narrower=narrower,
                           **sources.pressure()))
        groups.register(event, group)
    totals = {k: dict(sum((r[k] for r in result), Counter())) for k in
              ("direct", "portfolio", "changes", "unresolved", "overlap", "event_sets_by_status", "group_sets_by_status")}
    for key in ("read_sets", "disjoint_read_sets", "factored", "narrower", "source_requests", "source_classifications"):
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
