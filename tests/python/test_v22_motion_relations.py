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


class RelativeOrigins(unittest.TestCase):
    def test_earliest_conflict_and_the_query_are_both_bound(self):
        from scripts import v22_motion_revisions as m
        from scripts.v22_part_coordinates import refine

        cmd = (1, -1, -1)
        same, apart = ((1, 0), (1, 0)), ((3, 0), (-1, 0))

        def piece(slot, a, b, steps):
            return dict(slot=slot, event="e"+str(slot), command=cmd, positions=[a, b],
                        shapes=(((0, 0),), ((0, 0),)), parts=steps)

        first = piece(1, (1, 1), (3, 1), same)
        second = piece(2, (4, 1), (2, 1), apart)
        model = dict(seed=dict(kind="union", marker=None, offsets=[], colors=[1, 2]), pieces=[first, second])
        sites = {1: [(10, 12)], 2: [(8, 12)]}

        def plan(invalid=(), **kw):
            return m.decompose(model, sites, [cmd], invalid, 1, "full", **kw)

        ready = plan()
        h, = ready["hypotheses"]
        r = h["refinement"]
        self.assertEqual(h["parts"], apart)
        self.assertFalse(r["authority"])
        self.assertIsNone(r["old"])
        self.assertEqual(r["precise"]["alternatives"][0]["deletions"], [(1, 2)])
        self.assertEqual(r["query"], [-2, 0])
        self.assertTrue(r["shared"])
        self.assertFalse(h["conditional"])
        self.assertTrue(m.component_outcome(ready, cmd, apart)["refined"]["positions"])
        self.assertFalse(m.component_outcome(ready, cmd, same)["refined"]["conditional"])
        self.assertIsNone(m.component_outcome(ready, cmd, [None, (0, 1)])["refined"]["positions"])
        self.assertEqual(plan([r["ref"]]), plan(refine_parts=False))
        self.assertEqual(plan([r["source"]]), plan(refine_parts=False))
        self.assertEqual(plan(["e2"])["hypotheses"][0]["parts"], same)
        self.assertIsNone(plan(refine_parts=False)["hypotheses"][0]["parts"])
        for damaged in (dict(h, parts=same), dict(h, refinement=dict(r, authority=True))):
            with self.assertRaisesRegex(ValueError, "changed part hypothesis"):
                m.component_outcome(dict(ready, hypotheses=[damaged]), cmd, same)

        def project(second, query, **kw):
            return refine("id", [1, 2], [first, second], query, cmd, None, **kw)["refinement"]

        for name, result in (
            ("outside_image", project(second, {1: [(1, 1)], 2: [(4, 1)]})),
            ("limited", project(second, sites, limit=1)),
            ("disagreement", project(piece(2, (3, 1), (2, 2), apart), {1: [(2, 2)], 2: [(4, 3)]}))
        ):
            self.assertEqual(result["precise"]["status"], name)
            self.assertIsNone(result["anchored"])
        anchored = project(piece(2, (3, 1), (5, 1), apart), {1: [(3, 1)], 2: [(5, 1)]})
        self.assertEqual(anchored["precise"]["status"], "inseparable")
        self.assertEqual(anchored["anchored"]["candidate"], apart)
        self.assertFalse(anchored["anchored"]["authority"])
