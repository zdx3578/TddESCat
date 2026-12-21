"""Check symmetry reduction against labeled trajectories and reject unsupported probes."""
from itertools import combinations, product
import unittest

from scripts.v21_permutation_plans import corners, shortest, verify_plans


class PermutationPlans(unittest.TestCase):
    def test_distances_agree_with_labeled_trajectories(self):
        a, b, c, d = sites = [(1, 1), (3, 1), (5, 1), (3, 3)]
        laws = [dict(ring=[a, b, c], shift=-1), dict(ring=[b, d], shift=1)]
        transitions = [{a: c, c: b, b: a}, {b: d, d: b}]
        for start in combinations(sites, 2):
            paths = {}
            for depth in range(6):
                for path in product((1, 2), repeat=depth):
                    labels = start
                    for i in path:
                        labels = tuple(transitions[i-1].get(p, p) for p in labels)
                    paths.setdefault(tuple(sorted(labels)), list(path))
            for goal in combinations(sites, 2):
                result = shortest(start, goal, laws)
                self.assertEqual(result["status"], "reached")
                self.assertEqual(result["path"], paths[tuple(sorted(goal))])
                self.assertLessEqual(result["states"], 6)
        self.assertEqual(shortest([a], [d], laws[:1])["status"], "unreachable")
        self.assertEqual(shortest([a], [d], laws, limit=1), dict(status="limited", path=[], states=1))

    def test_marker_requires_four_consistent_corners(self):
        boxes = {(x, y, 1, 1, 2) for x in (1, 4) for y in (1, 4)}
        self.assertEqual(corners(boxes, (2, 2), (2, 2), 2), (1, 1))
        self.assertIsNone(corners(boxes, (2, 2), (2, 2), 1))
        for b in boxes:
            self.assertIsNone(corners(boxes - {b}, (2, 2), (2, 2), 2))

    def test_reject_unwitnessed_and_control_offers(self):
        session = dict(permutation_plan_version=1, response_operator_version=5, frozen=False)
        q = dict(action=dict(id=6, x=2, y=2), source="intervention", reason="probe_visible_object",
                 control=False, permutation_probe=dict(purpose="test_composition", plans=[]))
        decision = dict(task_arbitration=dict(candidates=[q]), query_batch={})
        for q["control"] in (True, False):
            with self.assertRaises(ValueError):
                verify_plans(session, decision, {}, None, [])
        q.pop("permutation_probe")
        verify_plans(session, decision, {}, None, [])
        with self.assertRaises(ValueError):
            verify_plans(dict(session, response_operator_version=4), decision, {}, None, [])
