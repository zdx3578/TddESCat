"""Trace the path from paid click feedback to the next protected comparison.

Only the operator monitor's inputs change. The alternative has no new
action, effect, obligation, measured successor or outcome assigned to it.
"""
from collections import Counter, defaultdict

from scripts.v14_public_validation import read_diagnostic_report
from scripts.v20_target_audit import require
from scripts.v21_reopening import history_blocks
from scripts.v21_operator_monitor import check_release, contrast_context, probe, reopen
from scripts.v21_sweep_probes import sweep_probes
from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking
from tests.bench.v14_program_process import Evidence, Fairness
from tests.bench.v21_domain_matrix import command, digest


def refresh(candidates, records, before, trace, deadlines, prior, index):
    """Recompute all probes, including the alternatives that were not admitted."""
    context = contrast_context(*trace, rank_duration=True)
    sweeps = sweep_probes(*trace, candidates, forks=True, contacts=True)
    offers = []
    for old in candidates:
        offer = old.copy()
        offer.pop("operator_probe", None)
        wanted = probe(records, before, offer, context=context, sweeps=sweeps)
        value = check_release(offer, wanted, deadlines, prior, index)
        if value is not None:
            offer["operator_probe"] = value
        offers.append(offer)
    return offers


def choose(arb, candidates, resumed, *, original):
    priority = frozen_history_priority(arb)
    index = arb["service_index"]
    cmp = (arb.get("comparison") or {}).copy()
    recorded = cmp.pop("operator_experiment", None)
    admitted = (recorded or {}).get("reopened", [])
    base = set(arb["ranking_ready"]) - set(admitted)
    offers = [p for p in candidates if p["ready"]]
    protected = any(p["question"] in base and (p["control"] or p["source"] == "repeat_confirmation")
                    for p in offers)
    earlier = any((cmp.get(key) or {}).get("reopened") for key in ("slot_experiment", "pulse_experiment"))
    reasons = []
    if not resumed:
        reasons.append("fresh_round")
    if protected:
        reasons.append("committed_control")
    if earlier:
        reasons.append("prior_experiment")
    if priority or arb.get("branch_continuations") or history_blocks(arb):
        reasons.append("priority")
    extra = [] if reasons else reopen(arb, offers, base, priority, resumed)
    ranked = base | set(extra)
    if original:
        require(extra == admitted and candidates == arb["candidates"], "Changed historical probe or reopened question")
        comparison = arb
    else:
        if extra:
            cmp["operator_experiment"] = dict(reopened=extra)
        comparison = dict(arb, candidates=candidates, comparison=cmp, ranking_ready=sorted(ranked),
                          ready=sorted((set(arb["ready"]) - set(admitted)) | set(extra)))
    winner, scope, _ = frozen_offer_ranking(offers, ranked, index, priority=priority, compatible=True,
                                            arbitration=comparison, check_report=original)
    if original:
        require(winner == arb["choice"], "Actual offer cannot be reproduced")
    probes = [dict(question=p["question"], action=command(p["action"]), ready=p["ready"],
                   proof=p["operator_probe"]) for p in candidates if "operator_probe" in p]
    if not extra and not reasons:
        if not probes:
            reasons.append("no_probe")
        elif not any(p["ready"] and p["question"] not in base for p in probes):
            reasons.append("no_pending_alternative")
        else:
            reasons.append("no_eligible_contrast")
    return dict(probes=probes, reopened=extra, vote_domain=digest(sorted(ranked)), scope=scope,
                question=winner["question"], command=command(winner["action"]), blockers=reasons)


def difference(actual, masked):
    changed = [k for k in ("probes", "reopened", "vote_domain", "scope", "question", "command")
               if actual[k] != masked[k]]
    # Identical commands can serve different obligations. Do not replay the
    # changed future service clock against the actual observation trace.
    return dict(changed=changed, diverged="command" in changed,
                stop=any(k in changed for k in ("vote_domain", "scope", "question", "command")),
                unissued_outcome=None)


class CompareMenus:
    def __init__(self, public):
        self.service = Fairness()
        self.evidence = Evidence()
        self.continuations = defaultdict(set)
        report = read_diagnostic_report(public.parents[1])["independent_verification"]
        require("event_ids" in report, "No independent service audit")
        self.confirmed = set(report["event_ids"])
        for field in ("projected_distinction_continuations", "visual_continuations"):
            for row in report[field]:
                self.continuations[row["event"]].add(row["question"])

    def __call__(self, rows, event, prior, decision, trace, deadlines):
        arb = decision.get("task_arbitration") or {}
        if not arb.get("action_comparison_version"):
            return dict(reason="no_comparison", stop=False, diverged=False)
        require(arb["service_vote_version"] == 1 and arb["action_comparison_version"] == 3
                and arb["comparison_before"] == event["before_ref"]
                and arb["service_index"] == len(self.service.service_receipts), "Changed service prefix")
        candidates = arb["candidates"]
        offered = Counter(p["action"]["id"] for p in candidates if p["ready"])
        resumed = bool(self.service.remaining.keys() & {p["question"] for p in candidates if p["ready"]})
        calls = {}
        for mode in ("recorded", "masked", "restored"):
            offers = refresh(candidates, rows[mode], event["before_ref"], trace, deadlines, prior, arb["service_index"])
            calls[mode] = choose(arb, offers, resumed, original=mode != "masked")
        actual, masked = calls["recorded"], calls["masked"]
        require(actual == calls["restored"] and actual["command"] == command(event["action"]),
                "Unrestored winner or action")
        return dict(actual=actual, masked=masked, restored=digest(calls["restored"]),
                    available=prior["available_actions"], offers=dict(offered), service=arb["service_index"],
                    menu=digest(candidates), **difference(actual, masked))

    def consume(self, event, decision, check):
        ref = event["event_id"]
        require(ref in self.confirmed, "Unknown service receipt")
        self.service.consume(event, decision, check, self.evidence, self.continuations[ref])
