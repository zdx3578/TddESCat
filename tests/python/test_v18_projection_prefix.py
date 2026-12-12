"""Bounded finite relations, without a session, actions or environment."""

from copy import deepcopy
import unittest

from tests.bench.check_real_public import checked_projection_prefix, projection_guarantees
from tests.python import test_v18_effect_routes as routes


def prefix(remaining, boundary, terminal):
    return dict(version=1, remaining=remaining, reserved=1, depth=remaining-1,
                boundary=boundary, terminal=terminal)


class ProjectionPrefixTest(unittest.TestCase):
    def setUp(self):
        self.graph = routes.ExperimentalRouteTest()
        self.graph.setUp()
        self.proof = self.graph.proof
        self.inputs = self.proof["projected_inputs"]

    def test_boundary_keeps_every_hidden_successor_and_never_proves_failure(self):
        self.inputs.update(prefix=prefix(2, [3, 4], [2]), frontier=[3, 4])
        for menu in self.proof["enabled"]:
            if menu["state"] in (3, 4):
                menu["actions"] = []
        del self.graph.transitions[1:]
        del self.graph.bindings[1:]
        self.proof["max_work"] = 3
        successors, ranks, missing, interrupted = projection_guarantees(self.proof, prefix_version=1, remaining=2)
        self.assertTrue(missing)
        self.assertFalse(interrupted)
        self.assertEqual(ranks, {frozenset({2}): 0})
        branches, _ = successors({1}, (1, -1, -1))
        self.assertEqual(set(branches.values()), {frozenset({2}), frozenset({3, 4})})
        self.assertEqual(self.graph.plan(2), ("incomplete_route", []))
        for key, value in (("boundary", [3]), ("terminal", [2, 4]), ("reserved", 0),
                           ("depth", 2), ("version", True), ("remaining", 3)):
            bad = deepcopy(self.proof)
            bad["projected_inputs"]["prefix"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                projection_guarantees(bad, prefix_version=1, remaining=2)
        self.inputs["frontier"].pop()
        with self.assertRaises(ValueError):
            self.graph.plan(2)

    def test_foreign_budget_legacy_and_prepared_probe(self):
        self.assertIsNone(self.graph.plan(3)[0])
        projection_guarantees(self.proof, prefix_version=0, remaining=3)
        projection_guarantees(self.proof, prefix_version=1, remaining=2**63-1)
        with self.assertRaises(ValueError):
            projection_guarantees(self.proof, prefix_version=1, remaining=3)
        self.inputs["prefix"] = prefix(3, [], [2])
        self.assertIsNone(self.graph.plan(3)[0])
        self.assertEqual(projection_guarantees(self.proof, prefix_version=1, remaining=3)[1][frozenset({1})], 2)
        with self.assertRaises(ValueError):
            projection_guarantees(self.proof, prefix_version=0, remaining=3)
        with self.assertRaises(ValueError):
            self.graph.plan(2)
        rerouted = dict(self.proof, goal=[3, 4])
        projection_guarantees(rerouted, prepare_comparison=True)
        with self.assertRaises(ValueError):
            projection_guarantees(rerouted)
        self.inputs.update(prefix=prefix(2, [3, 4], [2]), frontier=[3, 4])
        with self.assertRaises(ValueError):  # extra expansion at the budget boundary
            projection_guarantees(self.proof)

    def test_aliases_are_free_and_cycles_do_not_spend_the_shortest_prefix(self):
        # 1,6,7 represent one origin. 3 is reached both directly and via 2.
        # The terminal 4 and the open state 5 arrive on the last allowed edge.
        inputs = dict(prefix=prefix(3, [5], [4]), frontier=[5])
        enabled = {s: {1} if s not in (4, 5) else set() for s in range(1, 8)}
        targets = {1: [2, 3], 2: [3], 3: [1, 4, 5], 6: [2], 7: [3]}
        transitions = {(s, 1): dict(successors=values) for s, values in targets.items()}
        checked_projection_prefix(inputs, enabled, transitions, {6, 7}, {4}, prefix_version=1, remaining=3)
        enabled[5].add(1)
        with self.assertRaises(ValueError):
            checked_projection_prefix(inputs, enabled, transitions, {6, 7}, {4})
