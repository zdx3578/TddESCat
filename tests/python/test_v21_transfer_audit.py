from copy import deepcopy
import unittest

import numpy as np

from scripts.v21_transfer_audit import check_common_transfer, next_count


class MemberTransferTests(unittest.TestCase):
    def setUp(self):
        self.image = np.array([[1, 2, 3, 5, 4]], dtype=np.uint8)
        self.action = [6, 4, 0]
        groups = [[[0, 0]], [[1, 0]], [[2, 0]]]
        move = [2, 3, 1]
        self.final = {(0, 0, 1, 3), (1, 0, 2, 1), (2, 0, 3, 2)}
        history = self.image.copy()
        history[0, :3] = [3, 1, 2]
        self.data = {"a": (self.action, self.image, history), "b": (self.action, self.image, self.image)}
        self.record = dict(mode="direct", trigger=[[4, 0]], pigment=4, command=self.action,
                           reads=["a", "b"], sources=["a"], groups=groups, move=move,
                           rule=dict(members=groups, move=move, sources=["a"]),
                           region=[*groups, [[3, 0]]], side="hold",
                           series=dict(mode="hold", indices=["a"]), anchors=[[3, 0]], witnesses=["b"],
                           edits=[[0, *row] for row in self.final], held=[[0, 3, 0, 5, 5]],
                           prior=[[3, 0, 5, 1]], removals=[dict(edit=[3, 0, 5, 1], reason="outside_motion")],
                           reconciliation=dict(overlap=1, agreed=0, opposed=[[3, 0, 5, 1]]))

    def check(self, record, data=None):
        check_common_transfer(record, self.image, self.action, self.final, {"a", "b"},
                              self.data if data is None else data)

    def test_reject_false_binding_or_consequence(self):
        self.check(self.record)
        for delta in (dict(trigger=[[2, 0]]), dict(command=[6, 1, 0]), dict(pigment=8),
                      dict(witnesses=["a"], anchors=[[1, 0]]), dict(witnesses=[]),
                      dict(held=[]), dict(reads=["a"]), dict(anchors=[[3, 1]]),
                      dict(edits=[]), dict(move=[2, 1, 2]), dict(move=[3, 1, 2]),
                      dict(mode="inactive"), dict(mode="translated"), dict(side="advance"),
                      dict(removals=[dict(edit=[3, 0, 5, 1], reason="residual")]),
                      dict(reconciliation=dict(overlap=1, agreed=1, opposed=[]))):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                self.check(dict(self.record, **delta))
        data = deepcopy(self.data)
        data["b"][2][0, 3] = 9
        with self.assertRaises(ValueError):
            self.check(self.record, data)
        with self.assertRaises(ValueError):
            self.check(self.record, {"a": self.data["a"]})

    def test_external_clock(self):
        self.assertEqual(next_count([2, 2, 2]), 2)
        self.assertIsNone(next_count([0, 0, 4]))
        self.assertEqual(next_count([0, 1, 0, 1]), 0)
