import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts import v14_public_validation as validation
from scripts.v14_effect_control_evidence import EffectControlEvidence
from tests.bench import v14_public_acceptance as acceptance
from tests.bench.v14_acceptance_verdicts import campaign_core, campaign_gate, dimensions
from tests.bench.v14_program_process import Evidence, REQUIRED, public_context


class ActionObjectInterpretationTests(unittest.TestCase):
    def test_ordinary_interpretation_requires_current_version_and_readable_receipt(self):
        model = dict(kind="scene_invariant", version="same-model")
        phase = dict(context="scene", scope="ordered-support", issued_at="previous", issued_sequence=3, models=[model])
        units = {"source": dict(latest="current-version", phase_interpretation=phase,
                                observation=dict(source=dict(before="original-before"),
                                                 initial=dict(unit="original-unit")))}
        action = {"id": 2}
        query = dict(kind="phase_response_contrast", context="scene", scope="ordered-support",
                     before_ref="previous", action=action, sources=[dict(event="source", before="original-before")],
                     alternatives=[dict(model, expected=["00","06","00"])])
        read = validation.action_object_phase_read(units, query)
        contract = dict(question="question", public_query=query, action_object_read=read)
        decision = dict(question_contracts=[contract], task_arbitration=dict(
            phase_companion=dict(question="question",action=action,action_object_read=read)))
        event = dict(event_id="actual", before_ref="previous", action=action, response_blob="actual-response", sequence=4)
        observed = dict(event="actual", before_ref="previous", action=action, response_blob="actual-response",
                        values=["00","06","00"])
        check = dict(question_settlement=dict(questions=[dict(question="question", observed=observed)]))
        prediction = dict(event_reads=["previous","source","original-before"])
        verified = {"question":("resolved", "phase_predictions_distinguished")}
        use, = validation.checked_action_object_reads(check, decision, prediction, event, verified, units)
        self.assertEqual((use["source"],use["version"],use["result"]), ("source","current-version","supported"))

        observed["values"][1] = None
        self.assertEqual(validation.checked_action_object_reads(check, decision, prediction, event, verified, units), [])
        units["source"]["latest"] = "superseded-version"
        with self.assertRaisesRegex(ValueError, "changed its current action"):
            validation.checked_action_object_reads(check, decision, prediction, event, verified, units)

    def test_ordinary_reads_keep_the_version_of_their_scope(self):
        model = dict(kind="scene_invariant", version="same-model")
        phases = {("scene", scope): dict(context="scene", scope=scope, issued_at="previous",
                                       issued_sequence=3, models=[model], version=scope)
                  for scope in ("first", "second")}
        units = {"source": dict(latest="history-only-revision", phase_interpretations=phases,
                                observation=dict(source=dict(before="original-before"),
                                                 initial=dict(unit="original-unit")))}
        query = dict(context="scene", scope="first", before_ref="previous", action={"id": 2},
                     sources=[dict(event="source", before="original-before")],
                     alternatives=[dict(model, expected=["unchanged"])])
        self.assertEqual(validation.action_object_phase_read(units, query)["version"], "first")
        del phases["scene", "first"]
        self.assertIsNone(validation.action_object_phase_read(units, query))
        self.assertEqual(validation.action_object_phase_read(units, dict(query, scope="second"))["version"], "second")

    def test_original_game_audit_accepts_the_published_interpretation_contracts(self):
        with TemporaryDirectory() as directory:
            public = Path(directory)
            (public / "events").mkdir()
            (public / "events/e-test-c000000001.json").touch()
            (public / "learning").mkdir()
            session = public / "learning/session.json"
            with (patch.object(validation, "tracks_source_semantics", return_value=False),
                  patch.object(validation, "tracks_cognitive_closure", return_value=True),
                  patch.object(validation, "read_public_file", side_effect=FileNotFoundError("original cognitive head"))):
                for version in (0, 1, 2, 3, 4, 5):
                    with self.subTest(version=version), self.assertRaisesRegex(FileNotFoundError, "original cognitive head"):
                        session.write_text(json.dumps(dict(frozen=False, action_object_contract_version=version)))
                        validation.audit_game(public, "test")
                session.write_text(json.dumps(dict(frozen=False, action_object_contract_version=6)))
                with self.assertRaisesRegex(ValueError, "signed change ledgers"):
                    validation.audit_game(public, "test")
                session.write_text(json.dumps(dict(frozen=False, action_object_contract_version=6,
                                                   cognitive_closure_version=28)))
                with self.assertRaisesRegex(FileNotFoundError, "original cognitive head"):
                    validation.audit_game(public, "test")
                for version in (True, 7):
                    with self.subTest(version=version), self.assertRaisesRegex(ValueError, "Unsupported action–object"):
                        session.write_text(json.dumps(dict(frozen=False, action_object_contract_version=version)))
                        validation.audit_game(public, "test")


