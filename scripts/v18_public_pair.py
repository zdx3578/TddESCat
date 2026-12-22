"""Compare original bounded captures only through their first public divergence."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import tomllib

from scripts.check_v13_process import check_profile, replay_matches
from scripts.evaluate_public24 import unconfirmed_transport
from scripts.evaluate_public25 import charged_ordinary_actions
from scripts.v14_public_prefix import check_event_names, public_blob, read_public_file
from scripts.v14_public_windows import original_launch_identity
from tests.bench.public_coverage import parameter_key
from tddesc_tools.codex_feedback import check_original_source
from tddesc_tools.isolation import NativeAccessUnavailable, validate_public_access


def official_pin():
    return json.loads((Path(__file__).resolve().parents[1] / "config/official-public25-sources.json").read_bytes())


def installed_source(official, game):
    entry = official["games"][game]
    return dict(environment="official_offline_http", game_id=game, catalog_sha256=official["catalog_sha256"],
                game_source_sha256=entry["source_sha256"], metadata_sha256=entry["metadata_sha256"],
                toolkit=official["toolkit"], engine=official["engine"])


def strategy_digest(profile):
    """Compare the deployed policy, ignoring only launch-local addresses.

    attempt_profile has already checked the exact case, budget and deployment
    paths. Binary and policy file contents stay bound to each launch build.
    """
    normalized = dict(profile)
    for section, keys in (("environment", ("base_url",)), ("learning", ("engine", "policy_file")),
                          ("compute", ("solver_python", "circuit_python", "factor_kernel"))):
        normalized[section] = dict(profile[section])
        for key in keys:
            value = normalized[section][key]
            if not isinstance(value, str) or not value or (section != "environment" and not Path(value).is_absolute()):
                raise ValueError("Expected a deployed address for " + key)
            del normalized[section][key]
    payload = json.dumps(normalized, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(payload.encode()).hexdigest()


def attempt_profile(case, public, game, limit, remaining):
    check_profile(public / "agent.toml", game, ordinary_limit=remaining)
    original = read_public_file(case, "agent.toml")[0]
    expected = tomllib.loads(original.decode())
    effective = tomllib.loads(read_public_file(public, "agent.toml")[0].decode())
    if expected["execution"]["max_ordinary_actions"] != limit:
        raise ValueError("Ordinary command budget differs from the original configuration")
    expected["execution"]["max_ordinary_actions"] = remaining
    expected["environment"]["base_url"] = effective["environment"]["base_url"]
    if expected != effective:
        raise ValueError("The original bounded profile changed at launch")
    return sha256(original).hexdigest()


def selected_public(directory, identity, run):
    game, budget = identity["game"], identity["ordinary_action_budget"]
    attempt = run.get("selected_attempt", "")
    if (not isinstance(game, str) or game not in official_pin()["games"] or run.get("game_id") != game
            or type(budget) is not int or budget < 1
            or attempt not in ("", "transport-retry") or bool(attempt) != ("discarded_transport_attempt" in run)):
        raise ValueError("Unknown diagnostic game, budget or native attempt")
    if attempt:
        first = run["discarded_transport_attempt"]
        if (not isinstance(first, dict) or first.get("game_id") != game or first.get("verified") is True
                or "selected_attempt" in first or "discarded_transport_attempt" in first
                or type(first.get("budget_ordinary_actions")) is not int or first["budget_ordinary_actions"] != budget
                or not first.get("transport_failure")):
            raise ValueError("A retry must identify its single discarded transport attempt")
    return directory / game / attempt / "public"


def remaining_budget(total, earlier, selected):
    if (any(type(n) is not int for n in (total, earlier, selected))
            or earlier < 0 or selected < 1 or earlier + selected > total):
        raise ValueError("Ordinary actions exceed the original budget")
    return total - earlier


def check_diagnostic_overrides(overrides, actual):
    """Use the same closed set of options at template projection and launch verification."""
    from scripts.v21_metered_motion import EXCLUSIONS, MASK, PRIORITY_MASK
    from scripts.v21_scoped_claims import valid_withdrawal

    if type(overrides) is not dict:
        raise ValueError("Invalid diagnostic overrides")
    selected = EXCLUSIONS.intersection(overrides)
    if len(selected) > 1 or EXCLUSIONS.intersection(actual) != selected:
        raise ValueError("Mixed or unrecorded diagnostic intervention")
    active = not actual.get("frozen_evaluation")
    numbered = ("withdraw_click_sequence", "withhold_regulation_sequence", MASK, PRIORITY_MASK)
    for key, value in overrides.items():
        if (not ((key == "julia_opt_level" and type(value) is int and value in range(4))
                 or (key == "julia_trace_compile" and value is True)
                 or (key == "measure_origin_prices" and active and value is True)
                 or (key in numbered and active and type(value) is int and 0 < value < 2**63)
                 or (key == "withdraw_scoped_use" and active and valid_withdrawal(value)))
                or type(actual.get(key)) is not type(value) or actual[key] != value):
            raise ValueError("Unexpected diagnostic override")


def bounded_origin(directory, identity, report, audited):
    """Use each launch's own source pins and private seal, never the current solver build."""
    run = report["environment_run"]
    public = selected_public(directory, identity, run)
    game, budget = identity["game"], identity["ordinary_action_budget"]
    case = directory / game
    charged = charged_ordinary_actions(case / "public") if run.get("selected_attempt") else 0
    remaining = remaining_budget(budget, charged, audited["ordinary_actions"])
    state = json.loads(read_public_file(public, "supervision.json")[0])
    seal = original_launch_identity(public, state)
    source = json.loads(read_public_file(public, "arc-source.json")[0])
    pin = official_pin()
    check_original_source(source, game, pin)
    official = installed_source(dict(pin, toolkit=source["toolkit"], engine=source["engine"]), game)
    profile = attempt_profile(case, public, game, budget, remaining)
    overrides = identity.get("diagnostic_overrides", {})
    actual = tomllib.loads(read_public_file(public, "agent.toml")[0].decode())["execution"]
    check_diagnostic_overrides(overrides, actual)
    original_run = json.loads(read_public_file(public, "generalization.json")[0])
    if (any(run.get(k) != v for k, v in original_run.items())
            or run.get("budget_ordinary_actions") != remaining
            or run.get("budget_commands") != "unlimited" or audited["game_id"] != game
            or run.get("confirmed_actions") != audited["ordinary_actions"] or run.get("resets") != audited["confirmed_resets"]
            or charged_ordinary_actions(public) != audited["ordinary_actions"]):
        raise ValueError("The selected native attempt changed its profile, command count or remaining budget")
    if seal == "verified":
        try:
            validate_public_access(json.loads(read_public_file(public, "native-access.json")[0]), public=public)
        except NativeAccessUnavailable:
            seal = "missing_native_access"
    previous_seal = None
    if run.get("selected_attempt"):
        first = run["discarded_transport_attempt"]
        initial = case / "public"
        attempt_profile(case, initial, game, budget, budget)
        previous = json.loads(read_public_file(initial, "supervision.json")[0])
        previous_seal = original_launch_identity(initial, previous)
        if (first["transport_failure"] != unconfirmed_transport(case)
                or any(previous.get(k) != state.get(k) for k in ("learning_build", "implementation_commit", "arc_source_sha256"))):
            raise ValueError("A retry lacks its quarantined first attempt")
    ledger = [(h["event"], h["response_sha256"], h["frames"]) for h in audited["receipt_hashes"]]
    receipt_hash = sha256(json.dumps(audited["receipt_hashes"], sort_keys=True, separators=(",", ":")).encode())
    replay = replay_matches(public, ledger)
    complete = (run.get("verified") is True and state.get("state") == "FINISHED"
                and run.get("worker_exit") == run.get("capture_exit") == run.get("replay_exit") == 0
                and (audited["ordinary_actions"] == remaining or audited["WIN"] is True))
    status = seal
    if seal == "verified":
        if identity.get("git_commit") != state["implementation_commit"]:
            status = "different_commit"
        elif (identity["solver_sources"] != state["solver_source_sha256"]
              or report["solver_sources_at_end"] != identity["solver_sources"]):
            status = "different_sources"
        elif previous_seal not in (None, "verified"):
            status = "unsealed_prior_attempt"
        elif "launch_build" not in identity:
            status = "missing_diagnostic_launch_identity"
        elif (identity["launch_build"] != state["learning_build"] or report.get("ending_build") != state["learning_build"]
              or identity.get("case_sha256") != profile
              or identity.get("official_source") != official or report.get("effective_template_match") is not True):
            status = "different_build_or_profile"
        elif not replay:
            status = "unverified_replay"
        elif not complete:
            status = "incomplete_case"
        else:
            status = "verified_bounded_launch"
    return dict(status=status, launch_identity=seal, commit=state.get("implementation_commit"),
                **({"diagnostic_overrides": overrides} if overrides else {}),
                source_sha256=state.get("solver_source_sha256"), config_sha256=state.get("config_sha256"),
                agent_template=identity["agent_template"], receipt_chain_sha256=receipt_hash.hexdigest(),
                official=official, replay_verified=replay, attempt_completed_or_won=complete,
                attempt=run.get("selected_attempt") or "initial", earlier_launch_identity=previous_seal,
                earlier_charges=charged, remaining_budget=remaining)


