"""Deliberately break one correspondence, label or boundary at a time."""
from itertools import combinations, product
import unittest

import numpy as np

from scripts import v22_motion_revisions as m


class MotionRevisions(unittest.TestCase):
    def test_minimal_joint(self):
        rows = list(product(range(2), repeat=3))
        # Independent oracle, including the constant function and all
        # 256 Boolean labellings of the three-column domain.
        for cube in product((1, 2), repeat=len(rows)):
            minimal = []
            for width in range(4):
                for key in combinations(range(3), width):
                    if any(set(p) <= set(key) for p in minimal):
                        continue
                    if not any(cube[i] != cube[j] and all(rows[i][k] == rows[j][k] for k in key)
                               for i, j in combinations(range(len(rows)), 2)):
                        minimal.append(key)
            proof = m.project(rows, cube, rows[-1])
            self.assertEqual(proof["status"], "defined")
            self.assertEqual(proof["answer"], cube[-1])
            self.assertEqual([tuple(i - 1 for i in alt["key"]) for alt in proof["alternatives"]], minimal)
            for alt in proof["alternatives"]:
                for omit, (a, b) in zip(alt["key"], alt["deletions"], strict=True):
                    self.assertNotEqual(cube[a - 1], cube[b - 1])
                    self.assertTrue(all((rows[a - 1][i - 1] != rows[b - 1][i - 1]) == (i == omit)
                                        for i in alt["key"]))

    def test_completeness_and_query(self):
        samples = [(4, 4), (7, 7)]
        self.assertEqual(m.project(samples, [1, 2], (4, 7))["status"], "disagreement")
        self.assertEqual(m.project(samples, [1, 2], (4, 9))["status"], "outside_image")
        self.assertEqual(m.project(samples, [1, 2], (4, 4))["aliases"], [[1, 2]])
        self.assertEqual(m.project(samples, [1, 2], (None, None))["status"], "missing_read")
        self.assertEqual(m.project([(3,), (3,)], [1, 2], (3,))["status"], "inseparable")
        with self.assertRaises(ValueError):
            m.project(samples, [1], (4, 4))

    def test_complete_command_and_source(self):
        v = m.MotionReview()
        original = np.array([[2, 3, 0, 0, 0, 0]], dtype=np.uint8)
        moved = np.roll(original, 2)
        c = (6, 2, 3)
        v.observe("1", c, original, moved)
        plan = v.plan("a", "1", moved, [c, (6, 2, 1), c], {})
        self.assertFalse(plan["control"])
        self.assertIsNone(plan["trial"])
        item = next(r for r in plan["models"] if r["seed"]["kind"] == "union")
        self.assertEqual([r["command"] for r in item["predictions"]], [c])
        result = m.measure(plan, c, moved, [np.roll(moved, 2)])
        self.assertTrue(all(r["correct"] for r in result["details"]))
        self.assertTrue(all(r["state"] == "withdrawn"
                            for r in v.plan("a", "1", moved, [c], {}, {"1"})["models"]))
        with self.assertRaises(ValueError):
            v.plan("a", "1", original, [c], {})
        with self.assertRaises(ValueError):
            v.observe("1", c, moved, moved)
        with self.assertRaises(ValueError):
            v.plan("a", "2", moved, [c], {})
        item["seed"]["offsets"].pop()
        with self.assertRaises(ValueError):
            m.measure(plan, c, moved, [original])

    def test_temporary_parts_and_cut(self):
        image = np.array([[2, 0, 2], [0, 2, 0], [2, 0, 2]], dtype=np.uint8)
        joined = np.full(image.shape, 2, dtype=np.uint8)
        calls = [r for r in m.bridges(image, [joined, image]) if r["color"] == 2]
        self.assertEqual([(r["arity"], len(r["groups"]), r["fresh"]) for r in calls],
                         [(4, 5, [2, 4, 6, 8])])
        self.assertFalse(m.bridges(image, [image]))
        revision = m.split_problem(dict(colors=[1, 2, 3]), ((2, 0), (2, 0), (-2, 0)))
        self.assertEqual(revision["split"]["solutions"], [[2, 3]])
        self.assertEqual(revision["protect"], [[1, 2]])
        self.assertIsNone(m.split_problem(dict(colors=[1, 2]), ((2, 0), None)))
