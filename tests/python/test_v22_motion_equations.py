from itertools import combinations, product
import unittest

import numpy as np

from scripts.v22_motion_equations import member_equations
from scripts.v22_motion_revisions import MotionReview, discover, sites


def exact(a, b):
    alphabet = sorted(set(a.ravel()) | set(b.ravel()))
    allowed = set()
    for k in range(1, len(alphabet) + 1):
        for colors in combinations(alphabet, k):
            left = np.argwhere(np.isin(a, colors))
            right = np.argwhere(np.isin(b, colors))
            if len(left) != len(right) or not len(left):
                continue
            delta = right[0] - left[0]
            if any(delta) and np.array_equal(left + delta, right):
                step = tuple(map(int, reversed(delta)))
                if not any(s == step and set(small) < set(colors) for s, small in allowed):
                    allowed.add((step, colors))
    return allowed


class MemberSupport(unittest.TestCase):
    def test_small_complete_and_nonsquare(self):
        r = np.random.default_rng(78)
        images = [np.array(row, dtype=np.uint8).reshape(1, 3) for row in product(range(3), repeat=3)]
        for inputs in (product(images, repeat=2), r.integers(5, size=(100, 2, 3, 5), dtype=np.uint8)):
            for before, after in inputs:
                cases = member_equations(before, after)
                self.assertEqual({(row["step"], tuple(c)) for row in cases for c in row["classes"]},
                                 exact(before, after))
                for row in cases:
                    x, y = row["step"]
                    h, w = before.shape
                    self.assertEqual(sum(n for _, _, n in row["occurrences"]),
                                     2 * w * h - (h - abs(y)) * (w - abs(x)))

    def test_cyclic_reassignment_without_singletons(self):
        before = np.asarray([[1, 2, 3, 0, 0, 0, 0]], np.uint8)
        after = np.asarray([[0, 0, 0, 2, 3, 1, 0]], np.uint8)
        evidence = []
        seeds = list(discover(before, after, sites(before), sites(after), evidence=evidence))
        origins = [e for s, e in zip(seeds, evidence, strict=True) if s["colors"] == [1, 2, 3]]
        self.assertEqual([(r["method"], r["step"], len(r["tree"])) for r in origins], [("minimal", (3, 0), 2)])
        review = MotionReview()
        cmd = (2, -1, -1)
        review.observe("v", cmd, before, after)
        issued = review.plan("root", "v", after, [cmd], {})
        joint = next(m for m in issued["models"] if m["seed"]["colors"] == [1, 2, 3])
        ref = joint["evidence"]["ref"]
        self.assertNotEqual(ref, origins[0]["ref"])
        withdrawn = review.plan("root", "v", after, [cmd], {}, {ref})
        self.assertTrue(all(m["state"] == "withdrawn" and not m["predictions"]
                            for m in withdrawn["models"] if m["id"] == joint["id"]))

    def test_generation_by_parallel_and_necessary_sources(self):
        a = np.asarray([[1, 2, 0, 0, 0]], np.uint8)
        b = np.asarray([[0, 0, 1, 2, 0]], np.uint8)
        c = np.asarray([[2, 1, 0, 0, 0]], np.uint8)
        review = MotionReview()
        review.observe("p", (1, -1, -1), a, b)
        review.observe("q", (2, -1, -1), b, c)

        def group(invalid):
            order = review.plan("root", "q", c, [], {}, invalid)
            joint, = (m for m in order["models"] if m["seed"]["colors"] == [1, 2])
            return joint
        first = group(set())
        self.assertEqual((first["roots"], first["evidence"]["method"]), ([1, 2], "parallel"))
        second = group({"p"})
        self.assertEqual((second["roots"], second["evidence"]["method"]), ([2], "minimal"))
        self.assertEqual(second["id"], first["id"])
        self.assertEqual(group({"p", "q"})["state"], "withdrawn")
