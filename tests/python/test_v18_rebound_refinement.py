"""Finite labelled maps and external variations only. No game traces."""

import itertools
import unittest

from scripts.v14_public_validation import semantic_digest
from scripts.v18_rebound_preparation import (
    matches_by_binding, rebound_contrast, rebound_difference, rebound_family,
)
from tests.python.test_v18_rebound_preparation import edge


class ReboundRefinementTest(unittest.TestCase):
    def test_identity_keeps_joint_roles_and_the_history_and_ignores_port_order(self):
        c = dict(producer=dict(id=2), consumer=dict(id=1),
                 ports=[dict(output_port=i, input_port=3-i) for i in (1, 2)])
        written, used = [edge(1, 3), edge(2, 4)], [edge(4, 6), edge(3, 5)]

        def key(condition=c, a=written, b=used, attempt=1, prefix=(1, -1, -1)):
            return rebound_family(attempt, prefix, condition, a, b)

        self.assertEqual(key(), "f9f10a63a8405c432211d5fce124bae0ed07fb9daf7c3b02d3817e557976011e")
        self.assertEqual(key(), key(dict(c, ports=c["ports"][::-1])))
        self.assertNotEqual(key(), key(prefix=(2, -1, -1)))
        self.assertNotEqual(key(), key(attempt=2))
        for field in (dict(family="other"), dict(before=[0]), dict(after=[9]), dict(values=[-1])):
            self.assertNotEqual(key(), key(a=[dict(written[0], **field), written[1]]))
            self.assertNotEqual(key(), key(b=[dict(used[0], **field), used[1]]))

    def test_external_variation_is_canonical_and_unambiguous(self):
        base = rebound_difference([(1, 2, 4, 5, 6), (2, 1, 1, 3, 4)])
        self.assertEqual(semantic_digest(base), "d46ecf76ae075a90874f0f47c08399d2abb121a7afe515932542f73e59f82950")
        self.assertEqual(base, rebound_difference([(2, 1, 1, 3, 4), (1, 2, 2, 5, 6), (1, 3, 4, 5, 6)]))
        for case in ([], [(1, 3, 2, 5, 6)], [(1, 2, 2, 5, 5)], [(1, 2, 3, 5, 6), (1, 3, 3, 5, 7)]):
            with self.assertRaises(ValueError):
                rebound_difference(case)
        self.assertIsNone(rebound_contrast([(0, 0, 2, 1)], [(0, 0, 3, 1)], False))

    def test_every_admitted_edge_decreases_a_finite_measure(self):
        # Enumerate all foreground/background masks with two possible
        # altered colors at each of three external coordinates.
        def changes(row):
            return [(i, 0, 0, v) for i, v in enumerate(row) if v]

        masks = list(itertools.product(range(3), repeat=3))
        for a, b, used in itertools.product(masks[1:], masks, (False, True)):
            old, current = changes(a), changes(b)
            proposal = rebound_contrast(old, current, used)
            shrink = any(b) and a != b and all(not y or y == x for x, y in zip(a, b))
            one = not used and sum(x != y for x, y in zip(a, b)) == 1 and all(
                bool(x) == bool(y) for x, y in zip(a, b))
            expected = "smaller_uncontrolled" if shrink else "single_change" if one else None
            self.assertEqual(proposal, expected)
            if proposal:
                self.assertLess(len(current) + int(not (used or one)), len(old) + int(not used))

    def test_change_of_local_matching_is_bound_to_both_ports(self):
        bindings = [[1, 2], [2, 1]]
        partial = matches_by_binding(bindings, [3, 0])
        self.assertEqual(partial, matches_by_binding(bindings[::-1], [0, 5]))
        self.assertNotEqual(partial, matches_by_binding(bindings, [0, 3]))
        with self.assertRaises(ValueError):
            matches_by_binding(bindings, [3])
        with self.assertRaises(ValueError):
            matches_by_binding(bindings[:1] * 2, [3, 0])
