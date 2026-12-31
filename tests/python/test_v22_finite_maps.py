from itertools import product
import unittest

import numpy as np

from scripts.v22_finite_maps import discover
from tests.bench.v22_finite_maps import exhaustive


class PublicMapTests(unittest.TestCase):
    def test_all_small_maps(self):
        frames = [[list(row)] for row in product((0, 1, 3), repeat=3)]
        for before, after in product(frames, repeat=2):
            result = discover(before, after)
            self.assertFalse(result["authority"])
            self.assertEqual({(c["ports"], c["step"], tuple(c["colors"]))
                              for c in result["candidates"]}, exhaustive(before, after))

    def test_color_equality_is_optional(self):
        a = np.array([[0, 1, 2, 0, 0]], dtype=np.uint8)
        b = np.array([[0, 0, 2, 1, 0]], dtype=np.uint8)
        trial = discover(a, b, origin="e/1")
        joint = next(c for c in trial["candidates"] if len(c["colors"]) == 2)
        self.assertFalse(joint["copy"])
        self.assertTrue(joint["shared"])
        self.assertEqual(joint["target"], [(2, 0), (3, 0)])
        self.assertEqual(joint["colors"], [1, 2])
        self.assertNotEqual(trial, discover(a, b, origin="e/2"))
        self.assertEqual(discover(a, b, budget=1)["state"], "pending")
        with self.assertRaises(ValueError):
            discover(a, b, solve=lambda _: [])

    def test_types(self):
        for after in ([[3, 1]], [[0], [0]], [[]], [[False]], [[-1]], [[0.0]]):
            with self.assertRaises(ValueError):
                discover([[0]], after)
