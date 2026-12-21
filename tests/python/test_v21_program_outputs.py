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
