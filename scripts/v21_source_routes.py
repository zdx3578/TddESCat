"""Compare removal of an offer supplier before the round and deletion at the last vote."""

import json

from scripts.v19_context import revision_continuations
from scripts.v21_control_service import REVISIT
from scripts.v21_motion_experiments import experiment_questions
from scripts.v21_permutation_routes import replay
from tests.bench.check_real_public import frozen_offer_ranking, prospective_history_offer


def supplier(p):
    if "reverse_probe" in p:
        from scripts.v22_operational import action, digest
        probe = p["reverse_probe"]
        aliases = {"revision_probe", "search_probe", "generated_probe", "factor_probe", "whole_probe",
                   "regulation_probe", "observation_probe", "residual_omission_probe"}
        require(p.get("source") == "effect_discrimination" and p.get("reason") == "test_directed_effect"
                and p.get("control") is False and not aliases.intersection(p) and type(probe) is dict
                and set(probe) == {"before", "command", "seal", "binding", "problem", "question"}
                and p.get("question") == probe["question"] == digest(["effect_discrimination",
                    ["reverse_experiment", probe["problem"], probe["command"]]])
                and isinstance(p.get("action"), dict) and type(p["action"].get("id")) is int
                and type(probe["command"]) is list and all(type(i) is int for i in probe["command"])
                and list(action(p["action"])) == probe["command"] and p.get("subject") == [probe["problem"]],
                "unbound directed experiment")
        return "reverse_experiment"
    if "revision_probe" in p:
        aliases = {"search_probe", "generated_probe", "factor_probe", "whole_probe",
                   "regulation_probe", "observation_probe", "residual_omission_probe"}
        require(p.get("source") == "effect_discrimination" and p.get("reason") == "test_revision_alternatives"
                and p.get("control") is False and not aliases.intersection(p), "relabelled a revision experiment")
        return "revision_experiment"
    if "whole_probe" in p:
        require(p.get("source") == "effect_discrimination" and p.get("reason") == "test_whole_projection"
                and p.get("control") is False and not any(k in p for k in ("search_probe", "generated_probe", "factor_probe")),
                "relabelled a whole experiment")
        return "whole_experiment"
    if "factor_probe" in p:
        require(p.get("source") == "effect_discrimination" and p.get("reason") == "test_factor_program"
                and p.get("control") is False and not ("search_probe" in p or "generated_probe" in p),
                "relabelled a factor experiment")
        return "factor_experiment"
    if p.get("source") == "operational":
        return "operational"
    if "search_probe" in p:
        require(p.get("source") == "effect_discrimination" and p.get("reason") == "test_search_experiment"
                and p.get("control") is False and "generated_probe" not in p,
                "relabelled an experimental binding")
        return "search_experiment"
    if "generated_probe" in p:
        require(p.get("source") == "effect_discrimination" and p.get("reason") == "test_generated_route"
                and p.get("control") is False, "relabelled a generated route")
        return "generated_route"
    if "effect_probe" in p:
        require(p.get("source") == "effect_discrimination" and p.get("reason") == "test_generated_phase_relation",
                "relabelled a generated relation")
        return "phase_relation"
    if "regulation_probe" in p:
        return "regulation"
    if p["source"] == "relation":
        return {"probe_blocked_query": "query", "test_joint_role_method": "joint_method"}.get(p["reason"])
    return {"effect_comparison": "comparison", "circuit": "circuit"}.get(p["source"])


def command(p):
    return dict(question=p["question"], action=p["action"])


def require(condition, reason):
    if not condition:
        raise ValueError("Source comparison " + reason)


def alternative(arb, name, late):
    """Link the downstream impact claim to its two counterfactuals."""
    route = arb.get("source_replay")
    if route is None:
        return late
    matches = [row for row in route["contrasts"] if row["source"] == name]
    if not matches and not any(p.get("ready") and supplier(p) == name for p in arb["candidates"]):
        return late
    require(len(matches) == 1 and matches[0]["late"] == command(late), "lost the local deletion")
    return matches[0]["replay"]["choice"]