def visible_output(response):
    """Public observation without the per-launch session identifier."""
    pixels = json.dumps(response["frame"], separators=(",", ":")).encode()
    return dict(game=response["game_id"], state=response["state"], levels=response["levels_completed"],
                target=response["win_levels"], full_reset=response.get("full_reset"),
                menu=response["available_actions"], frames_sha256=sha256(pixels).hexdigest())


def check_intervention_identity(guid, group, command, event):
    """Bind the session prefix used for independence to the original response bytes."""
    if (not isinstance(guid, str) or not guid or group != guid
            or event != "e-" + sha256(guid.encode()).hexdigest()[:16] + "-" + command):
        raise ValueError("Comparison event or intervention group differs from its original session")


def observed_trace(public, audited):
    trace = []
    prior = None
    for row in audited["receipt_hashes"]:
        raw = read_public_file(public, Path("events") / (row["event"] + ".json"))[0]
        event = json.loads(raw)
        check_event_names(event)
        response = json.loads(public_blob(public, row["response_sha256"]))
        check_intervention_identity(response.get("guid"), event.get("intervention_group"), event["command_ref"], row["event"])
        if (sha256(raw).hexdigest() != row["descriptor_sha256"] or event["event_id"] != row["event"]
                or event["command_ref"] != row["command"]
                or event["before_ref"] != prior or event["response_blob"] != row["response_sha256"]
                or parameter_key(response["action_input"]) != parameter_key(event["action"])
                or prior is None and event["action"]["id"] != 0):
            raise ValueError("Comparison lost an audited public transition")
        trace.append((event["action"], visible_output(response)))
        prior = row["event"]
    if not trace or len(trace) != audited["ordinary_actions"] + audited["confirmed_resets"]:
        raise ValueError("Incomplete comparison trace")
    return trace


