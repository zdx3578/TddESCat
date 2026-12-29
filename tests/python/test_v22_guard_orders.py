"""Blind deletion and finite order checks use only actually signed ports."""
from copy import deepcopy
from unittest import TestCase

import numpy as np

from scripts.v22_generated_reads import Prefix, original
from scripts.v22_guard_orders import cuts, joint_order, paid_effect


def setup():
    samples = []
    for i, (a, b) in enumerate(((0, 0), (0, 1), (1, 0), (1, 1))):
        prior = np.array([a, b, 0, 0, 0], dtype=np.uint8)
        changed = prior.copy()
        changed[2:4] = 2 if a == b else 3
        samples.append(original(dict(event_id=f"e{i+1}", before_ref=f"e{i}"), [1, -1, -1], prior, [changed]))
    prefix = Prefix(samples, np.zeros((1, 5), dtype=np.uint8), [1, -1, -1])
    proof = dict(status="complete", guards=[[0, 1, 0], [0, 2, 0]], aliases=[[[0, 1, 0]], [[0, 2, 0]]],
                 keys=[[1, 2]], witnesses=[[[1, 3], [2, 2]]])
    row = dict(status="known", prior=0, value=2, support=[1], sites=[3, 4], conditions=proof, id="r")
    return prefix, row


class Orders(TestCase):
    def test_joint_distinguishes_two_actual_outcomes_which_neither_axis_can_read(self):
        prefix, row = setup()
        order = joint_order(prefix, row, [1, 2])
        self.assertEqual(order["blocks"], [1, 2, 2, 4])
        self.assertEqual(order["strict"], True)
        self.assertEqual(order["omitted"], 0)
        self.assertEqual(order["support"], 4)
        self.assertEqual(len(order["witnesses"]), 2)
        self.assertRaises(ValueError, joint_order, prefix, row, [1, 1])

    def test_common_quotient_can_retain_nonconstant_support_and_cannot_add_missing_inputs(self):
        prefix, row = setup()
        for c in range(2):
            sample = deepcopy(prefix.samples[c])
            sample.event = f"e{5+c}"
            sample.before = f"e{4+c}"
            sample.prior[:2] += 5
            prefix.samples += (sample,)
        self.assertEqual(joint_order(prefix, row, [1, 2])["blocks"], [2, 3, 4, 6])
        row["conditions"]["guards"][0][0] = 1
        other = joint_order(prefix, row, [1, 2])
        self.assertEqual((other["support"], other["omitted"]), (5, 1))

    def test_one_guard_two_positions_and_a_missing_binding_are_separate_charges(self):
        prefix, row = setup()
        claims = list(cuts(prefix, row))
        self.assertEqual(len(claims), 2)
        self.assertEqual([c["status"] for c in claims], ["required"]*2)
        self.assertEqual([c["loss"] for c in claims], ["output"]*2)
        correct = paid_effect(row, np.array([0, 0, 2, 0, 0], dtype=np.uint8))
        self.assertEqual(correct["correct"], 1)
        self.assertEqual(correct["wrong"], 1)
        self.assertEqual(correct["to_hold_wrong"], 1)
        self.assertEqual(correct["to_hold_right"], 1)
        self.assertEqual(paid_effect(row, None), dict(boundary=2))
        row["conditions"]["witnesses"][0][0][1] = 2
        self.assertRaises(ValueError, list, cuts(prefix, row))

    def test_substitution_and_incomplete_evidence_never_earn_necessity(self):
        prefix, row = setup()
        proof = row["conditions"]
        proof["aliases"][0].append([0, 5, 0])
        with self.assertRaises(ValueError):
            list(cuts(prefix, row))
        for s in prefix.samples:
            s.prior[4] = s.prior[0]
        prefix.columns.clear()
        self.assertEqual(list(cuts(prefix, row))[0]["status"], "alias")

    def test_another_published_key_can_survive_without_a_direct_alias(self):
        prefix, row = setup()
        for s in prefix.samples:
            s.prior[4] = int(any(s.prior[:2]))
        proof = row["conditions"]
        proof["guards"].append([0, 5, 0])
        proof["aliases"].append([[0, 5, 0]])
        proof["keys"].append([3])
        proof["witnesses"].append([[3, 3]])
        self.assertEqual([c["status"] for c in cuts(prefix, row)], ["key", "key", "key"])
