"""Goal and experiment audit, fed by the verified public receipt stream, never by the planner."""
from collections import Counter, defaultdict
import tomllib

import numpy as np

from scripts.v14_public_prefix import read_public_file
from scripts.v14_public_validation import checked_future_abstraction, phase_contract_values
from scripts.v18_object_stability import stability_outcomes
from scripts.v22_goal_producers import planning_goals, reconstructed_goals
from scripts.v22_goal_projection import projected_trials
from scripts.v22_goal_trials import frozen_group, review_interventions, score_group
from scripts.v22_health import History, identity, rate, require
from scripts.v22_operational import action, legal
from scripts.v22_receipts import make_pairs, observation
from scripts.v22_step_readings import assess_plan, layers
from tests.bench.v14_policy_evidence import observable_successor
from tests.bench.v22_object_closure import handoffs, reference, withdrawal

__all__ = ["GoalEffects", "TASK_RATES", "review_interventions"]

TASK_RATES = {
    "26": {"distinction_execution": ("executed", "reachable"),
           "distinction_success": ("distinguished", "comparable"),
           "distinction_reselection": ("reselected", "distinguished")},
    "27": {"intervention_planning": ("scheduled", "eligible"),
           "object_stability": ("stable", "independent_repeats"),
           "independent_group_comparison": ("paired", "scheduled")},
    "28": {"joint_adoption": ("adopted", "solvable"),
           "joint_settlement": ("fulfilled", "compared"),
           "joint_member_accuracy": ("member_hits", "members"),
           "joint_required_writes": ("written", "writes"),
           "joint_required_holds": ("held", "holds"),
           "joint_plan_receipt": ("plan_fulfilled", "plan_due"),
           "joint_process_accuracy": ("process_hits", "process_compared"),
           "joint_whole_command": ("complete", "compared"),
           "joint_repair": ("repaired", "independent_reuses")},
    "39": {"producer_recall": ("recalled_producers", "feasible_producers"),
           "producer_joint_conflict": ("joint_unsatisfied", "joint_questions"),
           "producer_joint_check": ("joint_verified", "joint_questions"),
           "planning_goal_consumption": ("planning_used", "planning_goals")},
    "78": {"early_command_change": ("changed", "known_ablations"),
           "early_comparison_coverage": ("paired", "changed"),
           "early_distinct_control": ("selected_only", "paired")},
}


def _rates(task, counts):
    answer = {}
    for name, (a, b) in TASK_RATES[task].items():
        x, y = counts[a], counts[b]
        require(type(x) is int and type(y) is int and 0 <= x <= y, "invalid goal population "+name)
        answer[name] = rate(x, y)
    return answer


