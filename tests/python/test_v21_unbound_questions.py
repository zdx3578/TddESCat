"""Only the lack of a bound public measurement can be certified here."""
from copy import deepcopy
import unittest

from scripts.v14_public_validation import checked_question_outcomes
from tests.bench.v14_numeric_process import checked_unbound_role


class UnboundQuestions(unittest.TestCase):
    def case(self, reason):
        source = "spatial" if reason.startswith("approach_") else "base"
        action = dict(id=6, x=13, y=43) if reason == "click_role_unproved" else dict(id=1)
        event = dict(action=action, before_ref="b", event_id="e", sequence=3)
        prior = dict(available_actions=[1, 6], frame=[[[0]*64 for _ in range(64)]])
        point = [2, 3] if source == "spatial" else [action["id"], action.get("x", -1), action.get("y", -1)]
        contract = dict(question="q", action=action, before_ref="b", queries=[], source=source,
                        subject=[reason, point], reason=reason, model=None)
        proposal = dict(action=action, reason=reason, question="q", subject=contract["subject"],
                        source=source, ready=True, control=False)
        decision = dict(task_arbitration=dict(candidates=[proposal]), question_contracts=[contract],
                        candidates=[dict(action=action, reason=reason, relation_reads=[], projected_sources=[])])
        if source == "spatial":
            decision["spatial_experiment"] = dict(id=1, reason=reason, reads=["a", "b"], role=[2, 5],
                                                  destination=point, frontier=point,
                                                  region_probe=dict(point=[2, 1], event="b", status="unresolved"))
        row = dict(question="q", source=source, event="e", before_ref="b", action=action, queries=[],
                   attempted=True, status="pending", reason="needs_observation")
        check = dict(question_settlement=dict(questions=[row]))
        return decision, check, event, prior

    def audit(self, args, refs=("a", "b")):
        return checked_question_outcomes(*args, {}, [], [], prediction=dict(event_reads=refs),
                                         receipt=lambda ref: (dict(sequence=1 if ref == "a" else 2), {}))

    def test_pending_is_distinct_from_support(self):
        for reason in ("click_role_unproved", "incomplete_effect_binding", "approach_untried_region_relation",
                       "competing_predictions", "unqualified_joint_effects", "incomplete_effect_binding,unqualified_joint_effects"):
            packet = self.case(reason)
            self.assertEqual(self.audit(packet), {"q": ("pending", "needs_observation")})
            damaged = deepcopy(packet)
            damaged[1]["question_settlement"]["questions"][0]["status"] = "resolved"
            with self.assertRaises(ValueError):
                self.audit(damaged)
            damaged = deepcopy(packet)
            damaged[0]["task_arbitration"]["candidates"][0]["control"] = True
            with self.assertRaises(ValueError):
                self.audit(damaged)
        packet = self.case("approach_untried_region_relation")
        with self.assertRaises(ValueError):
            self.audit(packet, ("b",))
        packet[0]["spatial_experiment"]["region_probe"]["point"] = [2, 6]
        with self.assertRaises(ValueError):
            self.audit(packet)
        self.assertFalse(self.audit(self.case("unknown_reason")))

    def test_recovery_is_unreadable_for_an_unbound_joint_part(self):
        claim = dict(kind="joint_support", claims=[dict(unbound=True, source_color=5)])
        q = dict(operand=["part", 1, ["role", 5]], expected=None, independent=False)
        result = dict(raw_value=None, raw_effect=None, observable=False, independent=False,
                      applicability="unknown", agreement="unresolved")
        self.assertEqual(checked_unbound_role(claim, q, result), "unresolved")
        for field, value in (("independent", True), ("applicability", "applicable"),
                             ("observable", True), ("raw_value", 5), ("raw_effect", False)):
            with self.assertRaises(ValueError):
                checked_unbound_role(claim, q, dict(result, **{field: value}))
        with self.assertRaises(ValueError):
            checked_unbound_role(claim, dict(q, operand=["part", 1, ["role", 1]]), result)

    def test_interacting_unresolved_candidates(self):
        for reason in ("competing_measurement_successors,incomplete_effect_binding,unresolved_condition",
                       "competing_measurement_successors,entry_colors_out_of_scope,"
                       "learned_condition_unknown,unresolved_condition"):
            case = self.case(reason)
            self.assertEqual(self.audit(case), {"q": ("pending", "needs_observation")})
            for field, value in (("ready", False), ("control", True), ("reason", "incomplete_effect_binding")):
                changed = deepcopy(case)
                changed[0]["task_arbitration"]["candidates"][0][field] = value
                with self.assertRaises(ValueError):
                    self.audit(changed)
            changed = deepcopy(case)
            changed[0]["candidates"].clear()
            with self.assertRaises(ValueError):
                self.audit(changed)
        for reason in ("entry_colors_out_of_scope", "unknown,unresolved_condition", "unresolved_condition,",
                       "published_joint_effects,unresolved_condition", "unresolved_condition,unresolved_condition"):
            self.assertFalse(self.audit(self.case(reason)))

    def test_unknown_competing_binding_only_verifies_a_pending_question(self):
        reason = "incomplete_effect_binding,learned_condition_unknown,unverified_competing_binding"
        case = self.case(reason)
        self.assertEqual(self.audit(case), {"q": ("pending", "needs_observation")})
        for invalid in (reason + ",unverified_competing_binding", "unverified_competing_binding,incomplete_effect_binding",
                        reason + ",unsupported", "published_joint_effects,unverified_competing_binding"):
            self.assertFalse(self.audit(self.case(invalid)))
        for key, value in (("status", "resolved"), ("reason", "declared_action_outputs_checked")):
            edited = deepcopy(case)
            edited[1]["question_settlement"]["questions"][0][key] = value
            with self.assertRaises(ValueError):
                self.audit(edited)
        case[0]["task_arbitration"]["candidates"][0]["control"] = True
        with self.assertRaises(ValueError):
            self.audit(case)

    def test_multiple_unbound_reasons_have_one_canonical_form(self):
        reasons = ["incomplete_effect_binding", "learned_condition_unknown"]
        self.assertEqual(self.audit(self.case(",".join(reasons))), {"q": ("pending", "needs_observation")})
        for wrong in (reasons[::-1], reasons * 2, reasons + ["unknown_reason"]):
            self.assertFalse(self.audit(self.case(",".join(wrong))))


