"""Join independently checked public observations at the time of the later use.

The per-game auditor supplies the checked rows. These links do not qualify a
build, create a grant, or revise an earlier intervention or window verdict.
"""

from collections import Counter, defaultdict


def visible_alternatives(choices):
    """Count different public outcomes, independently of rule names or hidden contexts."""
    return {(p["projected_sha256"], tuple(sorted(p["coverage"]["next_actions"]))) for p in choices}


def same_answer_conflict(query):
    """Conservative witness after checked_policy_conflict has certified every deletion.

    All proper deletion cells must have the *same* first command as a winning
    witness. If it produces one public answer on the core yet the full core
    fails, a common continuation of that answer would contradict the failure.
    """
    conflict, proof = query["conflict"], query["proof"]
    deletion = conflict.get("deletion", ())
    if conflict["status"] != "conflict" or len(deletion) < 2 or any(not d["rank"] for d in deletion):
        return None
    command = deletion[0]["action"]
    if any(d["action"] != command for d in deletion):
        return None
    core = set(conflict["core"])
    steps = [t for t in proof["transitions"] if t["state"] in core and t["action"] == command]
    if len(steps) != len(core) or any(not t["complete"] or t["failed"] or t["domain"] != "proven" for t in steps):
        return None
    successors = {s for t in steps for s in t["successors"]}
    labels = {o["state"]: o["labels"] for o in proof["observations"]}
    answers = {label for s in successors for label in labels[s]}
    if len(answers) != 1 or len(successors) < 2 or not all(labels[s] for s in successors):
        return None
    return dict(action=command, core=sorted(core), answer=next(iter(answers)), successors=sorted(successors))


def grant_result(*, verified, conflict, status, outside, group, origin_group):
    if not verified or conflict:
        return "unverified"
    if status == "unread":
        return "unread"
    if status == "refuted":
        return "refuted"
    if not outside or group == origin_group:
        return "same_source"
    if status != "supported":
        raise ValueError("Unknown scoped control status")
    return "supported"


def launch_scope(seal, actual, expected, *, stable, complete, official, replayed, same_build, same_profile):
    """Tie each case to its own sealed launch, separately from historical P44–46."""
    if seal != "verified":
        return seal
    if not actual or actual != expected:
        return "different_commit"
    if not same_build or not same_profile or not official:
        return "different_build_or_profile"
    if not replayed:
        return "unverified_replay"
    if not complete:
        return "incomplete_case"
    return "verified" if stable else "unsealed_campaign"


def progress_state(counts, *, active, waiting, checked):
    """Evidence within the measured prefix only. An observation need not test a prediction."""
    if not checked:
        return "no_checked_actions"
    if not counts:
        return "pending" if waiting else "no_observed_opportunity" if active else "not_recorded"
    if counts.get("mixed_predictions"):
        return "mixed"
    support = bool(counts.get("supported") or counts.get("history_projection_supported"))
    refutation = bool(counts.get("refuted") or counts.get("history_projection_refuted")
                      or counts.get("effect_mismatch"))
    if support or refutation:
        return "mixed" if support and refutation else "supported" if support else "refuted"
    if waiting:
        return "pending"
    if all(s in ("not_selected", "not_adopted", "no_offer") for s in counts):
        return "not_selected"
    if all(s in ("unread", "unverified", "unverified_origin", "same_source", "outside_prefix",
                 "history_projection_training_group", "history_projection_unread", "ordered_control_unread",
                 "ordered_control_training_group", "effect_boundary", "unproven", "retired") for s in counts):
        return "insufficient_evidence"
    return "observed"


def method_use_status(reading, transfer, retired):
    # A negative observation remains counterevidence even when a method
    # is no longer eligible to raise the priority of new candidates.
    if reading.get("verdict") == "refuted":
        return "refuted"
    if retired:
        return "retired"
    if transfer is not None and transfer["status"] != "witnessed":
        return "unproven"
    if reading["stage"] == "recheck":
        return "reread"
    return reading.get("verdict", "unverified")


