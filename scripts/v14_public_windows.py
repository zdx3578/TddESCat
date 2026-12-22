"""Read-only reports for consecutive groups of five confirmed public actions."""

from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import tomllib

from scripts.v14_public_prefix import (
    check_event_names, confirmed_public_response, live_cognitive_progress, read_public_file,
    window_public_observation,
)
from scripts.check_v13_process import check_receipt_command
from scripts.v18_object_stability import stability_outcomes
from scripts.v18_numeric_consumers import numeric_window
from tests.bench.check_real_public import frozen_public_experiment
from tddesc_tools.window_observer import window_identity


WINDOW_SIZE = 5
COLORS = {"green": "🟢", "yellow": "🟡", "red": "🔴", "gray": "⚪"}
TERMINAL_STATES = {"WIN", "GAME_OVER"}


def history_contract(decision, check, questions):
    forecast = decision.get("history_prediction") or {}
    selected = forecast.get("prospective_dispatch")
    if selected is None or selected["question"] not in questions:
        return None
    ticket = selected["ticket"]
    tests = [row for row in forecast.get("future_tests", ()) if row["id"] == ticket]
    results = [row for row in (check.get("history_prediction_feedback") or {}).get("future_tests", ())
               if row["ticket"] == ticket]
    if len(tests) != 1 or len(results) != 1:
        return None
    test, = tests
    observed, = results
    outcome, reason = questions[selected["question"]]
    if reason not in ("awaiting_next_input", "future_test_observed"):
        return None
    remaining = test["steps"][len(observed["events"]):] if outcome == "pending" else []
    return dict(ticket=ticket, question=selected["question"], outcome=outcome, reason=reason,
                confirmed=observed["events"], expected_steps=test["steps"], status=observed["status"],
                required_input=remaining[0][0] if remaining else None)


def window_effects(decision, prediction, check, facts, *, summary):
    """Project only *after* checking declarations, revisions and their physical deliveries.

    Terminal and category readers consume one outcome per declaration
    and the original contracts. Never retain expanded formula trees for
    those readers. Full evidence and interactive feedback keep them.
    """
    recorded = {row["ref"]: row for row in facts}
    declarations = decision.get("effect_declarations", ())
    before = dict(event=decision["before_ref"], uses=decision.get("question_contracts", ()))
    if summary:
        queries = []
        for item in declarations:
            key = item["query_ref"]
            result = recorded.get(key)
            queries.append(dict(query=key, verification=None if result is None else
                                dict(status=result.get("status", "unread"))))
        return dict(before=before, queries=queries)
    outputs = [{
        "query": row["query_ref"], "definition": row.get("definition_version"),
        "expected": row.get("value"), "guard": row.get("guard"), "reads": row.get("reads", ()),
        "verification": recorded.get(row["query_ref"]),
    } for row in declarations]
    return dict(before=dict(event=before["event"], forecast=prediction.get("predicted_values"), uses=before["uses"]),
                queries=outputs, revisions=check.get("revisions", ()))


def audited_action(event, prior, decision, prediction, check, facts, questions, sources, uses,
                   retired, controls, main_control, roles, goal_recheck, open_questions, construction_coverage=None,
                   *, summary=False):
    from scripts.v14_public_diagnosis_audit import checked_witness_reuse

    arbitration = decision.get("task_arbitration") or {}
    checked_ranking = frozen_public_experiment(decision, event, prior, check, exploration_only=False)
    history_wait=arbitration.get("window_history_wait")
    if history_wait!=check.get("window_history_wait"):
        raise ValueError("History diagnosis lost its waiting decision at receipt settlement")
    settlement = check.get("question_settlement") or {}
    offered = arbitration.get("candidates", ())
    controls = list(controls.values()) if controls is not None else [] if main_control is None else [main_control]
    controls = [item for item in controls
                if item["receipt"].get("representative", item["receipt"]["question"]) == item["receipt"]["question"]]
    feedback = check.get("public_relation_feedback") or {}
    coverage = check.get("coverage") or {}
    results = window_effects(decision, prediction, check, facts, summary=summary)
    return dict(
        arbitration=dict(ranking_verified=checked_ranking is not None, choice=arbitration.get("choice"),
                         comparison=arbitration.get("comparison"), candidates=offered,
                         ready=arbitration.get("ready"), blocked=arbitration.get("blocked"),
                         ranking_ready=arbitration.get("ranking_ready", arbitration.get("ready")),
                         preservation_requests=arbitration.get("preservation_requests", []),
                         served=arbitration.get("served"), retired=retired),
        before=results["before"], queries=results["queries"],
        residuals=feedback.get("residual_questions", ()), sources=sources,
        construction_uses=uses, construction_use_coverage=construction_coverage, controls=controls, roles=list(roles.values()),
        witness_reuse=checked_witness_reuse(event["event_id"], check.get("witness_reuse")),
        action_object_unit=check.get("action_object_unit"), abstract_query_obligations=check.get("abstract_query_obligations"),
        goal=dict(plan=(decision.get("policy") or {}).get("goal_plan"), recheck=goal_recheck),
        confirmation=check.get("repeat_confirmation"),
        whole_effect=dict(complete=(check.get("evidence") or {}).get("complete"),
                          unexplained_pixels=coverage.get("unexplained_pixels")),
        confirmed_action_domain=(coverage.get("domain") or {}).get("confirmed_actions"),
        **({} if summary else {"revisions": results["revisions"]}),
        questions=dict(before=settlement.get("before"), after=open_questions,
                       offered=settlement.get("questions", ()), independently_read=questions,
                       recovered=settlement.get("recovered", ())),
        **{k: check[k] for k in ("unclaimed", "scoped_settlement", "stationary_response") if k in check},
        operator_judgment=check.get("operator_judgment"),
        preservation_comparison=check.get("preservation_comparison"),
        window_preservation=decision.get("window_preservation"),
        window_preservation_feedback=check.get("window_preservation_feedback"),
        control_components=check.get("control_components"),
        control_followup=check.get("control_followup"),
        window_construction_request=decision.get("window_construction_request"),
        window_construction_feedback=check.get("window_construction_feedback"),
        window_history_routing_version=arbitration.get("window_history_routing_version",1),
        **({"permutation_visits": [r["visit"] for r in
                (arbitration["permutation_route"][k] for k in ("actual", "rank_only", "withdrawn")) if r["visit"]]}
           if "permutation_route" in arbitration else {}),
        **({"source_visits": [row["visit"] for row in
                [arbitration["source_replay"]["actual"],
                 *(r["replay"] for r in arbitration["source_replay"]["contrasts"])] if row["visit"]]}
           if "source_replay" in arbitration else {}),
        window_history_review=arbitration.get("window_history_review"),
        window_history_wait=history_wait,
        window_history_feedback=check.get("window_history_feedback"),
        window_comparisons=check.get("window_comparisons"),
        history=history_contract(decision, check, questions))


def original_launch_identity(public, supervision):
    """Verify launch-time bytes. A later checkout cannot qualify an old session."""
    if "implementation_status" not in supervision:
        return "unsealed_origin"
    try:
        private = json.loads(read_public_file(public.parent / "private", "native-supervision.json")[0])
    except (FileNotFoundError, PermissionError):
        return "missing_private_origin"
    if set(private) == {"config_sha256", "policy_sha256", "engine_identity", "learning_build"}:
        return "unsealed_origin"
    keys = ("config_sha256", "policy_sha256", "engine_identity", "learning_build",
            "implementation_status", "implementation_commit", "arc_source_sha256", "native_access_sha256")
    build = supervision["learning_build"]
    if (any(private[k] != supervision[k] for k in keys)
            or supervision["solver_source_sha256"] != build["source_sha256"]
            or supervision["binary_sha256"] != private["engine_identity"]["binary_sha256"]):
        raise ValueError("Original supervision does not match the sealed launch")
    if (supervision["implementation_status"] != "verified"
            or not re.fullmatch(r"[a-f0-9]{40}", supervision["implementation_commit"] or "")):
        return "unverified_commit"
    if private["arc_source_sha256"] is None or supervision["execution_mode"] != "native_host":
        return "missing_official_source"
    try:
        for path, key in (("agent.toml", "config_sha256"), ("arc-source.json", "arc_source_sha256"),
                          ("native-access.json", "native_access_sha256")):
            if read_public_file(public, path, digest=True)[0] != private[key]:
                raise ValueError("Original source, access or agent changed after launch")
    except FileNotFoundError:
        return "missing_launch_evidence"
    source = json.loads(read_public_file(public, "arc-source.json")[0])
    if (source["environment"] != "official_offline_http" or source["game_id"] != original_startup(public)["game"]
            or build["worker"] != private["engine_identity"] or private["policy_sha256"] != build["policy_sha256"]):
        return "unmatched_official_profile"
    return "verified"


def original_run_status(public):
    path = Path("supervision.json")
    if not (public / path).is_file():
        return {}
    raw, _ = read_public_file(public, path)
    supervision = json.loads(raw)
    fields = ("state", "execution_mode", "reason", "launch_mode", "code",
              "solver_source_sha256", "learning_build", "implementation_commit", "codex_feedback",
              "introspection", "introspection_log",
              "implementation_status", "config_sha256", "native_access_sha256", "arc_source_sha256")
    status = {key: supervision[key] for key in fields if key in supervision}
    status["launch_identity"] = original_launch_identity(public, supervision)
    if status.get("state") in {"FAILED", "BLOCKED"} and (public / "solver.log").is_file():
        status["solver_log"] = dict(path="solver.log", sha256=read_public_file(public, "solver.log", digest=True)[0])
    return status


