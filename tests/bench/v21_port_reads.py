"""Measure actual shared supports. Every verdict is checked in both traversals."""
import argparse
import json
from pathlib import Path
from time import process_time_ns

from scripts.v14_public_validation import QUANTITY_OUTPUT_ATOMS, PublicPortReads, independently_read_port
from tests.bench.v21_domain_matrix import confirmed


def visual_queries(decision, check):
    queries = {q["query_ref"]: q for q in decision["effect_declarations"]}
    for row in check["effect_query_checks"]:
        q = queries[row["query_ref"]]
        positive = q["guard"] == "proven"
        negative = q["guard"] == "disproven" and q.get("semantics") == "total" and q["holds"] is False
        expr = q.get("expression")
        numeric = (isinstance(expr, dict) and expr.get("kind") == "typed_before_rows"
                   and expr.get("family") in QUANTITY_OUTPUT_ATOMS)
        if (not numeric and (positive or negative) and q["window"] == "final"
                and row["status"] in ("supported", "refuted")
                and q["channel"].split("-", 1)[0] in ("translation", "pigment")):
            yield q, row


def compare(before, after, pairs):
    # Alternate the order. Compare complete results in place without retaining all
    # duplicate templates. Timings exclude decoding, enumeration and comparison.
    pair = PublicPortReads(before, after)
    shared = fresh = visible = 0
    for i, (q, row) in enumerate(pairs):
        if i % 2:
            start = process_time_ns()
            actual = pair.read(q, row)
            shared += process_time_ns() - start
        start = process_time_ns()
        expected = independently_read_port(q, row, before, after)
        fresh += process_time_ns() - start
        if not i % 2:
            start = process_time_ns()
            actual = pair.read(q, row)
            shared += process_time_ns() - start
        if actual != expected:
            raise ValueError("Shared component changed an individual public reading")
        visible += actual is not None
    return dict(requested=pair.requested, expanded=pair.expanded, complete=visible, cells=pair.requested_cells,
                expanded_cells=pair.expanded_cells, distinct=len(pair.supports), shared_ns=shared, fresh_ns=fresh)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("--through", type=int, required=True)
    args = parser.parse_args()
    for _, _, event, prior, response, decision, check in confirmed(args.public, args.through):
        if not decision or not decision.get("effect_declarations"):
            continue
        data = compare(prior["frame"][-1], response["frame"][-1], visual_queries(decision, check))
        print(json.dumps(dict(event=event["event_id"], **data)), flush=True)


if __name__ == "__main__":
    main()
