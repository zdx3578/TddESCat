"""A co-served experiment cannot supply a missing history verdict."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v14_public_prefix import read_public_check, read_public_decision_and_prediction
from scripts.v21_history_questions import pending_history_input
from tests.bench.v14_computation_process import history_question_verifier, question_sources
from tests.bench.v21_domain_matrix import confirmed_public_response


class MissingHistoryState(unittest.TestCase):
    def test_another_prediction_protocol_is_not_a_missing_cell(self):
        fields = dict(source="relation", reason="test_history_response", model=None, before_ref="p", action={"id": 2},
                      queries=[], question="q", subject=["test_history_response", [2, -1, -1], [], [],
                          dict(prefix="p", action={"id": 3}, history={"ticket": "t"}, baseline={"id": 5})])
        for change in (dict(queries=["endpoint"]), dict(model={"ticket": "t"}), dict(subject=[]),
                       dict(reason="prepare_history_response"), dict(source="base"), {}):
            self.assertIsNone(pending_history_input(dict(fields, **change), {}, {}, {}, None, None))
        self.assertIsNone(pending_history_input(fields, dict(history_prediction={}), {}, {}, None, None))
        self.assertIsNone(pending_history_input(fields, {}, dict(history_prediction_feedback={}), {}, None, None))

    @unittest.skipUnless(os.getenv("TDDE_PENDING_HISTORY"), "Requires the original AR25 public input")
    def test_actual_prefix_and_source_table(self):
        public = Path(os.environ["TDDE_PENDING_HISTORY"])
        states = {}
        for path in sorted((public / "events").glob("*.json")):
            event = json.loads(path.read_bytes())
            request = json.loads((public / "commands" / (event["command_ref"] + ".json")).read_bytes())
            states[event["event_id"]] = event, confirmed_public_response(public, event, request)
            if event["sequence"] == 14:
                break
        self.assertEqual(event["dispatch"]["decision_sha256"],
                         "04aa4f027f505540554447fb00fd82440994e7bb802dc7388d719b9d560a270d")
        name = event["command_ref"] + ".json"
        decision, prediction = read_public_decision_and_prediction(public, name)
        check = read_public_check(public, name)
        contract, = [q for q in decision["question_contracts"] if q["reason"] == "test_history_response"]
        key = contract["question"]
        self.assertEqual(prediction["predicted_values"]["question-" + key], contract)
        answers = {q["question"]: (q["status"], q["reason"]) for q in check["question_settlement"]["questions"]}
        primary = decision["task_arbitration"]["choice"]["question"]
        self.assertNotEqual(primary, key)
        self.assertEqual(answers[primary], ("resolved", "ordered_followup_observed"))
        verified = history_question_verifier(public, states.__getitem__)
        self.assertEqual(verified(contract, decision, check, event), ("pending", "needs_observation"))
        self.assertEqual(verified(contract, decision, check, event), answers[key])
        ledger, blob, _ = question_sources(public, states.__getitem__)
        source = blob(contract["subject"][-1]["history"]["scope"])

        def verify(c=contract, d=decision, m=source):
            return pending_history_input(c, d, check, event, ledger, lambda _: m)

        self.assertEqual(verify(), answers[key])
        for field, value in (("prefix", event["event_id"]), ("baseline", {"id": 2}), ("action", {"id": 1})):
            altered = deepcopy(contract)
            altered["subject"][-1][field] = value
            with self.assertRaises(ValueError):
                verify(c=altered)
        for attribute, value in (("answer", "supported"), ("changed_action", False)):
            altered = deepcopy(contract)
            altered["subject"][-1]["history"][attribute] = value
            with self.assertRaises(ValueError):
                verify(c=altered)
        with self.assertRaises(ValueError):
            verify(d=dict(decision, adopted_proofs=[dict(question=key)]))
        with self.assertRaises(ValueError):
            verify(m=dict(source, snapshot=event["event_id"]))
        for field in ("input", "output"):
            altered = deepcopy(source)
            altered["episodes"][0]["steps"][0][field] = "foreign"
            with self.assertRaises(ValueError):
                verify(m=altered)
        for column, value in (("matrix", []), ("output_scope_digest", "foreign"), ("training_events", [])):
            with self.assertRaises(ValueError):
                verify(m=dict(source, spectral=dict(source["spectral"], **{column: value})))
        self.assertIsNone(verify(m=dict(source, model={"initial": 1})))
        self.assertIsNone(verify(d=dict(decision, history_prediction={"digest": key})))
        self.assertIsNone(verify(c=dict(contract, model={"ticket": key})))