def prefix_cut(first, second):
    """No resynchronization after a different command, reading or length."""
    for i, ((a, x), (b, y)) in enumerate(zip(first, second)):
        if a != b:
            return i, "command"
        if x != y:
            return i, "observation"
    return min(len(first), len(second)), "end" if len(first) == len(second) else "length"


def boundary_descriptor(public, row):
    raw = read_public_file(public, Path("events") / (row["event"] + ".json"))[0]
    event = json.loads(raw)
    if (sha256(raw).hexdigest() != row["descriptor_sha256"] or event["event_id"] != row["event"]
            or event["command_ref"] != row["command"]):
        raise ValueError("Unpaired command changed after audit")
    return event


def deadline_ablation(arbitration):
    """Rerank the original ready offers, changing only the deadline selection rule."""
    from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking, planning_service

    comparison = arbitration.get("comparison") or {}
    if arbitration.get("experiment_deadline_version") != 1 or not comparison.get("deadline"):
        return None
    without = dict(arbitration, experiment_deadline_version=0,
                   comparison={k: v for k, v in comparison.items() if k != "deadline"})
    offers = [p for p in without["candidates"] if p["ready"]]
    ready = set(without["ranking_ready"])
    alternate, scope, counts = frozen_offer_ranking(
        offers, ready, without["service_index"], priority=frozen_history_priority(without),
        compatible=True, arbitration=without)
    group = [p for p in offers if p["action"] == alternate["action"]]
    actual = arbitration["choice"]
    return dict(scope="frozen_offers_only", counterfactual_outcomes="unobserved",
                action_changed=alternate["action"] != actual["action"],
                leader_changed=alternate["question"] != actual["question"],
                comparison_scope_changed=scope != comparison["scope"],
                without_deadline=dict(action=alternate["action"], question=alternate["question"],
                                      source=alternate["source"], reason=alternate.get("reason"),
                                      comparison_scope=scope,
                                      eligible_planning_tickets=sorted(planning_service(group, alternate, ready)),
                                      votes=[dict(action=list(k), votes=counts[k]) for k in sorted(counts)]))