def original_startup(public):
    initial = {}
    if (public / "agent.toml").is_file():
        data = tomllib.loads(read_public_file(public, "agent.toml")[0].decode())
        initial = dict(game=data.get("environment", {}).get("game_id"),
                       prior_task_evidence_configured="prior_evidence" in data.get("learning", {}),
                       frozen_evaluation=data.get("execution", {}).get("frozen_evaluation", False),
                       max_public_commands=data.get("execution", {}).get("max_public_commands"),
                       max_ordinary_actions=data.get("execution", {}).get("max_ordinary_actions"))
    return initial


def startup_receipts(public):
    """Recover a reset confirmed before the cognition writer publishes its first head."""
    paths = sorted((public/"events").glob("*.json"))
    if len(paths) != 1:
        return []
    event = json.loads(read_public_file(public, paths[0].relative_to(public))[0])
    check_event_names(event)
    if event["event_id"] != paths[0].stem or event["before_ref"] is not None or event["action"]["id"]:
        return []
    command = event["command_ref"]
    request = json.loads(read_public_file(public, Path("commands")/(command+".json"))[0])
    check_receipt_command(request, event, event["version_refs"]["game"], allow_sent=True)
    response = confirmed_public_response(public, event, request)
    return [dict(event=event["event_id"], command=command, sequence=event["sequence"], kind="initial_reset",
                 before=None, response=event["response_blob"], public=window_public_observation(event, response, None))]


def unpublished_decision(public, snapshot, reason):
    if reason["state"] not in {"failed", "blocked"} or reason["event"] is None:
        return None
    known = list((public/"commands").glob("*.json"))
    ref = snapshot["confirmed_actions"][-1]["sequence"] if snapshot["confirmed_actions"] else 0
    if not known:
        return None
    last = max((int(p.stem[1:]) for p in known if re.fullmatch(r"c[0-9]{9,}", p.stem)), default=0)
    if last != ref:
        return None
    command = f"c{last+1:09}"
    path = Path("decisions")/(command+".json")
    if not (public/path).is_file():
        return None
    data, _ = read_public_file(public, path)
    proposal = json.loads(data)
    if proposal["before_ref"] != reason["event"] or proposal["command_id"] != command:
        return None
    return dict(command=command, action=proposal["action"], predecessor=proposal["before_ref"], decision=str(path))


def action_at_watermark(row, window_evidence):
    ref = row["event"]
    watermark = window_evidence["watermarks"].get(ref)
    observed = window_evidence["verdicts"].get(ref)
    if observed is not None and observed["sequence"] <= row["sequence"]:
        result = dict(verdict=row["verdict"], source=row["source"], adjudication=observed)
    elif watermark is not None and ref in watermark["cognition"]["open"]:
        work = watermark["cognition"]["open"][ref]
        result = dict(verdict=work["status"], source="committed_open_work", failure=work.get("failure"))
    elif row["source"] == "unabsorbed_confirmation":
        result = dict(verdict=row["verdict"], source=row["source"])
    else:
        result = dict(verdict=None, source="as_of_unavailable")
    evidence = {k: v for k, v in row["evidence"].items() if k not in ("verdict_proof", "check_sha256")}
    if "adjudication" in result and "check_sha256" in row["evidence"]:
        evidence["check_sha256"] = row["evidence"]["check_sha256"]
    return dict(event=ref, command=row["command"], sequence=row["sequence"], before=row["before"],
                response=row["response"], receipt=evidence, cognition=result,
                fit_manifest=window_evidence["fits"].get(ref))


def step_key(action):
    return ":".join(str(action.get(key, -1)) for key in ("id", "x", "y"))


def history_followups(actions, resets, termination):
    links = defaultdict(list)
    by_ticket = {}
    reset_sequences = {r["sequence"] for r in resets}
    for i, action in enumerate(actions):
        history = (action.get("audit") or {}).get("history")
        if history is None:
            continue
        event = action["event"]
        ticket = history["ticket"]
        later = actions[i+1] if i+1 < len(actions) else None
        first = later is not None and later["before"] == event
        reset = any(action["sequence"] < n < (later["sequence"] if later else float("inf"))
                    for n in reset_sequences)
        link = dict(history, origin=event, origin_step=action["step"], account_event=event)
        if history["outcome"] == "resolved":
            previous = by_ticket.get(ticket)
            if previous is not None and history["confirmed"][:-1] == previous["confirmed"]:
                link.update(prefix_event=previous["origin"], prefix_step=previous["origin_step"])
            link["status"] = "completed"
            if first:
                links[later["event"]].append(dict(link, status="after_completed_dispatch", account_event=later["event"],
                                                  next_event=later["event"], next_step=later["step"],
                                                  next_command=later["command"], actual_input=step_key(later["receipt"]["action"])))
        elif reset:
            link["status"] = "reset"
        else:
            link["status"] = "awaiting_dispatch"
            if first:
                read = (later.get("audit") or {}).get("history") or {}
                matches = (step_key(later["receipt"]["action"]) == history["required_input"]
                           and read.get("ticket") == ticket
                           and read.get("confirmed") == [*history["confirmed"], later["event"]])
                status = "continued" if matches else "next_dispatch_observed"
                followup = dict(link, status=status, account_event=later["event"], next_event=later["event"],
                                next_step=later["step"], next_command=later["command"],
                                actual_input=step_key(later["receipt"]["action"]))
                links[later["event"]].append(followup)
            elif later is None and termination["state"] in {"failed", "absorption_failed", "blocked"}:
                links[event].append(dict(link, status="required_dispatch_stopped"))
        links[event].append(link)
        by_ticket[ticket] = link
    return links


def question_flow(actions, seen):
    snapshots = [(row.get("audit") or {}).get("questions") for row in actions]
    if not snapshots or any(s is None or s["before"] is None or s["after"] is None for s in snapshots):
        return None
    start = set(snapshots[0]["before"])
    seen.update(start)
    transitions = []
    for row, snapshot in zip(actions, snapshots, strict=True):
        before, after = set(snapshot["before"]), set(snapshot["after"])
        opened = after - before
        removed = before - after
        settled = {q["question"] for q in snapshot["offered"]
                   if snapshot["independently_read"].get(q["question"], (None,))[0] == "resolved"}
        settled.update(q["question"] for q in snapshot["recovered"])
        terminated = set(row["audit"]["arbitration"]["retired"])
        transitions.append(dict(event=row["event"], opened=sorted(opened-seen), reopened=sorted(opened & seen),
                                settled=sorted(removed & settled), terminated=sorted(removed & terminated),
                                without_independent_disposition=sorted(removed-settled-terminated)))
        seen.update(after)
    return dict(before=sorted(start), after=snapshots[-1]["after"], changes=transitions)


def action_coverage(actions):
    domains = {}
    for row in actions:
        receipt = row["receipt"]
        available = receipt["public"]["before"]["available_actions"]
        # The before receipt is the observed domain. Equal screen geometry across
        # different histories does not prove equal causal or reachable domains.
        prior = row["before"]
        for action_id in available:
            domain = domains.setdefault(action_id, dict(menus=set(), parameters=0, dispatched=0, offered=set(), tried=set(),
                                                         readable=0, effects=0, scoped_controls=0))
            if prior not in domain["menus"]:
                domain["menus"].add(prior)
                domain["parameters"] += 4096 if action_id == 6 else 1
            if receipt["action"]["id"] == action_id:
                domain["dispatched"] += 1
                domain["tried"].add(step_key(receipt["action"]))
                phases = receipt["public"]["phases"]
                domain["readable"] += any(p["changed"] is not None for p in phases)
                domain["effects"] += any(p["changed"] for p in phases)
                domain["scoped_controls"] += sum(c["verified"] for c in (row.get("audit") or {}).get("controls", ()))
        for offer in (row.get("audit") or {}).get("arbitration", {}).get("candidates", ()):
            action = offer["action"]
            if action["id"] in available and offer.get("ready", True):
                domains[action["id"]]["offered"].add((prior, step_key(action)))
    return {k: dict(predecessors=len(v["menus"]), legal_parameters=v["parameters"], dispatched=v["dispatched"],
                    frozen_ready_bindings=len(v["offered"]), unvisited=v["parameters"]-v["dispatched"],
                    distinct_commands=len(v["tried"]), legal_command_union=4096 if k==6 else 1,
                    parameter_coverage=len(v["tried"])/(4096 if k==6 else 1),
                    opportunity_adoption=v["dispatched"]/v["parameters"],
                    public_reads=v["readable"], public_effects=v["effects"], verified_control_uses=v["scoped_controls"])
            for k, v in sorted(domains.items())}


def confirmed_binary_forecasts(prediction, verified, event, groups):
    from scripts.v14_effect_alternatives import outside_confirmation_sources, source_group
    from tests.bench.v14_computation_process import canonical

    if not prediction:
        return []
    ref = event["event_id"]
    scope = {k: prediction[k] for k in ("model_ref", "weight_version", "scope", "stratum", "action")}
    answers = []
    for j, target in enumerate(prediction["targets"]):
        if len(target["domain"]) != 2:
            continue
        reading = (verified or {}).get("binary", {}).get(j)
        status = ("missing_probability" if not reading else
                  "unread" if reading["outcome"] is None else
                  "training_group" if not outside_confirmation_sources(groups, ref, verified["fit_sources"]) else
                  "scored")
        answers.append(dict(scope=canonical([scope, target]), target=target, event=ref, group=source_group(groups, ref),
                            forecast=prediction["digest"], status=status, **(reading or {})))
    return answers


