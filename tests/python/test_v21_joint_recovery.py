"""Only independently observable joint roles may vote on final recovery."""
from copy import deepcopy
import unittest

from tests.bench.v14_numeric_process import endpoint_port_matches, joint_recovery_ports, recovery_question_vote


class JointRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.frame = [[10, 10, 9]]
        a = dict(kind="support_transform", source_color=10, cells=[[0, 0, 1, 11], [1, 0, 1, 11]],
                 missing=[], unbound=False, known=2, total=2)
        b = dict(kind="support_transform", source_color=0, cells=[], missing=[], unbound=True, known=0, total=1)
        self.claim = dict(kind="joint_support", claims=[a, b], overlap=[], write_set=[[0, 0], [1, 0]])
        self.q = dict(operand=["part", 1, ["color", 0, 0]], expected=10, independent=False, window="recovery", phase=-1)
        self.row = dict(raw_value=9, independent=False, observable=True, applicability="applicable")

    def vote(self, q=None, row=None, scoped=True):
        return recovery_question_vote(self.claim, q or self.q, row or self.row, self.frame, {}, 9, scoped)

    def test_unbound_peer_observable_mismatch_cannot_refute(self):
        self.assertEqual(self.vote(), "unresolved")
        with self.assertRaisesRegex(ValueError, "original measurement"):
            self.vote(dict(self.q, independent=True), dict(self.row, independent=True))
        with self.assertRaisesRegex(ValueError, "final reading"):
            self.vote(row=dict(self.row, raw_value=10))
        with self.assertRaisesRegex(ValueError, "original measurement"):
            self.vote(dict(self.q, expected=9))
        for i in (0, False, True, 2, 3):
            with self.subTest(i=i), self.assertRaises(ValueError):
                self.vote(dict(self.q, operand=["part", i, ["color", 0, 0]]))

    def test_shared_missing_and_unique_known_ownership(self):
        self.claim["claims"][1].update(source_color=10, missing=[[0, 0]], unbound=False)
        self.claim["overlap"] = [[0, 0]]
        table = joint_recovery_ports(self.claim, self.frame)
        self.assertEqual(table, {(1, 0, 0): (10, False), (2, 0, 0): (10, False), (1, 1, 0): (10, True)})
        self.assertEqual(self.vote(), "unresolved")
        q = dict(self.q, operand=["part", 1, ["color", 1, 0]], independent=True)
        self.assertEqual(self.vote(q, dict(self.row, independent=True)), "refuted")
        self.assertEqual(self.vote(q, dict(self.row, independent=True, applicability="unknown"), False), "unresolved")
        self.claim["overlap"] = []
        with self.assertRaisesRegex(ValueError, "shared writes"):
            self.vote()

    def test_tampered_original_source_or_declaration(self):
        q = self.q
        self.claim["recovery"] = [deepcopy(q)]
        self.assertTrue(endpoint_port_matches(self.claim, q, 0))
        self.assertFalse(endpoint_port_matches(self.claim, dict(q, independent=True), 0))
        self.claim["claims"][0]["source_color"] = 9
        with self.assertRaisesRegex(ValueError, "original role or pixel"):
            self.vote()