def phase_experiment(proposal, event, decision, check, prior, data, continuous):
    """An unchosen, same-action hypothesis receives no comparison without its own reader."""
    proof = proposal["subject"][4]
    group = proof["alternatives"]
    versions = [a["version"] for a in group]
    distinct = len({identity(a["expected"]) for a in group}) > 1
    require(len(set(versions)) == len(versions) and distinct and proof["action"] == proposal["action"]
            and proof["before_ref"] == event["before_ref"], "foreign or indistinguishable phase proposal")
    key = proposal["question"]
    contract = next((q for q in decision["question_contracts"] if q["question"] == key), None)
    row = dict(problem=proof["scope"], question=key, command=list(action(proof["action"])),
               versions=versions, distinction=proof["distinction"], reachable=True, executed=False)
    if not contract:
        return dict(row, status="not_issued" if proposal["action"] != event["action"] else "missing_reader")
    request = contract["public_query"]
    require(request["kind"] == "phase_response_contrast" and key in decision["task_arbitration"]["served"]
            and all(request.get(k) == v for k, v in proof.items())
            and contract["action"] == event["action"] == proposal["action"]
            and contract["before_ref"] == event["before_ref"], "changed phase consumer")
    row["executed"] = True
    values = phase_contract_values(request["query"], event, prior, data)
    results = {}
    for variant in group:
        failures = [i for i, (a, b) in enumerate(zip(variant["expected"], values, strict=True))
                    if b is not None and a != b]
        results[variant["version"]] = "refuted" if failures else "unread" if None in values else "supported"
    settlement = [s for s in check["question_settlement"]["questions"] if s["question"] == key]
    require(len(settlement) == 1, "missing or duplicate phase settlement")
    observed = settlement[0]["observed"]
    require(observed["event"] == event["event_id"] and observed["before_ref"] == event["before_ref"]
            and observed["response_blob"] == event["response_blob"] and observed["scope"] == proof["scope"]
            and observed["action"] == event["action"] and observed["values"] == values
            and len(observed["verdicts"]) == len(group)
            and {v["version"]: v["result"] for v in observed["verdicts"]} == results,
            "changed phase readings or source")
    statuses = set(results.values())
    status = ("boundary" if not continuous else "unread" if "unread" in statuses
              else "all_refuted" if statuses == {"refuted"} else "distinguished" if "refuted" in statuses
              else "same_answer")
    return dict(row, status=status, results=results, observed=identity(values),
                survivors=sorted(k for k, v in results.items() if v == "supported"))


def advance_path(future, index, prior, command, data, *, continuous, signed):
    """Check the first differing public successor. A shared preparation never eliminates a side."""
    steps = future["steps"]
    stage = steps[index]
    terminal = index == len(steps)-1
    expected = stage["action"]
    available = legal(expected, np.asarray(prior["frame"][-1]), prior["available_actions"])
    row = dict(position=index+1, length=len(steps), command=expected, reachable=available and terminal,
               executed=False)
    if not available:
        return dict(row, status="menu_changed")
    if expected != command or not signed:
        return dict(row, status="not_issued" if expected != command else "missing_reader")
    row["executed"] = terminal
    if not continuous:
        return dict(row, status="boundary")
    answer = identity(observable_successor(data))
    survivors = [side for side in ("left", "right") if answer in stage[side+"_output"]]
    status = ("all_refuted" if not survivors else "distinguished" if terminal and len(survivors) == 1
              else "same_answer" if terminal else "preparing")
    return dict(row, status=status, survivors=survivors, observed=answer)


