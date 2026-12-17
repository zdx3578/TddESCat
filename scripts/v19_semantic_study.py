"""Fit or check a finite comparison program using original paid dispatches."""
import argparse
import json
from collections import Counter
from pathlib import Path

from scripts.v14_public_prefix import effect_declaration_rows, live_cognitive_progress
from scripts.v19_query_cost import verified_bytes
from tddesc_tools.semantic_demand import ComparisonReader, load_rules, verify
from tddesc_tools.review_catalog import ReviewCatalog


def study(public, program=None):
    progress = live_cognitive_progress(public, verify_receipts=True)
    work = Counter()
    evidence = []
    sample = {}
    for row in progress["confirmed_actions"]:
        if row["source"] != "committed_verdict":
            raise ValueError("No settlement for this dispatch")
        reader = ComparisonReader(program)
        seal = row["evidence"]["decision_sha256"]
        decision = json.loads(verified_bytes(public, Path("decisions")/(row["command"]+".json"), seal))
        if decision["before_ref"] != row["before"]:
            raise ValueError("Changed comparison frame")
        for q in effect_declaration_rows(public, decision):
            reader.observe(q)
        work.update(reader.counts)
        for key, witness in reader.witnesses.items():
            if key in sample and sample[key] != witness["share"]:
                raise ValueError("Missing comparison input")
            if key not in sample:
                sample[key] = witness["share"]
                evidence.append(dict(event=row["event"], seal=seal, guard=key[0], readable=key[1], **witness))
    events = [r["event"] for r in progress["confirmed_actions"]]
    return dict(events=events, work=dict(work), witnesses=evidence), sample


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("public", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--frozen",type=Path)
    args = p.parse_args()
    if args.frozen:
        previous = json.loads(args.frozen.read_bytes())
        plan = load_rules(previous)
        checked = verify(plan)
        result, _ = study(args.public, plan)
        if set(result["events"]) & set(previous["events"]):
            raise ValueError("Reused training events")
        result.update(checked=checked, frozen=plan,
                      status="observed" if result["work"].get("pairs") else "no_opportunity")
    else:
        result, sample = study(args.public)
        program = ReviewCatalog().request("comparison_refinement", samples=sample.items())
        checked = verify(program["conditions"])
        result.update(candidate=program, checked=checked)
    with args.out.open("x") as stream:
        json.dump(result,stream,indent=2)
        stream.write("\n")
    print(result["work"])


if __name__ == "__main__":
    main()