class ProjectedEffectQualificationTests(unittest.TestCase):
    def setUp(self):
        self.action = {"id": 6, "x": 2, "y": 3}
        self.dep = dict(definition="typed-output", scope="exact-input")
        self.grant = dict(event="independent", query="original-query", sequence=5, group="independent")
        self.scope = ("effect", "bound-effect")
        self.proof = dict(port=1, channel="translation-1", definition=self.scope[0], qualification=self.scope[1],
                          definition_version="projected-version", semantic_digest="same-semantics",
                          output_reads=[self.dep], control_validation=self.grant)
        self.source = dict(self.proof, action=self.action, value=[0, -2], semantics="sufficient",
                           holds=True, query_ref=self.grant["query"], definition_version="source-version")
        self.step = {"before": 2, "action": [6, 2, 3], "expected": {"translation-1": [0, -2]},
                     "mechanism": "projected-version", "control_proofs": [self.proof]}
        self.event = {"sequence": 8, "action": self.action, "command_ref": "c000000008"}
        self.ledger = {self.scope: dict(status="supported", control_validation=self.grant)}
        self.prediction = {"event_reads": [self.grant["event"]]}

    def decision_at(self, source):
        self.assertEqual(source, self.grant["event"])
        return {"effect_declarations": [self.source]}

    def check(self, step, *, adopted=(), receipt_checker=None):
        validation.checked_projected_effect_steps([step], self.prediction, self.event, self.ledger,
                                                  self.decision_at, include_head=True, adopted=adopted,
                                                  receipt_checker=receipt_checker)

    def test_projected_effect_requires_source_at_original_binding(self):
        self.check(self.step, adopted=[self.proof])
        substitutions = (
            ("action", [6, 2, 4]),
            ("expected", {"translation-1": [0, -1]}),
            ("mechanism", "another-version"),
            ("control_proofs", [dict(self.proof, output_reads=[dict(self.dep, scope="other")])]),
        )
        for key, value in substitutions:
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "original bound effect"):
                self.check(dict(self.step, **{key: value}))
        with self.assertRaisesRegex(ValueError, "omitted a selected qualified effect"):
            self.check(dict(self.step, control_proofs=[]), adopted=[self.proof])
        self.prediction["event_reads"].clear()
        with self.assertRaisesRegex(ValueError, "earlier scoped confirmation"):
            self.check(self.step)

    def test_witness_cannot_turn_one_port_of_a_published_joint_into_a_successor(self):
        self.source["expression"] = {"joint_output": {"widths": [1, 1]}}
        self.prediction["event_reads"].append("origin")
        witness = dict(source="independent", sources=[dict(before="origin", event="independent")], after="frame")
        with self.assertRaisesRegex(ValueError, "complete qualified reads"):
            self.check(dict(self.step, receipt_successor=witness), receipt_checker=lambda *_: None)

    def test_goal_suffix_keeps_exact_qualified_steps_and_honors_later_refutation(self):
        original = [dict(self.step, before=1), self.step]
        decision = {"policy": dict(operation="revalidate_goal_suffix", parent_command="c000000007",
                                   projected_state=2, projected_steps_sha256=validation.semantic_digest([self.step]))}

        def check():
            return validation.checked_projected_effect_controls(
                Path("."), decision, self.prediction, self.event, self.ledger, self.decision_at, include_head=True)

        def artifact(steps):
            return validation.json.dumps({"steps": steps}).encode(), {}

        with patch.object(validation, "read_public_file", return_value=artifact(original)):
            check()
            self.ledger[self.dep["definition"], self.dep["scope"]] = dict(sequence=7)
            with self.assertRaisesRegex(ValueError, "refuted effect binding"):
                check()
        shortened = deepcopy(original)
        del shortened[-1]["control_proofs"]
        with patch.object(validation, "read_public_file", return_value=artifact(shortened)):
            with self.assertRaisesRegex(ValueError, "frozen continuation"):
                check()


class ReceiptSuccessorTests(unittest.TestCase):
    def setUp(self):
        from tests.bench.v14_computation_process import frame_identity

        self.action = {"id": 6, "x": 1, "y": 0}
        self.before = [[0, 2]]
        self.after = [[0, 3]]
        self.packets = {}
        self.add("reset", 1, None, {"id": 0}, self.before)
        self.add("before", 2, "reset", {"id": 2}, self.before)
        self.add("support", 3, "before", self.action, self.after)
        self.add("other", 4, "reset", {"id": 3}, self.before)
        self.add("different-history", 5, "other", self.action, [[1, 3]])
        self.context = validation.response_context(self.packets["before"][1])
        self.visits = {self.context: ["support", "different-history"]}
        self.witness = dict(source="support", sources=[dict(before="before", event="support")],
                            history=[2], cutoff=4, context=self.context, game="public", level=0, action=self.action,
                            before=frame_identity(self.before)[1], after=frame_identity(self.after)[1],
                            actions=[1, 6], next_actions=[1, 6])

    def add(self, ref, sequence, before, action, frame, legal=(1, 6)):
        self.packets[ref] = (dict(event_id=ref, sequence=sequence, before_ref=before, action=action),
                             dict(game_id="public", guid="original-session", levels_completed=0, state="NOT_FINISHED",
                                  frame=[frame], available_actions=list(legal), win_levels=1))

    def check(self, witness=None, *, live_before=None):
        return validation.checked_receipt_successor(
            self.witness if witness is None else witness, self.action, dict(sequence=10, before_ref=live_before),
            self.packets.__getitem__, self.visits, live=live_before is not None)

    def test_exact_successor_is_confirmed_for_its_complete_command_and_history(self):
        self.assertEqual(self.check(), (self.before, self.after))
        self.assertEqual(self.check(live_before="before"), (self.before, self.after))
        with self.assertRaisesRegex(ValueError, "actual dispatch input"):
            self.check(live_before="other")
        with self.assertRaisesRegex(ValueError, "original public scope"):
            self.check(dict(self.witness, action=dict(self.action, x=0)))
        with self.assertRaisesRegex(ValueError, "omitted its comparable original evidence"):
            self.check(dict(self.witness, sources=[]))

    def test_later_comparable_receipt_can_withdraw_either_successor_component(self):
        self.add("another-before", 6, "reset", {"id": 2}, self.before)
        self.visits[self.context].append("next-receipt")
        for frame, actions in (([[1, 3]], (1, 6)), (self.after, (1,))):
            with self.subTest(frame=frame, actions=actions):
                self.add("next-receipt", 7, "another-before", self.action, frame, legal=actions)
                with self.assertRaisesRegex(ValueError, "Comparable public receipts disagree"):
                    self.check()
        self.add("next-receipt", 7, "another-before", self.action, self.after)
        self.assertEqual(self.check(), (self.before, self.after))
        with self.assertRaisesRegex(ValueError, "omitted its comparable original evidence"):
            self.check(dict(self.witness, cutoff=8))

    def test_receipt_goal_checks_adoption_and_the_observed_successor(self):
        from tests.bench.v14_computation_process import action_key

        dispatch = dict(sequence=10, before_ref="before", command_ref="c000000010", action=self.action)
        held = dict(event="support", query="source-query", sequence=3, group="independent")
        proof = dict(port=1, channel="pigment", definition="effect", qualification="qualified",
                     definition_version="mechanism", semantic_digest="semantics", output_reads=[], control_validation=held)
        source = dict(proof, action=self.action, query_ref="source-query", semantics="sufficient", holds=True, value=3)
        step = dict(before=1, after=2, action=action_key(self.action), expected={"pigment": 3},
                    control_proofs=[proof], receipt_successor=self.witness)
        projection = dict(contract="full", status="witnessed_receipt", receipt_successor=self.witness,
                          mechanism="mechanism", receipt_control_proofs=[proof], history=[2],
                          version=validation.semantic_digest(["full", self.witness]),
                          base_sha256=self.witness["after"], projected_sha256=self.witness["after"],
                          base_writes=[[1, 0, 2, 3]], projected_writes=[[1, 0, 2, 3]],
                          coverage=dict(frame_complete=True, action_complete=True))
        marker = dict(root_command=dispatch["command_ref"], state=1, contract="full", version=projection["version"])
        policy = dict(operation="freeze_observed_goal_policy", projected_state=1, receipt_goal=marker,
                      projected_steps_sha256=validation.semantic_digest([step]), steps=[step])
        choice = dict(source="base", reason="observed_goal_policy", control=True, receipt_goal=marker, action=self.action)
        adopted = dict(proof, kind="effect", consumer="base")
        decision = dict(projection=projection, policy=policy, task_arbitration=dict(choice=choice),
                        effect_declarations=[source], adopted_proofs=[adopted])
        prior = self.packets["before"][1]
        actual = self.packets["support"][1]
        settled = dict(policy=dict(receipt_goal=marker, feedback="achieved"),
                       projection=dict(contract="full", version=projection["version"], matching=True))
        ledger = {("effect", "qualified"): dict(status="supported", control_validation=held)}

        def checker(witness, action, *, live=False):
            return validation.checked_receipt_successor(
                witness, action, dispatch, self.packets.__getitem__, self.visits, live=live)

        def check(chosen=decision, outcome=actual, receipt=settled):
            validation.checked_projected_effect_controls(
                Path("."), chosen, dict(event_reads=["before", "support"]), dispatch, ledger,
                lambda _: dict(effect_declarations=[source]), include_head=True, receipt_checker=checker,
                receipt_goal_outcome=(prior, outcome, receipt))

        check()
        with self.assertRaisesRegex(ValueError, "adopt every necessary port"):
            check(dict(decision, adopted_proofs=[]))
        with self.assertRaisesRegex(ValueError, "complete policy transition"):
            check(dict(decision, task_arbitration=dict(choice=dict(choice, receipt_goal=None))))
        counterexample = dict(actual, available_actions=[6])
        with self.assertRaisesRegex(ValueError, "settlement differs"):
            check(outcome=counterexample)
        check(outcome=counterexample, receipt=dict(settled, projection=dict(settled["projection"], matching=False)))


class EffectControlEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.evidence = EffectControlEvidence()
        self.evidence.start_session("reset")
        self.feedback = {}
        self.groups = {}
        self.read_training = []
        self.previous = "reset"
        self.sequence = 0

    def step(self, ref, *, read_ports=(), support=(), adopt=(), independent=True, experiment=False,
             refutations=(), pending=False, width=2, confirmed_scope=()):
        self.sequence += 1
        declarations = []
        proofs = []
        action = {"id": 1}
        compiled = dict(joint_output=dict(version=3, definitions=["typed1", "typed2"])) if width == 2 else {}
        for port in read_ports:
            ancestor = dict(definition="parent", evidence="parent-proof", question="parent-fit")
            q = dict(port=port, definition=f"d{port}", definition_version="joint-version" if width == 2 else "single-version",
                     qualification=f"s{port}", query_ref=f"{ref}-q{port}", value=port,
                     expression=compiled, guard="proven", holds=True, semantics="sufficient",
                     action=action, before_ref=self.previous, predicate="applicable-predicate", context="scene",
                     qualification_origin=dict(question=f"fit{port}", evidence=f"proof{port}", read_count=2,
                                               ancestor_evidence=[ancestor]),
                     reads=["reset", "formation"], output_reads=[dict(definition=f"typed{port}", scope=f"input{port}")])
            if width == 2:
                q["joint_prediction"] = dict(row=[1, 2])
            declarations.append(q)
            key = (q["definition"], q["qualification"])
            if port in adopt:
                proofs.append(dict(kind="effect", query_ref=q["query_ref"], consumer="base", question="apply",
                                   control_validation=self.feedback[key]["control_validation"]))
            if port in support:
                grant = dict(event=ref, query=q["query_ref"], sequence=self.sequence, group=self.groups.get(ref, ref),
                             parent_distinctions=["parent"])
                self.feedback[key] = dict(status="supported", joint=True, control_validation=grant)
        event = dict(event_id=ref, before_ref=self.previous, action=action, response_blob=f"blob-{ref}")
        self.previous = ref
        contracts = [dict(question="validate", queries=[q["query_ref"] for q in declarations])] if experiment else []
        verified = {"validate": ("resolved", "effect_control_validated")} if experiment else {}
        decision = dict(effect_declarations=declarations, adopted_proofs=proofs, question_contracts=contracts,
                        task_arbitration=dict(choice=dict(question="selected", source="base")))
        confirmed = [p["query_ref"] for p in proofs] + list(confirmed_scope)
        closed = dict(independent=independent, verdict="O" if pending else "L",
                      confirmed_control=confirmed if independent else [])

        def training_proof(*identity):
            self.assertIn(identity, self.read_training)
            return dict(samples=[dict(before="reset", event="formation")])

        self.evidence.observe(event, decision, closed, verified, self.feedback, self.groups, refutations,
                              training_proof, lambda *identity: self.read_training.append(identity))

    def test_ordinary_receipt_can_start_the_complete_adoption_and_refutation_chain(self):
        self.step("formation")
        self.step("partial-one", read_ports=[1], support=[1])
        self.step("partial-two", read_ports=[2], support=[2])
        self.step("pending", read_ports=[1, 2], support=[1, 2], pending=True)
        self.groups["same-training-group"] = "formation"
        self.step("same-training-group", read_ports=[1, 2], support=[1, 2])
        self.assertEqual(self.evidence.result(())["validations"], [])

        self.step("first-qualified", read_ports=[1, 2], support=[1, 2])
        self.step("renewed", read_ports=[1, 2], support=[1, 2])
        self.step("pending-adoption", read_ports=[1, 2], adopt=[1, 2], pending=True)
        self.step("actual-adoption", read_ports=[1, 2], adopt=[1, 2], confirmed_scope=("public-goal-scope",))
        self.feedback["typed1", "input1"] = dict(status="refuted", event="counterexample", sequence=self.sequence + 1)
        impact = dict(id="withdrawn-basis", event="counterexample", source_event="actual-adoption",
                      query="actual-adoption-q1", status="recheck", survivor=None)
        self.step("counterexample", read_ports=[1], refutations=[impact])
        self.step("next")
        next_choice = dict(impact="withdrawn-basis", event="next", changed_action=True)
        row, = self.evidence.result([next_choice])["validations"]
        self.assertEqual(row["event"], "first-qualified")
        self.assertIsNone(row["question"])
        self.assertEqual(row["selected_question"], "selected")
        self.assertEqual(row["first_adoption"]["event"], "actual-adoption")
        self.assertEqual({q["validation"]["event"] for q in row["first_adoption"]["queries"]}, {"renewed"})
        self.assertEqual(row["adoption_count"], 1)
        self.assertEqual(row["qualification_ended"], "counterexample")
        self.assertEqual(row["counterexamples"][0]["next_choice"], next_choice)

    def test_ordinary_receipt_cannot_treat_a_missing_joint_port_as_a_single_effect(self):
        self.step("formation")
        self.step("incomplete-joint", read_ports=[1], support=[1])
        self.assertEqual(self.evidence.result(())["validations"], [])
        self.step("single", read_ports=[1], support=[1], width=1)
        self.step("single-use", read_ports=[1], adopt=[1], width=1)
        row, = self.evidence.result(())["validations"]
        self.assertEqual(row["event"], "single")
        self.assertEqual(row["first_adoption"]["event"], "single-use")

    def test_same_session_verification_through_refresh_adoption_and_next_choice(self):
        self.step("formation")
        self.step("grant", read_ports=[1, 2], support=[1, 2], experiment=True)
        self.step("refresh", read_ports=[1, 2], support=[1, 2])
        self.step("incomplete", read_ports=[1, 2], adopt=[1])
        self.step("unverified", read_ports=[1, 2], adopt=[1, 2], independent=False)
        self.step("use", read_ports=[1, 2], adopt=[1, 2])
        self.feedback["typed1", "input1"] = dict(status="refuted", event="contrary", sequence=self.sequence + 1)
        impact = dict(id="impact", event="contrary", source_event="use", query="use-q1",
                      status="preserved", survivor={"basis": {"queries": ["alternative1", "alternative2"]}})
        self.step("contrary", read_ports=[1], refutations=[impact])
        self.step("next")
        next_choice = dict(impact="impact", event="next", changed_action=False, basis_verified=True)
        report = self.evidence.result([next_choice])
        row, = report["validations"]
        self.assertEqual(row["event"], "grant")
        self.assertTrue(all(q["training_in_session"] for q in row["ports"]))
        self.assertEqual(row["adoption_count"], 1)
        self.assertEqual(row["first_adoption"]["event"], "use")
        self.assertEqual({q["validation"]["event"] for q in row["first_adoption"]["queries"]}, {"refresh"})
        self.assertEqual(row["qualification_ended"], "contrary")
        self.assertEqual(row["counterexamples"][0]["next_choice"], next_choice)
        self.assertEqual(set(self.read_training),
                         {("typed1", "proof1", "fit1"), ("typed2", "proof2", "fit2"), ("parent", "parent-proof", "parent-fit")})
        self.assertEqual(len(report["constructions"]), 3)
        self.assertTrue(all(c["samples"] == [dict(before="reset", event="formation")] for c in report["constructions"]))

    def test_mixed_joint_refresh_and_full_reset_do_not_link_a_later_use(self):
        self.step("formation")
        self.step("not_committed", read_ports=[1, 2], support=[1, 2], experiment=True, pending=True)
        self.assertEqual(self.evidence.result(())["validations"], [])
        self.step("grant", read_ports=[1, 2], support=[1, 2], experiment=True)
        self.step("different_source", read_ports=[1], support=[1])
        self.step("too_late", read_ports=[1, 2], adopt=[1, 2])
        self.evidence.start_session("reset2")
        self.step("other_session", read_ports=[1, 2], adopt=[1, 2])
        row, = self.evidence.result(())["validations"]
        self.assertEqual(row["qualification_ended"], "different_source")
        self.assertNotIn("first_adoption", row)
        self.assertEqual(row["adoption_count"], 0)

    def test_failed_first_use_can_be_traced_without_counting_it_as_adoption(self):
        self.step("formation")
        self.step("grant", read_ports=[1, 2], support=[1, 2], experiment=True)
        impact = dict(id="failed-control", event="failed", source_event="failed", query="failed-q1",
                      status="recheck", survivor=None)
        self.step("failed", read_ports=[1, 2], adopt=[1, 2], independent=False, refutations=[impact])
        self.evidence.start_session("reset2")
        self.step("other_session")
        result = self.evidence.result([dict(impact="failed-control", event="other_session")])
        row, = result["validations"]
        counterexample, = row["counterexamples"]
        self.assertEqual(counterexample["affected_use"]["outcome"], "refuted")
        self.assertNotIn("next_choice", counterexample)
        self.assertEqual(row["adoption_count"], 0)