def preparation_tickets(arbitration, contracts, remaining):
    """A producer command alone does not imply adoption of its experiment."""
    from scripts.v18_effect_route import served_experimental_starts

    proposals = {p["question"]: p for p in arbitration["candidates"] if p.get("capability") is not None}
    selected = [c for q, c in contracts.items() if "capability" in c or q in proposals]
    if len(selected) > 1 or any(c["question"] not in proposals for c in selected):
        raise ValueError("The selected preparation has no unique frozen planning ticket")
    version = arbitration.get("experiment_deadline_version", 0)
    deadline = served_experimental_starts(arbitration, proposals, selected, remaining) if version else None
    preparations = []
    choice = arbitration["choice"]
    for question, p in proposals.items():
        cap = p["capability"]
        ticket = contracts.get(question)
        if ((ticket is not None) != (question in arbitration["served"])
                or ticket is not None and (ticket.get("capability") != cap
                    or ticket["action"] != choice["action"] or ticket["action"] != p["action"])):
            raise ValueError("Preparation service differs from the original selected contract")
        preparations.append(dict(question=question, action=p["action"], operation=p["reason"],
                                 definition=cap["goal"]["definition"], previous=cap["previous"],
                                 rebound="rebound" in cap["goal"]["condition"],
                                 served_as=("not_served" if ticket is None else
                                            "leader" if choice["question"] == question else "accompanying")))
    return dict(preparations=preparations, deadline_version=version, deadline=deadline,
                deadline_ablation=deadline_ablation(arbitration))


