"""Compare candidate generation work on two sealed, identical action prefixes.

This is a workload comparison, independent of the per-port semantic checks in
v19_mixed_guard_contrast. A deferred guard can cover previously dormant forms.
Only its active positions can save identities. A requested definition is paid
for even if its qualification and query reference are never constructed.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from scripts.v18_scalar_work import action_key
from scripts.v19_count_demand_audit import selected_attempts
from scripts.v19_query_cost import verified_bytes, wire
from tests.bench.v19_readout_contrast import rows
from tests.bench.v19_window_evidence import compare, prefix, require


def inventory(decision):
    _, votes = selected_attempts(decision)
    chosen = action_key(decision["action"])
    costs = Counter()
    meters = {}
    groups = []
    for vote in votes:
        selected = tuple(vote["action"]) == chosen
        groups.append([vote["action"], len(vote["attempts"])])
        for g in vote["attempts"]:
            d = g["demand"]
            signature = [vote["action"], g["attempted"], g["active"], g["dormant"],
                         g["protected"], g["withdrawn"]]
            groups.append(signature)
            costs.update({k: g[k] for k in ("active", "attempted", "dormant", "withdrawn")})
            if selected:
                costs["selected"] += g["active"]
            if not d:
                continue
            scope = d["scope"]
            absent = scope is not None and scope["absent"]
            if scope is not None:
                meters.setdefault(scope["meter"], set()).add(d["channel"])
            signature.extend([None if scope is None else absent, d["forms"], d["guards"],
                              d["separated"], len(d["deferred"])])
            costs["forms"] += d["forms"]
            costs["guards"] += d["guards"]
            costs["omitted_before_attempt"] += 2 * len(d["deferred"]) * d["forms"]
            costs["generation_ns"] += d["generation_ns"]
            costs["preparation_ns"] += d["forecast"]["preparation_ns"]
            if not absent:
                continue
            live = g["active"]
            costs["absent_active"] += live
            part = d.get("partition")
            if not part:
                if selected:
                    costs["selected_absent"] += live
                elif d["deferred"]:
                    costs["other_uniform_representatives"] += live
                else:
                    costs["other_unpartitioned"] += live
                continue
            postponed, restored = part["postponed"], part["restored"]
            require(not selected or restored == postponed, "Selected identities missing from dispatch")
            costs["skipped_grid_positions"] += 2 * part["branches"] * d["forms"]
            if d.get("physical"):
                costs["skipped_grid_positions"] += 2 * (live // d["guards"] - 2)
            costs["delayed_live"] += postponed
            costs["restored"] += restored
            costs["restore_ns"] += part["restore_ns"]
            costs["definition_ns"] += part.get("definition_ns", 0)
            if selected:
                costs["selected_absent"] += live
            else:
                costs["other_anchors"] += live - postponed
                costs["other_restored"] += restored
            if not restored:
                if "definition_reads" in part:
                    costs["definition_only"] += part["definition_reads"]
                    costs["no_definition"] += postponed - part["definition_reads"]
                else:
                    costs["definition_work_unknown"] += postponed
    costs["unbuilt"] = costs["delayed_live"] - costs["restored"]
    costs["built"] = costs["active"] - costs["unbuilt"]
    costs["absent_built"] = costs["absent_active"] - costs["unbuilt"]
    costs["covered_ns"] = sum(costs[k] for k in ("preparation_ns", "generation_ns", "definition_ns", "restore_ns"))
    require(costs["unbuilt"] == costs["definition_only"] + costs["no_definition"] + costs["definition_work_unknown"]
            and costs["absent_built"] == sum(costs[k] for k in (
                "selected_absent", "other_uniform_representatives", "other_unpartitioned", "other_anchors",
                "other_restored")), "Unbalanced absent count work")
    # Cross-run mechanism hashes and meter identifiers are local. Compare the
    # multisets of logical workloads, not identifiers or the order of ports.
    workload = sorted(map(wire, groups))
    return dict(targets_per_meter=sorted(map(len, meters.values())),
                workload_sha256=sha256(wire(workload).encode()).hexdigest(), costs=costs)


def paired(left, right, n):
    require(left.resolve() != right.resolve(), "Expected separate captures")
    trace = compare(prefix(right, n), prefix(left, n))
    require(trace["sha256"] == trace["baseline_sha256"], "Changed commands or observations")
    totals = [Counter(), Counter()]
    steps = []
    for i, pair in enumerate(zip(rows(left, n), rows(right, n), strict=True), 1):
        work = []
        for base, row, total in zip((left, right), pair, totals, strict=True):
            seal = row["evidence"]["decision_sha256"]
            file = Path("decisions") / (row["command"] + ".json")
            decision = json.loads(verified_bytes(base, file, seal))
            actual = inventory(decision)
            require(decision["action"] == row["evidence"]["action"]
                    and actual["costs"]["selected"] == decision["query_composition"]["queries"],
                    "Changed decision or selected denominator")
            total.update(actual["costs"])
            work.append(dict(decision=seal, **actual))
        before, after = work
        require(all(before[k] == after[k] for k in ("targets_per_meter", "workload_sha256")),
                f"Different candidate workloads at step {i}")
        steps.append(dict(step=i, before=before, after=after))
    return dict(prefix=trace, before=totals[0], after=totals[1], steps=steps)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("left", "right", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--steps", type=int, required=True)
    args = parser.parse_args()
    report = paired(args.left, args.right, args.steps)
    with args.output.open("x") as out:
        json.dump(report, out, indent=2)
        out.write("\n")