class OriginalGateTests(unittest.TestCase):
    def test_distributed_requirements_and_nonmaskable_error(self):
        def sample(name, **read):
            status, details = dimensions({}, read)
            return name,status,details
        rows = [sample("a",source=True,revision=False),sample("b",source=False,revision=True)]
        self.assertEqual(campaign_gate("P25",rows),"PASS")
        self.assertEqual(campaign_gate("P25",rows[:1]),"UNCOVERED")
        rows.append(("c",True,dict(failures=["late wrong query"])))
        self.assertEqual(campaign_gate("P25",rows,pending=["d"]),"FAIL")
        self.assertEqual(campaign_gate("P25",[],pending=["a"]),"NOT_RUN")
        self.assertEqual(campaign_gate("P25",[],blocked={"a":"native resource unavailable"}),"BLOCKED")
        self.assertEqual(campaign_gate("P25",[],invalid=True),"FAIL")

    def test_one_published_program_owns_every_dimension(self):
        state = Evidence()
        names = REQUIRED["P36"]
        proof = dict(publication="one",definition="program",input_sha256="source",event="original")
        for i,name in enumerate(names):
            state.record("P36",name,dict(proof,publication=str(i)))
        def read():
            ok,details = state.result("game",12)["P36"]
            return ok,campaign_gate("P36",[("game",ok,details)])
        self.assertEqual(read(),(False,"UNCOVERED"))
        for name in names:
            # This publisher arrives after more than four other examples.
            for i in range(5):
                state.record("P36",name,dict(proof,publication=name+str(i)))
            state.record("P36",name,proof)
        self.assertEqual(read(),(True,"PASS"))

    def test_real_ticket_cannot_be_pooled_between_games(self):
        rows = [("a",False,dict(original_ticket_chains=[])),("b",False,dict(original_ticket_chains=[]))]
        self.assertEqual(campaign_gate("P31",rows),"UNCOVERED")
        rows.append(("c",True,dict(original_ticket_chains=["ticket"])))
        self.assertEqual(campaign_gate("P31",rows),"PASS")

    def test_full_ledger_scope_and_actual_resume(self):
        r = dict(qualified=True,official=True,build_match=True,effective_profile_match=True,independent_replay=True,
                 P45_confirmed_revisions=[],P46_current_ledger=True,state="WIN",resumed_ledgers=[],ordinary_actions=1)
        games = {"a":dict(r),"b":dict(r)}
        def core(**kwargs):
            args = dict(required=["a","b"],failures={},blocked={},pending=[],identity_ok=True,stable=True)
            args.update(kwargs)
            return campaign_core(games,**args)
        self.assertEqual(core(),dict(P44="PASS",P45="UNCOVERED",P46="UNCOVERED"))
        games["b"]["resumed_ledgers"]=["attested live interruption"]
        self.assertEqual(core()["P46"],"PASS")
        games["a"]["P46_current_ledger"]=False
        self.assertEqual(core(pending=["new game"])["P46"],"FAIL")
        del games["a"]
        self.assertEqual(core(blocked={"a":"native host missing"})["P46"],"BLOCKED")
        self.assertEqual(core(pending=["a"],stable=False)["P46"],"NOT_RUN")
        self.assertEqual(core(failures={"a":"original hash mismatch"},pending=["other"])["P46"],"FAIL")
        self.assertEqual(core()["P46"],"FAIL")

    def test_action_denominator_includes_non_timeout_unfinished_work(self):
        counts = dict(N=5,L=1,R=1,T=1,F=0,O=2)
        summary = validation.action_closure_totals(counts)
        self.assertEqual((summary["F"],summary["pending_non_timeout"],summary["qualified"]),(2,2,2))
        self.assertFalse(summary["all_confirmed_qualified"])
        with self.assertRaises(ValueError):
            validation.action_closure_totals(dict(counts,N=4))

    def test_effect_read_trace_keeps_the_adopted_binding(self):
        import json
        from copy import deepcopy

        event = dict(event_id="receipt", before_ref="pre", sequence=3, action=dict(id=1))
        q = dict(query_ref="observed", definition="guard", qualification="scope", definition_version="model",
                 channel="output", context="context", port=1, phase=-1, window="final", before_ref=event["before_ref"],
                 action=event["action"], operand=[[2, 1, 4]], value=7, holds=True, semantics="sufficient")
        alternative = dict(q, query_ref="equivalent", definition="other")
        unrelated = dict(q, query_ref="different", operand=[[3, 1, 4]])
        decision = dict(effect_declarations=[q, alternative, unrelated], question_contracts=[],
                        adopted_proofs=[dict(kind="effect", query_ref=q["query_ref"], question="used", consumer="base")])
        check = dict(effect_query_checks=[dict(query_ref=p["query_ref"], status="supported")
                                          for p in decision["effect_declarations"]])
        reads = validation.receipt_effect_reads(event, decision, check)
        self.assertEqual([r["origin"]["query"] for r in reads], ["observed"])
        self.assertEqual([p["query"] for p in reads[0]["origin"]["equivalent"]], ["equivalent"])
        proof = dict(frozen=False, effect_reads=dict(count=1, reads="blob"))
        with patch.object(validation, "public_blob", return_value=json.dumps(reads).encode()):
            validation.checked_effect_adjudication_reads(None, event, decision, check, proof)
        recorded=reads[0]
        origin=recorded["origin"]
        encoding="indexed-effect-adjudication/v1"
        indexed=dict(format=encoding,references=recorded["reads"],watches=recorded["watches"],
                     proofs=[origin["choice"],*origin["equivalent"]],rows=[
                         dict(id=recorded["id"],origin=dict(origin,choice=1,equivalent=[2]),
                              reads=list(range(1,len(recorded["reads"])+1)),
                              watches=list(range(1,len(recorded["watches"])+1)))])
        indexed_proof=dict(proof,effect_reads=dict(proof["effect_reads"],format=encoding))
        with patch.object(validation,"public_blob",return_value=json.dumps(indexed).encode()):
            validation.checked_effect_adjudication_reads(None,event,decision,check,indexed_proof)
        indexed["rows"][0]["origin"]["equivalent"]=[True]
        with patch.object(validation,"public_blob",return_value=json.dumps(indexed).encode()):
            with self.assertRaisesRegex(ValueError,"invalid evidence reference"):
                validation.checked_effect_adjudication_reads(None,event,decision,check,indexed_proof)
        with self.assertRaisesRegex(ValueError, "lost an actual"):
            validation.checked_effect_adjudication_reads(None, event, decision, check, dict(frozen=False))
        tampered = deepcopy(reads)
        tampered[0]["origin"]["scope"]["binding"] = validation.semantic_digest(unrelated["operand"])
        with patch.object(validation, "public_blob", return_value=json.dumps(tampered).encode()):
            with self.assertRaisesRegex(ValueError, "changed its source"):
                validation.checked_effect_adjudication_reads(None, event, decision, check, proof)

        source, origin = reads[0]["id"], reads[0]["origin"]
        current = dict(event, event_id="other-receipt", sequence=4)
        impact = dict(id=validation.semantic_digest(["effect-impact", current["event_id"], source]),
                      kind="effect_impact", event=current["event_id"], cutoff=4, source=source,
                      source_event=event["event_id"], query=q["query_ref"], version=q["definition_version"],
                      scope=origin["scope"], status="preserved", survivor=dict(query="equivalent", event=None),
                      causes=[dict(kind="range", space=["effect-qualification", "guard"], values=["scope"])])
        checked = dict(effect_read_impacts=[impact],
                       effect_query_checks=[dict(query_ref=q["query_ref"], definition=q["definition"],
                                                 qualification=q["qualification"], status="refuted")])
        validation.checked_effect_read_impacts(current, decision, checked, {source:reads[0]}, lambda _: None)
        impact["causes"][0]["values"] = ["wrong-scope"]
        with self.assertRaisesRegex(ValueError, "watched binding"):
            validation.checked_effect_read_impacts(current, decision, checked, {source:reads[0]}, lambda _: None)

    def test_effect_dependency_audit_reconstructs_omissions_and_later_adoption(self):
        from copy import deepcopy

        action = dict(id=1)
        scope = dict(context="scene", channel="motion", port=1, phase=-1, window="final",
                     operand=[[2,1,4]], value=[1,0], holds=True, semantics="sufficient")

        def command(sequence, name, definitions, *, adopt=False, ask=False):
            event = dict(event_id=name, before_ref=name+"-before", sequence=sequence, action=action)
            queries = [dict(scope, query_ref=name+"-"+d, definition=d, qualification=d+"-scope",
                            definition_version="model", before_ref=event["before_ref"], action=action)
                       for d in definitions]
            qref = queries[0]["query_ref"]
            decision = dict(effect_declarations=queries,
                question_contracts=[dict(queries=[qref],question="read",source="base")] if ask else [],
                adopted_proofs=[dict(kind="effect",query_ref=qref,question="use",consumer="base")] if adopt else [])
            status = "refuted" if name=="negative" else "supported"
            value = [0,0] if status=="refuted" else [1,0]
            rows = [dict({k:q[k] for k in ("query_ref","definition","qualification","channel","context","phase","window")},
                         event=name,status=status,observable=True,raw_value=value,raw_effect=status=="supported")
                    for q in queries]
            return event, decision, dict(effect_query_checks=rows), {r["query_ref"]:status for r in rows}

        def consume(audit, step, *, refutations=False):
            event, decision, check, verified = step
            reads = validation.receipt_effect_reads(event,decision,check)
            impacts = audit.check(event,decision,check,reads,verified,{})
            return impacts if refutations else reads

        audit = validation.EffectDependencyAudit()
        direct, = consume(audit,command(1,"first",["original","alternative"],adopt=True))
        waiting, = consume(audit,command(2,"read",["original"],ask=True))
        counter = command(3,"negative",["original"])

        def impact(read, survivor):
            source, origin = read["id"], read["origin"]
            return dict(id=validation.semantic_digest(["effect-impact","negative",source]),kind="effect_impact",
                        event="negative",cutoff=3,source=source,source_event=origin["event"],query=origin["query"],
                        version=origin["version"],scope=origin["scope"],status="preserved" if survivor else "recheck",
                        survivor=survivor,causes=[dict(kind="range",space=["effect-qualification","original"],
                                                       values=["original-scope"])])

        preserved = impact(direct,dict(query="first-alternative",event="first"))
        denied = impact(waiting,None)
        reports = sorted([preserved,denied],key=lambda row:row["source"])
        combined = deepcopy(audit)
        combined.same_receipt = True
        current = command(3,"negative",["original"],adopt=True)
        reader, = validation.receipt_effect_reads(*current[:3])
        own = impact(reader,None)
        amended = dict(current[2],effect_read_impacts=sorted([*reports,own],key=lambda row:row["source"]))
        witnessed = consume(combined,(*current[:2],amended,current[3]),refutations=True)
        self.assertEqual({r["id"] for r in witnessed}, {preserved["id"], own["id"]})
        result = combined.result()
        self.assertEqual(result["same_receipt_impacts"],[own["id"]])
        self.assertEqual(result["independently_read"],3)
        self.assertEqual(combined.pending,{waiting["id"],reader["id"]})

        for altered in ([], reports[:1], sorted([dict(preserved,status="recheck",survivor=None),denied],
                                               key=lambda row:row["source"])):
            with self.assertRaisesRegex(ValueError,"omitted a watched binding|changed its surviving proof"):
                consume(deepcopy(audit), (*counter[:2],dict(counter[2],effect_read_impacts=altered),counter[3]))
        full = (*counter[:2],dict(counter[2],effect_read_impacts=reports),counter[3])
        uncertain = deepcopy(audit)
        self.assertEqual(consume(uncertain, (*full[:3],{}),refutations=True), [])
        self.assertEqual(set(uncertain.result()["unverified"]),{r["id"] for r in reports})
        consume(audit, full)
        self.assertEqual(audit.result()["independently_read"],2)
        with self.assertRaisesRegex(ValueError,"adopted a refuted"):
            consume(deepcopy(audit),command(4,"withdrawn",["original"],adopt=True))
        consume(audit, command(4,"later",["alternative"],adopt=True))
        result = audit.result()
        self.assertEqual(result["awaiting_later_adoption"],[])
        self.assertEqual({r["impact"] for r in result["later_adoptions"]},{r["id"] for r in reports})
        self.assertTrue(all(r["query"]=="later-alternative" and r["outcome"]=="supported"
                            for r in result["later_adoptions"]))
        self.assertEqual({r["impact"]:r["uses_surviving_proof"] for r in result["later_adoptions"]},
                         {preserved["id"]:True,denied["id"]:None})

    def test_same_action_choice_reports_the_new_forecast_and_its_actual_proof(self):
        action = {"id": 1}
        prior = dict(frame=[[[0]]], available_actions=[1], levels_completed=0, action_input={"id": 0})
        inputs = dict(scene=public_context(prior), history=[0], cell=None)
        context = validation.semantic_digest([inputs["scene"],inputs["history"],inputs["cell"]])
        event = dict(event_id="next", before_ref="before", command_ref="command", action=action, completion="confirmed")
        basis = dict(definition="replacement", qualification="new-scope", definition_version="second", port=1,
                     context=context, channel="motion", window="final", phase=-1, operand=[[0,0,1]],
                     before_ref="before", action=action, guard="proven", value=[2,0], holds=True)
        ref = validation.semantic_digest(dict(definition_version="second",
            obligation=dict(definition="replacement",port=1), binding=basis["operand"], before_ref="before",
            action=action, context=context, window="final", phase=-1))
        basis["query_ref"] = ref
        scope = validation.effect_read_scope(basis)
        choice = dict(action=action, source="base", question="a"*64, control=True,
                      separation=0, contrast=False, information=0, reason="published_joint_effects")
        arbitration = dict(choice=choice, candidates=[choice], ready=[choice["question"]],
                           served=[choice["question"]], blocked=[], round=1)
        decision = dict(candidates=[dict(action=action, rank=[1,0])], task_arbitration=arbitration,
                        adopted_proofs=[dict(kind="effect",query_ref=ref,definition_version="second")],
                        effect_choice_context=inputs,
                        effect_choice_rechecks=[dict(impact="impact", action=action, original=None, basis=basis)])
        original = dict(query="old-query", definition="earlier", qualification="old-scope", status="supported",operands=[])
        audit = validation.EffectDependencyAudit(track_choices=True)
        audit.readers["original"] = dict(action=action, scope=scope, choice=original), {"old-query"}
        audit.reader_predictions["original"] = [1,0], True
        audit.awaiting_choices["impact"] = dict(id="impact", source="original", scope=scope, event="counter",
            causes=[dict(space=["effect-qualification","earlier"], values=["old-scope"])])
        audit.feedback = {("earlier","old-scope"):dict(status="refuted",event="counter"),
                          ("replacement","new-scope"):dict(status="supported",event="separate-confirmation")}
        audit.measured = {key:True for key in audit.feedback}
        audit.recheck_choices(event,decision,dict(action=action),{ref:basis},prior,[0])
        actual, = audit.result()["next_choices"]
        self.assertFalse(actual["changed_action"])
        self.assertTrue(actual["basis_verified"])
        self.assertEqual(actual["blockers"][0]["event"],"counter")
        self.assertEqual(actual["comparable_adoptions"],[dict(query=ref,version="second",
                                                              changed_output=True,uses_candidate_basis=True)])
        self.assertEqual(audit.result()["awaiting_next_choice"],[])

    def test_one_excluded_required_output_settles_the_old_use_without_a_replacement(self):
        audit = validation.EffectDependencyAudit(complete_choices=True, link_recomputations=True)
        action = {"id": 1}
        ports = [[dict(query="move")], [dict(query="resource")]]
        priors = []
        for i, (query, channel) in enumerate((("move", "translation"), ("resource", "numeric")), 1):
            origin = dict(event="original", before="before-original", query=query, action=action,
                          scope=dict(context="context", channel=channel, window="final", phase=-1, binding="role"),
                          choice=dict(definition="earlier", qualification=query), control_lane=i,
                          control_bases=[dict(ports=ports)])
            priors.append(origin)
            audit.readers[validation.semantic_digest(["effect-adjudication", "original", query])] = origin, set()
        audit.feedback["earlier", "resource"] = dict(status="refuted")
        revision = dict(id="recalculation", event="fit", version="new-domain", status="absent")
        record = dict(revision, query="resource", source="original", before="before-original", cutoff=4, action=action,
                      scope={k: v for k, v in priors[1]["scope"].items() if k != "context"})
        audit.known_recomputations["original", "resource"] = record
        use = dict(impacts=["impact"], required=["move", "resource"], original=[None, None], basis=None,
                   recomputations=[None, revision])
        event, frame = dict(sequence=5), dict(frame=[[[0]]])

        def checked(use, events=("fit",)):
            return audit.checked_choice_use(use, ["impact"], priors[1], event, frame, {}, set(events))

        self.assertEqual(checked(use), (True, [None, None], None, None))
        for changed, events in ((use, ()), (dict(use, recomputations=[revision, None]), ("fit",)),
                                (dict(use, recomputations=None), ("fit",))):
            with self.subTest(changed=changed, events=events):
                with self.assertRaisesRegex(ValueError, "verified original recomputation"):
                    checked(changed, events)
        for changed in (dict(record, cutoff=5), dict(record, status="unresolved"),
                        dict(record, scope=dict(record["scope"], binding="different"))):
            audit.known_recomputations["original", "resource"] = changed
            self.assertEqual(checked(dict(use, recomputations=None)), (False, [None, None], None, None))
            with self.assertRaisesRegex(ValueError, "verified original recomputation"):
                checked(use)

    def test_independent_dispatch_leaves_the_effect_choice_pending(self):
        audit = validation.EffectDependencyAudit(track_choices=True, link_recomputations=True)
        audit.awaiting_choices["impact"] = dict(id="impact")
        event = dict(event_id="independent", sequence=5)
        check = dict(effect_query_checks=[])
        decision = dict(adopted_proofs=[])
        audit.check(event, decision, check, [], {}, {}, independent_dispatch=True)
        self.assertEqual(audit.result()["awaiting_next_choice"], ["impact"])
        self.assertEqual(audit.result()["next_choices"], [])
        with self.assertRaisesRegex(ValueError, "lost its original before-state context"):
            audit.check(event, decision, check, [], {}, {})
        with self.assertRaisesRegex(ValueError, "Independent dispatch read a pending effect choice"):
            audit.check(event, dict(decision, effect_choice_rechecks=[]), check, [], {}, {}, independent_dispatch=True)

    def test_joint_control_renews_only_with_one_receipt_independent_for_all_ports(self):
        old = validation.EffectDependencyAudit()
        current = validation.EffectDependencyAudit(joint_control_receipt=True)
        composition = dict(definitions=["move", "meter"], version=2)
        groups = {"partly_training": "meter_training"}

        def observe(ref, sequence, *, counterexample=False):
            event = dict(event_id=ref, sequence=sequence)
            claims, rows = {}, []
            for port, name in enumerate(("move", "meter"), 1):
                query_ref = f"{ref}-{name}"
                training = ["joint_training"] if port == 1 else ["joint_training", "meter_training"]
                q = dict(query_ref=query_ref, definition=name, qualification=name, definition_version="both",
                         predicate="same_guard", port=port, channel=name, context="scene", phase=-1, window="final",
                         value=port, expression=dict(joint_output=composition), guard="proven", holds=True,
                         semantics="sufficient", reads=training, qualification_origin=dict(read_count=len(training)))
                claims[query_ref] = q
                matched = not counterexample or port == 1
                rows.append(dict({k: q[k] for k in ("query_ref", "definition", "qualification", "channel", "context",
                                                   "phase", "window")},
                                 event=ref, status="supported" if matched else "refuted", raw_effect=matched,
                                 observable=True, raw_value=port if matched else -1, independent=False,
                                 joint_status="refuted" if counterexample else "established"))
            verified = {r["query_ref"]: r["status"] for r in rows}
            for audit in (old, current):
                audit.settle(event, claims, rows, verified, groups)

        def evidence(audit, port):
            return audit.feedback[port, port]["control_validation"]

        observe("available", 4)
        observe("partly_training", 5)
        self.assertEqual(evidence(old, "move")["event"], "partly_training")
        self.assertEqual(evidence(old, "meter")["event"], "available")
        self.assertTrue(all(evidence(current, port)["event"] == "available" for port in ("move", "meter")))
        observe("renewed", 6)
        self.assertTrue(all(evidence(current, port)["event"] == "renewed" for port in ("move", "meter")))
        observe("refuted", 7, counterexample=True)
        self.assertEqual(evidence(current, "move")["event"], "renewed")
        self.assertIsNone(evidence(current, "meter"))

    def test_shared_output_refutation_is_checked_against_the_actual_control_receipt(self):
        head = dict(definition="typed-output", scope="bound-input")
        support = dict(event="qualified", sequence=2)
        contradiction = dict(status="refuted", event="counterexample", sequence=3, query="failed-query")
        ledger = {("effect", "other-guard"): dict(status="supported", event="qualified", control_validation=support),
                  (head["definition"], head["scope"]): contradiction}
        forecast = dict(expression=dict(kind="typed_before_rows"), definition="effect", qualification="other-guard",
                        output_reads=[head], output_revalidation=[], reads=["qualified"])
        pending = dict(forecast, output_revalidation=[dict(head, event="counterexample", query="failed-query")],
                       reads=["qualified", "counterexample"])

        def checked(query, *, adopted=True, include_head=True):
            return validation.checked_typed_output_revalidation(query, query, {}, {}, ledger,
                adopted=adopted, required=True, include_head=include_head)

        with patch.object(validation, "typed_output_read_scopes", return_value=[head]):
            self.assertEqual(checked(forecast, include_head=False), head)
            with self.assertRaisesRegex(ValueError, "changed the scoped dependency"):
                checked(forecast)
            self.assertEqual(checked(pending, adopted=False), head)
            with self.assertRaisesRegex(ValueError, "outstanding revalidation"):
                checked(pending)
            with self.assertRaisesRegex(ValueError, "changed the scoped dependency"):
                checked(dict(pending, reads=["qualified"]), adopted=False)
            ledger["effect", "other-guard"]["control_validation"] = dict(event="outside", sequence=4)
            renewed = dict(forecast, reads=["counterexample", "outside"])
            self.assertEqual(checked(renewed), head)

    def test_live_dispatch_gate_uses_measured_original_timeout(self):
        limit=dict(reason="required_cognition_deadline",owner="event_fit",elapsed_seconds=1.2,limit_seconds=1)
        def check(f,**work):
            return validation.checked_ordinary_dispatch_gate(dict(counts=dict(F=f),open={"original":work} if work else {}))
        self.assertIsNone(check(0))
        self.assertIsNone(check(0,status="T",failure=limit))
        self.assertIsNone(check(0,status="O",endpoint_timeout=limit))
        for f,w in ((1,{}),(0,dict(status="O")),(0,dict(status="F",endpoint_timeout=limit)),
                    (0,dict(status="T",failure=dict(limit,elapsed_seconds=0.2)))):
            with self.assertRaises(ValueError):
                check(f,**w)

    def test_pending_original_identity_and_failure_type(self):
        import json
        from collections import Counter
        root = dict(before="b",response="raw",sequence=3,dispatch="d",decision="hash",stage="event_fit",
                    status="T",failure=dict(owner="event_fit",reason="required_cognition_deadline",limit_seconds=2,elapsed_seconds=3))
        manifest = dict(build="build",cognitive_progress=dict(open={"after":root}))
        event = dict(event_id="after",before_ref="b",response_blob="raw",sequence=3,command_ref="c")
        parent=dict(event="b",build="build",changes=dict(phase="dispatch"))
        with patch.object(validation,"read_public_file",return_value=("hash",None)), patch.object(
                validation,"public_blob",return_value=json.dumps(parent)), patch.object(validation,"checked_independent_dispatch"):
            counts = Counter()
            got = validation.checked_pending_intervention(None,manifest,root,event,{},counts)
            self.assertEqual((got["remaining"],counts),(root,dict(N=1,T=1)))
            for changed in (dict(root,status="O"),dict(root,response="later"),dict(root,failure=dict(root["failure"],elapsed_seconds=1))):
                with self.assertRaises(ValueError):
                    validation.checked_pending_intervention(None,manifest,changed,event,{},counts)

    def test_observer_failure_is_scoped_to_its_original_inputs(self):
        from tests.bench import v14_program_process as program, v14_computation_process as computation
        from tests.bench import v14_construction_process as construction
        def partial(ids):
            return {k:(False,{}) for k in ids}
        with patch.object(program,"observe",side_effect=ValueError("changed original binding")), patch.object(
                computation,"observe",return_value=partial(computation.IDS)), patch.object(
                construction,"observe",return_value=partial(construction.IDS)):
            results=acceptance.observe_second_stage(None,{})
        self.assertEqual(results["P36"][0],"FAIL")
        self.assertEqual(results["P37"][0],"NOT_RUN")
        self.assertIs(results["P31"][0],False)