def boundary_ranking(decision, event, prior, remaining):
    from scripts.v14_public_validation import checked_service_votes
    from scripts.v18_capability_evidence import protected_service

    arb = decision["task_arbitration"]
    if arb["remaining_actions"] != remaining or remaining <= 0:
        raise ValueError("Unpaired action did not have the common remaining budget")
    counts = checked_service_votes(arb, event, prior, required=True)
    contracts = {c["question"]: c for c in decision["question_contracts"]}
    if (len(contracts) != len(decision["question_contracts"]) or set(contracts) != set(arb["served"])
            or any(c["before_ref"] != event["before_ref"] or c["action"] != event["action"]
                   for c in contracts.values())):
        raise ValueError("Diverging dispatch lost a served question or changed its command")
    comparison = arb["comparison"]
    compared = []
    for row in comparison["rows"]:
        science = row["science"] or {}
        compared.append(dict(action=row["action"], question=row["question"], votes=counts[tuple(row["action"])],
                             guaranteed_steps=(row["goal"] or {}).get("guaranteed"),
                             guaranteed_exclusions=science.get("guaranteed"),
                             conditional_exclusions=science.get("conditional"),
                             consequences=[dict(question=c["question"], serviceable=c["serviceable"],
                                                guaranteed_steps=c["root_consequence"]["guaranteed"])
                                           for c in row["consequences"]]))
    # Preserve offer order. Opportunity indices refer to the ready subsequence only.
    fields = ("question", "action", "source", "reason", "control", "ready", "unit", "comparison_scope",
              "separation", "information", "unvisited")
    return dict(status="reranked", decision_reason=decision["reason"], service_index=arb["service_index"],
                ranking_ready=arb["ranking_ready"], served=arb["served"], coverage_start=arb.get("coverage_start"),
                served_contracts=[{k: c[k] for k in ("question", "action", "source", "reason")}
                                  for c in contracts.values()],
                candidates=[{k: c[k] for k in ("action", "rank", "reason")} for c in decision["candidates"]],
                offers=[{k: p[k] for k in fields if k in p} for p in arb["candidates"]],
                comparison={k: comparison[k] for k in ("scope", "unit", "winner", "reason")},
                compared=compared, opportunities=comparison["opportunities"],
                protected_service=protected_service(arb, contracts), preservation=comparison.get("preservation"),
                **preparation_tickets(arb, contracts, remaining))


def checked_boundary_decision(arm, shared, remaining, boundary):
    """Recheck the predecessor and sealed dispatch. Never open the divergent response."""
    from scripts.check_v13_process import check_dispatch_seal

    public = arm["public"]
    previous, row = arm["receipts"][shared-1:shared+1]
    before, event = (boundary_descriptor(public, r) for r in (previous, row))
    prior = json.loads(public_blob(public, previous["response_sha256"]))
    if (before["response_blob"] != previous["response_sha256"] or event["before_ref"] != previous["event"]
            or (before["action"], visible_output(prior)) != arm["trace"][shared-1]
            or event["action"] != arm["trace"][shared][0]):
        raise ValueError("Diverging command no longer follows the common visible predecessor")
    result = dict(boundary, confirmed_before=dict(event=previous["event"], command=previous["command"],
                                                 action=before["action"], response_sha256=before["response_blob"]))
    if not event["action"]["id"]:
        return dict(result, status="reset")
    if not event.get("dispatch"):
        return dict(result, status="no_dispatch_seal")
    ref = row["command"]
    command = json.loads(read_public_file(public, Path("commands") / (ref + ".json"))[0])
    data = read_public_file(public, Path("decisions") / (ref + ".json"))[0]
    if (command["command_id"] != ref or command["dispatch"] != event["dispatch"]
            or sha256(data).hexdigest() != boundary["decision_sha256"]):
        raise ValueError("Diverging action lost its pre-dispatch decision")
    check_dispatch_seal(public, event, command, (before, prior))
    result["prediction_sha256"] = event["dispatch"]["prediction_sha256"]
    decision = json.loads(data)
    arb = decision.get("task_arbitration") or {}
    if arb.get("action_comparison_version") != 3 or arb.get("service_vote_version") != 1:
        return dict(result, status="no_joint_ranking")
    session = json.loads(read_public_file(public, "learning/session.json")[0])
    return dict(result, effect_preparation_version=session.get("effect_preparation_version", 1),
                **boundary_ranking(decision, event, prior, remaining))


