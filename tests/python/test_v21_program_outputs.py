"""A command can simultaneously serve an endpoint and an executing program."""
import unittest
from copy import deepcopy

from scripts.v14_public_validation import checked_program_outputs, checked_question_outcomes


class ProgramStepEvidence(unittest.TestCase):
    def setUp(self):
        a = dict(id=2)
        self.event = dict(event_id="receipt", before_ref="prior", action=a, completion="confirmed")
        self.before = dict(frame=[[[0, 9, 9, 0], [0, 0, 0, 0]]], state="NOT_FINISHED", game_id="test",
                           guid="g", levels_completed=0, available_actions=[2])
        self.after = dict(self.before, frame=[[[0, 0, 0, 0], [0, 9, 9, 0]]])
        token = ["release", "method", None, 1, None]
        channel = "translation-1-0"
        port = dict(port=1, channel=channel, query_ref="q", definition="effect", definition_version="v",
                    semantic_digest="signature")
        q = dict(port, before_ref="prior", action=a, value=[0, 1], holds=True, window="final",
                 operand=[[1, 0, 9], [2, 0, 9]])
        domain = dict(port=1, effect=channel, role=q["operand"])
        self.contract = dict(question="program", source="program", subject=[token, None],
                             reason="revalidated_learned_program", action=a, queries=["q"], before_ref="prior")
        candidate = dict(self.contract, ready=True, model_outputs=[port])
        arb = dict(choice=dict(question="endpoint", source="endpoint", action=a), candidates=[candidate],
                   served=["program", "endpoint"])
        params = dict(stage=1, interface="interface", domains=[domain])
        call = dict(service_question=token, publication="release", definition="method", index=1, length=2,
                    use_scope="scope", purpose="test_program_interface", training_events=["train"],
                    parameter_binding=params)
        self.decision = dict(action=a, task_arbitration=arb, program=call, question_contracts=[self.contract],
                             effect_declarations=[q])
        evidence = dict(before="prior", event="receipt", step=1, interface="interface",
                        verified_outputs={"1": [[1, 1, 9], [2, 1, 9]]})
        claim = dict(before="prior", event="receipt", port=1, query=channel, expected=[0, 1], raw_value=[0, 1],
                     result="supported", binding="observed", raw_effect=True)
        self.program = dict(deepcopy(call), feedback="advance", confirmed_bindings=evidence, query_judgments=[claim])
        self.prediction = dict(query_scope=[channel], predicted_values={channel: [0, 1]})
        self.answers = {"q": dict(ref="q", status="supported")}

    def answer(self, **changes):
        args = dict(contract=self.contract, decision=self.decision, check=dict(program=self.program), event=self.event,
                    prior=self.before, response=self.after, prediction=self.prediction,
                    declarations={"q": self.decision["effect_declarations"][0]}, facts=self.answers,
                    question_effects={})
        return checked_program_outputs(**dict(args, **changes))

    def test_step_owned_by_accompanying_question(self):
        row = dict(self.contract, event="receipt", attempted=True, status="resolved",
                   reason="required_step_outputs_observed")
        check = dict(program=self.program, question_settlement=dict(questions=[row]))
        answers = checked_question_outcomes(self.decision, check, self.event, self.before, self.after, [],
                                            list(self.answers.values()), prediction=self.prediction)
        self.assertEqual(answers, {"program": ("resolved", "required_step_outputs_observed")})
        self.assertEqual(self.answer(facts={}, question_effects={"q": "supported"}), answers["program"])
        other = deepcopy(self.contract)
        other["subject"][0][2] = "other"
        for change in (dict(contract=other), dict(facts={}), dict(facts={"q": dict(status="refuted")})):
            self.assertEqual(self.answer(**change), ("pending", "requires_further_evidence"))

    def test_cross_event_wrong_binding_and_missing_pixels_fail(self):
        for alter in (lambda p: p.update(index=2), lambda p: p.update(feedback="completed"),
                      lambda p: p["query_judgments"].append(p["query_judgments"][0]),
                      lambda p: p["query_judgments"][0].update(raw_value=[0, 0]),
                      lambda p: p["confirmed_bindings"].update(event="other"),
                      lambda p: p["confirmed_bindings"].update(verified_outputs={"1": [[1, 1, 9]]})):
            modified = deepcopy(self.program)
            alter(modified)
            with self.assertRaises(ValueError):
                self.answer(check=dict(program=modified))
        for change in (dict(response=self.before), dict(response=dict(self.after, levels_completed=1)),
                       dict(prediction=dict(self.prediction, query_scope=[])), dict(question_effects={"q": "refuted"}),
                       dict(contract=dict(self.contract, queries=["q", "q"]))):
            with self.assertRaises(ValueError):
                self.answer(**change)

    def test_observed_value_does_not_bind_a_waiting_program(self):
        self.program["confirmed_bindings"]["verified_outputs"] = {}
        self.program["query_judgments"][0]["binding"] = "unknown"
        self.program.update(feedback="output_binding_unproved", confirmed_waiting_observation=True,
                            withdrawn_suffix=[2], observation_obligation=dict(scope="scope", event="receipt",
                            reason="output_binding_unproved", queries=["translation-1-0"]))
        row = dict(self.contract, event="receipt", attempted=True, status="pending",
                   reason="requires_further_evidence")
        check = dict(program=self.program, question_settlement=dict(questions=[row]))
        def audit():
            return checked_question_outcomes(self.decision, check, self.event, self.before, self.after, [],
                                             list(self.answers.values()), prediction=self.prediction)
        self.assertEqual(audit(), {"program": ("pending", "requires_further_evidence")})
        for alter in (lambda p: p.update(withdrawn_suffix=[]),
                      lambda p: p["confirmed_bindings"].update(verified_outputs={"1": []}),
                      lambda p: p["query_judgments"][0].update(binding="observed"),
                      lambda p: p["observation_obligation"].update(event="wrong"),
                      lambda p: p["observation_obligation"].update(queries=[])):
            changed = deepcopy(self.program)
            alter(changed)
            with self.assertRaises(ValueError):
                self.answer(check=dict(program=changed))
        with self.assertRaises(ValueError):
            self.answer(facts={})
        row.update(status="resolved", reason="required_step_outputs_observed")
        with self.assertRaises(ValueError):
            audit()

    def test_bound_meter_is_recomputed_only_for_the_served_step(self):
        from tests.bench.v14_numeric_process import binding_read, digest

        frame = [[5]*6, [5, 1, 1, 1, 0, 5], [5]*6]
        after = [[5]*6, [5, 1, 1, 0, 0, 5], [5]*6]
        prior = dict(self.before, frame=[frame])
        response = dict(self.after, frame=[after])
        face = dict(box=dict(x=1, y=1, width=4, height=1), fill=1, rim=5, source="src")
        binding = dict(face=face, blank=0, from_end=False, calibrated_at="calibrated")
        key, _, value = binding_read(binding, frame)
        self.assertEqual(value, 3)
        channel = "measurement-" + key
        operand = dict(instance=key, value=3)
        observed = dict(instance=key, value=2)
        scope = digest(["v", 1, channel])
        features = {"command": 2, "value": 3, "role-members": 1,
                    **{f"component-count/color/{c}": 1 for c in [0, 1, 5]}}
        source = dict(family="measurement", source=dict(binding=binding), instance=key, before=3,
                      unit="complete-cross-section", capacity=4, meters=[], state=dict(features=features, slots={}))
        reads = ["src", "calibrated", "prior"]
        q = self.decision["effect_declarations"][0]
        q.update(value=2, channel=channel, guard="proven", phase=-1, operand=operand, semantics="sufficient",
                 qualification="domain", context="input", reads=reads, definition_reads=reads,
                 numeric_scope=scope, expression=dict(code="33", ports=[], guard=[]))
        self.decision["task_arbitration"]["candidates"][0]["model_outputs"][0]["channel"] = channel
        self.decision["program"]["parameter_binding"]["domains"] = [dict(port=1, effect=channel, role=operand)]
        self.program["query_judgments"][0].update(query=channel, expected=2, raw_value=2)
        self.program["confirmed_bindings"]["verified_outputs"] = {"1": observed}
        row = dict(q, event="receipt", independent=True, observable=True, observation_reason="observed",
                   raw_value=2, raw_effect=True, status="supported", actual=2, agreement="supported",
                   applicability="applicable")
        evidence = dict(program=self.program, effect_query_checks=[row])
        # This other declaration uses the same physical meter. Its unrelated
        # calibration must never stand in for the program's bound scope.
        frozen = {"claim-q": deepcopy(q), channel: 2,
                  "numeric-scope-other": dict(source, capacity=9), "numeric-scope-"+scope: source}
        prediction = dict(predicted_values=frozen, query_scope=list(frozen), event_reads=reads)
        previous = dict(event_id="prior", action=dict(id=1))
        facts, questions = {}, {}

        def read(**changes):
            return self.answer(**dict(dict(facts=facts, question_effects=questions, earlier=set(reads),
                                          receipt=lambda _: (previous, prior), check=evidence, prior=prior,
                                          response=response, prediction=prediction), **changes))

        self.assertEqual(read(), ("resolved", "required_step_outputs_observed"))
        self.assertEqual((facts, questions), ({}, {}))
        pending = ("pending", "requires_further_evidence")
        self.assertEqual(read(earlier=None), pending)
        self.assertEqual(read(check=dict(evidence, effect_query_checks=[dict(row, independent=False)])), pending)
        for change in (dict(earlier={"prior"}), dict(response=prior),
                       dict(prediction=dict(prediction, event_reads=["prior"])),
                       dict(receipt=lambda _: (previous, response)),
                       dict(check=dict(evidence, effect_query_checks=[row, row])),
                       dict(check=dict(evidence, effect_query_checks=[dict(row, raw_value=3)])),
                       dict(check=dict(evidence, effect_query_checks=[dict(row, status="refuted")]))):
            with self.assertRaises(ValueError):
                read(**change)
        q["expression"]["code"] = "0"
        with self.assertRaises(ValueError):
            read()