def protected_service(arbitration, contracts):
    """Recover actual readers of each duty *after* checked_service_votes verified the ranking.

    A same-command policy alternative only counts if it had a complete
    guarantee before the action. Consuming a different planning ticket with
    that command is not evidence that the guarantee survived.
    """
    comparison = arbitration.get("comparison") or {}
    required = comparison.get("opportunities")
    if not required or arbitration.get("service_vote_version") != 1:
        return None
    choice = arbitration["choice"]
    served = set(arbitration["served"])
    if served != set(contracts):
        raise ValueError("A protected decision lost its frozen service contract")
    ready = set(arbitration["ranking_ready"])
    providers = defaultdict(set)
    for offer in arbitration["candidates"]:
        q = offer["question"]
        if not offer["ready"] or q not in ready or q not in served or offer["action"] != choice["action"]:
            continue
        if "receipt_goal" in offer:
            if choice["question"] == q:
                providers["0:receipt:" + q].add(q)
        elif "goal_continuation" in offer:
            providers["1:goal:" + q].add(q)
        elif q in arbitration["history_continuations"]:
            if choice["question"] == q:
                providers["2:history:" + q].add(q)
        elif q in arbitration["branch_continuations"]:
            providers["3:branch:" + q].add(q)
        root = offer.get("root_consequence")
        if (root and offer["control"] and root["guaranteed"] is not None
                and root["guaranteed"] < arbitration["remaining_actions"]):
            providers["4:policy:" + root["domain"]["goal_ref"]].add(q)

    actual = {label: sorted(providers[label]) for label in required["duties"]}
    missed = [label for label, readers in actual.items() if not readers]
    if missed and required["conflict"] is None:
        raise ValueError("A feasible protected duty disappeared before actual dispatch")
    if required["conflict"] is not None:
        offers = [p for p in arbitration["candidates"] if p["ready"]]
        clauses = required["conflict"]["requirements"]
        omitted = [i for i, label in enumerate(required["duties"], 1) if label in missed]
        if not any(offers[r["source"]-1] == choice and r["columns"] == omitted for r in clauses):
            raise ValueError("Actual service differed from the protected conflict witness")
    return dict(readers=actual, unserved=missed, decision=choice["question"], action=choice["action"],
                necessary_tickets=sorted({r[0] for r in actual.values() if len(r) == 1}),
                conflict=required["conflict"])


class MenuOpportunities:
    """Denominators are over observed pre-action menus, never a guessed reachable state space."""

    def __init__(self):
        self.menus = Counter()
        self.commands = defaultdict(Counter)
        self.reads = defaultdict(Counter)

    def add(self, available, key, phases):
        menu = tuple(sorted(available))
        a, x, y = key
        if (len(menu) != len(set(menu)) or a not in menu or
                not (0 <= x < 64 and 0 <= y < 64 if a == 6 else (x, y) == (-1, -1))):
            raise ValueError("Ambiguous menu or incomplete command parameters")
        self.menus[menu] += 1
        group = (menu, a)
        self.commands[group][tuple(key)] += 1
        reads = self.reads[group]
        if phases is not None:
            reads["observed"] += 1
            if any(c is not None for c in phases):
                reads["readable"] += 1
            if any(phases):
                reads["changed"] += 1
            if phases and all(c is not None for c in phases):
                reads["complete"] += 1
        return reads

    def report(self):
        result = []
        for menu, visits in sorted(self.menus.items()):
            rows = []
            for a in menu:
                width = 4096 if a == 6 else 1
                commands = self.commands.get((menu, a), Counter())
                sample = commands.total()
                counts = self.reads.get((menu, a), Counter())
                rows.append(dict(action=a, legal_union=width, opportunities=visits*width, dispatched=sample,
                                 distinct_commands=len(commands), parameter_coverage=len(commands)/width,
                                 opportunity_adoption=sample/(visits*width), unselected=visits*width-sample,
                                 unmeasured_phases=sample-counts["observed"], measured=dict(counts)))
            result.append(dict(available=list(menu), confirmed_predecessors=visits, by_action=rows,
                               reachability="observed_menus_only"))
        return result