def decision_boundary(arms, shared, ordinary, remaining, boundary):
    trace = arms["baseline"]["trace"]
    prefix = json.dumps(trace[:shared], sort_keys=True, separators=(",", ":")).encode()
    decisions = {name: checked_boundary_decision(arm, shared, remaining, boundary[name])
                 for name, arm in arms.items()}
    for name, other in (("baseline", "candidate"), ("candidate", "baseline")):
        reranked = decisions[name].get("deadline_ablation")
        if reranked:
            reranked["matches_other_command"] = reranked["without_deadline"]["action"] == decisions[other]["action"]
    return dict(scope="frozen_dispatch_only", command_position_including_reset=shared+1,
                shared_ordinary_actions=ordinary, remaining_actions=remaining,
                visible_prefix_sha256=sha256(prefix).hexdigest(), menu=trace[shared-1][1]["menu"],
                decisions=decisions, counterfactual_outcomes="unobserved")


def boundary_choice(public, row):
    """Read only pre-command evidence for the first actions that can no longer be paired."""
    event = boundary_descriptor(public, row)
    record = dict(event=row["event"], command=row["command"], before=event["before_ref"], action=event["action"])
    if not event["action"]["id"] or not event.get("dispatch"):
        return record
    data = read_public_file(public, Path("decisions") / (row["command"] + ".json"))[0]
    digest = sha256(data).hexdigest()
    if digest != event["dispatch"]["decision_sha256"]:
        raise ValueError("Unpaired decision differs from its pre-dispatch seal")
    choice = (json.loads(data).get("task_arbitration") or {}).get("choice") or {}
    return dict(record, decision_sha256=digest, choice={k: choice[k] for k in
                ("source", "question", "reason", "control", "control_use", "goal_continuation") if k in choice})


def prefix_readings(evidence, refs):
    """Do not carry later qualifications, withdrawals or outstanding work back across the cut."""
    counts, adopted = {}, []
    for topic, result in evidence["evidence"].items():
        readings = [r for r in result["readings"] if r["event"] in refs]
        counts[topic] = dict(Counter(r["status"] for r in readings))
        for r in readings:
            if (topic == "grant_reuse" and r.get("action") is not None or
                    topic == "visible_continuation" and r.get("adopted") is True):
                adopted.append(dict(topic=topic, **r))
    return dict(counts=counts, adopted=adopted)


def prefix_scope(shared, verified, independent, same_budget, same_template):
    return ("sealed_bounded_prefix" if shared > 0 and verified and independent and same_budget and same_template
            else "descriptive_only")


def prefix_workload(measurements, refs):
    """Count frozen graphs per decision. No estimate for absent graphs or missing timers."""
    rows = [r for r in measurements if r["event"] in refs]
    if len(rows) != len({r["event"] for r in rows}):
        raise ValueError("Repeated command in the common observation prefix")
    times = {}
    for k in ("durable_receipt_to_receipt_seconds", "decision_seconds",
              "confirmed_to_decision_seconds", "transport_round_trip_seconds"):
        values = [r[k] for r in rows if r.get(k) is not None]
        complete = bool(rows) and len(values) == len(rows)
        times[k] = dict(observations=len(values), missing=len(rows) - len(values),
                        observed_sum=sum(values) if values else None, total=sum(values) if complete else None,
                        maximum=max(values, default=None))
    graphs = [r["checked_projection"] for r in rows if r.get("checked_projection")]
    proofs = [p for g in graphs for p in g["proofs"].values()]
    work = None
    if proofs:
        work = {k: sum(p[k] for p in proofs) for k in ("roots", "states", "beliefs", "ranked_beliefs",
                "explored", "common_commands_examined", "complete_choices", "visible_branches", "missing", "interrupted")}
        work.update({k: sum(g[k] for g in graphs) for k in ("ranked_rows", "ranked_commands", "projected_sources")})
        work.update(proofs=len(proofs), peak_beliefs=max(p["beliefs"] for p in proofs),
                    winning_roots=sum(p["root_rank"] is not None for p in proofs))
    from scripts.v18_numeric_consumers import declared_totals, scalar_totals
    declared = declared_totals([r["declared_scalars"] for r in rows if "declared_scalars" in r])
    scalar = scalar_totals([r["scalar_work"] for r in rows if "scalar_work" in r])
    return dict(ordinary=len(rows), times=times, actions_with_checked_graphs=len(graphs), graph_counts=work,
                **({"scalar_work": scalar} if scalar else {}),
                **({"declared_scalars": declared} if declared else {}))