def binary_group_scores(readings):
    """Group-mean Brier scores over independently checked binary marginals."""
    from math import fsum

    grouped = defaultdict(dict)
    for r in readings:
        group = grouped[r["scope"]]
        if r["event"] in group and group[r["event"]] != r:
            raise ValueError("A frozen probability has conflicting observations")
        group[r["event"]] = r
    result = []
    for scope, records in sorted(grouped.items()):
        losses = defaultdict(list)
        counts = Counter()
        for r in records.values():
            counts[r["status"]] += 1
            if r["status"] == "scored":
                losses[r["group"]].append((r["probability"]-r["outcome"])**2)
        means = {group: fsum(values)/len(values) for group, values in sorted(losses.items())}
        result.append(dict(scope=scope, counts=dict(counts), by_group=means,
                           brier=fsum(means.values())/len(means) if means else None,
                           independent_sampling=False, positive=next(iter(records.values()))["target"]["domain"][1]))
    return result


def control_group_outcomes(controls):
    """Keep scopes separate, including repeated confirmations in the same source group."""
    groups = defaultdict(lambda: defaultdict(dict))
    for item in controls:
        receipt = item["receipt"]
        if not receipt["source_outside"]:
            continue
        group = groups[receipt["scope"]][receipt["group"]]
        event = receipt["event"]
        status = receipt["status"] if item["verified"] else "unread"
        if group.setdefault(event, status) != status:
            raise ValueError("A single public confirmation has conflicting scoped control readings")
    results = []
    for scope, sources in sorted(groups.items()):
        outcomes = {}
        for source, seen in sorted(sources.items()):
            values = set(seen.values())
            outcomes[source] = ("supported" if values == {"supported"} else
                                "mixed" if {"supported", "refuted"} <= values else
                                "refuted" if "refuted" in values else "unread")
        counts = Counter(outcomes.values())
        total = len(outcomes)
        decidable = counts["supported"] + counts["refuted"]
        results.append(dict(scope=scope, outcomes=outcomes, events=dict(sources), counts=dict(counts),
                            total=total, decidable=decidable, support_rate=counts["supported"]/total,
                            unresolved_rate=(counts["unread"]+counts["mixed"])/total,
                            decidable_support_rate=counts["supported"]/decidable if decidable else None))
    return results


def numerical_followups(actions):
    """Attribute the read only to the window containing its actual confirmation."""
    records = [(a.get("audit") or {}).get("numeric_revisions") for a in actions]
    rows = [r for row in records if row for r in row["readings"]]
    if not rows:
        return {}
    total = {field: sum(row[field] for row in rows) for field in ("queries", "supported", "refuted", "unread")}
    total.update(origins=sorted({row["origin"] for row in rows}),
                 definitions=len({(row["definition"], row["semantics"]) for row in rows}),
                 selected_queries=sum(len(row["selected_queries"]) for row in rows),
                 action_inputs=sum(len(row["action_inputs"]) for row in rows))
    services = [s for row in records if row for s in row.get("services", ())]
    total.update(accompanying=len([s for s in services if not s["selected"]]),
                 accompanying_distinguished=sum(not s["selected"] and bool(s["opposing_pairs"]) for s in services))
    comparisons = [s["ranking"] for s in services if (s.get("ranking") or {}).get("status") == "compared"]
    total.update(rank_tests=len(comparisons), rotated_scopes=sum(r["scope_changed"] for r in comparisons),
                 changed_commands=sum(r["command_changed"] for r in comparisons))
    failures = [r for r in records if r and r.get("refuted_programs")]
    if failures:
        groups = {r["confirmation_group"] for r in failures}
        programs = [p for r in failures for p in r["refuted_programs"]]
        total["refuted_programs"] = dict(queries=sum(p["queries"] for p in programs),
                                        syntax=len({p["syntax"] for p in programs}),
                                        events=len(failures), groups=len(groups) if None not in groups else None)
    if all("expressions" in r for r in rows):
        fields = ("queries", "supported", "refuted", "unread")
        total["expressions"] = {
            group: {k: sum(r["expressions"][group][k] for r in rows) for k in fields}
            for group in ("added", "retained", "undetermined")}
        if any(sum(e[k] for e in total["expressions"].values()) != total[k] for k in fields):
            raise ValueError("Revision expressions lost a numerical reading")
    scores = [s["ranking"]["score_only"] for s in services if (s.get("ranking") or {}).get("score_only")]
    if scores:
        total["score_changes"] = [
            dict(before=s["original_separation"], after=s["without_revision_separation"],
                 scope_changed=s["scope_changed"], leader_changed=s["leader_changed"],
                 command_changed=s["command_changed"]) for s in scores]
    return {"numeric_followups": total}


def learning_effect_counts(actions):
    # The full audit can settle an action later. Do not backfill the original
    # as-of verdict or credit a later adoption to the proposal that led to it.
    primary = Counter()
    events = defaultdict(list)
    for row in actions:
        checked = row.get("audit") or {}
        effects = checked.get("learning_effects")
        if effects is None:
            primary["unverified"] += 1
            continue
        primary[effects["primary"]] += 1
        for kind in ("sources", "protocols", "observations", "revisions", "reused"):
            if effects[kind]:
                events[kind].append(row["event"])
        if checked["reuse_verified"]:
            events["verified_reuse"].append(row["event"])
    return dict(confirmed=len(actions), primary=dict(primary), events=dict(events))


def learning_effect_summary(learning):
    # Primary effects partition confirmations. A revision may also have
    # consumed existing knowledge, so verified reuse is counted separately.
    labels = {"source": "纯来源新增", "protocol": "历史协议", "observation": "新增观测",
              "revision": "用途修订", "reuse": "复用", "unresolved": "未判明", "unverified": "待核"}
    primary = learning["primary"]
    if set(primary) - labels.keys() or sum(primary.values()) != learning["confirmed"]:
        raise ValueError("Learning classes must account for every confirmed action")
    counts = "，".join(f"{label} {primary.get(kind, 0)} 次" for kind, label in labels.items())
    verified = len(learning["events"].get("verified_reuse", ()))
    return (f'独立复核按主效应分列 {learning["confirmed"]} 次确认，{counts}。'
            f'各类中已验证复用共 {verified} 次。')


def experimental_use_counts(actions):
    offers = selections = 0
    routes, denials, rebound = Counter(), Counter(), Counter()
    starts, services, attribution = Counter(), Counter(), {}
    refined_starts, refinements = Counter(), Counter()
    outcomes = Counter()
    uses = defaultdict(set)
    searches, later = {}, defaultdict(set)
    transfers, transferred = {}, defaultdict(set)
    purposes = defaultdict(Counter)
    by_purpose = defaultdict(lambda: defaultdict(set))
    for row in actions:
        audit = row.get("audit") or {}
        experiment = audit.get("effect_preparation")
        if experiment:
            offers += len(experiment["offered"])
            rebound["offered"] += len(experiment.get("rebound_offers", ()))
            if questions := experiment.get("rebound_questions"):
                refined_starts.update(q["question"] for q in questions.values() if q["parent"] is not None)
            routes["offered"] += len(experiment.get("routed_offers", ()))
            denials.update(r["reason"] for r in experiment.get("route_rejections", ()))
            for start in experiment.get("deadline", {}).get("rows", ()):
                starts[start["reason"]] += 1
                services[start["service"]] += 1
            if experiment["selected"] is not None:
                selections += 1
                outcomes[experiment["outcome"]] += 1
                if experiment.get("rebound"):
                    rebound["selected"] += 1
                    rebound[experiment["outcome"]] += 1
                    refine = experiment["rebound"].get("refinement")
                    if refine and refine["parent"] is not None:
                        refinements[refine["comparison"]] += 1
                if experiment.get("route"):
                    routes["selected"] += 1
                    routes[experiment["outcome"]] += 1
        for use in audit.get("guard_method_uses", ()):
            reported = use.get("attribution")
            if reported:
                attribution[row["event"], reported["group"]] = reported["verdict"]
            reading = use.get("method_read")
            if reading:
                counts = purposes[use["purpose"]]
                counts["first" if reading["first_for_purpose"] else "repeat"] += 1
                if reading["stage"] == "recheck":
                    counts["rechecked"] += 1
                elif reading["first"] and reading["stage"] == "joint":
                    counts["joint"] += 1
                if "verdict" in reading:
                    by_purpose[use["purpose"]][row["event"]].add(reading["verdict"])
            hit = use.get("first_guard_read")
            if hit and hit["changed"]:
                # The same term may be reread in another window. Its first
                # ordinary use is determined over the complete audited prefix.
                if not reading or reading["first"]:
                    searches[(use["certificate"], hit["method"], hit["start"])] = hit["delta"]
                if "later_verdict" in hit:
                    later[row["event"]].add(hit["later_verdict"])
                condition = hit.get("transfer")
                if condition:
                    if reading and reading["first"]:
                        transfers[(use["certificate"], hit["method"], hit["start"])] = hit["transfer_delta"]
                    if condition["matched"] and "later_verdict" in hit:
                        transferred[row["event"]].add(hit["later_verdict"])
            generation = use.get("generation")
            if generation:
                kind = "joint_recheck" if reading and reading["stage"] == "recheck" else generation["kind"]
                uses[kind].add((row["event"], use["query"], use["definition"]))
    def observed(rows):
        return dict(Counter(next(iter(values)) if len(values)==1 else "mixed" for values in rows.values()))

    order = dict(earlier=sum(d>0 for d in searches.values()), later=sum(d<0 for d in searches.values()),
                 same=sum(d==0 for d in searches.values()), observed=observed(later))
    if transfers or transferred:
        order["binding_transfer"] = dict(earlier=sum(d>0 for d in transfers.values()),
            later=sum(d<0 for d in transfers.values()), same=sum(d==0 for d in transfers.values()),
            matched=observed(transferred))
    return dict(offered=offers, selected=selections, unselected=offers-selections, outcomes=dict(outcomes),
                **({"rebound": dict(rebound)} if rebound["offered"] else {}),
                **({"guard_attribution": dict(Counter(attribution.values()))} if attribution else {}),
                **({"deadline": dict(reasons=dict(starts), service=dict(services))} if starts else {}),
                **({"rebound_rechecks": dict(stages=dict(refined_starts), observed=dict(refinements))}
                   if refined_starts else {}),
                **({"effect_routes": dict(routes, declined=dict(denials))} if routes["offered"] or denials else {}),
                first_guard_read=order,
                **({"guard_reads_by_purpose": {k: dict(v, observed=observed(by_purpose[k]))
                                               for k, v in purposes.items()}} if purposes else {}),
                guard_uses={k: len(v) for k, v in uses.items()})