class NumericQuestionReadings(unittest.TestCase):
    def test_scalar_vote_is_tied_to_earlier_reads_and_the_original_joint_question(self):
        from scripts.v21_question_readings import check_numeric_receipt, measured_base

        event = dict(event_id="after", before_ref="before")
        q = dict(definition_version="v", semantic_digest="d", context="c", qualification="q",
                 channel="count-a", phase=-1, window="final", before_ref="before", port=1, guard="proven",
                 holds=True, semantics="sufficient", value=0, reads=["before"], query_ref="id", definition="D")
        row = dict(q, event="after", independent=True, observable=True, observation_reason="observed",
                   applicability="applicable", raw_value=0, actual=0, raw_effect=True,
                   status="supported", agreement="supported")

        def verify(measured, scope=("claim-id",), reads=("before",)):
            check_numeric_receipt(q, q, measured, event, scope, set(reads))
            return measured_base(q, measured, 0)

        self.assertEqual(verify(row), "supported")
        for key, value in (("observable", False), ("actual", False), ("actual", 1), ("raw_value", 1),
                           ("agreement", "refuted"), ("raw_effect", False), ("event", "another"),
                           ("independent", False), ("channel", "count-b"), ("definition", "other")):
            with self.assertRaises(ValueError):
                verify(dict(row, **{key: value}))
        for override in (dict(scope=()), dict(reads=("after",))):
            with self.assertRaises(ValueError):
                verify(row, **override)
        opposite = dict(row, actual=1, raw_value=1, raw_effect=False, status="refuted", agreement="refuted")
        self.assertEqual(measured_base(q, opposite, 1), "refuted")

    def test_dependent_missing_count_has_no_vote(self):
        from scripts.v21_question_readings import check_numeric_receipt, checked_missing_count, joint_count_owners

        event = dict(event_id="after", before_ref="before")
        q = dict(definition_version="v", semantic_digest="d", context="c", qualification="q",
                 channel="count-a", phase=-1, window="final", before_ref="before", port=1, guard="proven",
                 holds=True, semantics="sufficient", value=0, reads=["before"], query_ref="id", definition="D",
                 source_slice=None, binding=None)
        row = dict(q, event="after", independent=False, observable=False, observation_reason="local_receipt_incomplete",
                   applicability="applicable", raw_value=None, actual=None, raw_effect=None, joint_status="unresolved",
                   status="unknown", agreement="unknown")
        scope = dict(family="count", source=dict(include_displays=False))
        other = dict(q, port=2, channel="other", query_ref="other")

        def verify(r=row, sibling=other, query=q, reads=("before",)):
            joint = joint_count_owners([query, sibling])
            return checked_missing_count(query, q, r, event, {"claim-id"}, set(reads), scope, joint)

        self.assertEqual(verify(), "unknown")
        self.assertEqual(verify(dict(row, independent=True), sibling=q), "unknown")
        self.assertEqual(verify(dict(row, independent=True), query=dict(q, source_slice=[], binding={})), "unknown")
        for change in (dict(independent=True), dict(independent=0), dict(status="supported"), dict(observable=True),
                       dict(joint_status="established"), dict(actual=0), dict(event="wrong")):
            with self.assertRaises(ValueError):
                verify(dict(row, **change))
        for change in (dict(port=1), dict(definition_version="other"), dict(context="other"), dict(semantic_digest="x")):
            with self.assertRaises(ValueError):
                verify(sibling=dict(other, **change))
        with self.assertRaises(ValueError):
            verify(reads=())
        with self.assertRaises(ValueError):
            check_numeric_receipt(q, q, row, event, {"claim-id"}, {"before"})

    def test_translated_components_leave_an_unexplained_pixel(self):
        from scripts.v21_question_readings import count_residual
        from tests.bench.v14_numeric_process import components

        prior = dict(frame=[[[2, 2, 0, 0, 0, 0, 7, 7, 7, 3, 3]]])
        response = dict(frame=[[[0, 0, 0, 2, 2, 0, 7, 7, 3, 3, 3]]])
        frames = {-1: components(prior["frame"][-1]), 0: components(response["frame"][-1])}
        event = dict(action=dict(id=3), before_ref="a", event_id="b")
        shift = dict(family="translation", before=[[0, 0, 2], [1, 0, 2]], after=[[3, 0, 2], [4, 0, 2]],
                     values=[3, 0], changed=[[0, 0], [1, 0], [3, 0], [4, 0]],
                     context=dict(unmatched_before=1, stationary=0))
        evidence = dict(action=event["action"], before_ref="a", event_ref="b", residual=[[8, 0]], complete=True,
                        effects=[shift], alternatives=[], live_meters=[], uncertain_meters=[], public_delta={})

        def check(**changes):
            return count_residual(dict(evidence, **changes), event, prior, response, frames.__getitem__)

        self.assertTrue(check())
        self.assertFalse(check(effects=[shift, shift]))
        self.assertFalse(check(effects=[]))
        self.assertFalse(check(residual=[[0, 0]]))
        for change in (dict(values=[2, 0]), dict(values=[3, False]), dict(changed=[]), dict(after=shift["before"]),
                       dict(context=dict(unmatched_before=1, stationary=1))):
            with self.assertRaises(ValueError):
                check(effects=[dict(shift, **change)])

    def test_anchored_residual_proves_only_non_observation(self):
        from scripts.v21_question_readings import count_residual, missing_count
        from tests.bench.v14_numeric_process import components

        prior = dict(frame=[[[2, 0, 0, 7, 7, 7, 3, 3]]])
        response = dict(frame=[[[0, 0, 0, 7, 7, 3, 3, 3]]])
        frames = {-1: components(prior["frame"][-1]), 0: components(response["frame"][-1])}
        event = dict(action=dict(id=3), before_ref="a", event_id="b")
        effect = dict(family="count", changed=[[0, 0]], values=[-1], context=dict(
            prototype=[[0, 0, 2]], domain=dict(exclusions=[], include_displays=False), before_count=1, after_count=0))
        evidence = dict(action=event["action"], before_ref="a", event_ref="b", residual=[[5, 0]], complete=True,
                        effects=[effect], alternatives=[], live_meters=[], uncertain_meters=[], public_delta={})

        def proof(**overrides):
            return count_residual(dict(evidence, **overrides), event, prior, response, frames.__getitem__)

        self.assertTrue(proof())
        for change in (dict(residual=[]), dict(residual=[[6, 0]]), dict(residual=[[0, 0]]), dict(effects=[])):
            self.assertFalse(proof(**change))
        with self.assertRaises(ValueError):
            proof(effects=[dict(effect, values=[1])])
        scope = dict(family="count", source=dict(include_displays=False))
        q = dict(guard="proven", holds=True, semantics="total")
        r = dict(observation_reason="local_receipt_incomplete", observable=False, joint_status="unresolved",
                 status="unknown", agreement="unknown", applicability="applicable", actual=None,
                 raw_value=None, raw_effect=None)
        self.assertTrue(missing_count(q, r, scope))
        self.assertTrue(missing_count(dict(q, guard="disproven", holds=False), dict(r, applicability="inapplicable"), scope))
        self.assertFalse(missing_count(q, r, dict(scope, source=dict(include_displays=True))))
        for change in (dict(status="supported"), dict(joint_status="established"), dict(raw_effect=False), dict(actual=0)):
            with self.assertRaises(ValueError):
                missing_count(q, dict(r, **change), scope)