class CapabilityEvidence:
    def __init__(self, session=None):
        self.session = session or {}
        self.opportunities = MenuOpportunities()
        self.events = set()
        self.last = None
        self.grants = {}
        self.joint = {}
        self.preparations = {}
        self.reads = defaultdict(list)

    def mark(self, key, status, **evidence):
        self.reads[key].append(dict(event=self.last, status=status, **evidence))

    def numeric_followups(self, row):
        if not row:
            return
        if row["event"] != self.last:
            raise ValueError("Numerical follow-up moved to a different confirmation")
        for reading in row["readings"]:
            if reading["origin"] == self.last or reading["origin"] not in self.events:
                raise ValueError("A numeric revision has no earlier confirmed origin")
            outcome = ("mixed_predictions" if reading["supported"] and reading["refuted"] else
                       "supported" if reading["supported"] else "refuted" if reading["refuted"] else "unread")
            self.mark("revised_numeric_prediction", outcome, **reading)
        for service in row.get("services", ()):
            status = "selected" if service["selected"] else "accompanying"
            self.mark("revised_numeric_experiment", status if service["opposing_pairs"] else "unverified", **service)

    def observe(self, event, decision, ranking, controls, withdrawals, recheck, experiment,
                probes, transfers, questions, constructions, guard_uses, prior, observation):
        ref = event["event_id"]
        if ref in self.events:
            raise ValueError("Repeated ordinary action in the independently checked prefix")
        self.last = ref
        choice = (decision.get("task_arbitration") or {}).get("choice") or {}
        policy = decision.get("policy") or {}
        from tests.bench.v14_computation_process import action_key

        phases = None if observation is None else [
            None if p["from_before"] is None else p["from_before"]["changed"] for p in observation["phases"]]
        counts = self.opportunities.add(prior["available_actions"], action_key(event["action"]), phases)
        before = len(self.reads["grant_reuse"])
        self._controls(controls, ranking or {}, choice, withdrawals)
        reuse = self.reads["grant_reuse"][before:]
        if any(r["status"] == "supported" for r in reuse):
            counts["verified_reuse"] += 1
        main = controls.get(choice.get("question"))
        if main and main["verified"] and main["receipt"].get("participation", "dispatch") == "dispatch":
            r = main["receipt"]
            counts["verified_dispatch"] += 1
            if r["source_outside"] and not r.get("scope_conflict"):
                counts["source_outside_" + r["status"]] += 1
        comparisons = {q[1] for q in questions.values() if q and q[1] in (
            "phase_predictions_distinguished", "phase_predictions_refuted", "residual_omission_observed",
            "different_ordered_endpoint", "same_ordered_endpoint")}
        for reason in comparisons:
            counts[reason] += 1
        service = protected_service(decision.get("task_arbitration") or {},
                                    [c["question"] for c in decision.get("question_contracts", ())])
        if service:
            self.mark("opportunity_service", "conflict" if service["unserved"] else "served", **service)
        self._policy(main, policy, recheck, event)
        self._experiments(experiment, probes, transfers, questions, decision)
        for use in guard_uses:
            reading = use.get("method_read")
            if not reading or use["purpose"] not in ("control", "prediction"):
                continue
            generation = use["generation"]
            transfer = generation.get("repair_transfer")
            status = method_use_status(reading, transfer, use.get("retired_by"))
            origin = dict(certificate=use["certificate"], query=use["query"], purpose=use["purpose"],
                          definition=use["definition"], methods=use["methods"], first=reading["first_event"],
                          first_for_purpose=reading["purpose_event"], stage=reading["stage"])
            if transfer is not None:
                self.mark("recursive_guard_read", status, **origin, omissions=transfer["omissions"],
                          withdrawn_by=use.get("retired_by", []),
                          **({"condition_omissions": transfer["condition_omissions"]}
                             if transfer["version"] == 2 else {}))
            hit = use.get("first_guard_read")
            if hit and hit["changed"]:
                condition = hit.get("transfer")
                comparison = {} if not condition else dict(binding_transfer=dict(
                    **condition, exact_baseline=hit["exact"],
                    evaluations_saved=hit["transfer_delta"] if reading["first"] else None))
                self.mark("search_order_read", status, **origin, method=hit["method"],
                          evaluations_saved=hit["delta"] if reading["first"] else None,
                          first_read=reading["first"], **comparison)
        for use in constructions:
            if use["purpose"] not in ("control", "prediction"):
                continue
            status = ("supported" if use["source_outside_support"] else
                      "refuted" if use["verified"] and use["status"] == "refuted" else "unverified")
            self.mark("definition_read", status, definition=use["definition"], purpose=use["purpose"])
        self.events.add(ref)

    def _controls(self, controls, ranking, choice, withdrawals):
        for offer in ranking.get("available", ()):
            origin = self.grants.get(offer["grant"])
            if origin is not None:
                if origin["withdrawn"] or origin["source"] != offer["grant_event"] or origin["scope"] != offer["scope"]:
                    raise ValueError("An inactive or unrelated grant returned to a later ranking")
                origin["comparisons"] += 1
        for question, item in controls.items():
            r = item["receipt"]
            if r.get("representative", question) != question:
                continue
            if r["admitted"] is not None:
                key = r["admitted"]["id"]
                if key in self.grants:
                    raise ValueError("Repeated admission of the same control evidence")
                self.grants[key] = dict(source=self.last, scope=r["scope"], group=r["group"],
                                        verified=item["verified"], comparisons=0, dispatches=0, withdrawn=None)
            grant = r.get("grant")
            if grant is None:
                continue
            key = grant["id"]
            origin = self.grants.get(key)
            if origin is None:
                # A frozen session may import pre-existing evidence. Its original
                # qualification has not been independently observed in this prefix.
                self.mark("grant_reuse", "outside_prefix", grant=key, source=grant["event"])
                continue
            if (origin["withdrawn"] or origin["source"] not in self.events or origin["source"] != grant["event"]
                    or origin["scope"] != r["scope"]):
                raise ValueError("Control reuse preceded, changed or outlived its original qualification")
            if r.get("participation", "dispatch") == "dispatch" and question == choice.get("question"):
                compared = any(p["question"] == question and p["grant"] == key and p["action"] == choice["action"]
                               for p in ranking.get("available", ()))
                status = grant_result(verified=compared and origin["verified"] and item["verified"],
                                      conflict=r.get("scope_conflict"), status=r["status"], outside=r["source_outside"],
                                      group=r["group"], origin_group=origin["group"])
                self.mark("grant_reuse", status, grant=key, scope=r["scope"], source=origin["source"],
                          question=question, group=r["group"], action=choice["action"])
                origin["dispatches"] += 1
            if r.get("withdrawal"):
                origin["withdrawn"] = self.last
        for row in withdrawals:
            origin = self.grants.get(row["withdrawal"]["grant"])
            if origin is not None:
                origin["withdrawn"] = self.last

    def _policy(self, main, policy, recheck, event):
        if recheck:
            source = recheck["link"]["event"]
            previous = self.joint.get(source)
            if previous is not None:
                resumed = policy.get("prepared_goal") or (policy.get("goal_plan") or {}).get("previous")
                actual = bool(resumed) and event["action"] == previous["next_action"]
                if not previous["qualified"]:
                    result = "unverified_origin"
                elif not actual:
                    result = "not_adopted"
                elif not main or not main["verified"] or main["receipt"].get("scope_conflict"):
                    result = "unverified"
                elif main["receipt"]["status"] == "supported" and not main["receipt"]["source_outside"]:
                    result = "same_source"
                else:
                    result = main["receipt"]["status"]
                previous["consumer"] = self.last
                self.mark("visible_continuation", result, source=source, selected=actual, reason=recheck["reason"],
                          action=event["action"], scope=previous["scope"], outcomes=previous["outcomes"],
                          prior_group=previous["group"], group=main["receipt"]["group"] if main else None,
                          adopted=bool(actual and previous["adopted"] and main and main["receipt"].get("grant")))
        plan = policy.get("goal_plan") or {}
        goal = policy.get("goal")
        condition = goal.get("preparation") if isinstance(goal, dict) else None
        if (self.session.get("public_goal_plan_version") == 3 and plan and isinstance(condition, dict)
                and condition.get("kind") == "joint_effect_values"):
            judged = main["receipt"] if main else None
            checked = bool(judged and main["verified"] and not judged.get("scope_conflict")
                           and judged.get("participation", "dispatch") == "dispatch")
            status = judged["status"] if checked else "unverified"
            if status == "supported" and not judged["source_outside"]:
                status = "same_source"
            result = judged["result"] if checked else {}
            self.mark("joint_goal_plan", status, goal=goal["definition"], root=plan["root_command"],
                      rank=plan["rank"], resumed=plan["previous"] is not None, action=event["action"],
                      prepares=result.get("prepares"), observed=result.get("preparation"),
                      next_action=result.get("next_action"), granted=bool(checked and judged.get("grant")))
        choices = policy.get("projected_choices") or ()
        if not main or len(choices) < 2 or not (policy.get("goal_plan") or {}).get("rank"):
            return
        r = main["receipt"]
        n = len(visible_alternatives(choices))
        if n < 2:
            return
        measured = main["verified"] and not r.get("scope_conflict")
        self.joint[self.last] = dict(scope=r["scope"], outcomes=n, branches=len(choices), rules=len({c["rule"] for c in choices}),
            next_action=r["result"].get("next_action"), consumer=None,
            qualified=bool(measured and r["source_outside"] and r["status"] == "supported"),
            status=r["status"] if measured else "unverified", group=r["group"], adopted=bool(r.get("grant")))

    def _experiments(self, experiment, probes, transfers, questions, decision):
        if experiment:
            parent = experiment.get("previous")
            if parent is not None and self.preparations.get(parent) not in ("effect_prepared", "effect_routed", "rebound_prepared"):
                raise ValueError("Experimental follow-up has no earlier confirmed preparation")
            if skipped := experiment.get("skipped_route"):
                if self.preparations.get(skipped["previous"]) not in ("effect_prepared", "effect_routed"):
                    raise ValueError("Skipped experiment has no confirmed predecessor")
                self.mark("pre_progress", "route_not_selected", source=skipped["previous"],
                          goal=skipped["definition"], proof=skipped["proof"])
            for row in experiment.get("route_rejections", ()):
                if row["previous"] is not None:
                    if self.preparations.get(row["previous"]) not in ("effect_prepared", "effect_routed"):
                        raise ValueError("Declined experiment has no confirmed predecessor")
                    self.mark("pre_progress", "route_rejected", source=row["previous"], goal=row["definition"],
                              reason=row["reason"], proof=row["proof"])
            outcome = experiment["outcome"] or "not_selected"
            if experiment["offered"] and (not experiment.get("skipped_route") or experiment["selected"] is not None):
                self.mark("pre_progress", outcome, source=parent, goal=experiment["selected"], offers=len(experiment["offered"]),
                          **{k: experiment[k] for k in ("route", "rebound_offers", "rebound", "rebound_questions", "deadline") if k in experiment})
            if experiment["selected"] is not None:
                self.preparations[self.last] = outcome
        for key, prefix in (("policy_conflict", ""), ("open_policy_contrast", "open_")):
            problems = probes.get(prefix + "problems", 0)
            adopted = probes.get("open_selected", False) == bool(prefix) and probes["selected"]
            offered = probes.get("open_offered", 0)
            if not prefix:
                offered = probes["offered"] - offered
            if problems or adopted:
                status = ("preparation_" + probes["preparation"] if adopted and probes.get("preparation") else
                          "revised" if adopted and probes.get("revised") else
                          "resolved" if adopted and probes.get("resolved") else
                          "unread" if adopted else "not_selected" if offered else "no_offer")
                self.mark(key, status, problems=problems, offered=offered, selected=adopted,
                          revised=bool(adopted and probes.get("revised")),
                          testable=None if prefix else probes["testable"])
        for proof in probes.get("same_answer", ()):
            self.mark("same_answer_conflict", "selected" if proof["selected"] else "not_selected", **proof)
        for source in probes["reread"]:
            self.mark("successor_review", "reread", source=source)
        for q, result in transfers.items():
            origin = result["transfer"]["basis"]
            self.mark("history_projection", questions[q][1], source=origin["cutoff"], question=q, proof=origin["proof"],
                      witnesses=result["transfer"]["sources"])
        for c in decision.get("question_contracts", ()):
            if (c.get("public_query") or {}).get("kind") == "ordered_control":
                self.mark("ordered_comparison", questions.get(c["question"], (None, "unverified"))[1],
                          question=c["question"], operation=c["reason"], trial=c["public_query"]["trial"])

    def report(self):
        waiting = dict(
            grant_comparison=[key for key, g in self.grants.items() if not g["withdrawn"] and not g["comparisons"]],
            grant_dispatch=[key for key, g in self.grants.items() if not g["withdrawn"] and g["comparisons"]
                            and not g["dispatches"]],
            visible_continuation=[ref for ref, p in self.joint.items() if p["qualified"] and not p["consumer"]],
            preparation_followup=sorted({ref for ref, status in self.preparations.items()
                                         if status in ("effect_prepared", "effect_routed", "rebound_prepared")}
                                         - {r["source"] for r in self.reads["pre_progress"]}),
            conflict_review=sorted({r["event"] for key in ("policy_conflict", "open_policy_contrast")
                                    for r in self.reads[key] if r.get("revised") or r["status"] == "revised"}
                                   - {r["source"] for r in self.reads["successor_review"]}))
        topics = {}
        contracts = dict(opportunity_service="action_comparison", grant_reuse="scoped_control_ranking", visible_continuation="public_goal_plan",
                         pre_progress="effect_preparation", policy_conflict="policy_conflict_refinement",
                         joint_goal_plan="public_goal_plan",
                         open_policy_contrast="policy_conflict_refinement",
                         same_answer_conflict="policy_conflict_refinement", successor_review="policy_conflict_refinement",
                         history_projection="history_projection", ordered_comparison="ordered_control",
                         definition_read="construction_use_audit", recursive_guard_read="guard_method_search",
                         search_order_read="guard_method_search")
        if self.session.get("distinction_cover_version"):
            contracts.update(revised_numeric_prediction="distinction_cover",
                             revised_numeric_experiment="distinction_cover")
        unresolved = dict(grant_reuse=waiting["grant_comparison"] + waiting["grant_dispatch"],
                          visible_continuation=waiting["visible_continuation"],
                          pre_progress=waiting["preparation_followup"], successor_review=waiting["conflict_review"])
        for key, contract in contracts.items():
            rows = self.reads[key]
            counts = dict(Counter(r["status"] for r in rows))
            version = self.session.get(contract + "_version")
            minimum = 3 if key in ("joint_goal_plan", "open_policy_contrast") else 1
            state = progress_state(counts, active=bool(version) and version >= minimum and not self.session.get("frozen"),
                                   waiting=unresolved.get(key), checked=bool(self.events))
            topics[key] = dict(events=len({r["event"] for r in rows}), counts=counts, readings=rows,
                               state=state, contract_version=version)
        return dict(version=2, through=self.last, checked_ordinary=len(self.events), awaiting=waiting,
                    scope="independently_checked_public_prefix", grants=self.grants, branching_plans=self.joint,
                    command_domains=self.opportunities.report(), evidence=topics)


