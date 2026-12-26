"""Small disjoint controls for target-driven transport and common-source selection."""

from collections import Counter
from itertools import product
import os
import unittest

from tests.bench import v21_control_extensions_check as check
from tests.bench import v21_control_extensions_classes as classes
from tests.bench import v21_control_extensions_freeze as freeze
from tests.bench import v21_control_extensions_proofs as proofs
from tests.bench import v21_control_extensions_scope as scope
from tests.bench import v21_control_extensions_terms as terms
from tests.bench.v21_target_control_terms import Evidence, Goal, Ledger
from tests.python.test_v21_target_control import fixture


def example(n, a, b):
    return Evidence(n, (6, 0, 0), (6,), len(a), 1, bytes(a), bytes(b))


def projection(events, readings, goal):
    atoms = {}
    frame = bytes(readings)
    relation = classes.relation(events, frame, goal, atoms)
    codes = [classes.class_code(k) for k in atoms]
    relation.update(classes.restore(relation, codes, frame, goal))
    check.origin(relation, events, frame, goal, Counter())
    return relation


def balanced():
    return [example(1, [1, 1, 2, 2, 3, 7], [2, 2, 1, 1, 7, 7]),
            example(2, [4, 4, 5, 5, 6, 7], [5, 5, 4, 4, 7, 7])]


class Origins(unittest.TestCase):
    def test_permutation_ambiguity_and_external_residue(self):
        roles = projection(balanced(), [9, 9, 11, 11, 4, 7], {0: (9, 11), 2: (11, 9)})
        self.assertEqual(roles["resolved"], [[0, 11], [1, 11], [2, 9], [3, 9]])
        self.assertTrue(roles["complete"])
        self.assertEqual(len(roles["retained"]), 2)
        self.assertTrue(all(len(roles["labels"][i]["donors"]) == 2 for i in roles["retained"]))

    def test_recover_only_a_tied_class_with_a_common_reading(self):
        roles = projection(balanced(), [9, 8, 11, 11, 4, 7], {0: (9, 11), 2: (11, 9)})
        self.assertFalse(roles["complete"])
        self.assertEqual(roles["resolved"], [[0, 11], [1, 11]])
        self.assertEqual(len(roles["disputed"]), 1)

    def test_imbalance_propagates_to_connected_sites(self):
        roles = projection([example(1, [1, 2, 3], [9, 1, 2]), example(2, [2, 3, 4], [8, 2, 3])],
                           [7, 0, 2], {1: (0, 7)})
        self.assertFalse(roles["complete"])
        self.assertFalse(roles["retained"])

    def test_missing_target_and_contradictory_multiplicity(self):
        roles = projection(balanced(), [9, 9, 11, 11, 4, 7], {5: (7, 11)})
        self.assertEqual(roles["missing"], [5])
        self.assertEqual(classes.class_code((1, 2, (4,), (4,))), 2)
        self.assertRaises(ValueError, classes.class_code, (1, 1, (3, 5), (3,)))

    def test_tampered_roles_are_detected(self):
        frame = bytes([9, 9, 11, 11, 4, 7])
        purpose = {0: (9, 11)}
        role = projection(balanced(), frame, purpose)
        role["resolved"].pop()
        self.assertRaises(ValueError, check.origin, role, balanced(), frame, purpose, Counter())

    @unittest.skipUnless(os.getenv("V21_HISTORY_GAP") and os.getenv("V21_HISTORY_ROOTS"), "requires GAP and CAP")
    def test_native_cardinality_pullback_and_equalizer(self):
        a = list(product((2, 3), (2, 3), [(4,), (3, 5)], [(), (3,), (4,), (3, 4)]))
        self.assertEqual(classes.native(a, os.environ["V21_HISTORY_GAP"], os.environ["V21_HISTORY_ROOTS"])["codes"],
                         [classes.class_code(v) for v in a])


class Contacts(unittest.TestCase):
    def test_probe_is_a_member_and_uses_an_xy_tie_break(self):
        self.assertEqual(scope.representative([1, 4, 6, 9], 4), (0, 1))
        self.assertEqual(scope.representative([3, 4, 8, 9], 5), (3, 0))

    def test_trigger_transports_at_new_coordinates_and_sizes(self):
        for width, x, y in ((7, 1, 0), (11, 7, 1)):
            first, q, _ = fixture(width, x, y)
            ledger = Ledger()
            ledger.advance(first)
            ledger.advance(q)
            points = terms.generate(q, {"reason": "fallback"}, ledger)[0]
            active = next(p for p in points if p["command"] == (6, x+1, y))
            self.assertTrue(any(i["whole"] for i in active["aligned"]))
            self.assertFalse(terms.generate(q, {"reason": "local"}, ledger)[0])
            self.assertFalse(terms.generate(dict(q, menu=[1, 2]), {"reason": "fallback"}, ledger)[0])
            ledger.advance(dict(q, step=3, segment=2))
            self.assertFalse(terms.generate(dict(q, step=3, segment=2), {"reason": "fallback"}, ledger)[0])

    def test_signed_axis_exchanges_and_colour_binding(self):
        e = example(1, [1, 3, 7], [3, 7, 1])
        goal = Goal("fixed", {0: (6, 5), 1: (8, 6)})
        t = terms.FrameMap(3, 1, terms.BASES.index((-1, 0, 0, 1)), 2, 0)
        self.assertTrue(all(t.backward(t.forward(i)) == i for i in range(3)))
        self.assertEqual(terms.pigment(e, goal, t, bytes([6, 8, 5]), True), {7: 6, 1: 5, 3: 8})
        self.assertIsNone(terms.pigment(e, goal, t, bytes([6, 8, 6]), True))

    def test_whole_conflict_and_held_preservation(self):
        writes = [(0, 0, 1, 3), (1, 0, 2, 3), (3, 0, 6, 2)]
        values, conflict, rejected = proofs.supplement(bytes([1, 2, 4, 6]), 4, writes, [(2, 0, 4, 4)], [[0, 8]])
        self.assertEqual(values, {0: 8, 2: 4, 3: 2})
        self.assertEqual(conflict, [0])
        self.assertEqual(set(rejected[0]), {0, 1})

    def test_uncertainty_and_probe_have_separate_permissions(self):
        choices = [dict(code="1", kind="transport", priority=[1], eligible=False)]
        self.assertIsNone(freeze.nominate("regional", choices))
        self.assertEqual(freeze.nominate("challenge", choices), 0)
        choices.append(dict(code="1", kind="current", priority=[2], eligible=True))
        self.assertEqual(freeze.nominate("challenge", choices), 1)
        self.assertIsNone(freeze.nominate("certain", choices))
        choices.append(dict(code="5", kind="origins", priority=[0], eligible=True))
        self.assertEqual(freeze.nominate("certain", choices), 2)
        self.assertEqual(freeze.nominate("current", choices), 1)
        self.assertIsNone(freeze.nominate("retained", choices))
