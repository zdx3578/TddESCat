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
    if (not isinstance(row, dict) or set(row) - {"forecast","generation_ns","partition","physical"} != {"channel", "scope", "forms", "guards", "representative",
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
    physical = row.get("physical")
    if physical is not None:
        verify_physical_plan(group)
    elif "physical" in row and partition is not None:
        raise ValueError("Lazy count identities lack a physical plan")
    if partition is not None:
        fields = {"branches", "postponed", "restored", "restore_ns"}
        if (not isinstance(partition, dict) or set(partition) not in (
                fields, fields | {"definition_reads", "definition_ns"})
                or any(not natural(v) for v in partition.values()) or not scope or not scope["absent"]
                or not diff or omitted or row["forms"] < 2 or group["protected"] or group["withdrawn"]
                or not group["active"] or group["programs"] != 2 or group["active"] % (2 * row["guards"])
                or not partition["branches"] == row["guards"]-2 > 0
                or (physical is None and partition["postponed"] * row["guards"] != partition["branches"] * group["active"])
                or (physical is not None and partition["postponed"] != group["active"] - 4)
                or partition["restored"] not in (0, partition["postponed"])
                or not partition["restored"] and partition["restore_ns"]):
            raise ValueError("Invalid mixed guard partition or identity restoration")
        # Only the proven siblings can contribute to a discrimination offer.
        # A repeat offer reuses its ordered pairs. Never bill it a second time.
        eligible = (row["guards"] - diff - 1) * (group["active"] // row["guards"])
        if physical is not None:
            eligible += group["active"] // row["guards"] - 2
            if "definition_reads" not in partition:
                raise ValueError("Missing sparse anchor definition work")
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


def verify_physical_plan(group):
    """Derive both identity bounds before comparing the observed recovery."""
    row = group["demand"]
    plan = row["physical"]
    fields = {"lower", "upper", "samples", "complete", "planning_ns"}
    allowed = fields | {"reason", "expected", "expected_ns", "direct_reads"}
    if (not isinstance(plan, dict) or set(plan) not in (allowed, allowed | {"recovery_mix"})
            or not all(natural(plan[k]) for k in fields) or type(plan["direct_reads"]) is not bool
            or not 0 <= plan["complete"] <= plan["samples"] <= 8 or row["guards"] < 3
            or row["forms"] < 2 or not row["separated"] or not row["scope"] or not row["scope"]["absent"]
            or group["withdrawn"] or group["protected"] or group["programs"] != 2
            or group["active"] % (2 * row["guards"]) or not group["active"]):
        raise ValueError("Invalid count plan scope")
    n = plan["samples"]
    direct = plan["reason"] in ("selected", "withdrawn") or n >= 2 and plan["complete"] == n
    lower = group["active"] if direct else 4
    # Older receipts stored only unanimous prefixes. Every sparse entry
    # describes a mixed prefix of equally sized, atomic reader groups.
    mix = plan.get("recovery_mix", [])
    if not isinstance(mix, list) or ("recovery_mix" in plan and not 0 < len(mix) <= n - plan["complete"]):
        raise ValueError("Invalid count recovery history")
    rate = plan["complete"]
    index = 0
    if mix:
        from fractions import Fraction
        for entry in mix:
            if (not isinstance(entry, dict) or set(entry) != {"sample", "restored", "readers"}
                    or not all(map(natural, entry.values())) or not index < entry["sample"] <= n
                    or not 0 < entry["restored"] <= entry["readers"]):
                raise ValueError("Invalid count recovery fraction")
            index = entry["sample"]
            rate += Fraction(entry["restored"], entry["readers"])
    expected = lower if direct else None if not n else lower + (group["active"] - lower) * rate // n
    if (plan["reason"] not in ("selected", "prior_full", "on_demand", "withdrawn")
            or plan["reason"] == "withdrawn" and n
            or (plan["reason"] == "on_demand") == direct
            or (row.get("partition") is None) != direct
            or (plan["lower"], plan["upper"], plan["expected"]) != (lower, group["active"], expected)
            or (plan["expected"] is not None and not natural(plan["expected"]))
            or (not natural(plan["expected_ns"]) if n >= 2 and not direct else plan["expected_ns"] is not None)):
        raise ValueError("Physical count forecast contradicts its preflight")


def verify_forecast_version(group, decision):
    row = group.get("demand")
    version = decision.get("count_partition_version", 0)
    if (not natural(version) or version > 1 or version and decision.get("count_guard_plan_version") != 1
            or row is not None and ("partition" in row) != bool(version)):
        raise ValueError("Mixed guard inventory differs from the dispatch contract")
    planner = decision.get("count_plan_version", 0)
    if (not natural(planner) or planner > 1 or planner and not version
            or row is not None and ("physical" in row) != bool(planner)):
        raise ValueError("Missing or unversioned count physical plan")
    if row is not None and ("forecast" in row) != (decision.get("count_guard_plan_version") == 1):
        raise ValueError("Missing or unversioned count forecast")


def count_recovery_version(decision):
    """The version is shared across all physical plans in the settlement."""
    if "count_settlement" not in decision:
        return 1
    settlement = decision["count_settlement"]
    ledger = settlement.get("ledger") if isinstance(settlement, dict) else None
    version = ledger.get("version") if isinstance(ledger, dict) else None
    if type(version) is not int or version not in (1, 2):
        raise ValueError("Unsupported count recovery protocol")
    return version


def decision_demand(decision):
    """Return candidate work, not counts of distinct mechanisms across actions."""
    from scripts.v18_scalar_work import action_key, checked_attempts

    recovery_version = count_recovery_version(decision)
    from scripts.v22_ranking_attempts import expand_ranking_attempts
    votes = list(expand_ranking_attempts(decision)["scalar_work"]["competition"])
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
            physical = r.get("physical")
            if physical is not None:
                if recovery_version == 1 and "recovery_mix" in physical:
                    raise ValueError("Unexpected recovery fraction in a legacy plan")
                reason = physical["reason"]
                if reason == "selected" and (not picked or vote not in (decision.get("scalar_supplement") or {}).get(
                        "work", {}).get("competition", ())):
                    raise ValueError("Unproved mandatory supplement")
                totals["physical_" + reason] += 1
                totals["planning_ns"] += physical["planning_ns"]  # nested in generation_ns
                observed = g["active"] if part is None else 4 + part["restored"]
                # For a forced direct trial the counterfactual demand is
                # censored. Do not award a zero-error prediction to it.
                if reason != "on_demand":
                    totals["fixed_identity_groups"] += 1
                elif physical["expected"] is not None:
                    totals["estimated_identity_groups"] += 1
                    totals["estimated_identities"] += physical["expected"]
                    totals["observed_identities"] += observed
                    totals["identity_absolute_error"] += abs(physical["expected"] - observed)
                if physical["expected_ns"] is not None:
                    ns = r["generation_ns"] + part["restore_ns"] + part["definition_ns"]
                    totals["estimated_time_groups"] += 1
                    totals["estimated_ns"] += physical["expected_ns"]
                    totals["observed_ns"] += ns
                    totals["time_absolute_error_ns"] += abs(physical["expected_ns"] - ns)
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
