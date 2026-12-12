"""Finite permutation and group constraints only."""

from itertools import product
import unittest

from scripts.v14_public_validation import ordered_control_groups, ordered_control_result


class OrderedControlTests(unittest.TestCase):
    def test_commands_and_independent_groups(self):
        a, b = (6, 1, 0), (6, 0, 1)
        for inverse, n in product((False, True), (1, 2)):
            probes = [(a, b), (b, a)][inverse][:n]
            sequence = (b, a, b, *probes)
            groups = list(range(len(sequence)))
            self.assertTrue(ordered_control_groups(sequence, groups, n, inverse))
            for k in range(len(sequence)):
                if inverse and n == 1 and k == 1:
                    continue  # No second command yet.
                altered = list(sequence)
                altered[k] = (6, 1, 1)
                with self.assertRaises(ValueError):
                    ordered_control_groups(altered, groups, n, inverse)
            self.assertFalse(ordered_control_groups(sequence, [*groups[:-1], 0], n, inverse))
            with self.assertRaises(ValueError):
                ordered_control_groups(sequence, [1, *groups[1:]], n, inverse)
        with self.assertRaises(ValueError):
            ordered_control_groups([a]*5, range(5), 2, True)

    def test_unread_and_dependent_precede_comparison(self):
        for n, unchanged, same in product((1, 2), (False, True), (False, True)):
            self.assertEqual(ordered_control_result(n, False, True, unchanged, same),
                             ("pending", "ordered_control_unread"))
            self.assertEqual(ordered_control_result(n, True, False, unchanged, same),
                             ("resolved", "ordered_control_training_group"))
            if n == 1:
                reason = "ordered_input_observed" if unchanged else "ordered_input_changed"
            else:
                reason = "same_ordered_endpoint" if same else "different_ordered_endpoint"
            self.assertEqual(ordered_control_result(n, True, True, unchanged, same), ("resolved", reason))
