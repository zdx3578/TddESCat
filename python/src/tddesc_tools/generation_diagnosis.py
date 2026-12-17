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
    if (not isinstance(row, dict) or set(row) - {"forecast","generation_ns"} != {"channel", "scope", "forms", "guards", "representative",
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
        totals["absent_target_declarations"] += counts["absent_active"]
        totals["outside_selected_action"] += counts["active"] - counts["selected"]
        totals["unchanged_checkpoint_slots"] += inc["unchanged_slots"]
        totals["new_leaves_matching_previous_root"] += inc["new_leaf_prior_matches"]
        totals["reused_proof_references"] += inc["proof_reuses"]
        totals["indistinguishable_outer_guards"] += counts["tested_conditions"]-counts["different_conditions"]
        now = (counts["selected"], growth["sources"]["separate_read_sets"])
        if prior and now[0] > prior[0] and now[1] <= prior[1]:
            totals["growth_without_more_separate_read_sets"] += now[0]-prior[0]
        prior = now
    return {k:v for k,v in totals.items() if v}