class PendingConcreteEffects(unittest.TestCase):
    def paired(self, obligation):
        from scripts.v14_public_validation import semantic_digest

        key, args, prediction = self.data()
        decision, check = args[:2]
        task = decision["public_relation_task"]
        task["obligation"] = obligation
        contract = deepcopy(decision["question_contracts"][0])
        subject = contract["subject"]
        subject[4] = obligation
        fields = [["producers", obligation["producers"]]]
        other = semantic_digest(["relation", [*subject[:4], fields, None, None]])
        contract["question"] = other
        decision["question_contracts"].append(contract)
        arb = decision["task_arbitration"]
        arb["candidates"].append(arb["candidates"][0] | dict(question=other, subject=subject))
        arb["served"].append(other)
        rows = check["question_settlement"]["questions"]
        rows.append(rows[0] | dict(question=other))
        prediction["predicted_values"]["question-" + other] = deepcopy(contract)
        return key, other, args, prediction

    def test_competing_roles_and_plain_observation_keep_independent_keys(self):
        key, other, args, prediction = self.paired(dict(comparison="distinguish_moving_roles", producers=["a"*64]))
        self.assertNotEqual(key, other)
        status = ("pending", "requires_further_evidence")
        self.assertEqual(checked_question_outcomes(*args, prediction=prediction), {key: status, other: status})
        args[0]["task_arbitration"]["served"].remove(other)
        with self.assertRaises(ValueError):
            checked_question_outcomes(*args, prediction=prediction)

    def test_comparison_cannot_import_a_producer_or_another_obligation(self):
        for change in (dict(comparison="unverified"), dict(producers=[]),
                       dict(producers=["b"*64]), dict(context="unverified")):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "own tested producers"):
                _, _, args, prediction = self.paired(
                    dict(comparison="distinguish_moving_roles", producers=["a"*64]) | change)
                checked_question_outcomes(*args, prediction=prediction)

    def data(self, selected=True):
        from scripts.v14_public_validation import semantic_digest

        reason = "test_concrete_effect"
        subject = [reason, [1, -1, -1], [], ["a"*64], None]
        key = semantic_digest(["relation", [*subject[:4], [], None, None]])
        action = dict(id=1)
        offer = dict(question=key, subject=subject, reason=reason, action=action, source="relation")
        contract = dict(offer, before_ref="b", queries=["q"] if selected else [], model=None)
        transition = dict(key="parent", version="v", query_refs=[dict(query_ref="q")])
        task = dict(intent=reason if selected else "probe_blocked_query", action=action, transitions=[transition],
                    contracts=[dict(producer="a"*64)] if selected else [])
        decision = dict(question_contracts=[contract], adopted_proofs=[], public_relation_task=task,
                        task_arbitration=dict(candidates=[dict(offer, ready=True, control=False)], served=[key]))
        row = dict(event="e", source="relation", before_ref="b", question=key, action=action,
                   queries=contract["queries"], attempted=True, status="pending",
                   reason="requires_further_evidence" if selected else "needs_observation")
        prediction = dict(predicted_values={"question-"+key: deepcopy(contract)})
        args = [decision, dict(question_settlement=dict(questions=[row])),
                dict(event_id="e", action=action, before_ref="b"), dict(available_actions=[1]), {},
                [dict(query="q", key="parent", version="v")], []]
        return key, args, prediction

    def test_a_shared_action_cannot_claim_another_producers_ports(self):
        for selected in (True, False):
            key, args, prediction = self.data(selected)
            self.assertEqual(checked_question_outcomes(*args, prediction=prediction),
                             {key: ("pending", "requires_further_evidence" if selected else "needs_observation")})
            args[5].clear()
            self.assertEqual(bool(checked_question_outcomes(*args, prediction=prediction)), not selected)
            if not selected:
                args[0]["adopted_proofs"] = [dict(question=key)]
                self.assertEqual(checked_question_outcomes(*args, prediction=prediction), {})

    def test_requires_prior_contract_original_transition_and_pending_status(self):
        for path, val in (
                ([0, "task_arbitration", "candidates", 0, "control"], True),
                ([0, "task_arbitration", "served"], []),
                ([0, "public_relation_task", "transitions", 0, "query_refs"], []),
                ([1, "question_settlement", "questions", 0, "status"], "resolved"),
                ([5, 0, "version"], "other")):
            with self.subTest(path=path):
                key, args, prediction = self.data()
                obj = args
                for k in path[:-1]:
                    obj = obj[k]
                obj[path[-1]] = val
                with self.assertRaises(ValueError):
                    checked_question_outcomes(*args, prediction=prediction)
        key, args, prediction = self.data()
        prediction["predicted_values"].clear()
        with self.assertRaises(ValueError):
            checked_question_outcomes(*args, prediction=prediction)