class Distinctions:
    def __init__(self):
        self.pending = None
        self.history = [0]

    def check(self, decision, event, check, prior, data, continuous):
        arb = decision["task_arbitration"]
        seen, trials = set(), []
        for p in [*arb["candidates"], arb.get("phase_companion")]:
            if not p or p["reason"] != "test_phase_response" or not p.get("ready", p["question"] in arb.get("ready", ())):
                continue
            require(p["question"] not in seen, "duplicate phase opportunity")
            seen.add(p["question"])
            trials.append(phase_experiment(p, event, decision, check, prior, data, continuous))
        note = decision.get("policy") or {}
        proof = note.get("preparation") or {}
        delayed = proof.get("delayed")
        marker = next((c["projected_distinction"] for c in decision["question_contracts"]
                       if c.get("projected_distinction")), None)
        handled = set()
        if self.pending:
            handled.add((self.pending["problem"], self.pending["definition"]))
        if self.pending and (not marker or marker["digest"] != self.pending["definition"]
                             or self.pending["last"] != event["before_ref"]):
            path = self.pending
            if path["index"] < 0:
                outcome = dict(status="not_issued", reachable=False, executed=False)
            else:
                outcome = advance_path(path["future"], path["index"], prior, list(action(event["action"])),
                                       data, continuous=continuous, signed=False)
            trials.append(dict(problem=path["problem"], origin=path["origin"],
                               definition=path["definition"], **outcome))
            self.pending = None
        if delayed:
            future = delayed["future"]
            steps = future["steps"]
            checked_future_abstraction(dict(state=steps[0]["left"], other=steps[0]["right"],
                                            query=dict(future=future)), prior)
            require(marker and marker["digest"] == identity(proof) and not self.pending
                    and delayed["readout"] == "final_frame_shape_and_menu"
                    and future["distinction"]["kind"] == "output", "changed delayed goal")
            nodes = {n["id"]: n for n in proof["nodes"]}
            index = len(steps)-1-nodes[marker["node"]]["rank"]
            require(index <= 0, "skipped preparation")
            self.pending = dict(definition=marker["digest"], problem=marker["question"], future=future,
                                index=index, origin=event["event_id"], last=None, nodes=nodes)
        if self.pending:
            path = self.pending
            handled.add((path["problem"], path["definition"]))
            require(marker and marker["question"] == path["problem"]
                    and (not path["last"] or marker["previous"] == path["last"]
                         and marker["origin"] == path["origin"]), "swapped delayed predecessor")
            if path["index"] < 0:
                node = path["nodes"][marker["node"]]
                feedback = check["abstraction_feedback"]
                nxt = feedback["next_node"]
                require(node["action"] == list(action(event["action"])) and feedback["event"] == event["event_id"]
                        and feedback["preparation_sha256"] == marker["digest"], "changed approach")
                status = "approach" if continuous and nxt is not None else "aborted"
                result = dict(status=status, reachable=False, executed=False)
                if status == "approach":
                    path["index"] = len(path["future"]["steps"])-1-path["nodes"][nxt]["rank"]
                    require(path["index"] <= 0, "omitted common action")
            else:
                result = advance_path(path["future"], path["index"], prior, list(action(event["action"])), data,
                                      continuous=continuous, signed=True)
                path["index"] += 1
            trials.append(dict(problem=path["problem"], origin=path["origin"], definition=path["definition"],
                               **result))
            path["last"] = event["event_id"]
            if result["status"] not in ("approach", "preparing"):
                self.pending = None
        projected = projected_trials(decision, event, check, prior, data, continuous, self.history, handled)
        for projected_trial in projected:
            identity_key = projected_trial["problem"], projected_trial["definition"]
            if identity_key not in handled:
                trials.append(projected_trial)
                continue
            delayed_trial, = (t for t in trials if (t["problem"], t.get("definition")) == identity_key)
            delayed_trial["consumer"] = projected_trial["consumer"]
            if projected_trial["executed"]:
                require(delayed_trial["executed"] and (projected_trial["status"] == delayed_trial["status"]
                        or projected_trial["status"] == "unread"), "changed delayed experiment verdict")
                delayed_trial["status"] = projected_trial["status"]
                delayed_trial["survivors"] = projected_trial.get("survivors", [])
            elif projected_trial["status"].startswith("preparation_"):
                delayed_trial["status"] = projected_trial["status"]
                self.pending = None
        self.history.append(event["action"]["id"])
        return trials


def composition_error(group, outputs):
    """Check changes and explicit holds at each layer after the object was introduced."""
    for stage in ("members", "registered", "final"):
        emitted = {p[:2]: p[3] for p in outputs[stage]}
        for x, y, old, new in group["targets"]:
            actual = emitted.get((x, y), old)
            if new != actual:
                return dict(stage="composition" if stage == "members" else "issue_rewrite",
                            layer=stage, point=[x, y], expected=new, observed=actual)
    return None


def _plans(row, ledger, decision, prior):
    ids = row["pairs"]
    plans = ledger.pairs[-len(ids):] if ids else []
    require([p["id"] for p in plans] == ids and all(p["step"] == row["step"] and
            p["command"] == row["command"] and p["prefix"] == row["prefix"] and
            p["decision_sha256"] == row["decision"] and p["before"] == row["before"] and
            p["selected"] == row["action"] != p["alternative"] for p in plans), "unbound intervention schedule")
    expected = make_pairs(decision, prior, row["step"], row["prefix"])
    for item in expected:
        item.update(command=row["command"], decision_sha256=row["decision"])
    require(plans == expected, "missing contrast or altered intervention goal")
    return plans, expected