def policy_conflict_counts(actions):
    """Count later exclusions only at their actual read, including across windows."""
    counts = Counter()
    reread = []
    for row in actions:
        checked = (row.get("audit") or {}).get("policy_conflicts")
        if not checked:
            continue
        for key in ("problems", "testable", "offered", "selected", "resolved", "revised"):
            count = int(checked.get(key, 0))
            if key in ("resolved", "revised"):
                pending = count if checked.get("open_selected") else 0
            else:
                pending = int(checked.get("open_" + key, 0))
            if pending:
                counts["open_" + key] += pending
            counts[key] += count - (0 if key == "problems" else pending)
        # Count the command witnesses separately from the actual intervention.
        future = [r for r in checked.get("same_answer", ()) if "deletion" in r]
        if future:
            counts["same_answer_commands"] += len(future)
            counts["posterior_dispatches"] += int(any(r["selected"] for r in future))
            counts["forced_command_dispatches"] += int(any(r["forced_command"] for r in future))
        if checked.get("preparation"):
            prefix = "open_" if checked.get("open_selected") else ""
            counts[prefix + "preparation_" + checked["preparation"]] += 1
        reread.extend(dict(source=ref, event=row["event"]) for ref in checked["reread"])
    return dict(counts, reread=reread)


def termination_state(snapshot, status):
    actions = snapshot["confirmed_actions"]
    resets = snapshot["confirmed_resets"]
    last = max((*actions, *resets), key=lambda r:r["sequence"], default=None)
    after = (last.get("public") or (last.get("evidence") or {})["public"])["after"] if last is not None else {}
    if snapshot.get("ingestion_failure"):
        state = "absorption_failed"
    elif after.get("state") in TERMINAL_STATES:
        state = "public_terminal"
    elif status.get("state") in {"FAILED", "BLOCKED"}:
        state = status["state"].lower()
    elif status.get("state") == "FINISHED":
        state = "normal_stop"
    else:
        state = "running" if status.get("state") == "RUNNING" else "end_of_record"
    proof = None
    if after.get("state") in TERMINAL_STATES:
        proof = dict(kind="original_terminal_receipt", event=last["event"])
    elif status.get("state") in {"FINISHED", "FAILED", "BLOCKED"}:
        proof = dict(kind="supervisor_state", state=status["state"], code=status.get("code"))
    return dict(state=state, event=last["event"] if last else None, public_state=after.get("state"),
                next_legal_menu=after.get("available_actions"), unconfirmed=snapshot["unconfirmed_commands"],
                ingestion_failure=snapshot.get("ingestion_failure"), terminal_proof=proof)


def window_verdicts(actions, history, termination):
    audits = [r["audit"] for r in actions if r.get("audit") is not None]
    phases = [p for r in actions for p in r["receipt"]["public"]["phases"]]
    queries = [q for a in audits for q in a["queries"]]
    results = Counter((q["verification"] or {}).get("status", "unread") for q in queries)
    residuals = [r for a in audits for r in a["residuals"]]
    sources = {row["origin"]["source_query"] for a in audits for row in a["sources"]}
    uses = [u for a in audits for u in a["construction_uses"]]
    supported_uses = [u for u in uses if u["source_outside_support"] and u["purpose"] in {"control", "prediction"}]
    controls = [c for a in audits for c in a["controls"]]
    readable_controls = [c["receipt"] for c in controls
                         if c["verified"] and c["receipt"]["source_outside"] and c["receipt"]["status"] != "unread"]
    ranks = Counter(a["arbitration"]["ranking_verified"] for a in audits if a["arbitration"]["choice"] is not None)
    contextual = [a for a in audits if a["goal"]["plan"] or a["goal"]["recheck"]]
    scope = {json.dumps(c["receipt"].get("scope"), sort_keys=True) for c in controls if c["receipt"].get("scope")}
    next_failures = [r["event"] for r in actions if r["cognition"]["verdict"] in ("F", "T")]
    stopped = termination and termination["state"] in {"failed", "blocked", "absorption_failed"} and (
        termination["next_legal_menu"] or termination["ingestion_failure"])
    if stopped and termination["event"] not in next_failures:
        next_failures.append(termination["event"])
    continued = [link for link in history if link["status"] in {"continued", "after_completed_dispatch"}]
    waiting = [link for link in history if link["status"] == "awaiting_dispatch"]
    failed_history = [link for link in history if link["status"] == "required_dispatch_stopped"]
    own_audits = len(audits) == len(actions)

    return dict(
        public_effect=dict(color="green" if any(p["changed"] is not None for p in phases) else "gray",
                           readable_phases=sum(p["changed"] is not None for p in phases), total_phases=len(phases),
                           changed_phases=sum(bool(p["changed"]) for p in phases),
                           transient_phases=sum(bool(p["returned_by_final"]) for p in phases),
                           scope="相对于派发前公开帧的像素差"),
        binary_forecasts=binary_group_scores(r for a in audits for r in a.get("binary_forecasts", ())),
        prediction=dict(color="red" if results["refuted"] else "green" if results["supported"] and not results["unread"]
                        else "yellow" if queries else "gray", counts=dict(results), declared=len(queries),
                        scope="审计器能独立读取的冻结局部预测"),
        whole_explanation=dict(color="yellow" if residuals or any(a["whole_effect"]["unexplained_pixels"] for a in audits)
                               else "green" if own_audits and any(a["whole_effect"]["complete"] and a["queries"] for a in audits)
                               and all(a["whole_effect"]["complete"] for a in audits) else "gray",
                               residual_phase_reads=len(residuals)),
        construction=dict(color="yellow" if residuals or uses else "gray",
                          residual_sources=len({q["id"] for q in residuals}), registered_source_queries=len(sources),
                          ordinary_reads=len(uses), source_outside_ordinary_support=len(supported_uses),
                          accompanying_reads=sum(u["purpose"]=="accompanying" for u in uses),
                          scope="须核对同前态反事实或撤权后的实际消费者"),
        ordinary_definition_read=dict(color="green" if supported_uses else "yellow" if uses else "gray",
                                      source_outside_ordinary_support=len(supported_uses)),
        arbitration=dict(color="red" if ranks[False] else "green" if ranks[True] else "gray",
                         independently_recomputed=ranks[True], unreproduced=ranks[False],
                         scope="冻结候选和正式胜出票据"),
        control=dict(color="red" if any(c["status"]=="refuted" for c in readable_controls)
                     else "yellow" if controls else "gray", attempts=len(controls), scopes=len(scope),
                     source_outside_readable=len(readable_controls),
                     source_outside_groups=len({c["group"] for c in readable_controls}),
                     source_groups_by_scope=control_group_outcomes(controls),
                     supported=sum(c["status"]=="supported" for c in readable_controls),
                     refuted=sum(c["status"]=="refuted" for c in readable_controls),
                     unread=sum(item["receipt"]["status"]=="unread" or not item["verified"] for item in controls),
                     scope="同域独立读数及反例，稳定性需独立分组和校准"),
        goal=dict(color="yellow" if contextual else "gray", frozen_reads=len(contextual),
                  scope="冻结目标及后继复核"),
        history=dict(color="red" if failed_history else "green" if continued else "yellow" if waiting else "gray",
                     actual_successors=len(continued), pending_observed=len(waiting), stopped=len(failed_history)),
        next_dispatch=dict(color="red" if next_failures else "yellow" if termination and termination["state"] == "running"
                           else "gray" if termination else "green", failures=next_failures),
        physical_factor=dict(color="green" if any(u["verified_factors"] for u in supported_uses)
                             else "yellow" if any(u["verified_factors"] for u in uses) else "gray"),
        end_to_end_speed=dict(color="gray", reason="本窗口没有同公开前缀、同工作量的计时配对"),
    )


def raw_references(action):
    command, event, response = (action[k] for k in ("command", "event", "response"))
    return dict(event=event, step=action["step"], action=action["receipt"]["action"], predecessor=action["before"],
                descriptor=f"events/{event}.json", request=f"commands/{command}.json", receipt=f"blobs/{response}",
                forecast=f"predictions/{command}.json", decision=f"decisions/{command}.json",
                check=f"checks/{command}.json" if action.get("audit") is not None else None)


