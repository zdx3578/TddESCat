"""Local algebra and guards only. Synthetic arrays never enter any SDK result."""

from collections import Counter
from copy import deepcopy
from itertools import combinations, product
import unittest

import numpy as np

from scripts.v21_common_bindings import verify_shared_selection
from tests.bench.v21_competing_check import options, visit
from tests.bench.v21_competing_forecast import GuardedCommands, conditional
from tests.bench.v21_competing_graphs import Graphs, check, extreme, images, mass, normalize, unique
from tests.bench.v21_competing_policy import closed_set, preserving
from tests.python.test_v21_common_bindings import fixture, side


def sole():
    plan, history = fixture(scale=3)
    claim, = plan["shared_bindings"]
    claim.update(evidence="repeated_coordinate", aliases=[claim["command"]])
    history["b"] = (claim["command"], *history["b"][1:])
    return plan, history


class Repeated(unittest.TestCase):
    def test_distinct_inputs_at_same_measured_point(self):
        p, h = sole()
        verify_shared_selection(*side(p), h)

    def test_cannot_borrow_multi_click_or_center(self):
        for changed in (dict(evidence="unrelated"), dict(aliases=[[6, 1, 2], [6, 2, 3]]),
                        dict(command=[6, 2, 2]), dict(sources=["a"])):
            p, h = sole()
            p["shared_bindings"][0].update(changed)
            with self.assertRaises(ValueError):
                verify_shared_selection(*side(p), h)

    def test_duplicated_input_has_no_license(self):
        p, h = sole()
        key, old, new = h["a"]
        repeated = {"a": h["a"], "r": ([1, -1, -1], new, old), "b": (key, old, new)}
        p["reference"] = new.ravel(order="F").tolist()
        with self.assertRaisesRegex(ValueError, "duplicated input"):
            verify_shared_selection(*side(p), repeated)

    def test_in_scope_noop_is_a_counterexample(self):
        p, h = sole()
        key, _, new = h["b"]
        h["c"] = (key, new, new)
        with self.assertRaises(ValueError):
            verify_shared_selection(*side(p), h)


class CommonSuccessors(unittest.TestCase):
    op = normalize([([1, 2], [3, 4]), ([3, 4], [1, 2])])

    def test_unordered_occupants_remove_identity(self):
        self.assertEqual(mass(self.op), 4)
        self.assertEqual(unique(self.op, (1, 2)), (3, 4))
        self.assertIsNone(unique(self.op, (1, 3)))
        graph = Graphs(None).build(4, (3, 4), (self.op,))
        result = graph.shortest((1, 2))
        self.assertEqual(result["keys"], [1])
        self.assertEqual(result["stable"]["at"], 1)
        self.assertIsNone(graph.shortest((1, 3)))

    def test_extremes_independent_of_enumeration(self):
        cols = [dict(sources=x, targets=y) for x, y in self.op]
        variants, = options(dict(operations=[dict(blocks=cols, alternatives=4, move=[3, 4, 1, 2])]), 4)
        for n in range(1, 5):
            for state in combinations(range(1, 5), n):
                all_images = [tuple(sorted(p[i-1] for i in state)) for p in variants]
                self.assertEqual((min(all_images), max(all_images)), extreme(self.op, state))

    def test_public_partition_exhaustive_and_exact(self):
        for values in product(range(2), repeat=4):
            outcomes = images(self.op, values, 4)
            self.assertEqual(sum(mass(split) for split in outcomes.values()), 4)
            for reading, split in outcomes.items():
                self.assertEqual(conditional(self.op, values, reading), split)
        self.assertIsNone(images(self.op, (1, 2, 3, 4), 3))
        with self.assertRaises(ValueError):
            conditional(self.op, (1, 2, 3, 4), (3, 4, 1, 1))

    def test_separating_cut_and_unknown(self):
        cut, _ = closed_set((self.op,), (1,), (2,), 4, 100)
        self.assertIn(1, cut)
        self.assertNotIn(2, cut)
        policy = Graphs(None).build(4, (2,), preserving((self.op,), cut))
        self.assertIsNone(policy.shortest((1,)))
        self.assertIsNone(closed_set((self.op,), (1,), (2,), 4, 0)[0])
        with self.assertRaises(ValueError):
            Graphs(None, limit=5).build(4, (1, 2), (self.op,))

    def test_tampered_projection_distance_or_preimage(self):
        op = normalize([([1], [2]), ([2], [3]), ([3], [1])])
        graph = Graphs(None).build(3, (3,), (op,)).graph
        rows = ("agreement 1 2 3\njoint 3\npreimage 2\npreimage 1\npreimage 3\n"
                "distances 2 1 0\ncomplete\n")
        self.assertEqual(check(graph, rows, Counter()), [[2, 1, 0]])
        for a, b in (("1 2 3", "1 2 2"), ("joint 3", "joint 1"), ("preimage 2", "preimage 1"),
                     ("2 1 0", "1 1 0")):
            with self.assertRaises(ValueError):
                check(graph, rows.replace(a, b), Counter())

    def test_no_coverage_credit_for_unissued_suffix(self):
        node = dict(kind="unresolved", covered=1, worlds=1, worst=0, total_steps=0)
        with self.assertRaises(ValueError):
            visit(node, (1, 2), [[(1, 2)]], dict(color=1), Counter())


class Guard(unittest.TestCase):
    model = dict(extent=[1, 3], members=[[[0, 0]], [[1, 0]]], bindings=[[1, -1, -1], [2, -1, -1]],
                 question=dict(color=3, refs=[dict(site=2, pixels=[[2, 0]])]),
                 selected=dict(kind="read", key=1, children=[
                     dict(reading=dict(values=[3, 4]), next=dict(kind="tail", keys=[2])),
                     dict(reading=dict(values=[4, 3]), next=dict(kind="unresolved"))]))

    def run_case(self, row):
        cmd = GuardedCommands(deepcopy(self.model))
        it = iter(cmd)
        self.assertEqual(next(it), [1, -1, -1])
        cmd.observe(np.array([[row]], dtype=np.uint8))
        return list(it), cmd.verdict

    def test_matched_branch(self):
        self.assertEqual(self.run_case([3, 4, 3]), ([[2, -1, -1]], "licensed_suffix"))
        self.assertEqual(self.run_case([4, 3, 3]), ([], "no_suffix"))

    def test_unknown_observation_or_lost_reference_stops(self):
        self.assertEqual(self.run_case([3, 4, 0]), ([], "counterexample"))
        self.assertEqual(self.run_case([3, 2, 3]), ([], "counterexample"))

    def test_missing_readback_cannot_continue(self):
        commands = iter(GuardedCommands(self.model))
        next(commands)
        with self.assertRaises(ValueError):
            next(commands)
