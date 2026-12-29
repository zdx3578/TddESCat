"""Recompute V21 intervention windows from closed native captures, one session at a time."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from scripts.check_v13_process import replay_matches
from scripts.v14_click_binding import checked_click_binding
from scripts.v14_public_prefix import (
    continuous_history, ordered_event_paths, public_blob, read_public_check, receipt_boundary, review_revision_headers,
)
from scripts.v14_public_windows import original_launch_identity
from scripts.v19_count_demand_audit import audit as count_audit
from scripts.v20_target_audit import audit as target_audit, load, require
from scripts.v21_queries import audit
from scripts.v21_operator_report import EffectReport, operator_summary
from scripts.v21_effect_programs import dispatch_images
from tests.bench.check_real_public import public_scorecard_win


def totals(rows, field):
    counts = Counter()
    for row in rows:
        counts.update(row.get(field, {}))
    return counts


def visual_response(event, prior, response):
    """Describe public frames without attributing them to a particular object or mechanism."""
    boundary = receipt_boundary(event, prior, response)
    if event["action"]["id"] == 7:
        return "isolated"
    if boundary != "continuous":
        return boundary
    before = prior["frame"][-1]
    frames = response["frame"]
    if frames[-1] != before:
        return "final_changed"
    return "transient_only" if any(f != before for f in frames[:-1]) else "unchanged"


def frame_digest(frame):
    return sha256(json.dumps(frame, separators=(",", ":")).encode()).digest()


def visible_state(response, digest):
    return (response["game_id"], response["guid"], response["levels_completed"], response["state"],
            tuple(sorted(response["available_actions"])), digest)


class VisibleContrasts:
    """Compare each continuous receipt once, using only earlier public observations.

    A new command is compared to the first command from this view. Repeats
    are compared to the first occurrence of that exact command from this view.
    Equality of observations makes no claim about latent state or causality.
    """

    def __init__(self):
        self.views = {}

    def observe(self, event, prior, response):
        if not continuous_history(event, prior, response):
            self.views.clear()
            return dict(kind="excluded", reference=None)
        view = visible_state(prior, frame_digest(prior["frame"][-1]))
        commands = self.views.setdefault(view, {})
        command = json.dumps(event["action"], sort_keys=True, separators=(",", ":"))
        frames = tuple(map(frame_digest, response["frame"]))
        result = visible_state(response, frames[-1])
        first = commands.get(command)
        mode = "repeat"
        if first is None:
            first = next(iter(commands.values()), None)
            commands[command] = (event["event_id"], result, frames)
            mode = "new_command"
        if first is None:
            return dict(kind="first_view", reference=None)
        ref, previous_result, previous_frames = first
        difference = ("different_result" if result != previous_result else
                      "different_process" if frames != previous_frames else "identical")
        return dict(kind=f"{mode}_{difference}", reference=ref)


def observations(rows):
    programs = [item for r in rows for item in r.get("set_images", ())]
    images = dict(trials=len(programs), actions=sum(bool(r.get("set_images")) for r in rows),
                  definitions=len({r["key"] for r in programs}),
                  bindings=len({(r["key"], r["signature"]) for r in programs}),
                  by_status=Counter(r["status"] for r in programs),
                  unbound_supported_earlier=sum("historical_support" in r for r in programs),
                  claimed=sum(r["pixels"] for r in programs),
                  matched=sum(r.get("matched", 0) for r in programs),
                  residual_pixels=totals(programs, "residual_pixels"))
    return dict(set_image_trials=images, visual=Counter(r["visual"] for r in rows), contrasts=Counter(r["contrast"]["kind"] for r in rows),
                residuals=totals(rows, "residuals"),
                effects=totals(rows, "effects"), producers=sum(r["producer"] for r in rows))


def checked_terminal(public, run, final):
    """Use the last confirmed response, including any trailing RESET."""
    learned = run["learned"]
    require(final and run["requested_game_id"] == final["game_id"]
            and all(type(learned[k]) is type(final[k]) and learned[k] == final[k]
                    for k in ("state", "levels_completed", "win_levels")),
            "Learned terminal result differs from the last public receipt")
    win, digest = public_scorecard_win(public, final["game_id"], final)
    require(win is (final["state"] == "WIN") and (not win or final["levels_completed"] == final["win_levels"]),
            "Unconfirmed victory in the final public receipt")
    return dict(state=final["state"], levels=final["levels_completed"], target_levels=final["win_levels"],
                win=win, scorecard_sha256=digest)


def attach_windows(summary, verified, discovery):
    """Join online categories, opportunities and query outcomes by confirmed event."""
    coverage = verified["action_coverage_v19"]
    trace = summary["trace"]
    require(verified["game"] == summary["game"] and verified["state"] == summary["state"]
            and verified["win"] is summary["win"] and verified["resets"] == summary["resets"],
            "Window verdict differs from the original public receipts")
    require(coverage["independent_model_complete"] and verified["terminal_diagnosis"]
            and verified["recorded_categories"] == len(trace) == coverage["ordinary"],
            "Incomplete diagnosis or action coverage")
    inventory = verified.get("dispatch_inventory")
    if inventory is not None:
        require([r["event"] for r in inventory["rows"]] == [r["event"] for r in trace]
                and len(inventory["resets"]) == summary["resets"], "Inventory lost paid commands")
        for window, checked in zip(summary["windows"], inventory["windows"], strict=True):
            require((window["first"], window["last"]) == (checked["first"], checked["last"]),
                    "Different five-action or tail boundaries")
            window["services"] = checked
        summary["dispatch_inventory"] = {k: inventory[k] for k in
                                         ("modes", "multiple", "confirmed_groups", "missing_group")}
    classes = set()
    for row, step, observed in zip(trace, discovery, coverage["observations"], strict=True):
        category = step["category"]
        require(row["event"] == category["target"] == observed["event"]
                and row["action"] == observed["action"] and row["boundary"] == observed["boundary"],
                "Category or binding detached from dispatch")
        # Use the actual online status. A more expensive offline split cannot erase a work limit.
        row.update(pattern=category["status"], binding=observed["binding"], phases=category["phases"])
        if "class_id" in category:
            classes.add(category["class_id"])
            row["class_id"] = category["class_id"]
        if "conflict" in category:
            row["conflict"] = category["conflict"]
    for window, domain in zip(summary["windows"], coverage["windows"], strict=True):
        first, last = window["first"], window["last"]
        require((first, last) == (domain["start"], domain["end"]), "Mismatched window boundaries")
        part = trace[first-1:last]
        window.update(**observations(part), patterns=Counter(r["pattern"] for r in part),
                      bindings=Counter(r["binding"] for r in part), blockers=totals(part, "blockers"),
                      changes=totals(part, "changes"),
                      untried=[int(k) for k, v in domain["domains"].items() if v["menus"] and not v["paid"]],
                      progress=[r["event"] for r in part if r["levels"] > r["previous_level"]])
    summary.update(**observations(trace), patterns=Counter(r["pattern"] for r in trace), classes=len(classes),
                   bindings=Counter(r["binding"] for r in trace), domains=coverage["domains"],
                   requests=totals(trace, "requests"), blockers=totals(trace, "blockers"),
                   changes=totals(trace, "changes"), control_offers=coverage["control_opportunities"])
    control = verified["scoped_control"]
    scoped = verified.get("scoped_uses", {})
    if "goal_payments" in scoped:
        summary["goal_settlements"] = goal_settlements(trace, scoped, control)
    require(control["grants"] == summary["control"].get("admitted", 0)
            and control["scope_receipts"] == summary["control"].get("settled", 0),
            "Inconsistent control receipt counts")
    offers = coverage["control_opportunities"]
    require(control["active_reencounters"] == offers["revisits"]
            and control["ready_reencounters"] == offers["ready_grants"]
            and control["confirmed_reencounters"] == summary["control"].get("reencounter", 0)
            and control["grants_without_reencounter"] == offers["grants_without_reencounter"]
            and control["selected_adoptions"] == offers["selections"] == offers["paid"],
            "Control opportunities differ from the original dispatches")
    summary["control"].update(active_reencounters=control["active_reencounters"],
                              ready_reencounters=control["ready_reencounters"],
                              eligible_reencounters=control["eligible_reencounters"],
                              independently_refuted=control["independently_refuted"],
                              unread_adoptions=control["unread_adoptions"],
                              confirmed_reencounters=control["confirmed_reencounters"],
                              grants_without_reencounter=control["grants_without_reencounter"],
                              selected_adoptions=control["selected_adoptions"],
                              independently_supported=control["independently_supported"],
                              total_withdrawals=len(control["withdrawals"]))


def goal_settlements(trace, scoped, control):
    """Keep the payment of a command distinct from later support for its purpose."""
    requests = {r["link"]["event"]: r for r in scoped["goal_requests"]}
    payments = {p["event"]: p for p in scoped["goal_payments"]}
    expected = {r["event"] for r in trace if any(
        q["participation"] == "dispatch" for q in r.get("goal_requests", ()))}
    require(len(requests) == len(scoped["goal_requests"]) and set(requests) == expected
            and len(payments) == len(scoped["goal_payments"])
            and set(payments) == {r["event"] for r in trace if r.get("control_followup")},
            "Unmatched scoped goal requests or payments")
    resolved = set()
    outcomes = Counter()
    for row in trace:
        payment = payments.get(row["event"])
        if payment is None:
            continue
        request = requests[row["before"]]
        paid = row["control_followup"]
        require(payment["previous"] == row["before"] and payment["request"] == request["id"]
                and payment["scope"] == request["link"]["scope"] and payment["disposition"] == paid["disposition"]
                and payment["question"] == paid["question"] and payment["progress"] == paid["progress"],
                "Scope payment disagrees with paid command")
        for change in payment["resolutions"]:
            old = requests[change["event"]]
            require(change["request"] == old["id"] and old["purpose"] == "control"
                    and change["request"] not in resolved and old["grant"] == change["grant"]
                    and change["reader"] == old["reader"] and len(change["affected"]) == len(old["edges"]),
                    "Settlement credited another purpose")
            resolved.add(old["id"])
            outcomes[payment["result"]] += 1
    interruptions = scoped.get("goal_interruptions", ())
    for boundary in interruptions:
        require(requests[boundary["previous"]]["id"] == boundary["request"] and boundary["result"] == "interrupted",
                "Reset interrupted a different goal")
        for change in boundary["resolutions"]:
            old = requests[change["event"]]
            require(old["id"] == change["request"] and old["id"] not in resolved and old["edges"]
                    and not change["independent"] and not change["stop"], "A reset awarded a control use")
            resolved.add(old["id"])
            outcomes["interrupted"] += 1
    waiting = [r["id"] for r in requests.values() if r["edges"] and r["id"] not in resolved]
    actual = [r for r in control["receipts"] if "goal_outcome" in r]
    require(len(actual) == len(waiting) + len(resolved), "Adopted services do not match the pending control ledger")
    return dict(requests=len(requests), validation=sum(r["purpose"] == "control_validation" for r in requests.values()),
                outstanding=len(scoped["outstanding"]), interrupted=len(interruptions), payments=Counter(r["result"] for r in payments.values()),
                control_outcomes=outcomes, waiting=waiting,
                independently_supported=sum(r["independent_adoption"] for r in actual),
                independently_refuted=sum(r["independent_refutation"] for r in actual))


def continuation_ledger(rows):
    """Read the next paid ticket without mutating the earlier pending receipt."""
    pending = {}
    dispositions = Counter()
    for row in rows:
        paid = row.get("control_followup")
        previous = pending.pop(row["before"], None)
        require((paid is None) == (previous is None), "Unmatched goal request and follow-up")
        if paid is not None:
            require(paid["event"] == row["event"] and paid["previous"] == row["before"]
                    and paid["root_command"] == previous["root_command"] and paid["scope"] == previous["scope"]
                    and paid["action"] == row["action"] and paid["next_action"] == previous["continuation"]
                    and paid["disposition"] in ("issued", "switched", "suspended", "withdrawn"),
                    "Mismatched goal continuation payment")
            dispositions[previous["kind"], paid["disposition"]] += 1
        for request in row.get("goal_requests", ()):
            if request["participation"] != "dispatch":
                dispositions[request["kind"], "not_selected"] += 1
                continue
            require(row["event"] not in pending and request["root_command"] is not None,
                    "Multiple goal plans on one dispatch")
            pending[row["event"]] = request
    for request in pending.values():
        dispositions[request["kind"], request["status"]] += 1
    return {kind: dict(plans=sum(n for (k, _), n in dispositions.items() if k == kind),
                       outcomes={s: n for (k, s), n in dispositions.items() if k == kind})
            for kind in ("single", "branch")}


def summarize(public, *, diagnostic=None):
    with review_revision_headers(public):
        return _summarize(public, diagnostic=diagnostic)


def _summarize(public, *, diagnostic=None):
    state = load(public / "supervision.json")
    require(state["state"] == "FINISHED" and original_launch_identity(public, state) == "verified",
            "Require a closed native session launched from an identified commit")
    session = load(public / "learning/session.json")
    run = load(public / "public-run.json")
    target = session["frozen"]
    learned = run["learned"]
    queries = audit(public)
    index = {r["event"]: r for r in queries["trace"]}
    earlier_events = {}
    receipts = []
    ordinary = []
    actions, controls = Counter(), Counter()
    scopes = set()
    opportunities = Counter()
    parameters = set()
    peak = 0
    prior = None
    chain = sha256()
    contrasts = VisibleContrasts()
    effects = EffectReport(public, session) if session.get("response_operator_version") else None
    for path in ordered_event_paths(public):
        event = load(path)
        key = event["event_id"]
        require(path.stem == key and key not in earlier_events, "Wrong or duplicate public event file")
        earlier_events[key] = {k: event[k] for k in ("before_ref", "action", "sequence", "completion", "response_blob")}
        chain.update(sha256(path.read_bytes()).digest())
        if effects:
            effects.seen.add(key)
        receipts.append((key, event["response_blob"], event["frame_count"]))
        response = json.loads(public_blob(public, event["response_blob"]))
        peak = max(peak, response["levels_completed"])
        action = event["action"]
        contrast = contrasts.observe(event, prior, response)
        if not action["id"]:
            if effects:
                effects.replay.reset(prior, response, event)
            prior = response
            continue
        name = event["command_ref"] + ".json"
        decision = load(public / "decisions" / name, event["dispatch"]["decision_sha256"])
        check = read_public_check(public, name, revision_headers=True)
        actions[action["id"]] += 1
        menu = prior["available_actions"]
        require(action["id"] in menu, "Selected an unavailable command")
        opportunities.update(set(menu))
        if action["id"] == 6:
            point = action["x"], action["y"]
            require(all(type(i) is int and i in range(64) for i in point), "Out of bounds command")
            parameters.add(point)
        for c in check.get("control_qualifications") or ():
            if c["question"] != c["representative"]:
                continue
            scopes.add(c["scope"])
            controls["settled"] += 1
            controls["admitted"] += int(c["admitted"] is not None)
            controls["reencounter"] += int(c["grant"] is not None)
            controls["withdrawn"] += int(c["withdrawal"] is not None)
            controls["supported_outside"] += int(c["source_outside"] and c["status"] == "supported")
        row = index.get(key)
        batch = decision.get("query_batch")
        primary = (decision.get("task_arbitration") or decision.get("query_arbitration") or {})["choice"]
        participating = [p for p in batch["proposals"] if p["served"]] if batch else []
        feedback = check.get("public_relation_feedback") or {}
        if feedback:
            require(feedback["event"] == key and feedback["before"] == event["before_ref"],
                    "Relation feedback belongs to another intervention")
        details = dict(event=key, action=action, primary=primary["reason"], control=primary["control"],
                       before=event["before_ref"], boundary=receipt_boundary(event, prior, response),
                       visual=visual_response(event, prior, response), contrast=contrast,
                       set_images=dispatch_images(public, decision, check, event, prior, response, history=earlier_events),
                       residuals=Counter(set(feedback.get("unresolved", ()))),
                       producer=feedback.get("producer") is not None,
                       effects=Counter(q["status"] for q in check.get("effect_query_checks", ())),
                       previous_level=prior["levels_completed"], state=response["state"],
                       levels=response["levels_completed"], changed=False, selected=False, cases=[])
        if 6 in menu:
            trace = checked_click_binding(decision, check, event, prior, response, required=True)
            domain = decision["click_binding_domain"]
            require(sum(domain["counts"].values()) == 4096, "Incomplete point partition")
            details["points"] = dict(counts=domain["counts"], visited=domain["visited"],
                                     partition=domain["partition"])
            if trace:
                details["points"].update(selected=trace["selected"]["kind"], phases=len(trace["phases"]),
                                         changed=sum(r["component"] == "changed" for r in trace["phases"]))
        if batch:
            require(row is not None, "Missing audited query batch")
            attempts = {a["id"]: a for a in batch["attempts"]}
            details.update(without=row["without"], changed=row["changed"], selected=bool(row["selected"]),
                           attempts=len(attempts), proposals=row["proposals"],
                           consumers=sum(len(a["consumers"]) for a in attempts.values()),
                           blockers=Counter(a["reason"] for a in attempts.values() if a["reason"] != "ready"),
                           ready=sum(a["reason"] == "ready" for a in attempts.values()),
                           changes=Counter(a["change"] for a in attempts.values()),
                           requests=Counter(a["request"]["use"] for a in attempts.values()))
            for p in participating:
                result, = [r for r in row["answers"] if r["question"] == p["question"]]
                observations = {r["id"]: r for r in result["observations"]}
                for outcome in result["outcomes"]:
                    request = attempts[outcome["id"]]
                    readings = [observations[k] for k in outcome["readers"]]
                    rejected = [v for o in readings for v in o["excluded"]]
                    details["cases"].append(dict(id=outcome["id"], use=request["request"]["use"],
                        attempt=request["attempt"], previous=request["previous"], missing_since=request["pending_since"],
                        reason=request["reason"], outcome=outcome["status"], readers=len(readings),
                        excluded=sorted(set(rejected))))
        if effects:
            details["operator"] = effects.add(decision, check, event, prior, response)
        if decision.get("control_components_version") == 2:
            from scripts.v21_control_components import checked_control_components
            checked_control_components(decision, check, event, prior, response)
            plan = (decision.get("policy") or {}).get("goal_plan") or {}
            details["goal_requests"] = [
                dict(question=c["question"], scope=c["scope"], root_command=plan.get("root_command"),
                     participation=c["participation"], continuation=c["continuation"],
                     status=c["continuation_status"], **c["request"])
                for c in check.get("control_components", ()) if c["request"]]
            details["control_followup"] = check.get("control_followup")
        ordinary.append(details)
        prior = response
    require(type(learned["actions"]) is int and len(ordinary) == learned["actions"]
            and len(receipts) == run["recorded"] and run["quarantined"] is False,
            "Unsettled or quarantined prefix")
    terminal = checked_terminal(public, run, prior)
    windows = []
    for start in range(0, len(ordinary), 5):
        part = ordinary[start:start+5]
        windows.append(dict(first=start + 1, last=start + len(part),
                            changed=sum(r["changed"] for r in part), selected=sum(r["selected"] for r in part),
                            cases=Counter(c["outcome"] for r in part for c in r["cases"])))
    replay = replay_matches(public, receipts) if (public / "replay.json").exists() else None
    require(target or replay is True, "Ordinary capture lacks full native replay")
    summary = dict(game=run["requested_game_id"], frozen=target, commit=state["implementation_commit"],
                   build=state["solver_source_sha256"], config=state["config_sha256"],
                   event_chain_sha256=chain.hexdigest(), events=len(receipts), actions=len(ordinary),
                   **terminal, resets=len(receipts) - len(ordinary), peak=peak, replay=replay, windows=windows, trace=ordinary,
                   menu_opportunities=opportunities, action_counts=actions, unique_clicks=len(parameters),
                   queried={k: v for k, v in queries.items() if k != "trace"},
                   control=dict(controls, scopes=len(scopes)), effect_on_win=None, net_time_gain=None)
    if session.get("control_components_version") == 2:
        summary["goal_continuations"] = continuation_ledger(ordinary)
    if "withdraw_scoped_use" in session:
        summary["diagnostic_intervention"] = dict(withdraw_scoped_use=session["withdraw_scoped_use"])
    if "withhold_regulation_sequence" in session:
        summary["diagnostic_intervention"] = dict(withhold_regulation_sequence=session["withhold_regulation_sequence"])
    if "withhold_motion_priority_sequence" in session:
        summary["diagnostic_intervention"] = dict(withhold_motion_priority_sequence=session["withhold_motion_priority_sequence"])
    if "withhold_motion_grant_sequence" in session:
        summary["diagnostic_intervention"] = dict(withhold_motion_grant_sequence=session["withhold_motion_grant_sequence"])
    if "withdraw_click_sequence" in session:
        summary["diagnostic_intervention"] = dict(withdraw_click_sequence=session["withdraw_click_sequence"])
    if effects:
        summary["operators"] = operator_summary(ordinary)
        for window in windows:
            window["operators"] = operator_summary(ordinary[window["first"]-1:window["last"]])
    if diagnostic is not None:
        from scripts.v14_public_validation import checked_capture
        capture = checked_capture(diagnostic)
        live = capture["summary"]
        origin = live["origin"]
        require(capture["public"].resolve() == public.resolve() and
                origin["status"] == "verified_bounded_launch" and origin["attempt_completed_or_won"] and
                live["actual_actions"] == len(ordinary) and origin["commit"] == state["implementation_commit"]
                and live["WIN"] is terminal["win"],
                "The bounded diagnostic did not close this original capture")
        summary["diagnostic"] = dict(status=origin["status"], receipt_chain_sha256=origin["receipt_chain_sha256"],
                                     budget=live["build"]["ordinary_action_budget"],
                                     attempt=origin["attempt"], earlier_charges=origin["earlier_charges"],
                                     remaining_budget=origin["remaining_budget"],
                                     unverified_questions=len(live["unverified_questions"]))
        if not target:
            from scripts.v14_public_validation import audit_game
            from scripts.v14_public_windows import verify_capture_windows
            verified = verify_capture_windows(capture, audit_game, compact=True)
            attach_windows(summary, verified, live["recursive_discovery"])
    if target:
        summary["target"] = target_audit(public)
    elif session.get("count_plan_version") == 1:
        counts = count_audit(public)
        require(len(counts["steps"]) == len(ordinary), "Count audit did not cover the closed capture")
        settlements = [s["settlement"] for s in counts["steps"]]
        summary["count_plan"] = dict(counts["totals"], definition_pairs=sum(s["definition_pairs"] for s in settlements),
                                     forecasts=sum(s["forecasts"] for s in settlements),
                                     deviations=Counter(s["first_deviation"]["reason"] for s in settlements
                                                        if s["first_deviation"]))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("--diagnostic", type=Path, help="Reopen a completed native diagnostic and verify all receipts")
    args = parser.parse_args()
    print(json.dumps(summarize(args.public, diagnostic=args.diagnostic), indent=2, ensure_ascii=False))
