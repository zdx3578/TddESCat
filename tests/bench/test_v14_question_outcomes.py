from copy import deepcopy
import hashlib
import unittest

from scripts.v14_public_validation import checked_query_contracts, checked_question_outcomes, semantic_digest
from tests.bench.v14_numeric_process import checked_endpoint_windows
from tests.bench.v14_policy_evidence import macro_control_channels


class QuestionEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.action = {"id": 5}
        self.event = {"event_id": "observed", "before_ref": "previous", "action": self.action}
        self.prior = {"game_id": "game", "guid": "session", "state": "NOT_FINISHED", "levels_completed": 0,
                      "available_actions": [5], "frame": [[[0, 2, 0, 0]]]}
        self.response = dict(self.prior, full_reset=False, frame=[[[0, 0, 2, 0]]])
        self.earlier = {"previous", "witness"}

    def test_negative_total_forecast_is_scored_for_discrimination(self):
        queries, results = [], []
        frozen = {}
        for rule, holds, status in (("a", True, "refuted"), ("b", False, "supported")):
            binding = [[1, 0, 2]]
            ref = semantic_digest(dict(definition_version=rule, obligation={"definition": rule, "port": 1},
                binding=binding, before_ref="previous", action=self.action, context="scene", window="final", phase=-1))
            q = dict(query_ref=ref, definition=rule, definition_version=rule, semantic_digest=rule, port=1,
                     operand=binding, action=self.action, before_ref="previous", context="scene", window="final",
                     phase=-1, channel="translation-1-0", value=[2, 0], holds=holds, semantics="total",
                     guard="proven" if holds else "disproven", reads=["witness"])
            queries.append(q)
            results.append(dict(query_ref=ref, definition_version=rule, semantic_digest=rule, status=status,
                                raw_value=[1, 0], observable=True, independent=True))
            frozen["claim-" + ref] = q
        c = dict(question="contrast", source="effect_discrimination", reason="distinguish_effect_definitions",
                 before_ref="previous", action=self.action, queries=[q["query_ref"] for q in queries],
                 subject=["a","b"], model=None)
        frozen["question-contrast"] = c
        observed = dict(c, attempted=True, event="observed", status="resolved", reason="distinguished_predictions")
        d = dict(adopted_proofs=[], effect_declarations=queries, question_contracts=[c])
        check = dict(effect_query_checks=results, question_settlement={"questions": [observed]})
        prediction = dict(predicted_values=frozen)
        votes = {}
        facts, adopted = checked_query_contracts(d, check, prediction, self.event, self.prior, self.response,
                                                 self.earlier, question_effects=votes)
        self.assertEqual([q["ref"] for q in facts], [queries[0]["query_ref"]])
        self.assertEqual(adopted, [])
        self.assertEqual(checked_question_outcomes(d, check, self.event, self.prior, self.response, [], facts,
                                                   question_effects=votes),
                         {"contrast": ("resolved", "distinguished_predictions")})
        altered = deepcopy(prediction)
        altered["predicted_values"]["claim-"+queries[1]["query_ref"]]["guard"] = "proven"
        with self.assertRaisesRegex(ValueError, "frozen qualification"):
            checked_query_contracts(d, check, altered, self.event, self.prior, self.response,
                                    self.earlier, question_effects={})

    def test_endpoint_question_keeps_a_missing_role_unresolved(self):
        frame = self.prior["frame"][0]
        raw = bytes(frame[y][x] for x in range(4) for y in range(1))
        scene = semantic_digest([0, [1, 4], hashlib.sha256(raw).hexdigest(), [5]])
        key, version, signature = "support", "v1", "read"
        claim = dict(kind="support_transform", cells=[], missing=[], unbound=True, query_color=4,
                     source_color=2, known=0, total=1)
        operand = ["role", 2]
        ref = semantic_digest(dict(definition_version=version, obligation=[key, operand, None],
            binding=[signature, operand], before_ref="previous", action=self.action, context=scene,
            window="final", phase=-1))
        port = dict(query_ref=ref, operand=operand, expected=None, window="final", phase=-1, context=scene,
                    before_ref="previous", definition_version=version, semantic_digest=key, independent=False)
        trial = dict(key=key, version=version, signature=signature, expected=claim, query_refs=[port],
                     reads=["witness"])
        c = dict(question="support-group", source="endpoint", reason="test_endpoint_transform", before_ref="previous",
                 action=self.action, queries=[ref], subject=["test_endpoint_transform", [5, -1, -1], [key], [], None])
        reported = dict(c, event="observed", attempted=True, status="pending", reason="requires_further_evidence")
        d = dict(action=self.action, before_ref="previous", public_relation_task={"transitions": [trial]},
                 question_contracts=[c])
        result = dict(port, event="observed", applicability="unknown", agreement="unresolved", observable=False)
        check = dict(event_ref="observed", question_settlement={"questions": [reported]},
                     public_relation_feedback={"feedback":{"transition_checks":[dict(key=key, version=version, queries=[result])]}})

        def windows():
            return checked_endpoint_windows(d, check, {}, self.event, self.prior, self.response,
                                            self.earlier, support_questions=True)

        def answers():
            return checked_question_outcomes(d, check, self.event, self.prior, self.response, windows(), [])

        self.assertEqual(answers(), {"support-group": ("pending", "requires_further_evidence")})
        reported.update(status="resolved", reason="distinguished_predictions")
        with self.assertRaisesRegex(ValueError, "contradicts its own"):
            answers()
        reported.update(status="pending", reason="requires_further_evidence", queries=[])
        c["queries"] = []
        with self.assertRaisesRegex(ValueError, "changed its declared ports"):
            answers()

    def test_program_control_requires_the_command_that_used_its_frozen_ports(self):
        choice = dict(source="program", question="step", control=True, action=self.action)
        query = dict(query_ref="movement", channel="translation-1-0", holds=True, guard="proven", window="final")
        proof = dict(kind="effect", consumer="program", question="step", query_ref="movement", channel=query["channel"])
        d = dict(action=self.action, task_arbitration={"choice":choice}, effect_declarations=[query],
                 adopted_proofs=[proof], question_contracts=[dict(question="step", source="program",
                                                                 action=self.action, queries=["movement"])])
        self.assertEqual(macro_control_channels(d, {"purpose":"execute_program"}), {query["channel"]})
        self.assertEqual(macro_control_channels(d, {"purpose":"test_program_interface"}), set())
        altered = deepcopy(d)
        altered["task_arbitration"]["choice"]["source"] = "intervention"
        self.assertEqual(macro_control_channels(altered, {"purpose":"execute_program"}), set())
        altered = deepcopy(d)
        altered["adopted_proofs"][0]["channel"] = "translation-2-0"
        self.assertEqual(macro_control_channels(altered, {"purpose":"execute_program"}), set())