def _group_id(check, event):
    independent = check.get("source_independence") or {}
    confirmation = check.get("repeat_confirmation") or {}
    if independent:
        require(independent["event"] == event, "borrowed confirmation group")
    if independent and confirmation:
        require(independent["group"] == confirmation["group"], "conflicting confirmation groups")
    return independent.get("group", confirmation.get("group"))


class GoalEffects:
    """One attempt, with independent denominators by task. Reset does not count as a step."""
    def __init__(self, public, width):
        require(type(width) is int and width > 0, "invalid goal review width")
        self.public, self.width = public, width
        self.limit = None
        self.game = self.ledger = self.previous = self.prefix = None
        self.steps = self.reset_count = 0
        self.history = []
        self.counts = {k: Counter() for k in TASK_RATES}
        self.events = {k: [] for k in TASK_RATES}
        self.errors, self.groups, self.answers, self.stability = {}, {}, {}, {}
        self.histories = defaultdict(lambda: History(width))
        self.distinctions = Distinctions()
        self.pending = defaultdict(dict)
        self.interpretations = {}
        self.stability_units = []
        self.changed_selections = set()

    def _emit(self, task, row, counts, detail, *, error=None, answers=()):
        self.counts[task].update(counts)
        signals = []
        for scope, success in answers:
            key = identity([row["segment"], row["action"][0], task, scope])
            signals.append(dict(scope=key, **self.histories[key].update(row["step"], success)))
        if error:
            self.errors.setdefault(task, dict(event=row["event"], step=row["step"], **error))
            key = (row["segment"], error["problem"], error["stage"])
            issue = self.pending[task].setdefault(key, dict(event=row["event"], step=row["step"],
                                                           segment=row["segment"], failures=0, **error))
            issue.update(last=row["event"], failures=issue["failures"]+1)
        self.events[task].append(dict(step=row["step"], event=row["event"], segment=row["segment"],
                                      counts=dict(counts), signals=signals, first_error=error, **detail))

    def _followups(self, trials, decision, event, check, row):
        """Keep the original revision, its later reader and the alternative command separable."""
        unit = check.get("action_object_unit") or {}
        stability = unit.get("stability")
        if stability:
            require(unit["source"]["event"] == row["event"], "different action-object observation")
            self.stability_units.append(dict(source=dict(event=row["event"]), stability=stability,
                                              revisions=[r for r in unit["revisions"] if r.get("withdrawals")]))
        issued = {q["question"]: q for q in decision["question_contracts"]}
        arb = decision["task_arbitration"]
        readers = {r["consumer"]: r for r in (stability or {}).get("rows", []) if r["consumer"]}
        found = []
        for use in unit.get("interpretation_uses", ()):
            version = use["version"]
            if version not in self.interpretations:
                continue
            issue = self.interpretations[version]
            q = use["question"]
            read = issued[q]["action_object_read"]
            model = use["model"]["version"]
            require(read["issued_at"] == issue["origin"] and read["model"] == use["model"]
                    and model in issue["survivors"] and use["event"] == event["event_id"]
                    and use["response_blob"] == event["response_blob"]
                    and all(use[k] == read[k] == issue[k] for k in ("scope", "source", "unit", "version"))
                    and read["action"] == event["action"] and q in arb["served"], "changed phase reuse")
            eligible = readers.get(use["consumer"])
            independent = bool(eligible and eligible["source_outside"] and not eligible["missing"]
                               and eligible["result"] == use["result"] and eligible["group"] is not None
                               and issue["segment"] == row["segment"])
            chosen = arb["choice"]["question"] == q
            alternative = (arb.get("baseline") or {}).get("action")
            reason = (issue["origin"], issue["question"])
            changed = bool(independent and chosen and alternative and alternative != event["action"]
                           and reason not in self.changed_selections)
            if changed:
                self.changed_selections.add(reason)
            found.append(dict(issue, consumer=use["consumer"], question_read=q, model=model,
                              result=use["result"], independent=independent, chosen=chosen,
                              baseline=alternative, reselected=changed))
        for trial in trials:
            if trial["status"] != "distinguished" or "question" not in trial:
                continue
            for r in unit.get("revisions", ()):
                evidence = r["evidence"]
                if evidence["kind"] != "phase_response_distinction" or evidence["question"] != trial["question"]:
                    continue
                require(r["issued_at"] == row["event"] and evidence["scope"] == trial["problem"]
                        and r["version"] not in self.interpretations, "borrowed phase revision")
                self.interpretations[r["version"]] = dict(
                    origin=row["event"], segment=row["segment"], question=trial["question"],
                    scope=trial["problem"], survivors=trial["survivors"], source=r["source"],
                    version=r["version"], unit=r["unit"])
        return found

    def _experiments(self, decision, event, check, prior, data, row, continuous):
        trials = self.distinctions.check(decision, event, check, prior, data, continuous)
        counts, answers = Counter(), defaultdict(list)
        error = None
        for trial in trials:
            status = trial["status"]
            counts.update(reachable=int(trial["reachable"]), executed=int(trial["executed"]))
            counts[status] += 1
            if trial["executed"] and status in ("distinguished", "all_refuted", "same_answer"):
                counts["comparable"] += 1
                answers[trial["problem"]].append(status == "distinguished")
            if not error and status in ("all_refuted", "missing_reader", "same_answer", "menu_changed"):
                error = dict(problem=trial["problem"], stage=status, position=trial.get("position"))
        if not trials and any((c.get("public_query") or {}).get("kind") == "delayed_response"
                              for c in decision["question_contracts"]):
            counts["unpaired_followup"] += 1
        followups = self._followups(trials, decision, event, check, row)
        if followups:
            counts.update(reselected=sum(f["reselected"] for f in followups),
                          independent_readers=sum(f["independent"] for f in followups))
        self._emit("26", row, counts, dict(experiments=trials, followups=followups), error=error,
                   answers=[(k, all(v)) for k, v in answers.items()])

    def _control(self, row, check, ledger, claims, group, decision, before):
        plans, frozen = _plans(row, ledger, decision, before)
        eligible = {p["id"] for p in frozen if not p["excluded"]}
        counts = Counter(eligible=len(eligible), scheduled=sum(not p["excluded"] for p in plans),
                         excluded=len(plans)-len(eligible))
        used = len(row["payments"])
        uses = ledger.uses[-used:] if used else []
        require({u["supplier"] for u in uses} == {c["supplier"] for c in claims if c["kind"] == "operational"}
                and all(u["event"] == row["event"] for u in uses), "missing or foreign goal reader")
        observations, answers = {}, {}
        token = _group_id(check, row["event"])
        self.groups[row["event"]] = token
        for u in uses:
            # Endpoints can be examined in-stream. Only a different public treatment can test causation.
            scope = identity([row["segment"], u["law"], u["origin"], u["action"], u["opponent"]])
            if scope in observations:
                require(observations[scope]["hit"] is u["hit"], "contradictory object aliases")
                observations[scope]["suppliers"].append(u["supplier"])
                continue
            training = {self.groups.get(k) for k, _ in u["source_atoms"]}
            status = "unread"
            if u["hit"] is not None and token is not None and None not in training:
                prior = self.stability.setdefault(scope, set())
                if token in prior or token in training:
                    status = "dependent"
                else:
                    status = "repeat" if prior else "first"
                    if prior:
                        counts.update(independent_repeats=1, stable=int(u["hit"]))
                        answers[scope] = u["hit"]
                    prior.add(token)
            observations[scope] = dict(problem=scope, law=u["law"], program=u["program"], group=token,
                                       status=status, hit=u["hit"], suppliers=[u["supplier"]])
        error = next((dict(problem=r["problem"], stage="object_receipt", law=r["law"])
                      for r in observations.values() if r["hit"] is False), None)
        self._emit("27", row, counts, dict(uses=list(observations.values()), pairs=sorted(eligible),
                                             independent_result=None), error=error, answers=answers.items())
        ablations = Counter()
        changed = row["comparisons"].get("early")
        primary = next((u for u in uses if u["primary"]), None)
        early = [p for p in plans if "early" in p["reasons"] and not p["excluded"]]
        if primary:
            if changed is None:
                ablations["unknown_alternative"] += 1
            else:
                distinct = row["action"] != changed
                ablations.update(known_ablations=1, changed=int(distinct), same_command=int(not distinct))
                require(primary["changed"] is distinct and
                        (not distinct or 7 in (changed[0], row["action"][0]) or
                         len(early) == 1 and primary["supplier"] in early[0]["suppliers"]
                         and early[0]["alternative"] == changed), "missing or crossed early deletion")
        require(not early or primary, "no early consumer")
        self._emit("78", row, ablations, dict(suppliers=sorted(group["suppliers"]) if group else [],
                   alternative=changed, early=[p["id"] for p in early], independent_result=None,
                   reason="independent_receipts_required" if early else "no_eligible_divergence"))

    def check(self, event, decision, check, prior, data, ledger):
        self.ledger = ledger
        self.game = self.game or data["game_id"]
        require(self.game == data["game_id"] and event["completion"] == "confirmed", "unconfirmed goal event")
        if not event["action"]["id"]:
            require(not decision and not check and len(ledger.reset) == self.reset_count+1
                    and ledger.reset[-1]["event"] == event["event_id"], "repeated or changed goal reset")
            self.reset_count = len(ledger.reset)
            self.history = [0]
            self.distinctions.history = [0]
            self.previous = event["event_id"]
            self.prefix = ledger.prefix
            if self.distinctions.pending:
                self.counts["26"]["reset_truncated"] += 1
                self.distinctions.pending = None
            return
        if len(ledger.reset) > self.reset_count:  # Allow callers that deliver ordinary steps only.
            self.reset_count = len(ledger.reset)
            self.history = [0]
            self.distinctions.history = [0]
            self.previous = ledger.reset[-1]["event"]
            self.prefix = None
            if self.distinctions.pending:
                self.counts["26"]["reset_truncated"] += 1
                self.distinctions.pending = None
        row = ledger.rows[-1]
        require(row["step"] == self.steps+1 and row["event"] == event["event_id"] == check["event_ref"]
                and row["command"] == event["command_ref"] == decision["command_id"]
                and row["before"] == event["before_ref"] == decision["before_ref"] == self.previous
                and row["decision"] == event["dispatch"]["decision_sha256"]
                and (self.prefix is None or self.prefix == row["prefix"])
                and row["action"] == list(action(event["action"])) == list(action(decision["action"]))
                and ledger.prefix == identity([row["prefix"], row["action"], observation(data)]),
                "discontinuous or repeated goal receipt")
        self.previous, self.prefix = row["event"], ledger.prefix
        self.steps += 1
        continuous = row["boundary"] == "continuous"
        self._experiments(decision, event, check, prior, data, row, continuous)
        ticket = decision.get("adjacent_effect") or {}
        proof = ticket.get("operational") or {}
        claims = proof.get("claims", [])
        producers, counts = reconstructed_goals(decision.get("operational_domain"), ledger.history, prior,
                                                 row["before"], row["event"], claims, decision["task_arbitration"])
        if decision.get("goal_batch", {}).get("inputs") and self.limit is None:
            cfg = tomllib.loads(read_public_file(self.public, "agent.toml")[0].decode())
            self.limit = cfg.get("search", {}).get("max_action_coordinates", 4096)
        plans, planning = planning_goals(decision, prior, row["before"], self.history, self.limit)
        counts.update(planning)
        if continuous or row["boundary"] == "isolated":
            self.history.append(row["action"][0])
        else:
            self.history.clear()
        first = next((dict(problem=p["problem"], stage=p["error"]) for p in producers if p["error"]), None)
        self._emit("39", row, counts, dict(goals=producers, planning=plans), error=first,
                   answers=[(p["problem"], not p["error"]) for p in producers])
        result, count, group, error = None, Counter(), None, None
        count.update({k: counts[k] for k in ("adopted", "solvable", "issued_goals", "admitted_goals")})
        before = np.asarray(prior["frame"][-1], dtype=np.uint8)
        lost = withdrawal(row, {c["supplier"] for c in claims})
        if lost:
            count.update(composition_withdrawals=len(row["refused"]))
            failure = row["refused"][0]
            error = dict(problem=failure["question"], stage="composition", supplier=failure["supplier"],
                         mismatch=failure["missing"][0])
        answers = []
        if claims:
            group = frozen_group(ticket, before, row["action"])
            mismatch = composition_error(group, layers(ticket, before)[0])
            require(mismatch is None, f"issued goal changed at {row['event']} {mismatch}")
            count.update(issued=1, suppliers=len(claims))
            if continuous:
                result = score_group(group, before, data["frame"])
                holds = sum(old == new for _, _, old, new in group["targets"])
                count.update(compared=1, fulfilled=int(result["endpoint"]), complete=int(result["hit"]),
                             members=result["members"], member_hits=result["hits"],
                             holds=holds, held=result["held"], writes=result["members"]-holds,
                             written=result["changed"],
                             process_compared=int(result["process"] is not None),
                             process_hits=int(result["process"] is True))
                answers.append((group["problem"], result["hit"]))
                if not result["hit"] and not error:
                    error = dict(problem=group["problem"], stage="receipt" if result["first_wrong"] else "process",
                                 mismatch=result["first_wrong"], phase=result["first_phase_error"])
            else:
                count["truncated"] += 1
            if result:
                anchor = min(p[:2] for p in group["targets"])
                relative = [(x-anchor[0], y-anchor[1], a, b) for x, y, a, b in group["targets"]]
                phases = [[(x-anchor[0], y-anchor[1], a, b) for x, y, a, b in window]
                          for window in group["process"]]
                result["relative_obligation"] = identity([relative, phases])
            self.answers[row["event"]] = result
        control = ticket.get("control") or {}
        path = None
        if control.get("adopted") and control.get("current") and continuous:
            path = assess_plan(control, row["action"], np.asarray(data["frame"][-1]), Counter(), {})
            path["due"] = path["step"] == path["length"]
            path["hit"] = (path["projected"] and path["references"] and not path["missed"]
                           and (not path["due"] or path["goal"]))
            count.update(plan_steps=1, plan_due=int(path["due"]), plan_fulfilled=int(path["due"] and path["hit"]))
            if not path["hit"] and not error:
                error = dict(problem=path["id"], stage="plan_receipt")
        self._emit("28", row, count, dict(problem=group["problem"] if group else None, result=result, plan=path,
                   obligation=group["obligation"] if group else None, withdrawn=lost), error=error, answers=answers)
        self._control(row, check, ledger, claims, group, decision, prior)

    def finish(self, summary):
        require(self.ledger is not None and self.steps == summary["actions"] == len(self.ledger.rows)
                and self.game == summary["game"] and self.prefix == summary["last_prefix"] == self.ledger.prefix,
                "goal review does not cover the sealed attempt")
        audit = handoffs(self.game, self.ledger)
        revisions = revision_paths(self.ledger, audit, self.answers, self.groups)
        tasks = {}
        for task, events in self.events.items():
            counts = self.counts[task].copy()
            if task == "28":
                outcomes = {r["event"]: r["result"] for r in revisions if r.get("independent")}
                counts.update(revision_candidates=len(revisions), independent_reuses=len(outcomes),
                              repaired=sum(outcomes.values()))
                require(counts["issued"] == counts["compared"]+counts["truncated"],
                        "missing group settlement")
            if task == "26" and self.distinctions.pending:
                counts["tail_truncated"] += 1
            windows = []
            for i in range(0, self.steps, self.width):
                part = events[i:i+self.width]
                totals = sum((Counter(r["counts"]) for r in part), Counter())
                first = next((r for r in part if r["first_error"]), None)
                windows.append(dict(first=i+1, last=i+len(part), tail=len(part) < self.width,
                                    segments=sorted({r["segment"] for r in part}), counts=dict(totals),
                                    problems=len({r["first_error"]["problem"] for r in part if r["first_error"]}),
                                    first_error=first["event"] if first else None))
            tasks[task] = dict(counts=dict(counts), rates=_rates(task, counts), events=events,
                               first_error=self.errors.get(task), windows=windows,
                               outstanding=[dict(item, age=self.steps-item["step"])
                                            for item in self.pending[task].values()])
        return dict(version=1, game=self.game, actions=self.steps, last_prefix=self.prefix, tasks=tasks,
                    receipts=[dict(**reference(r), group=self.groups[r["event"]], boundary=r["boundary"])
                              for r in self.ledger.rows],
                    revisions=revisions, control_gain=None, causal_authority=False,
                    object_stability=stability_outcomes(self.stability_units, whole_prefix=True)
                    if self.stability_units else None)