def domain(arb, offers, previous, continued):
    """Rebuild admission using only earlier paid service and independently checked continuations."""
    questions = {p["question"] for p in offers}
    active = questions & previous.remaining.keys()
    resumed = previous.blocked | previous.endpoint_pending.keys()
    ready = ((questions & resumed) | active) if active else questions.copy()
    history = {p["question"] for p in offers if p["question"] in previous.history_pending and
               prospective_history_offer(p).get("continuation")}
    ready.update(history)
    visual = {p["question"] for p in offers if "visual_continuation" in p}
    branches = continued & questions
    if arb.get("action_comparison_version") == 3:
        ready.update(p["question"] for p in offers if p["control"]
                     and (p.get("root_consequence") or {}).get("guaranteed") is not None
                     and p["root_consequence"]["guaranteed"] < arb["remaining_actions"])
    if not history and branches <= visual and not any(
            p["question"] in ready | branches and (p["source"] == "repeat_confirmation" or
                                                   p["control"] and "metered_offer" not in p) for p in offers):
        branches.update(p["question"] for p in offers if p["control"] and p["reason"] == REVISIT
                        and "metered_offer" in p and
                        (p["question"], p["control_use"]["scope"]) not in previous.metered_dispatches)
    branches.update(experiment_questions(offers, True, ready, branches, visual, history))
    ready.update(branches)
    committed = any(p["question"] in ready and (p["control"] or p["source"] == "repeat_confirmation")
                    for p in offers)
    branches.update(revision_continuations(offers, ready, arb.get("revision_service_version", 1)))
    ready.update(branches)
    starts = set()
    if not committed and not history:
        if not branches:
            ready.update(p["question"] for p in offers if "endpoint_repetition" in p or "common_probe" in p
                            or (p.get("generated_probe") or {}).get("fresh") is True)
            ready.update(p["question"] for p in offers if "operational_probe" in p
                            and p["operational_probe"]["priority"][0] == 1)
        starts.update(p["question"] for p in offers if (h := prospective_history_offer(p))
                      and not h["continuation"] and (h.get("window", 0) > 1 or h.get("controlled_requirement")))
    if committed or history or branches:
        ready.difference_update(p["question"] for p in offers if p["source"] == "operational")
    return ready, active, dict(arb, candidates=offers, history_starts=sorted(starts),
                               history_continuations=sorted(history), branch_continuations=sorted(branches),
                               visual_continuations=sorted(visual))


def check_readers(decision):
    arb = decision["task_arbitration"]
    contrasts = {r["source"]: r["replay"]["choice"] for r in (arb.get("source_replay") or {}).get("contrasts", ())}
    for field, source, baseline in (("effect_comparison", "comparison", "baseline"),
                                    ("circuit_experiment", "circuit", "without_circuit")):
        reader = decision.get(field)
        if reader is not None:
            other = contrasts.get(source, arb["choice"])
            require(reader.get(baseline) == other["action"], "detached a downstream command")
    batch = decision.get("query_batch")
    if batch and not batch.get("transfer") and "without" in batch:
        require(command(batch["without"]) == command(contrasts.get("query", arb["choice"])),
                "detached a blocked-query reader")


