"""Identity algebra only. These checks do not dispatch commands or certify a control use."""
from copy import deepcopy
import unittest

from scripts.v14_public_validation import semantic_digest, spatial_question_identity
from tests.bench.v14_computation_process import digest


class SpatialIdentity(unittest.TestCase):
    def setUp(self):
        action = {"id": 2}
        forecast = dict(destination=[0, 3], orientation=None)
        role = dict(binding=dict(point=[0, 1], orientation=1), role=[[0, 0, 1]], orientations=[])
        definition = dict(owner="spatial", action=action, target=dict(**role, **forecast))
        self.scope = digest(definition)
        subject = ["experiment_at_learned_spatial_frontier", forecast["destination"], "probe"]
        self.identity = [*subject, [2, -1, -1]]
        self.question = semantic_digest(["spatial", [self.identity, self.scope]])
        self.contract = dict(subject=subject, action=action, question=self.question,
                             spatial_probe=dict(**role, forecast=forecast),
                             control_use=dict(scope=self.scope, definition=definition, question=self.question))
        self.offer = dict(source="spatial", subject=subject, question=self.question, action=action,
                          control_use=dict(mode="validate", scope=self.scope, grant=None))
        self.decision = dict(task_arbitration=dict(candidates=[self.offer]))

    def test_protocol_selects_one_identity(self):
        legacy = spatial_question_identity(self.identity, self.contract, self.decision, scoped_control_ranking=False)
        scoped = spatial_question_identity(self.identity, self.contract, self.decision, scoped_control_ranking=True)
        self.assertEqual(legacy, semantic_digest(["spatial", self.identity]))
        self.assertEqual(scoped, self.question)
        self.assertNotEqual(legacy, scoped)
        self.assertEqual(legacy, spatial_question_identity(self.identity, {}, {}, scoped_control_ranking=True))

    def test_changed_scope_offer_or_role_is_rejected(self):
        for key in ("scope", "question", "role", "action", "destination"):
            contract = deepcopy(self.contract)
            if key in ("scope", "question"):
                contract["control_use"][key] = "changed"
            elif key == "role":
                contract["spatial_probe"][key] = []
            elif key == "destination":
                contract["spatial_probe"]["forecast"][key] = [3, 0]
            else:
                contract["action"] = {"id": 3}
            with self.subTest(key=key), self.assertRaises(ValueError):
                spatial_question_identity(self.identity, contract, self.decision, scoped_control_ranking=True)
        for offers in ([], [self.offer]*2, [dict(self.offer, control_use=dict(scope="other"))]):
            with self.assertRaises(ValueError):
                spatial_question_identity(self.identity, self.contract, dict(task_arbitration=dict(candidates=offers)),
                                          scoped_control_ranking=True)

    def test_continuation_wraps_the_scoped_identity(self):
        continuation = dict(previous=dict(event="start"), next=dict(before=[0, 1], landing=[0, 3]))
        contract = dict(self.contract, visual_continuation=continuation)
        expected = semantic_digest(["spatial", [[self.identity, self.scope], "start", [0, 1], [0, 3]]])
        self.assertEqual(spatial_question_identity(self.identity, contract, self.decision, scoped_control_ranking=True),
                         expected)