def window_example(actions, history):
    audit = lambda row: row.get("audit") or {}
    for row in actions:
        for use in audit(row).get("construction_uses", ()):
            if use["source_outside_support"] and use["purpose"] in {"control", "prediction"}:
                return dict(raw_references(row), kind="ordinary_definition_read", use=use)
    successors = {r["account_event"]:r for r in history if r["status"] in {"continued", "after_completed_dispatch"}}
    for row in actions:
        if row["event"] in successors:
            return dict(raw_references(row), kind="history_successor", link=successors[row["event"]])
    for row in actions:
        residues = audit(row).get("residuals")
        if residues:
            return dict(raw_references(row), kind="verified_residual", residual=residues[0])
    for row in actions:
        for q in audit(row).get("queries", ()):
            if (q["verification"] or {}).get("status") == "supported":
                return dict(raw_references(row), kind="verified_prediction", query=q)
    return dict(raw_references(actions[0]), kind="public_receipt")


def group_action_windows(snapshot, audit, status, *, physical=(), termination=None):
    evidence = snapshot["window_evidence"]
    audited = {} if audit is None else audit["window_actions"]
    timing = {} if audit is None else {row["event"]: row for row in audit["per_action"]}
    if termination is None:
        termination = termination_state(snapshot, status)
    resets = snapshot["confirmed_resets"]
    actions = []
    for step, row in enumerate(snapshot["confirmed_actions"], 1):
        action = action_at_watermark(row, evidence)
        action.update(step=step, audit=audited.get(row["event"]), timing=timing.get(row["event"]))
        actions.append(action)
    history = history_followups(actions, resets, termination)
    steps = {a["event"]: a["step"] for a in actions}
    by_event = {a["event"]: a for a in actions}
    current_verdicts = {r["event"]:r["verdict"] for r in snapshot["confirmed_actions"]}
    late = defaultdict(list)
    for original, observed in evidence["verdicts"].items():
        src = by_event[original]
        if observed["sequence"] > src["sequence"]:
            late[observed["event"]].append(dict(observed, source_event=original, source_step=steps[original],
                                               effective_verdict=current_verdicts[original]))
    physical_reads = defaultdict(list)
    for run in physical:
        for receipt in run["scope_deliveries"]:
            physical_reads[receipt["cutoff"]].append(receipt)

    seen_questions, residual_ids, verified_definitions = set(), set(), set()
    windows = []
    before_sequence = 0
    for start in range(0, len(actions), WINDOW_SIZE):
        rows = actions[start:start+WINDOW_SIZE]
        first, last = rows[0], rows[-1]
        after_sequence = last["sequence"]
        terminal = termination if last is actions[-1] else None
        scoped_resets = [r for r in resets if before_sequence < r["sequence"] and
                         (r["sequence"] <= after_sequence or terminal)]
        history_events = [link for row in rows for link in history[row["event"]]]
        followups = [l for row in rows for l in late[row["event"]]]
        followups.extend(l for row in scoped_resets for l in late[row["event"]])
        claims = window_verdicts(rows, history_events, terminal)
        failures = set(claims["next_dispatch"]["failures"])
        earliest = next((raw_references(row) for row in rows if row["event"] in failures), None)
        if earliest is None:
            for row in rows:
                samples = [q for q in (row.get("audit") or {}).get("queries", ())
                           if (q["verification"] or {}).get("status") == "refuted"]
                if samples:
                    earliest = dict(raw_references(row), refuted_query=samples[0])
                    break
        for row in rows:
            checked = row.get("audit") or {}
            residual_ids.update(r["id"] for r in checked.get("residuals", ()))
            verified_definitions.update(u["definition"] for u in checked.get("construction_uses", ()) if u["verified"])
        latest = evidence["watermarks"].get(last["event"])
        if audit is not None and "action_object_stability" in audit:
            units = [r["audit"]["action_object_unit"] for r in rows if r.get("audit") is not None]
            stability = dict(stability_outcomes(units), audited_actions=len(units), unaudited_actions=len(rows)-len(units))
        else:
            stability = None
        windows.append(dict(
            start=first["step"], end=last["step"], complete=len(rows) == WINDOW_SIZE, actions=rows, resets=scoped_resets,
            **({"action_object_stability": stability} if stability is not None else {}),
            as_of=latest, termination=terminal, later_adjudications=followups,
            audited_learning=learning_effect_counts(rows), experimental_uses=experimental_use_counts(rows),
            **numerical_followups(rows), **numeric_window(rows),
            policy_conflicts=policy_conflict_counts(rows),
            obligations=question_flow(rows, seen_questions), history=history_events, action_coverage=action_coverage(rows),
            cumulative=dict(ordinary_steps=last["step"], residual_queries=len(residual_ids),
                            definitions_read=len(verified_definitions), pending_identities_seen=len(seen_questions)),
            claims=claims, deepest=window_example(rows, history_events), earliest_failure=earliest,
            computation=dict(scoped_deliveries=[d for row in rows for d in physical_reads.get(row["sequence"], ())],
                             scope="连接交付的证据截止，无法据此分摊物理执行时间",
                             whole_window_cost=None)))
        before_sequence = after_sequence
    return dict(windows=windows, termination=termination, audited_learning=learning_effect_counts(actions),
                **({"action_object_stability": audit["action_object_stability"]}
                   if audit and "action_object_stability" in audit else {}),
                experimental_uses=experimental_use_counts(actions), policy_conflicts=policy_conflict_counts(actions),
                action_coverage=action_coverage(actions), source_groups_by_scope=control_group_outcomes(
                    c for row in actions for c in (row.get("audit") or {}).get("controls", ())),
                binary_forecasts=binary_group_scores(r for a in actions for r in (a.get("audit") or {}).get("binary_forecasts", ())))


def public_action_window_report(public, audit_game, *, summary=False):
    """Full report by default. Only internal summary consumers may request a projection."""
    root = public.resolve()
    status = original_run_status(root)
    snapshot = None
    for _ in range(3):
        snapshot = live_cognitive_progress(root, verify_receipts=True, include_windows=True)
        if snapshot is not None:
            break
    common = dict(schema_version=1, public=str(root), window_size=WINDOW_SIZE, supervision=status,
                  startup=original_startup(root), capability_evidence=None, physical_evidence=None, distinction_uses=None)
    if snapshot is None:
        resets = startup_receipts(root)
        observed_ordinary = len(list((root/"events").glob("*.json"))) > len(resets)
        termination = None if observed_ordinary else termination_state(
            dict(confirmed_actions=[], confirmed_resets=resets, unconfirmed_commands=[]), status)
        return dict(common, audit_status="no_stable_cognitive_snapshot",
                    confirmed_ordinary=None if observed_ordinary else 0, confirmed_resets=resets,
                    termination=termination, windows=[])

    from tests.bench.v14_construction_process import compressions

    head = snapshot["window_evidence"]["audit_head"]
    descriptor = next((r for r in snapshot["confirmed_actions"] if head is not None and
                       r["sequence"] <= head["sequence"]), None)
    game = None if descriptor is None else json.loads(
        read_public_file(root, Path("events") / (descriptor["event"]+".json"))[0])["version_refs"]["game"]
    sealed = status.get("state") in {"FINISHED", "FAILED"}
    complete = sealed and head is not None and all(
        r["sequence"] <= head["sequence"] for r in (*snapshot["confirmed_actions"], *snapshot["confirmed_resets"]))
    options = dict(measure_costs=True) if complete else {}
    if summary:
        options["window_summary"] = True
    audit = None if game is None else audit_game(root, game, window_snapshot=snapshot, **options)
    measured = compressions(root).get("exact_join_workload", ()) if status.get("state") in {"FINISHED", "FAILED"} else ()
    termination = termination_state(snapshot, status)
    proposal = unpublished_decision(root, snapshot, termination)
    if proposal is not None:
        termination["draft_without_transport_record"] = proposal
    grouped = group_action_windows(snapshot, audit, status, physical=measured, termination=termination)
    report = dict(common, **grouped, audit_status="audited_prefix" if audit is not None else "raw_receipts",
                origin=snapshot["receipt_verification"], audited_head=head, game=game,
                capability_evidence=None if audit is None else audit.get("capability_evidence"),
                physical_evidence=None if audit is None else audit.get("physical_evidence"),
                **({"numeric_dispatch": audit["numeric_dispatch"]} if audit and "numeric_dispatch" in audit else {}),
                distinction_uses=None if audit is None else audit.get("distinction_uses"),
                confirmed_ordinary=len(snapshot["confirmed_actions"]), confirmed_resets=snapshot["confirmed_resets"],
                independent_audit=None if audit is None else dict(
                    ordinary=audit["ordinary_actions"], startup=audit["startup"], state=audit["state"],
                    win=audit["WIN"], resumptions=audit["resumed_ledgers"],
                    **({"settled_without_dispatch": audit["settled_without_dispatch"]}
                       if "settled_without_dispatch" in audit else {})),
                computation_processes=measured)
    from scripts.v14_public_diagnosis_audit import audit_recorded_ingestion_failure, compare_runtime_diagnosis

    report["runtime_diagnosis"] = compare_runtime_diagnosis(root,snapshot,report)
    if (shared := report["distinction_uses"]) and shared["version"]:
        by_event = {}
        for w in report["windows"]:
            w["distinction_uses"] = {}
            for action in w["actions"]:
                by_event[action["event"]] = w
        for domain, evidence in shared["domains"].items():
            for row in evidence["readings"]:
                w = by_event[row["event"]]
                w["distinction_uses"].setdefault(domain, []).append(row)
    if audit is not None and audit.get("recursive_discovery"):
        from scripts.v19_context import experiment_report
        for w in report["windows"]:
            steps = [(a.get("audit") or {}).get("recursive_discovery") or {} for a in w["actions"]]
            if any(r.get("contexts") for r in steps):
                w["context_experiments"] = experiment_report(steps)
            categories = [s["category"] for s in steps if "category" in s]
            if categories:
                from scripts.v19_action_category import category_report
                w["action_category"] = category_report(categories)
    if audit is not None and audit.get("join_consumers") is not None:
        readings = {r["event"]:r["counts"] for r in audit["join_consumers"]}
        for w in report["windows"]:
            counts = Counter()
            for action in w["actions"]:
                counts.update(readings.get(action["event"],{}))
            w["computation"]["guard_joins"] = dict(counts)
    if costs := report["physical_evidence"]:
        by_start = {w["start"]: w for w in report["windows"]}
        for w in costs["checkpoints"]["windows"]:
            if w["start"] in by_start:
                by_start[w["start"]]["computation"]["checkpoint"] = w
        for generation in (costs.get("queries") or {}).get("generations", ()):
            for w in generation["windows"]:
                if w["first_action"] in by_start:
                    work = by_start[w["first_action"]]["computation"]
                    work.setdefault("operator_generations", []).append(dict(generation=generation["generation"], **w))
    if termination.get("ingestion_failure") and report["windows"]:
        actions = report["windows"][-1]["actions"]
        window = window_identity(game or common["startup"]["game"], actions[0]["event"], actions[-1]["event"])
        report["ingestion_failure_audit"] = audit_recorded_ingestion_failure(root, window)
    if complete and (root/"agent.toml").is_file():
        from tddesc_tools.deep_review import terminal_review
        if (review := terminal_review(root, report)) is not None:
            report["introspection"] = review
    return report