class PendingObservedRelation(unittest.TestCase):
    def fixture(self):
        from scripts.v14_public_validation import semantic_digest
        from tests.bench.v14_computation_process import response_context

        reason = "establish_observed_relation"
        raw = dict(game_id="sample", state="NOT_FINISHED", levels_completed=0, frame=[[[1]]], available_actions=[1])
        context = response_context(raw)
        action = dict(id=1)
        history = [[6, 2, 3]]
        route = [context, deepcopy(history), [1, -1, -1]]
        subject = [reason, [1, -1, -1], [], ["a"*64], dict(prior="old", route=route)]
        key = semantic_digest(["relation", [*subject[:4], [], None, None]])
        offer = dict(question=key, subject=subject, reason=reason, action=action, source="relation")
        contract = dict(offer, before_ref="b", queries=[], model=None)
        decision = dict(question_contracts=[contract], adopted_proofs=[], coverage_predecessor_version=1,
                        context_coverage=dict(context=context, history=dict(value=history)),
                        public_relation_task=dict(intent="test_endpoint_transform", action=action),
                        task_arbitration=dict(candidates=[dict(offer, ready=True, control=False)], served=[key]))
        prediction = dict(event_reads=["old", "original", "b"], predicted_values={"question-"+key: contract})
        row = dict(event="e", source="relation", before_ref="b", question=key, action=action,
                   queries=contract["queries"], attempted=True, status="pending", reason="needs_observation")
        feedback = dict(event="old", before="original", context=context, producer=dict(key="a"*64))
        events = {"original": (dict(event_id="original", sequence=1), deepcopy(raw)),
                  "old": (dict(event_id="old", sequence=2, action=deepcopy(action), before_ref="original"), deepcopy(raw))}
        args = [decision, dict(question_settlement=dict(questions=[row])),
                dict(event_id="e", action=action, before_ref="b", sequence=5), raw, {}, [dict(query="endpoint")], []]
        opts = dict(prediction=prediction, receipt=events.__getitem__,
                    check_at={"old": dict(public_relation_feedback=feedback)}.__getitem__)
        return key, args, opts, events, feedback, route

    def test_only_pending_can_be_certified(self):
        key, args, opts, *_ = self.fixture()
        self.assertEqual(checked_question_outcomes(*args, **opts), {key: ("pending", "needs_observation")})
        self.assertEqual(checked_question_outcomes(*args, prediction=opts["prediction"]), {})
        for field, value in (("status", "resolved"), ("reason", "requires_further_evidence")):
            _, args, opts, *_ = self.fixture()
            args[1]["question_settlement"]["questions"][0][field] = value
            with self.assertRaises(ValueError):
                checked_question_outcomes(*args, **opts)

    def test_replay_requires_same_event_context_producer_and_route(self):
        for field in ("reads", "state", "future", "action", "context", "producer", "route", "coverage", "event"):
            with self.subTest(field=field):
                key, args, opts, events, feedback, route = self.fixture()
                target, name, value = {
                    "reads": (opts["prediction"], "event_reads", ["old", "b"]),
                    "state": (events["old"][1], "state", "GAME_OVER"),
                    "future": (events["old"][0], "sequence", 6),
                    "action": (events["old"][0], "action", dict(id=2)),
                    "context": (events["original"][1], "levels_completed", 1),
                    "producer": (feedback["producer"], "key", "b"*64),
                    "route": (route, 1, [[6, 2, 4]]),
                    "coverage": (args[0]["context_coverage"], "context", "c"*64),
                    "event": (feedback, "event", "other"),
                }[field]
                target[name] = value
                with self.assertRaises(ValueError):
                    checked_question_outcomes(*args, **opts)

    def test_foreign_measurements_never_qualify(self):
        for kind in ("adoption", "binding", "selected"):
            key, args, opts, *_ = self.fixture()
            if kind == "adoption":
                args[0]["adopted_proofs"].append(dict(question=key))
            elif kind == "binding":
                args[0]["question_contracts"][0]["queries"].append("endpoint")
            else:
                args[0]["public_relation_task"]["intent"] = "establish_observed_relation"
            self.assertEqual(checked_question_outcomes(*args, **opts), {})

    def test_selected_observation_recovers_each_endpoint_but_no_control_credit(self):
        for defect in ("", "version", "contract", "producer", "reads", "source", "status", "absent"):
            with self.subTest(defect=defect):
                key, args, opts, *_ = self.fixture()
                d, c = args[:2]
                contract = d["question_contracts"][0]
                row = c["question_settlement"]["questions"][0]
                contract["queries"].append("endpoint")
                row["reason"] = "requires_further_evidence"
                port = dict(query_ref="endpoint", before_ref="b", window="final", phase=-1, context="s")
                task = d["public_relation_task"]
                task.update(intent=contract["reason"], obligation=contract["subject"][4],
                            contracts=[dict(producer="a"*64)], reads=["old", "original"],
                            transitions=[dict(key="test", version="v", query_refs=[port])])
                args[5][0].update(key="test", version="v", window="final", phase=-1, context="s")
                if defect == "absent":
                    args[5].clear()
                    self.assertEqual(checked_question_outcomes(*args, **opts), {})
                elif defect:
                    obj, name, value = {
                        "version": (args[5][0], "version", "other"),
                        "contract": (port, "query_ref", "other"),
                        "producer": (task, "contracts", []),
                        "source": (port, "before_ref", "other"),
                        "reads": (task, "reads", ["absent"]),
                        "status": (row, "status", "resolved"),
                    }[defect]
                    obj[name] = value
                    with self.assertRaises(ValueError):
                        checked_question_outcomes(*args, **opts)
                else:
                    self.assertEqual(checked_question_outcomes(*args, **opts),
                                     {key: ("pending", "requires_further_evidence")})
