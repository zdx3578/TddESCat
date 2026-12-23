"""Independently rebuild the service domain before comparing permutation priorities."""
from scripts.v21_operator_monitor import reopen
from scripts.v21_slot_probes import slot_reopen
from tests.bench.check_real_public import (
    frozen_offer_ranking, frozen_spatial_priority, offer_merit, prospective_history_offer,
)


def expansions(arb, offers, independent, active, *, early):
    starts = set(arb.get("history_starts", ()))
    continuing = set(arb.get("history_continuations", ()))
    seeds = independent | starts
    if (early and not continuing and not arb.get("branch_continuations")
            and not any(p["question"] in independent and (p["control"] or p["source"] == "repeat_confirmation")
                        for p in offers)):
        seeds.update(p["question"] for p in offers if
                     (p.get("permutation_probe") or {}).get("purpose") in {"test_composition", "seek_uncovered_site"})

    def domain(p):
        return p["scientific_question"], p["comparison_scope"], offer_merit(p)

    aliases = [p for p in offers if "scientific_question" in p]
    existing = {domain(p) for p in aliases if p["question"] in seeds}
    propagated = {p["question"] for p in aliases if domain(p) in existing} - seeds
    ready = seeds | propagated
    priority = frozen_spatial_priority(arb, offers, ready, continuing or starts, check=False)
    ready.update(priority)
    slot = slot_reopen(arb, offers, ready, priority, active)
    pulse = [] if slot else slot_reopen(arb, offers, ready, priority, active, repaint=True)
    operator = [] if slot or pulse else reopen(arb, offers, ready, priority, active)
    reopened = slot + pulse + operator
    ready.update(reopened)
    coverage = (arb.get("coverage_service_version") == 1 and not active and not priority
                and not arb.get("branch_continuations")
                and not any(p["control"] for p in offers if p["question"] in ready)
                and any(p["unvisited"] and p["unit"] == "public_coverage" for p in offers if p["question"] in ready))
    return dict(seeds=sorted(seeds), propagated=sorted(propagated), priority=sorted(priority), reopened=reopened,
                eligible=sorted(ready), coverage_start=coverage), operator


def replay(arb, offers, independent, active, name, *, observed=None, require_new_visit=False, ranking=None):
    # Rebuild both domains even when the solver could share the two disabled routes.
    row, operator = expansions(arb, offers, independent, active, early=name != "withdrawn")
    priority = set(row["priority"])
    ready = set(row["eligible"])
    comparison = dict(arb.get("comparison") or {})
    comparison.pop("operator_experiment", None)
    if operator:
        comparison["operator_experiment"] = dict(reopened=operator)
    frozen = dict(arb, comparison=comparison, coverage_start=row["coverage_start"], ranking_ready=sorted(ready))

    if ranking is not None:
        ranking.update(frozen)

    def rank(preferred):
        trace = {}
        choice, _, _ = frozen_offer_ranking(offers, ready, arb["service_index"], priority=preferred,
                                            compatible=arb.get("service_vote_version") == 1, arbitration=frozen,
                                            prefer_permutation=name == "actual", trace=trace)
        return choice, trace["deadline"]

    choice, deadline = rank(priority)
    starts = set(arb.get("history_starts", ()))
    request = (arb.get("window_history_review") or {}).get("request") or arb.get("window_history_wait")
    visit = None
    if request and starts and all(
            p["action"]["id"] == request["action_id"] and (h := prospective_history_offer(p)).get("probe")
            and h.get("window") == 2 and not h.get("controlled_requirement") and h.get("answer") == "unknown"
            and h.get("state") is None for p in offers if p["question"] in starts):
        alternate, cost = rank(set())
        preferred = set()
        if arb.get("window_history_routing_version", 1) >= 2 and alternate["question"] in starts and ready - starts:
            probe, change = rank(ready - starts)
            if probe["source"] == "intervention" and probe["action"]["id"] == request["action_id"]:
                alternate, cost, preferred = probe, change, ready - starts
        if alternate["source"] == "intervention" and alternate["action"] != choice["action"]:
            # The prefix reader checks the visit against original public frames.
            if require_new_visit:
                return dict(row, priority=sorted(priority), choice=None, deadline=deadline, visit=None)
            visit = (arb["permutation_route"][name] if observed is None else observed).get("visit")
            if not visit or visit["action"] != alternate["action"] or type(visit["confirmed"]) is not bool:
                raise ValueError("Permutation alternative lost its opportunity in this history")
            if not visit["confirmed"]:
                choice, deadline, priority = alternate, cost, preferred
    return dict(row, priority=sorted(priority), choice={k: choice[k] for k in ("question", "action")},
                deadline=deadline, visit=visit)


def check_routes(arb, offers, independent, active):
    import json

    if not any("permutation_probe" in p for p in offers):
        raise ValueError("Unexposed permutation route")
    actual = replay(arb, offers, independent, active, "actual")
    if (actual["eligible"] != sorted(arb["ranking_ready"])
            or actual["choice"] != {k: arb["choice"][k] for k in ("question", "action")}):
        raise ValueError("Permutation baseline changed the actual question or command")
    result = dict(version=1, independent=sorted(independent), actual=actual,
                  additional=sorted(set(actual["seeds"]) - independent - set(arb.get("history_starts", ()))))
    for name in ("rank_only", "withdrawn"):
        other = replay(arb, offers, independent, active, name)
        result[name] = dict(other, changed_candidates=other["eligible"] != actual["eligible"],
                            changed_question=other["choice"]["question"] != actual["choice"]["question"],
                            changed_command=other["choice"]["action"] != actual["choice"]["action"])
    if json.dumps(arb.get("permutation_route"), sort_keys=True) != json.dumps(result, sort_keys=True):
        raise ValueError("Permutation route altered service, priority, deadline or hypothetical result")
    return result