def checked_cover_use(cover):
    """Bind the exact original clauses and private deletion witnesses of one consumed result."""
    from scripts.v14_public_validation import minimal_distinction_cover, semantic_digest

    requirements = cover["requirements"]
    clauses = [r["columns"] for r in requirements]
    sources = [r["source"] for r in requirements]
    if (not requirements or any(not c or any(type(i) is not int or i < 1 for i in c) for c in clauses)
            or semantic_digest(cover) != semantic_digest(minimal_distinction_cover(clauses, sources))):
        raise ValueError("A shared distinction use has no reproducible inclusion-minimal cover")
    return dict(proof=semantic_digest(cover), requirements=len(requirements),
                selected=cover["selected"], deletion=cover["deletion"])


def dispatch_statuses(readings):
    # Several matched branches may require the same physical port. Only
    # identical measured answers count as a single reading for that port.
    statuses = defaultdict(set)
    for query, status in readings:
        if query is not None:
            statuses[query].add(status)
    return {q: next(iter(values)) for q, values in statuses.items()
            if len(values) == 1 and values <= {"supported", "refuted"}}


def decoder_usage(choices, reads, adoptions):
    """Count distinct (prefix, operation, method) triples, never reading ports or calls."""
    if choices is None:
        return None, {}
    read, adopted = set(reads), set(adoptions)
    if not adopted <= read <= choices.keys():
        raise ValueError("A smaller decoder use lost its confirmed reader or selected operation")
    predecessors = {}
    ambiguous = unmeasured = 0
    for key, selected in choices.items():
        origins = selected["sources"]
        if not origins:
            unmeasured += 1
        elif len(origins) > 1:
            ambiguous += 1
        elif None not in origins:
            # Only a checked, earlier-frame key transfer supplies a source.
            # The same program on a later frame alone establishes no reuse.
            previous, = origins
            if (previous not in choices or previous[0] == key[0] or previous[2] != key[2]
                    or choices[previous]["choice"] != selected["choice"]):
                raise ValueError("Decoder transfer changed its source, method or dictionary choice")
            predecessors[key] = previous
    return dict(selected_operations=len(choices), read_operations=len(read), adopted_operations=len(adopted),
                verified_transfers=len(predecessors),
                read_again=sum(k in read and v in read for k, v in predecessors.items()),
                adopted_again=sum(k in adopted and v in adopted for k, v in predecessors.items()),
                ambiguous_origins=ambiguous, unmeasured_operations=unmeasured), predecessors