def removal(arb, previous, continued, actual, name, claimed):
    """Delete all occurrences before admission. A historical replay may lack a required visit."""
    candidates = arb["candidates"]
    removed = [i for i, p in enumerate(candidates, 1) if supplier(p) == name]
    require(all(not p["control"] and "scientific_question" not in p and "planning_service" not in p
                for p in candidates if supplier(p) == name), "altered another supplier")
    other = [p for p in candidates if supplier(p) != name and p["ready"]]
    questions = {p["question"] for p in other}
    frozen = set(actual["eligible"]) & questions or questions
    late, _, _ = frozen_offer_ranking(other, frozen, arb["service_index"],
                                     priority=set(actual["priority"]) & questions,
                                     compatible=arb.get("service_vote_version") == 1, arbitration=arb)
    initial, still_active, new_arb = domain(arb, other, previous, continued)
    ranking = {} if name in ("phase_relation", "operational") else None
    trial = replay(new_arb, other, initial, still_active, "actual", ranking=ranking,
                   observed=None if claimed is None else claimed["replay"], require_new_visit=claimed is None)
    known = trial["choice"] is not None
    row = dict(source=name, removed=removed, late=command(late),
               round=previous.round_number + int(not still_active), independent=sorted(initial),
               history=new_arb["history_starts"], branches=new_arb["branch_continuations"], replay=trial,
               changed_candidates=trial["eligible"] != actual["eligible"],
               changed_question=None if not known else trial["choice"]["question"] != actual["choice"]["question"],
               changed_command=None if not known else trial["choice"]["action"] != actual["choice"]["action"])
    if ranking is not None and known:
        available = [p for p in candidates if p["ready"]]
        own = {p["question"] for p in available if supplier(p) == name}
        require(own.isdisjoint(questions), "aliased a phase vote")
        direct = set(trial["eligible"]) | (own & set(actual["eligible"]))
        preferred = set(trial["priority"]) | (own & set(actual["priority"]))
        compatible = arb.get("service_vote_version") == 1
        vote, _, _ = frozen_offer_ranking(available, direct, arb["service_index"], priority=preferred,
                                          compatible=compatible, arbitration=dict(ranking, candidates=available,
                                                                                ranking_ready=sorted(direct)))
        restored, _, _ = frozen_offer_ranking(available, set(actual["eligible"]), arb["service_index"],
                                              priority=set(actual["priority"]), compatible=compatible,
                                              arbitration=arb)
        require(command(restored) == actual["choice"], "failed to restore the original vote")
        row.update(direct_only=dict(eligible=sorted(direct), priority=sorted(preferred), choice=command(vote)),
                   restored=command(restored))
    return row


def phase_comparison(arb, previous, continued, checked, *, sealed):
    offers = [p for p in arb["candidates"] if p["ready"]]
    if not any(supplier(p) == "phase_relation" for p in offers):
        return
    if checked:
        actual = checked["actual"]
    else:
        independent, active, original = domain(arb, offers, previous, continued)
        actual = replay(original, offers, independent, active, "actual", require_new_visit=True)
        if actual["choice"] is None:
            return dict(status="unknown_visit", sealed=False)
        require(actual["choice"] == command(arb["choice"]) and actual["eligible"] == sorted(arb["ranking_ready"])
                and arb["round"] == previous.round_number + int(not active), "legacy baseline changed")
    if sealed:
        delta, = [r for r in checked["contrasts"] if r["source"] == "phase_relation"]
    else:
        delta = removal(arb, previous, continued, actual, "phase_relation", None)
    before = actual["choice"]
    after = delta["replay"]["choice"]
    return dict(status="checked" if after is not None else "unknown_visit", sealed=sealed,
                removed=delta["removed"], actual=before, late=delta["late"], trial=after,
                direct_only=(delta.get("direct_only") or {}).get("choice"), restored=delta.get("restored"),
                changed_question=delta["changed_question"], changed_command=delta["changed_command"],
                changed_candidates=delta["changed_candidates"])


def check_source_routes(arb, previous, continued, *, enabled, phase=False):
    candidates = arb["candidates"]
    offers = [p for p in candidates if p["ready"]]
    require(type(phase) is bool and (not phase or enabled), "invalid phase protocol")
    sources = ("comparison", "query", "joint_method", "circuit", "regulation") + (
        ("phase_relation",) if phase else ()) + ("operational", "generated_route", "search_experiment", "factor_experiment",
                                                 "whole_experiment", "revision_experiment", "reverse_experiment")
    exposed = {supplier(p) for p in offers}
    names = [name for name in sources if name in exposed]
    require(("source_replay" in arb) == bool(enabled and names), "exposure changed")
    if not enabled or not names:
        return
    saved = arb["source_replay"]
    require(isinstance(saved, dict) and len(saved.get("contrasts", [])) == len(names), "lost a source")
    independent, active, original = domain(arb, offers, previous, continued)
    actual = replay(original, offers, independent, active, "actual", observed=saved["actual"])
    require(actual["eligible"] == sorted(arb["ranking_ready"]) and actual["choice"] == command(arb["choice"])
            and arb["round"] == previous.round_number + int(not active), "changed the paid round")
    rows = []
    for name, claimed in zip(names, saved["contrasts"], strict=True):
        rows.append(removal(arb, previous, continued, actual, name, claimed))
    result = dict(version=1, actual=actual, contrasts=rows)
    require(json.dumps(saved, sort_keys=True) == json.dumps(result, sort_keys=True),
            "changed the removed source, eligibility, vote or command")
    return result
