"""Recount old anchors, changed commands, within-arm controls and member counterexamples."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from tests.bench.v21_control_cap_inputs import read, records
from tests.bench.v21_shared_grade import plan_totals
from tests.bench.v21_unseen_protocol import digest, require, save


def strata(root):
    audit = root / "audit"
    summary = read(audit/"summary.json")
    preflight = root / "preflight"
    proof = read(preflight/"verified.json")
    require(summary["verified"] == digest(preflight/"verified.json") and
            summary["ledger"] == digest(root/"sdk"/"actual.jsonl.gz"), "changed source")
    for folder, record in ((preflight, proof), (audit, summary)):
        for file, wanted in record["files"].items():
            require(digest(folder/file) == wanted, "changed audit table")
    counts = defaultdict(Counter)
    seen = Counter()
    for row in records(audit/"paths.jsonl.gz"):
        group = f'{row["series"]}.{row["mode"]}'
        status = "same" if row["same_old_commands"] else "different" if row["anchored"] else "new"
        binding = "shared" if row["shared"] else "unpooled"
        results = row["outcome"]
        counters = counts[f"{group}.{binding}.{status}"]
        length = row["length"]
        counters.update(plan_totals(results, length, row["windows"]))
        baseline = row["controls"][str(length)]
        counters["no_control"] += baseline is None
        if baseline:
            a, b = results["progress"] > 0, baseline["progress"] > 0
            counters["both" if a and b else "candidate_only" if a else "control_only" if b else "neither"] += 1
        seen[group] += 1
    for tag, metrics in summary["metrics"].items():
        if tag.count(".") == 1:
            require(seen[tag] == metrics.get("plans", 0), "missing arm")
    skipped = {}
    sessions = {}
    for plan, result in zip(records(preflight/"agenda.jsonl.gz"), records(audit/"sessions.jsonl.gz"), strict=True):
        require(plan["id"] == result["id"] and plan["labels"] == result["labels"], "session pairing")
        sessions[plan["id"]] = len(result["samples"])
        for miss in plan["skipped"]:
            key = (plan["series"], plan["index"], miss["width"])
            require(skipped.setdefault(key, miss["reason"]) == miss["reason"], "inconsistent control")
    require(len(sessions) == summary["usage"]["sessions"] and sum(sessions.values()) ==
            summary["usage"]["path_actions"], "physical workload")
    return dict(summary=digest(audit/"summary.json"), by_arm=counts, missing=Counter(skipped.values()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    save(args.output, strata(args.root))
