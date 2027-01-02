"""Recompute the consensus from prior seals only. No image data or later scores required."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from scripts.v22_failure_algebra import require
from tests.bench.v22_method_payments import entries, delta


def independent(record):
    paid = record.get("competition") or {}
    base = paid.get("answer", record["answer"])
    prior_offer = record["selected"] is not None
    explicit = prior_offer or paid.get("selected") is not None
    recall = record["recall"]
    classes = dict(recall["valid"])
    licensed = {k for k, _ in recall["admission"]}
    tables = {classes[key] for key in licensed}
    pick = recall["picks"].get("split")
    reason = "active" if prior_offer else ("conflict" if len(tables) > 1 else None)
    if reason or (tables and not pick):
        return dict(reason=reason or "unresolved", answer=base, explicit=explicit, support=[])
    evidence, opinions = [], set()
    if pick:
        require(pick[0] in licensed, "inactive term in consensus")
        evidence.append(["recall", pick[0]])
        opinions.add(recall["answers"]["split"])
    rule = record["recommendation"]
    if rule["use"]:
        require(rule["validation"] < record["event"], "unvalidated answer")
        evidence.append(["validated", rule["source"], rule["validation"]])
        opinions.add(rule["answer"])
    for key, target, _, permit, _ in record["preconditions"]["tests"]:
        if permit:
            require(permit[1] < record["event"], "unpaid split")
            evidence.append(["conditional", key, permit])
            opinions.add(target)
    if len(opinions) == 1:
        return dict(reason="agreed", answer=opinions.pop(), explicit=True, support=evidence)
    return dict(reason="conflict" if opinions else "unresolved", answer=base, explicit=explicit, support=[])


def same_state(original, extended):
    """The only extra fields are the separate prediction and its score."""
    counts = Counter()
    with original.open("rb") as f, extended.open("rb") as g:
        for line, (a, b) in enumerate(zip(f, g, strict=True), 1):
            counts["records"] += 1
            if a == b:
                continue
            left, right = json.loads(a), json.loads(b)
            kind, record = right["kind"], right["record"]
            if kind == "issue":
                consensus = record.pop("consensus")
                require(consensus == independent(record), "different prepayment support")
                counts["basis/" + consensus["reason"]] += 1
            elif kind == "receipt":
                record.pop("consensus")
                counts["payments"] += 1
            else:
                require(kind == "review", "foreign event")
                for k in ("consensus_hits", "consensus_added", "consensus_lost"):
                    record.pop(k, None)
            require(left == right, f"unexpected divergence at {line}")
    return counts


def review(baseline, proposed):
    old, new = [json.loads(p.read_bytes()) for p in (baseline, proposed)]
    require(old["choice"] == "compare" and new["choice"] == "consensus"
            and all(old[k] == new[k] for k in ("index", "coverage", "reach", "learning"))
            and all(new["totals"][k] == value for k, value in old["totals"].items()),
            "unmatched decisions")
    counts = same_state(baseline.with_suffix(".ledger"), proposed.with_suffix(".ledger"))
    groups = defaultdict(Counter)
    with proposed.with_suffix(".ledger").open("rb") as journal:
        for identity, fresh, candidates, _ in entries(new, journal):
            if fresh:
                truth = identity[-1]
                for name, forecast in candidates.items():
                    if name != "consensus":
                        groups[name].update(delta(forecast, candidates["consensus"], truth))
    require(counts["payments"] == new["coverage"]["aligned"] and
            all(v["inputs"] == new["coverage"]["fresh"] and
                new["totals"]["all/consensus"]["correct"] - new["totals"]["all/" + k]["correct"] == v["net"]
                for k, v in groups.items()), "unbalanced consensus")
    return dict(counts=counts, comparisons=groups)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("proposed", type=Path)
    args = parser.parse_args()
    print(json.dumps(review(args.baseline, args.proposed), sort_keys=True))