def _decoder_consumers(choices, rows):
    if choices is None:
        return None
    readers = defaultdict(list)
    for row in rows:
        choice = row.get("decoder_choice")
        if choice and choice["selected_smaller"]:
            key = (row["before"], row["operation"], row["method"])
            if key not in choices or choices[key]["choice"] != choice:
                raise ValueError("The decoder reader differs from its checked operation")
            readers[key].append(row)
    adopted = {k for k, ports in readers.items() if any(r["adopted"] for r in ports)}
    summary, predecessors = decoder_usage(choices, readers, adopted)
    for key, previous in predecessors.items():
        for row in readers.get(key, ()):
            row["decoder_previous"] = dict(before=previous[0], operation=previous[1], method=previous[2],
                                           read=previous in readers, adopted=previous in adopted)
    return summary


class DistinctionUses:
    """Join already independently reconstructed domain proofs with their actual readers."""

    def __init__(self, version):
        if type(version) is not int or version not in (0, 1):
            raise ValueError("Unknown shared distinction algorithm")
        self.version = version
        self.uses = defaultdict(list)
        self.histories = {}
        self.dispatches = {}

    def control(self, event, decision, controls):
        if not self.version:
            return
        choice = (decision.get("task_arbitration") or {}).get("choice") or {}
        question = choice.get("question")
        use = next((c.get("control_use") for c in decision.get("question_contracts", ())
                    if c["question"] == question), None)
        if not use and not choice.get("control_use"):
            return
        # Do not fall back to an old proof after a failed formal qualification.
        ref = event["event_id"]
        self.dispatches[ref] = {}
        item = controls.get(question)
        if not (use and item and item["verified"] and choice.get("control")):
            return
        r = item["receipt"]
        if not r["grant"] or r.get("scope_conflict") or r.get("participation", "dispatch") != "dispatch":
            return
        observed = dispatch_statuses((p["query"], p["status"]) for p in r["ports"])
        for port in use["ports"]:
            q = port["query"]
            if q in observed:
                self.dispatches[ref][port["kind"], q] = dict(question=question, grant=r["grant"]["id"],
                    port=observed[q], result=r["status"], outside=r["source_outside"])

    def binding(self, domain, row):
        use = self.dispatches.get(row["event"])
        if use is None:
            return dict(row, adoption_basis="original_proofs", scoped_dispatch=None)
        kind = "endpoint" if domain == "world" and row.get("consumer") != "numeric_guard" else "effect"
        dispatched = use.get((kind, row["question"]))
        return dict(row, adoption_basis="scoped_control", scoped_dispatch=dispatched, adopted=bool(dispatched))

    def numeric(self, readings):
        # Scope a prediction to its exact port. Evidence spread over many
        # predicates is still one derivation for this guarded expression.
        from scripts.v14_public_validation import semantic_digest
        for row in readings:
            if not self.version:
                raise ValueError("A numeric guard has no shared distinction contract")
            if row["status"] == "unread":
                continue
            key = semantic_digest([row["scope"], row["syntax"], row["anchor"], row["proof"]])
            for query, status in row["votes"].items():
                self.uses["world"].append(dict(
                    event=row["event"], before=row["before"], consumer="numeric_guard", question=query,
                    scope=row["scope"], guard=row["syntax"], path=row["path"], anchor=row["anchor"],
                    outside=row["outside"], status=status, adopted=query in row["action_inputs"],
                    proof=key, cover=row["proof"], requirements=row["requirements"],
                    selected=row["selected"], deletion=row["deletion"]))

    def endpoints(self, event, decision, ports):
        # Only keep measured ports, never all guards considered in the search.
        if not self.version or not ports:
            return
        by_key = defaultdict(list)
        for p in ports:
            by_key[p["instance"], p["bound_version"]].append(p)
        for trial in (decision.get("public_relation_task") or {}).get("transitions", ()):
            guard = trial.get("condition_proof")
            if not guard:
                continue
            queries = {q["query_ref"] for q in trial.get("query_refs", ())}
            for row in by_key[trial["key"], trial["version"]]:
                if row["ref"] not in queries:
                    continue
                self.uses["world"].append(dict(event=event["event_id"], before=event["before_ref"],
                    consumer=row["kind"], question=row["ref"], guard=guard["id"], transition=trial["key"],
                    version=trial["version"], status=row["status"], adopted=row["adopted"],
                    **checked_cover_use(guard["distinction"])))

    def history(self, event, decision, history_input, transfers, questions):
        if not self.version:
            return
        from tests.bench.v14_computation_process import digest
        choice = (decision.get("task_arbitration") or {}).get("choice") or {}
        # The current intervention cannot serve as its own earlier refinement.
        for q, transfer in transfers.items():
            basis = transfer["transfer"]["basis"]
            prior = self.histories.get(basis["cutoff"])
            if prior is None or prior["proof"] != basis["proof"]:
                raise ValueError("History projection has no earlier checked distinction in this prefix")
            if prior["cover"]["status"] != "covered":
                continue
            self.uses["cognition"].append(dict(event=event["event_id"], before=event["before_ref"],
                consumer="history_projection", source=basis["cutoff"], matrix=prior["matrix"],
                columns=basis["selected"], question=q, status=questions[q][1],
                selected_question=choice.get("question") == q, **checked_cover_use(prior["cover"])))
        columns = (history_input or {}).get("column_cover")
        if columns and columns["status"] == "complete":
            self.histories[event["event_id"]] = dict(proof=digest(columns), cover=columns["proof"],
                                                       matrix=history_input["matrix_sha256"])

    def report(self, accounting):
        uses = dict(self.uses)
        if self.version and accounting is not None:
            uses["computation"] = [dict(**{k: v for k, v in row.items() if k != "cover"},
                                        **checked_cover_use(row["cover"])) for row in accounting.distinction_uses]
        domains = {}
        for domain in ("world", "cognition", "computation"):
            rows = uses.get(domain, [])
            if domain != "cognition":
                rows = [self.binding(domain, row) for row in rows]
            state = ("not_recorded" if not self.version else
                     "not_measured" if domain == "computation" and accounting is None else
                     "read" if rows else "no_verified_use")
            domains[domain] = dict(state=state, interventions=len({r["event"] for r in rows}),
                                   derivations=len({r["proof"] for r in rows}), readings=rows)
            if domain == "computation":
                # Apply original or scoped dispatch qualification before counting adoption.
                choices = getattr(accounting, "decoder_choices", None) if self.version else None
                domains[domain]["smaller_decoder"] = _decoder_consumers(choices, rows)
        return dict(version=self.version, domains=domains, scope="verified_readers_only",
                    observed_in_all_domains=all(d["state"] == "read" for d in domains.values()))