def public_window_summary(report):
    lines = [f'原始记录 {report["public"]}']
    if report["confirmed_ordinary"] is None:
        return "\n".join([*lines, "⚪ 尚未取得稳定的认知快照。"])
    lines.append(f'已确认普通动作 {report["confirmed_ordinary"]} 次，重置 {len(report["confirmed_resets"])} 次。')
    startup = (report.get("independent_audit") or {}).get("startup", {})
    if first := startup.get("first_dispatch"):
        if first["status"] == "measured":
            stages = first["segments_ns"]
            ready = sum(stages[key] for key in
                        ("reset_to_backends", "backends_to_policy", "policy_to_settled_manifest"))
            end = first["total_ns"] - ready - stages["settled_manifest_to_decision"]
            lines.append(f'按原件时间戳，RESET 至首个普通回执共 {first["total_ns"]/1e9:.3f} 秒，'
                         f'其中至首个认知快照 {ready/1e9:.3f} 秒，'
                         f'再至决策落盘 {stages["settled_manifest_to_decision"]/1e9:.3f} 秒，'
                         f'再至回执 {end/1e9:.3f} 秒。')
        else:
            lines.append(f'原件无法分段计时（{first["reason"]}）。')
    evidence = report.get("capability_evidence")
    if evidence is not None:
        topics = evidence["evidence"]
        plans = evidence["branching_plans"]
        later = topics["visible_continuation"]["counts"].get("supported", 0)
        grants = topics["grant_reuse"]["counts"].get("supported", 0)
        lines.append(f'独立复核前缀覆盖 {evidence["checked_ordinary"]} 次普通动作。'
                     f'有不同公开后继的共同准备 {len(plans)} 次，后续按原策略采用并获支持 {later} 次。'
                     f'跨来源组重新派发并获支持的控制资格共 {grants} 次。')
    if not report["windows"] and report["audit_status"] == "no_stable_cognitive_snapshot":
        lines.append("⚪ 尚未取得稳定的认知快照。")
    labels = {
        "public_effect": "公开作用", "prediction": "局部预测", "whole_explanation": "全变化解释",
        "construction": "新定义改变行为依据", "ordinary_definition_read": "定义来源外读取",
        "arbitration": "仲裁复算", "control": "同域控制",
        "goal": "目标推进", "history": "历史续步", "next_dispatch": "下一派发",
        "physical_factor": "物理因子回流", "end_to_end_speed": "全程提速",
    }
    for w in report["windows"]:
        tail = "" if w["complete"] else "（不足五步）"
        lines.append(f'普通第 {w["start"]}–{w["end"]} 步{tail}')
        stability = w.get("action_object_stability")
        if stability and (stability["probes"] or stability["withdrawals"]):
            missing = sum(s["missing"] for s in stability["scopes"])
            lines.append(f'  动作对象解释应读 {stability["probes"]} 次，含缺读 {missing} 次，'
                         f'完整读取 {stability["consumers"]} 次，撤回 {stability["withdrawals"]} 次，'
                         f'其中跨窗撤回 {len(stability["prior_window_withdrawals"])} 次。')
        for domain, readings in w.get("distinction_uses", {}).items():
            name = {"world": "过渡及数值守卫", "cognition": "历史区别", "computation": "计数编码"}[domain]
            events = {r["event"] for r in readings}
            adopted = {r["event"] for r in readings if r.get("adopted", r.get("selected_question"))}
            label = "主选问题" if domain == "cognition" else "有采用依据"
            lines.append(f'  {name}在 {len(events)} 次动作中有独立核验的读取，其中{label} {len(adopted)} 次。')
        uses = w.get("experimental_uses") or {}
        if uses.get("offered"):
            counts = uses["outcomes"]
            lines.append(f'  首次进展前准备实验采用 {uses["selected"]}/{uses["offered"]}，'
                         f'准备吻合 {counts.get("effect_prepared",0)}，效果重现 {counts.get("effect_repeated",0)}，'
                         f'不符 {counts.get("effect_mismatch",0)}，跨边界 {counts.get("effect_boundary",0)}。')
        if deadline := uses.get("deadline"):
            service = deadline["service"]
            lines.append(f'  准备实验首次提议中，主选 {service.get("leader", 0)}，'
                         f'伴随 {service.get("accompanying", 0)}，未服务 {service.get("not_served", 0)}。')
        if attribution := uses.get("guard_attribution"):
            lines.append(f'  按同一前件和端口核对守卫，支持 {attribution.get("supported", 0)} 组，'
                         f'反驳 {attribution.get("refuted", 0)} 组，未决 {attribution.get("unresolved", 0)} 组。')
        if refinements := uses.get("rebound_rechecks"):
            counts = refinements["observed"]
            lines.append(f'  背景差异复验共提议 {sum(refinements["stages"].values())} 个阶段，'
                         f'实际读到的端口匹配情况相同 {counts.get("same_matches", 0)}，'
                         f'有变化 {counts.get("changed_matches", 0)}。')
        if rebound := uses.get("rebound"):
            lines.append(f'  未隔离的重绑定实验采用 {rebound.get("selected", 0)}/{rebound["offered"]}，'
                         f'准备吻合 {rebound.get("rebound_prepared", 0)}，局部读写重现 {rebound.get("rebound_repeated", 0)}，'
                         f'不符 {rebound.get("rebound_mismatch", 0)}，跨边界 {rebound.get("effect_boundary", 0)}。')
        if routes := uses.get("effect_routes"):
            lines.append(f'  多后继准备实验采用 {routes.get("selected", 0)}/{routes["offered"]}，'
                         f'沿分支继续 {routes.get("effect_routed", 0)}，绕路后重现 {routes.get("effect_transferred", 0)}，'
                         f'未通过复核 {sum(routes["declined"].values())}。')
        if uses.get("guard_uses"):
            lines.append('  守卫方法实际读取 ' + '，'.join(f'{k} {v}' for k,v in sorted(uses["guard_uses"].items())))
        for purpose, counts in sorted(uses.get("guard_reads_by_purpose", {}).items()):
            name = {"control": "行动依据", "accompanying": "伴随判断", "prediction": "预测"}[purpose]
            observed = counts["observed"]
            lines.append(f'  {name}守卫首读 {counts.get("first",0)}，复读 {counts.get("repeat",0)}，'
                         f'其中联合替换旧项复验 {counts.get("rechecked",0)}。'
                         f'按回执计，独立支持 {observed.get("supported",0)}，'
                         f'反例 {observed.get("refuted",0)}，同次结论不一 {observed.get("mixed",0)}。')
        search = uses.get("first_guard_read") or {}
        if any(search.get(k) for k in ("earlier","later","same")):
            lines.append(f'  已读取的首个新守卫在同批重排中提前 {search["earlier"]}，'
                         f'持平 {search["same"]}，推迟 {search["later"]}。'
                         f'后续独立支持 {search["observed"].get("supported",0)}，'
                         f'反例 {search["observed"].get("refuted",0)}。')
        if transfer := search.get("binding_transfer"):
            lines.append(f'  相对仅复用完整绑定，极小参数条件使同批首个有效守卫提前 {transfer["earlier"]}，'
                         f'持平 {transfer["same"]}，推迟 {transfer["later"]}。'
                         f'命中该条件的首个守卫后续独立支持 {transfer["matched"].get("supported",0)}，'
                         f'反例 {transfer["matched"].get("refuted",0)}。')
        conflicts = w.get("policy_conflicts") or {}
        if conflicts.get("same_answer_commands"):
            lines.append(f'  同一公开读数下仍需区分后续控制的命令 {conflicts["same_answer_commands"]} 个，'
                         f'为对应信息状态启动实验 {conflicts["posterior_dispatches"]} 次，'
                         f'其中实际执行见证命令 {conflicts["forced_command_dispatches"]} 次。')
        if conflicts.get("open_problems") or conflicts.get("open_selected"):
            lines.append(f'  未闭合规划中的局部区别 {conflicts.get("open_problems",0)}，'
                         f'提案 {conflicts.get("open_offered",0)}，派发 {conflicts.get("open_selected",0)}，'
                         f'判明 {conflicts.get("open_resolved",0)}，新增修订 {conflicts.get("open_revised",0)}。')
        if conflicts.get("problems") or conflicts.get("reread") or conflicts.get("selected"):
            lines.append(f'  共同策略冲突 {conflicts["problems"]}，可直接区别 {conflicts["testable"]}，'
                         f'提案 {conflicts["offered"]}，派发 {conflicts["selected"]}，'
                         f'判明 {conflicts["resolved"]}，新增修订 {conflicts["revised"]}，'
                         f'后续排除时读取反例 {len(conflicts["reread"])} 次。')
        learning = w.get("audited_learning")
        if learning is not None:
            lines.append("  " + learning_effect_summary(learning))
        for path, counts in w.get("numeric_guards", {}).items():
            label = "联合条件" if path == "joint_cover" else "单条件"
            lines.append(f'  数值{label}在 {counts["proofs"]} 项证明中有 {counts["measured"]} 项取得读数，'
                         f'涉及 {counts["syntax"]} 种表达式。主问题读取 {counts["selected"]} 项，'
                         f'伴随问题读取 {counts["accompanying"]} 项，行动输入 {counts["action_inputs"]} 项，'
                         f'训练来源以外的确认组 {counts["outside_groups"]} 个。')
        if census := w.get("declared_scalars"):
            lines.append(f'  逐次按原输入复算 {census["declarations"]} 条数值声明，'
                         f'按作用域分列共 {census["scoped_programs"]} 个算式，按实际读取值分列共 '
                         f'{census["input_classes"]} 组。未纳入 {census["skipped"]} 条。')
        if work := w.get("scalar_work"):
            lines.append(f'  初次候选排序中核验 {work["requests"]} 次标量请求，求值 {work["evaluations"]} 次，'
                         f'共享 {work["hits"]} 次，其中来源和读者均关联本次声明 {work["paired_bound_hits"]} 次。'
                         f'逐项复算样本外另有 {work["bypassed"]} 次请求。')
            if detail := work.get("verified_work"):
                scalar, meter, ranking = (detail[k] for k in ("physical", "projection", "competition"))
                lines.append(f'  有完整计数的 {detail["rankings"]} 次排序共请求算术 {scalar["calls"]} 次，'
                             f'实际求值 {scalar["evaluations"]} 次，含复核 {scalar["checks"]} 次，'
                             f'省去 {scalar["saved"]} 次求值。逐项复算了 {detail["replayed"]} 条请求。')
                lines.append(f'  计量投影覆盖 {meter["covered"]}/{meter["requests"]} 次角色读取，'
                             f'其中复用 {meter["reused"]} 次，拒用模板 {meter["rejected"]} 个。'
                             f'在 {ranking["candidates"]} 个候选上比较 {ranking["total"]} 条声明，'
                             f'逐定义展开 {ranking["expanded"]} 条，延后 {ranking["deferred"]} 条。')
                if frames := detail.get("frames"):
                    lines.append(f'  有角色读取的 {frames["inputs"]} 次端口绑定共做 '
                                 f'{frames["scans"]} 次连通块计数、{frames["meter_reads"]} 次计量读数，'
                                 f'复用计量读数 {frames["meter_reuses"]} 次。')
        if reads := w.get("numeric_followups"):
            lines.append(f'  后续检验 {reads["definitions"]} 个修订定义，涉及 {reads["queries"]} 条数值查询，'
                         f'支持 {reads["supported"]}、反驳 {reads["refuted"]}、未判明 {reads["unread"]}，'
                         f'主实验引用 {reads["selected_queries"]} 条，行动输入 {reads["action_inputs"]} 条。')
            if by_expression := reads.get("expressions"):
                lines.append('  按新旧表达式分列，' + '，'.join(
                    f'{label} {by_expression[k]["queries"]} 条，其中反驳 {by_expression[k]["refuted"]} 条'
                    for k, label in (("added", "新增"), ("retained", "沿用"), ("undetermined", "归属未明"))) + '。')
            if failures := reads.get("refuted_programs"):
                groups = failures["groups"] if failures["groups"] is not None else "未判明"
                lines.append(f'  受反驳的 {failures["queries"]} 个标量查询使用 {failures["syntax"]} 种表达式，'
                             f'来自 {failures["events"]} 个回执，确认组数为 {groups}。')
            for score in reads.get("score_changes", ()):
                outcome = "改变" if score["command_changed"] else "不变"
                lines.append(f'  仅移除修订项对分值的贡献，区分分值从 {score["before"]} 到 {score["after"]}，'
                             f'冻结候选重排后的命令{outcome}。')
            if reads["accompanying"]:
                lines.append(f'  同一命令另有 {reads["accompanying"]} 个伴随问题，'
                             f'其中 {reads["accompanying_distinguished"]} 个在同一通道上区分了修订后的预测。')
            if reads["rank_tests"]:
                lines.append(f'  按冻结排名逐个移除完整区别问题 {reads["rank_tests"]} 次，'
                             f'比较域变化 {reads["rotated_scopes"]} 次，命令变化 {reads["changed_commands"]} 次。')
        lines.append("  " + "  ".join(f'{COLORS[f["color"]]} {labels[k]}' for k, f in w["claims"].items()
                                      if k in labels))
        if category := w.get("action_category"):
            states = category["status"]
            unresolved = category["actions"] - sum(states.get(k, 0) for k in
                ("initial", "new_input", "repeated", "refined"))
            lines.append(f'  V19 范畴记录覆盖 {category["actions"]}/{len(w["actions"])} 步，共 {category["phases"]} 帧。'
                         f'起点 {states.get("initial", 0)}，新输入 {states.get("new_input", 0)}，'
                         f'重复 {states.get("repeated", 0)}，细分 {states.get("refined", 0)}，'
                         f'隔离、边界或未决 {unresolved}。')
        if experiments := w.get("context_experiments"):
            outcomes = experiments["outcomes"]
            lines.append(f'  V19 局部变化实验提出 {experiments["offers"]} 项，'
                         f'主导派发 {experiments["selected"]} 项，含同命令伴随共结算 {experiments["served"]} 项。'
                         f'支持 {outcomes.get("context_supported", 0)} 项，反驳 {outcomes.get("context_refuted", 0)} 项，'
                         f'训练同组 {outcomes.get("context_training_group", 0)} 项，未读 {outcomes.get("context_unread", 0)} 项。')
            if experiments.get("measured") or experiments.get("rebound"):
                lines.append(f'  新条件测量 {experiments["measured"]} 项，已结算定义重绑 {experiments["rebound"]} 项，'
                             f'其中反例修订后重绑 {experiments["repaired_rebound"]} 项。')
            lines.append(f'  从冻结候选中移除这组实验并重排 {experiments["rank_tests"]} 次，'
                         f'其中命令变化 {experiments["command_changes"]} 次。其他命令的回执未知。')
        example = w["deepest"]
        lines.append(f'  进展证据 {example["request"]}  {example["descriptor"]}')
        if w["earliest_failure"]:
            failure = w["earliest_failure"]
            lines.append(f'  首个断点 {failure["request"]}  {failure["descriptor"]}')
        if "runtime_diagnosis" in w:
            production = w["runtime_diagnosis"]
            color = COLORS[{"committed":"green","not_due":"gray"}.get(production["state"],"yellow")]
            lines.append(f'  {color} 运行诊断 {production["state"]}  {production["id"]}')
            lines.append(f'  回执 {production["transport_confirmed"]}  '
                         f'已吸收 {production["cognition_absorbed"] or "待吸收"}  '
                         f'已裁决 {len(production["adjudicated"])}/{len(w["actions"])}')
            if production.get("revisions") and (discovery := production["revisions"][-1].get("discovery")):
                control, menu = discovery["control"], discovery["menu"]
                lines.append(f'  V19 来源 {len(discovery["sources"])} 项，条件实验 {discovery["conditional_tests"]} 项，'
                             f'未决上下文 {sum(discovery["context_gaps"].values())} 项。')
                lines.append(f'  转换验证通过的控制任务 {control["generation"].get("verified", 0)}/{control["tasks"]}，'
                             f'菜单任务 {menu["generation"].get("verified", 0)}/{menu["tasks"]}，'
                             f'改写后恢复相同结果 {control["same_recovery"] + menu["same_recovery"]} 项。')
            for waiting in production.get("waiting", ()):
                lines.append(f'  历史诊断待消费，第 {waiting["step"]} 步 {waiting["reason"]}，实际选择 {waiting["winner"]}')
    return "\n".join(lines)