def compare_traces(arms):
    first, second = (arms[k]["trace"] for k in ("baseline", "candidate"))
    shared, reason = prefix_cut(first, second)
    boundary, readings, work = {}, {}, {}
    for name, arm in arms.items():
        rows = arm["receipts"]
        boundary[name] = boundary_choice(arm["public"], rows[shared]) if shared < len(rows) else None
        if reason == "observation":
            boundary[name]["visible"] = arm["trace"][shared][1]
        refs = {r["event"] for r in rows[:shared]}
        summary = arm["summary"]
        readings[name] = prefix_readings(summary["capability_evidence"], refs)
        if "numeric_guards" in summary:
            from scripts.v18_numeric_consumers import guard_totals
            readings[name]["numeric_guards"] = guard_totals(
                [r for r in summary["numeric_guards"] if r["event"] in refs])
        readings[name]["distinction_uses"] = {
            domain: [r for r in evidence["readings"] if r["event"] in refs]
            for domain, evidence in summary["distinction_uses"]["domains"].items()}
        work[name] = prefix_workload(summary["cost"]["per_action_seconds"], refs)
        if work[name]["ordinary"] != sum(bool(a["id"]) for a, _ in arm["trace"][:shared]):
            raise ValueError("Missing an ordinary command measurement in the common prefix")
    origins = [arm["summary"]["origin"] for arm in arms.values()]
    if origins[0]["official"] != origins[1]["official"]:
        raise ValueError("Compared controllers used different original game or engine releases")
    sessions = [{r["event"].rsplit("-c", 1)[0] for r in arm["receipts"]} for arm in arms.values()]
    independent = sessions[0].isdisjoint(sessions[1])
    verified = all(o["status"] == "verified_bounded_launch" for o in origins)
    templates = [arm["summary"]["build"]["agent_template"] for arm in arms.values()]
    same_template = (isinstance(templates[0], str) and re.fullmatch(r"[0-9a-f]{64}", templates[0]) is not None
                     and templates[0] == templates[1])
    strategies = [arm["summary"]["effective_strategy_sha256"] for arm in arms.values()]
    policies = [arm["summary"]["build"].get("launch_build", {}).get("policy_sha256") for arm in arms.values()]
    same_strategy = (strategies[0] == strategies[1] and policies[0] == policies[1]
                     and isinstance(policies[0], str) and re.fullmatch(r"[0-9a-f]{64}", policies[0]) is not None)
    same_budget = origins[0]["remaining_budget"] == origins[1]["remaining_budget"]
    extra = {}
    if (reason == "command" and shared and verified and independent and same_budget
            and same_template and same_strategy):
        ordinary = work["baseline"]["ordinary"]
        extra["decision_boundary"] = decision_boundary(
            arms, shared, ordinary, origins[0]["remaining_budget"] - ordinary, boundary)
    return dict(shared=shared, stop=reason, verified_bounded_launches=verified,
                disjoint_sessions=independent, same_agent_template=same_template,
                same_remaining_budget=same_budget, same_effective_strategy=same_strategy,
                shared_ordinary_actions=work["baseline"]["ordinary"],
                shared_prefix_readings=readings, shared_prefix_workload=work, first_unpaired=boundary,
                differing_fields=([k for k, v in first[shared][1].items() if second[shared][1][k] != v]
                                  if reason == "observation" else []),
                first_command_difference=shared + 1 if reason == "command" and shared else None,
                scope=prefix_scope(work["baseline"]["ordinary"], verified, independent, same_budget,
                                   same_template and same_strategy),
                counterfactual_outcomes="unobserved", **extra)
