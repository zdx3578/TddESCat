"""Read a frozen demand ledger. No learning, ranking or control writes here."""
from collections import Counter, defaultdict
import re


def natural(n):
    return type(n) is int and n >= 0


def fingerprint(key):
    return isinstance(key, str) and re.fullmatch("[0-9a-f]{64}", key)


def inspect_branch(group):
    """The dormant and withdrew columns only count *attempted* identities."""
    row = group["demand"]
    if row is None:
        return
    if (not isinstance(row, dict) or set(row) - {"forecast","generation_ns","partition"} != {"channel", "scope", "forms", "guards", "representative",
                                                 "deferred", "separated", "terms", "hypotheses"}
            or not isinstance(row["channel"], str) or not row["channel"].startswith("count-")
            or not fingerprint(row["channel"][6:])
            or not all(natural(row[key]) for key in ("forms", "terms", "hypotheses", "guards"))
            or not row["guards"]):
        raise ValueError("Incomplete count demand")
    scope = row["scope"]
    if scope is not None and (not isinstance(scope, dict) or set(scope) != {"meter", "absent"}
                              or not fingerprint(scope["meter"]) or type(scope["absent"]) is not bool):
        raise ValueError("Unknown display or ambiguous target")
    omitted = row["deferred"]
    diff = row["separated"]
    representative = row["representative"]
    if (diff is not None and (not natural(diff) or diff >= row["guards"])
            or not isinstance(omitted, list) or not all(map(fingerprint, omitted))
            or len(set(omitted)) != len(omitted)
            or not omitted and representative is not None):
        raise ValueError("Malformed guard demand")
    if omitted and (not fingerprint(representative) or representative in omitted
                    or not scope or not scope["absent"] or diff != 0
                    or len(omitted) + 1 != row["guards"] or not group["active"]
                    or group["withdrawn"] or group["protected"] or group["attempted"] != 2*row["forms"]):
        raise ValueError("Unwitnessed or protected omission")


    partition = row.get("partition")
    if partition is not None:
        fields = {"branches", "postponed", "restored", "restore_ns"}
        if (not isinstance(partition, dict) or set(partition) not in (
                fields, fields | {"definition_reads", "definition_ns"})
                or any(not natural(v) for v in partition.values()) or not scope or not scope["absent"]
                or not diff or omitted or row["forms"] < 2 or group["protected"] or group["withdrawn"]
                or not group["active"] or group["programs"] != 2 or group["active"] % (2 * row["guards"])
                or not partition["branches"] == row["guards"]-2 > 0
                or partition["postponed"] * row["guards"] != partition["branches"] * group["active"]
                or partition["restored"] not in (0, partition["postponed"])
                or not partition["restored"] and partition["restore_ns"]):
            raise ValueError("Invalid mixed guard partition or identity restoration")
        # Only the proven siblings can contribute to a discrimination offer.
        # A repeat offer reuses its ordered pairs. Never bill it a second time.
        eligible = (row["guards"] - diff - 1) * (group["active"] // row["guards"])
        if partition.get("definition_reads", 0) not in (0, eligible):
            raise ValueError("Unresolved or partial definitions in a discrimination offer")

    if "forecast" in row or "generation_ns" in row:
        prediction = row.get("forecast")
        if (not isinstance(prediction, dict) or not natural(row.get("generation_ns"))
                or set(prediction) != {"raw","attempted","probes","physical","preparation_ns"}
                or any(not natural(prediction[k]) for k in ("probes","physical","preparation_ns"))
                or not prediction["physical"] <= prediction["probes"]
                or prediction["probes"] != (row["guards"]-1 if diff is not None else 0)):
            raise ValueError("Invalid guard probe costs or scope")
        if prediction["raw"] is None:
            if prediction["attempted"] is not None or omitted or diff is not None:
                raise ValueError("Missing forecast used to avoid work")
        elif (not natural(prediction["raw"]) or not natural(prediction["attempted"])
              or prediction["raw"] != 2*row["forms"]*row["guards"]
              or prediction["attempted"] != 2*row["forms"]*(row["guards"]-len(omitted))
              or prediction["attempted"] != group["attempted"]):
            raise ValueError("Changed preflight estimate or observed construction count")


def verify_forecast_version(group, decision):
    row = group.get("demand")
    version = decision.get("count_partition_version", 0)
    if (not natural(version) or version > 1 or version and decision.get("count_guard_plan_version") != 1
            or row is not None and ("partition" in row) != bool(version)):
        raise ValueError("Mixed guard inventory differs from the dispatch contract")
    if row is not None and ("forecast" in row) != (decision.get("count_guard_plan_version") == 1):
        raise ValueError("Missing or unversioned count forecast")


def decision_demand(decision):
    """Return candidate work, not counts of distinct mechanisms across actions."""
    from scripts.v18_scalar_work import action_key, checked_attempts

    votes = list(decision["scalar_work"]["competition"])
    if decision.get("scalar_supplement"):
        votes.extend(decision["scalar_supplement"]["work"]["competition"])
    selected = action_key(decision["action"])
    if sum(tuple(v["action"]) == selected for v in votes) != 1:
        raise ValueError("Demand ledger lost the chosen action")
    totals = Counter()
    meters = defaultdict(set)
    for vote in votes:
        picked = tuple(vote["action"]) == selected
        checked_attempts(vote)
        for g in vote["attempts"]:
            verify_forecast_version(g, decision)
            totals["attempted"] += g["attempted"]
            totals["active"] += g["active"]
            totals["dormant"] += g["dormant"]
            totals["withdrawn"] += g["withdrawn"]
            totals["bodies"] += g["active"] - g["aliases"]
            if picked:
                totals["selected"] += g["active"]
            r = g["demand"]
            if r is None:
                continue
            part = r.get("partition")
            if part is not None:
                if picked and part["postponed"] != part["restored"]:
                    raise ValueError("Selected count identities were not restored before dispatch")
                totals["partition_groups"] += 1
                totals["partition_branches"] += part["branches"]
                totals["postponed_rows"] += part["postponed"]
                totals["restored_rows"] += part["restored"]
                totals["restore_ns"] += part["restore_ns"]
                if "definition_reads" in part:
                    totals["discrimination_definitions"] += part["definition_reads"]
                    totals["discrimination_ns"] += part["definition_ns"]
                    if not part["restored"]:
                        totals["definition_only"] += part["definition_reads"]
                        totals["unbuilt_definitions"] += part["postponed"] - part["definition_reads"]
                totals["unbuilt_rows"] += part["postponed"] - part["restored"]
                if picked:
                    totals["selected_restored_rows"] += part["restored"]
            totals["count_targets"] += 1
            totals["count_candidates"] += g["active"]
            totals["terms"] += r["terms"]
            totals["hypotheses"] += r["hypotheses"]
            totals["forms"] += r["forms"]
            totals["outer_branches"] += r["guards"]
            plan = r.get("forecast")
            if plan:
                totals["preparation_ns"] += plan["preparation_ns"]
                totals["generation_ns"] += r["generation_ns"]
                totals["probes"] += plan["probes"]
                totals["physical_probes"] += plan["physical"]
                if plan["raw"] is None:
                    totals["unpredicted"] += 1
                else:
                    totals["predictions"] += 1
                    totals["predicted_attempts"] += plan["attempted"]
                    totals["observed_attempts"] += g["attempted"]
                    totals["absolute_error"] += abs(g["attempted"]-plan["attempted"])
            if r["separated"] is not None:
                totals["tested_conditions"] += r["guards"]-1
                totals["different_conditions"] += r["separated"]
            totals["deferred_guards"] += len(r["deferred"])
            totals["avoided_combinations"] += len(r["deferred"])*2*r["forms"]
            if picked:
                totals["selected_count"] += g["active"]
                if r["deferred"]:
                    totals["selected_avoided"] += len(r["deferred"])*2*r["forms"]
            scope = r["scope"]
            if scope is not None:
                meters[scope["meter"]].add(r["channel"])
                totals["display_targets"] += 1
                if scope["absent"]:
                    totals["absent_targets"] += 1
                    totals["absent_active"] += g["active"]
    if decision.get("count_partition_version") == 1:
        totals["materialized_active"] = totals["active"] - totals["unbuilt_rows"]
        totals["materialized_absent"] = totals["absent_active"] - totals["unbuilt_rows"]
    return dict(counts=dict(totals), targets_per_meter={k:len(v) for k,v in meters.items()})


def inspect_growth(decision, check, changes, queries):
    data = decision_demand(decision)
    count = Counter(data["counts"])
    source = check["source_independence"]
    if queries != count["selected"] or queries != source["requests"]:
        raise ValueError("Selected declarations escaped the generation ledger")
    separate, refs = 0, set()
    for slot, n in source["runs"]:
        if not natural(slot) or not 1 <= slot <= len(source["proofs"]) or not natural(n) or not n:
            raise ValueError("Missing source proof for candidate")
        if source["proofs"][slot-1]["status"] == "separate":
            separate += n
            refs.add(slot)
    if sum(n for _, n in source["runs"]) != queries:
        raise ValueError("Uncovered source requests")
    # A distinct read set is not an independent intervention.
    data["sources"] = dict(separate_requests=separate, separate_read_sets=len(refs),
                           assessments=source["executions"], requests=queries)
    inc = changes["incremental"]
    fields = ("new_slots", "changed_slots", "unchanged_slots", "proof_references", "proof_reuses")
    if (any(not natural(inc[k]) for k in fields) or inc["proof_reuses"] > inc["proof_references"]
            or not natural(inc["new_leaf_slots"]) or not natural(inc["new_leaf_prior_matches"])
            or not inc["new_leaf_prior_matches"] <= inc["new_leaf_slots"] <= inc["new_slots"]
            or sum(inc[k] for k in fields[:3]) != changes["examined"]):
        raise ValueError("Unbalanced checkpoint inspection")
    data["checkpoint"] = inc
    return data


def pressure(settlements):
    """Rank investigation opportunities by unit within a single window only."""
    prior = None
    totals = Counter()
    for item in settlements:
        growth = item.get("generation")
        if not growth:
            prior = None
            continue
        counts = Counter(growth["counts"])
        inc = growth["checkpoint"]
        # A recipe whose identities were never requested is not a live cost.
        totals["absent_target_declarations"] += counts.get("materialized_absent", counts["absent_active"])
        totals["outside_selected_action"] += counts.get("materialized_active", counts["active"]) - counts["selected"]
        totals["restored_outside_selected_action"] += counts["restored_rows"] - counts["selected_restored_rows"]
        totals["unchanged_checkpoint_slots"] += inc["unchanged_slots"]
        totals["new_leaves_matching_previous_root"] += inc["new_leaf_prior_matches"]
        totals["reused_proof_references"] += inc["proof_reuses"]
        totals["indistinguishable_outer_guards"] += counts["tested_conditions"]-counts["different_conditions"]
        now = (counts["selected"], growth["sources"]["separate_read_sets"])
        if prior and now[0] > prior[0] and now[1] <= prior[1]:
            totals["growth_without_more_separate_read_sets"] += now[0]-prior[0]
        prior = now
    return {k:v for k,v in totals.items() if v}