def checked_window_ranges(steps, total):
    """Partition all ordinary rows, allowing only the last window to be short."""
    if type(total) is not int or total < 1:
        raise ValueError("Window verification requires an ordinary public confirmation")
    expected = [(k, min(k + WINDOW_SIZE - 1, total)) for k in range(1, total + 1, WINDOW_SIZE)]
    if len(steps) != len(expected):
        raise ValueError("Missing or repeated public window")
    for group, (start, end) in zip(steps, expected, strict=True):
        if group != list(range(start, end + 1)) or not all(type(k) is int for k in group):
            raise ValueError("Window skipped or repeated an ordinary action")
    return expected


def verify_terminal_diagnoses(report, version):
    """Validate the final publication of each learning window, including a short tail."""
    actions = [a for w in report["windows"] for a in w["actions"]]
    if not actions or report["origin"]["final_verdicts"] != len(actions):
        raise ValueError("Terminal verdicts do not cover the paid actions")
    records = []
    for window in report["windows"]:
        diagnosis = window.get("runtime_diagnosis") or {}
        revisions = diagnosis.get("revisions")
        events = [a["event"] for a in window["actions"]]
        if (diagnosis.get("state") != "committed" or not revisions
                or diagnosis.get("adjudicated") != events
                or diagnosis.get("awaiting_ingestion") != [] or diagnosis.get("awaiting_adjudication") != []):
            raise ValueError(f"Uncommitted or incomplete terminal diagnosis at step {window['end']}")
        revision = revisions[-1]
        if (revision["phase"] != "settled" or revision["adjudicated"] != sorted(events)
                or revision["missing_interventions"] or revision["phase_observation_mismatches"]
                or not revision.get("discovery")):
            raise ValueError(f"Unsettled or inconsistent terminal diagnosis at step {window['end']}")
        if version >= 5:
            discovery = revision["discovery"]
            for action in window["actions"]:
                step = (action.get("audit") or {}).get("recursive_discovery") or {}
                if (step.get("category") or {}).get("target") != action["event"]:
                    raise ValueError("Terminal diagnosis lacks the original action category")
            if (discovery.get("action_category") != window.get("action_category")
                    or (discovery.get("action_category") or {}).get("actions") != len(events)
                    or (discovery.get("effect_queries") or {}).get("per_action") != [
                        len(a["audit"]["effect_query_checks"]) for a in window["actions"]]):
                raise ValueError("Terminal diagnosis lost category or effect query coverage")
        records.append(dict(record=revision["record"], events=events, phase=revision["phase"]))
    return dict(version=version, final_verdicts=len(actions), settled_windows=records)


