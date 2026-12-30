"""Compare paid count-port distinctions under two numerical grammars.

Input is a pair of public directories, each validated through its own committed
journal. Equal projected readings can arise from different rules, predicates,
proofs and training events. This projection must never qualify a controller or
discard a competing explanation.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.v22_ranking_attempts import expand_ranking_attempts
from scripts.v14_public_prefix import (
    coverage_triples, effect_declaration_rows, expand_effect_verdicts, live_cognitive_progress,
)
from scripts.v19_query_cost import candidate_pressure, channel_family, verified_bytes, wire
from tests.bench import measurement_audit as meter
from tests.bench.v14_numeric_process import digest
from tests.bench.v19_window_evidence import compare, prefix

FIELDS = ("channel", "operand", "binding", "phase", "window", "semantics", "guard", "holds", "value")
# Count each published row even if the observable projection already exists.
# These fields are copied literally. In particular never unify two historical
# role owners or drop a relation read on the basis of a matching pixel value.
BRANCH_FIELDS = ("port", "predicate", "expression", "definition_reads", "relation_reads")


def difference(left, right):
    def summarize(keys):
        return Counter(status for _, status in keys)

    return dict(shared=summarize(left & right), lost=summarize(left - right), added=summarize(right - left))


def branch_key(q, indices):
    # Only the current before-frame and earlier events have aligned ordinals.
    return wire([*(q[k] for k in BRANCH_FIELDS), sorted(indices[event] for event in q["reads"])])


def branch_difference(left, right):
    def summarize(counts):
        result = Counter()
        for ((_, status), _), multiplicity in counts.items():
            result[status] += multiplicity
        return result

    return dict(shared=summarize(left & right), lost=summarize(left - right), added=summarize(right - left))


def rows(public, steps):
    progress = live_cognitive_progress(public, verify_receipts=True)
    actions = progress["confirmed_actions"][:steps]
    if len(actions) != steps or any(a["source"] != "committed_verdict" for a in actions):
        raise ValueError("Comparison requires a committed prefix")
    events = sorted((public / "events").glob("*.json"))[:steps + 1]
    if any(r["event"] != events[i].stem or r["before"] != events[i-1].stem
           for i, r in enumerate(actions, 1)):
        raise ValueError("Committed actions differ from the compared frame prefix")
    return actions


def count_domain(scope, indices):
    source = scope["source"]
    if scope["family"] != "count" or scope["unit"] != "discrete-component":
        raise ValueError("Not a component count")
    original, aligned = [], []
    for b in source["exclusions"]:
        f = b["face"]
        box = tuple(f["box"][k] for k in ("x", "y", "width", "height"))
        original.append(meter.identity(box, f["fill"], f["rim"], f["source"], b["blank"], b["from_end"]))
        # The same calibration action has a different event ID on each
        # scorecard. Only align it by position in an identical frame prefix.
        aligned.append(dict(b, face=dict(f, source=indices[f["source"]]),
                            calibrated_at=indices[b["calibrated_at"]]))
    body = (["all-visible-component-count", source["template"]] if source["include_displays"] else
            ["discrete-component-count", source["template"], sorted(original)])
    if digest(body) != scope["instance"]:
        raise ValueError("Count instance differs from template or calibration sources")
    return digest(dict(source, exclusions=sorted(aligned, key=wire)))


def projections(public, row, indices, *, on_refutation=None):
    ev = row["evidence"]
    name = row["command"] + ".json"
    decision = expand_ranking_attempts(json.loads(verified_bytes(public, Path("decisions") / name, ev["decision_sha256"])))
    raw = json.loads(verified_bytes(public, Path("checks") / name, ev["check_sha256"]))
    check = expand_effect_verdicts(raw, effect_declaration_rows(public, decision, verdict_only=True),
                                   ev["decision_sha256"])
    if (check["event_ref"] != row["event"] or check["coverage"]["before"] != row["before"]
            or decision["before_ref"] != row["before"] or decision["action"] != ev["action"]):
        raise ValueError("Reading detached from its paid intervention")
    prediction = json.loads(verified_bytes(public, Path("predictions") / name, ev["seal"]["prediction_sha256"]))
    scopes = prediction["predicted_values"]
    domains = {}
    projected, branches, queries = {}, Counter(), Counter()
    for q, verdict, unit in coverage_triples(effect_declaration_rows(public, decision), check, ev["decision_sha256"]):
        status = verdict["status"]
        if (status != unit["verdict"] or verdict["event"] != row["event"]
                or q["before_ref"] != row["before"] or q["action"] != ev["action"]
                or q["query_ref"] != verdict["query_ref"] or unit["query_ref"] != q["query_ref"]):
            raise ValueError("Mismatched projected verdict")
        if channel_family(q["channel"]) == "count":
            view = {k: q[k] for k in FIELDS}
            key = q.get("numeric_scope")
            scope = None
            if key:
                scope = scopes["numeric-scope-" + key]
                if key not in domains:
                    domains[key] = count_domain(scope, indices)
                if (q["channel"] != "count-" + scope["instance"]
                        or q["operand"]["instance"] != scope["instance"]):
                    raise ValueError("Count is not bound to its stated operand")
                view.update(channel="count-" + domains[key], operand=dict(q["operand"], instance=domains[key]))
            # Reuse long operand encodings within this action. Do not retain
            # a separate copy of the same component support for every guard.
            key = (wire(view), status)
            reading = projected.setdefault(key, key)
            branches[reading, branch_key(q, indices)] += 1
            if on_refutation is not None and status == "refuted":
                on_refutation(public, indices, reading, q, verdict, scope)
        queries[status] += 1
    if sum(queries.values()) != decision["query_composition"]["queries"]:
        raise ValueError("Projection missed a declaration")
    pressure = candidate_pressure(decision["scalar_work"], decision["action"])
    return set(projected), branches, dict(
        event=row["event"], decision=ev["decision_sha256"], all_statuses=queries,
        count_rows=branches.total(), distinct_branches=len(branches), distinct_readings=len(projected),
        ranked={k: pressure[k] for k in ("before_filter", "total", "dormant", "bodies", "withdrawn")})


def contrast(left, right, n, *, on_refutation=None):
    shared = compare(prefix(right, n), prefix(left, n))
    if shared["changed_observations"] or shared["changed_commands"]:
        raise ValueError("Comparison requires the same commands and public frames")
    results = []
    totals = {key: Counter() for key in ("shared", "lost", "added")}
    branch_totals = {key: Counter() for key in totals}
    li, ri = {}, {}
    for i, (a, b) in enumerate(zip(rows(left, n), rows(right, n), strict=True), 1):
        li[a["before"]] = ri[b["before"]] = i - 1
        before, left_rows, ar = projections(left, a, li, on_refutation=on_refutation)
        after, right_rows, br = projections(right, b, ri, on_refutation=on_refutation)
        diff = difference(before, after)
        branches = branch_difference(left_rows, right_rows)
        for k in totals:
            totals[k].update(diff[k])
            branch_totals[k].update(branches[k])
        results.append(dict(step=i, before=ar, after=br, branches=branches, **diff))
    return dict(prefix=shared, channel_family="count", fields=FIELDS, totals=totals,
                extra_branch_fields=(*BRANCH_FIELDS, "read_ordinals"), branch_totals=branch_totals, steps=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("left", "right", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--steps", type=int, required=True)
    args = parser.parse_args()
    if any(args.output.resolve().is_relative_to(p.resolve()) for p in (args.left, args.right)):
        parser.error("Write the comparison outside both public directories")
    result = contrast(args.left, args.right, args.steps)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(result["totals"])
