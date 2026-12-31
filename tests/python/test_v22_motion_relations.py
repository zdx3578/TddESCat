"""The membership query and the equal-displacement query have distinct cuts."""
from itertools import combinations, permutations, product
import unittest

import numpy as np

from scripts.v22_motion_relations import relation_revision
from scripts.v22_operational import digest


class Members(unittest.TestCase):
    def claim(self, a, b, colors, *, event="e2", limit=4096):
        return relation_revision(colors, "body", "equation", event, [1, -1, -1],
                                 np.array([a], np.uint8), np.array([b], np.uint8), limit=limit)

    def test_independent_pixel_oracle(self):
        # A mask is legal iff it selects equal coordinates in the two
        # aligned windows. Test every permutation and mask up to size 5.
        for n in range(2, 6):
            colors = list(range(1, n+1))
            for p in permutations(colors):
                row = self.claim(colors, p, colors)
                if list(p) == colors:
                    self.assertIsNone(row)
                    continue
                self.assertTrue(row["same"])
                self.assertFalse(row["authority"])
                self.assertEqual(row["seal"], digest({k: v for k, v in row.items() if k != "seal"}))
                joint = row["join"]
                labels = joint["projection"]
                self.assertEqual(joint["alphabet"], colors)
                for bits in product((False, True), repeat=n):
                    direct = tuple(bits[c-1] for c in p) == bits
                    projected = all(bits[i] == bits[j] for i, j in combinations(range(n), 2) if labels[i] == labels[j])
                    self.assertEqual(direct, projected)
                for i, j in row["split"]["separate"]:
                    self.assertNotEqual(p.index(i)-i, p.index(j)-j)
                for i, j in row["split"]["protect"]:
                    self.assertEqual(p.index(i)-i, p.index(j)-j)
                for block in joint["blocks"]:
                    self.assertEqual(block["status"], "complete")
                    self.assertIn(block["basis"], block["solutions"])
                    for member, witness in block["deletion"]:
                        left, right, count = joint["rows"][witness-1]
                        self.assertGreater(count, 0)
                        self.assertNotEqual(colors[left-1] == member, p[right-1] == member)

    def test_limited_or_unseen(self):
        a = [1, 2, 3, 0, 0, 0, 0]
        b = [0, 0, 0, 2, 3, 1, 0]
        full = self.claim(a, b, [1, 2, 3])
        other = self.claim(a, b, [1, 2, 3], event="e3")
        self.assertNotEqual(full["seal"], other["seal"])
        self.assertEqual(full["join"]["blocks"][0]["solutions"], [[1, 2], [1, 3], [2, 3]])
        short = self.claim(a, b, [1, 2, 3], limit=1)["join"]["blocks"][0]
        self.assertEqual((short["status"], short["solutions"], short["basis"]), ("limited", [], [1, 2]))
        self.assertIsNone(self.claim([1, 2, 0], [2, 0, 0], [1, 2]))
        partial = self.claim([1, 2, 3, 0, 0], [0, 1, 0, 0, 2], [1, 2, 3])
        self.assertEqual(partial["known"], [1, 2])
        self.assertEqual(partial["split"]["colors"], [1, 2])
        self.assertIsNone(partial["join"])
        invisible = self.claim([1, 0, 0], [0, 2, 0], [1, 2])
        self.assertIsNone(invisible["split"])
        self.assertEqual(invisible["join"]["projection"], [1, 1])
        with self.assertRaises(ValueError):
            self.claim(a, b, [1, 1, 3])