def verify_capture_windows(capture, audit_game, *, compact=False, include_compact=False):
    """Reopen the committed snapshot separately from the terminal case audit."""
    summary = capture["summary"]
    origin = summary["origin"]
    if origin["status"] != "verified_bounded_launch":
        raise ValueError("A window cannot seal an unverified bounded launch")
    report = public_action_window_report(capture["public"], audit_game, summary=True)
    supervisor = report["supervision"]
    total = summary["actual_actions"]
    if (report["audit_status"] != "audited_prefix" or supervisor["state"] != "FINISHED"
            or supervisor["launch_identity"] != "verified"
            or supervisor["implementation_commit"] != origin["commit"]
            or supervisor["solver_source_sha256"] != origin["source_sha256"]
            or supervisor["config_sha256"] != origin["config_sha256"]
            or supervisor["learning_build"] != summary["build"]["launch_build"]
            or report["game"] != summary["game_id"] or report["confirmed_ordinary"] != total
            or report["independent_audit"]["ordinary"] != total
            or report["origin"]["sealed_dispatches"] != total
            or report["origin"]["receipts"] != len(capture["receipts"])
            or report["audited_head"]["manifest"] != report["origin"]["manifest"]):
        raise ValueError("The cognitive snapshot does not cover this exact supervised capture")
    groups = report["windows"]
    ranges = checked_window_ranges([[r["step"] for r in g["actions"]] for g in groups], total)
    version = summary.get("learning_discovery_version", 0)
    if version >= 5 and summary["unverified_questions"]:
        raise ValueError("Terminal diagnosis contains unverified question settlements")
    completeness = verify_terminal_diagnoses(report, version) if version else None
    if completeness and "introspection" in report:
        completeness["introspection"] = report["introspection"]
    action_domains = None
    if completeness and version >= 5:
        from scripts.v19_action_coverage import action_coverage as audit_action_domains
        session = json.loads(read_public_file(capture["public"], "learning/session.json")[0])
        if (session.get("action_object_contract_version") == 6 and session.get("action_object_stability_version") == 1
                and session.get("click_binding_version") == 1 and not session.get("frozen")):
            action_domains = audit_action_domains(capture["public"], report)
    actions = [r for group in groups for r in group["actions"]]
    ordered = sorted([*actions, *report["confirmed_resets"]], key=lambda r: r["sequence"])
    if len(ordered) != len(capture["receipts"]) or len({r["sequence"] for r in ordered}) != len(ordered):
        raise ValueError("Window and terminal audit have different confirmation sequences")
    for row, raw, (command, _) in zip(ordered, capture["receipts"], capture["trace"], strict=True):
        if (row["event"] != raw["event"] or row["command"] != raw["command"]
                or row["response"] != raw["response_sha256"] or bool(command["id"]) != ("step" in row)
                or command["id"] and (row["receipt"]["request_sha256"] != raw["request_sha256"]
                                      or row["receipt"]["action"] != command)):
            raise ValueError("A confirmed command or response differs between windows and replay")
    for key in ("capability_evidence", "distinction_uses", "physical_evidence"):
        value = summary["cost"][key] if key == "physical_evidence" else summary[key]
        if report[key] != value:
            raise ValueError(f"The two independent reads disagree on {key}")
    if report.get("numeric_dispatch") != summary.get("numeric_dispatch"):
        raise ValueError("Scalar dispatch groups differ between the committed head and the five-step windows")
    guard_uses = [entry for row in actions for entry in row["audit"].get("numeric_guards", ())]
    if guard_uses != summary.get("numeric_guards", []):
        raise ValueError("Scalar guard derivations differ from the independently replayed decisions")
    per_action = summary["cost"].get("per_action_seconds", ())
    for field in ("scalar_work", "declared_scalars"):
        measured = [(r["event"], r[field]) for r in per_action if field in r]
        if measured != [(r["event"], r["audit"][field]) for r in actions if field in r["audit"]]:
            raise ValueError("Arithmetic accounting changed at a window boundary")
    seen = set()
    observed = []
    result = []
    for group, (start, end) in zip(groups, ranges, strict=True):
        if (group["start"], group["end"], group["complete"]) != (start, end, end - start + 1 == WINDOW_SIZE):
            raise ValueError("Window range differs from its confirmed commands")
        for row in group["actions"]:
            decision = row["audit"]
            followup = decision.get("numeric_revisions")
            if followup:
                if (followup["event"] != row["event"] or followup["before"] != row["before"]
                        or any(r["origin"] not in seen for r in followup["readings"])):
                    raise ValueError("A revised prediction precedes its confirmed origin")
                observed.append(followup)
            seen.add(row["event"])
        diagnosis = group.get("runtime_diagnosis") or {}
        numerical = numeric_window(group["actions"])
        if numerical != {k: group[k] for k in ("numeric_guards", "scalar_work", "declared_scalars") if k in group}:
            raise ValueError("Numerical summary does not cover the actual window")
        methods = experimental_use_counts(group["actions"])
        fields = ("guard_attribution", "deadline", "rebound_rechecks")
        extra = {k: methods[k] for k in fields if k in methods}
        if any(group["experimental_uses"].get(k) != extra.get(k) for k in fields):
            raise ValueError("Guard or preparation credit changed at the window boundary")
        conflicts = policy_conflict_counts(group["actions"])
        if conflicts.get("same_answer_commands"):
            if group["policy_conflicts"] != conflicts:
                raise ValueError("Future distinctions changed at the window boundary")
            extra["policy_conflicts"] = conflicts
        if diagnosis.get("revisions") and "discovery" in diagnosis["revisions"][-1]:
            extra["discovery"] = diagnosis["revisions"][-1]["discovery"]
            if extra["discovery"].get("action_category") != group.get("action_category"):
                raise ValueError("Action category differs between the original and audited window")
        result.append(dict(start=start, end=end, primary=group["audited_learning"]["primary"], **numerical, **extra,
                           numeric_followups=group.get("numeric_followups"),
                           diagnosis=diagnosis.get("id"), publication=diagnosis.get("state")))
    if observed != (summary["numeric_revisions"] or []):
        raise ValueError("Revised numerical uses differ from their original window")
    if compact or include_compact:
        from scripts.v19_action_category import compact_windows
        from scripts.v19_conditional_history import history_report
        from scripts.v19_control_lineages import control_report
        from scripts.v19_recursive_review import recursive_report
        output = compact_windows(capture["public"], report)
        if action_domains:
            output["action_coverage_v19"] = action_domains
        if output.get("recursive_service") != recursive_report(summary.get("recursive_discovery", ())):
            raise ValueError("Window and launch audits disagree on binding or family service")
        if output["conditional_history"] != history_report(summary.get("recursive_discovery", ())):
            raise ValueError("Window and launch audits disagree on the conditional experiment path")
        if output["scoped_control"] != control_report(summary.get("recursive_discovery", ())):
            raise ValueError("Window and launch audits disagree on control adoption or withdrawal")
        if completeness:
            output["terminal_diagnosis"] = completeness
        if compact:
            return output
        compact_report = output
    output = dict(scope="same_confirmed_prefix", through=report["audited_head"],
                  receipt_chain_sha256=origin["receipt_chain_sha256"],
                  final_verdicts=report["origin"]["final_verdicts"],
                  resets=len(report["confirmed_resets"]), windows=result)
    ledger = (report.get("runtime_diagnosis") or {}).get("generator")
    if ledger is not None:
        output["generator"] = ledger
    if completeness:
        output["terminal_diagnosis"] = completeness
    if action_domains:
        output["action_coverage_v19"] = action_domains
    return (output, compact_report) if include_compact else output