def revision_paths(ledger, audit, answers, groups):
    """A paid rebinding is a candidate. Test an identical version again after independent validation."""
    uses = {(u["event"], u["supplier"]): u for u in ledger.uses}
    by_version = defaultdict(list)
    for u in ledger.uses:
        by_version[u["program"], u["law"]].append(u)
    revisions = []
    for path in audit["paths"]:
        child = path["reuse"]
        if not child or not child["difference"] or child["role"] != "positive":
            continue
        parent = uses[path["event"], path["supplier"]]
        use = uses[child["event"], child["supplier"]]
        require(parent["hit"] is False and parent["program"] != use["program"]
                and parent["step"] < use["step"] and child["source"] == [parent["event"], parent["origin"]]
                and child["position"] in use["positive"], "detached counterexample")
        record = dict(problem=path["question"], failure=parent["event"], parent=parent["program"],
                      child=use["program"], witness=child["difference"], validation=use["event"],
                      first_reader=path["first_reader"], moved=child["moved"], independent=False,
                      result=None, reason="waiting_validation")
        revisions.append(record)
        training = {groups.get(s) for s, _ in use["source_atoms"]}
        validation = groups.get(use["event"])
        if (None in training or not validation or validation in training
                or use["segment"] != parent["segment"] or not use["hit"]
                or not (answers.get(use["event"]) or {}).get("hit")):
            continue
        record["reason"] = "waiting_independent_issue"
        for later in by_version[use["program"], use["law"]]:
            token = groups.get(later["event"])
            if (later["step"] <= use["step"] or later["segment"] != use["segment"]
                    or not token or token == validation or token in training
                    or later["origin"] in (parent["origin"], use["origin"]) or later["hit"] is None
                    or later["source_atoms"] != use["source_atoms"] or later["members"] != use["members"]):
                continue
            receipt = answers.get(later["event"])
            if (receipt is None or not receipt.get("relative_obligation")
                    or receipt["relative_obligation"] != answers[use["event"]].get("relative_obligation")):
                continue
            hit = bool(receipt["hit"] and later["hit"])
            record.update(event=later["event"], supplier=later["supplier"], independent=True,
                          result=hit, reason="verified" if hit else "reopened")
            break
    return revisions
