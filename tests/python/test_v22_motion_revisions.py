"""Deliberately break one correspondence, label or boundary at a time."""
from itertools import combinations, product
import unittest

import numpy as np

from scripts import v22_motion_revisions as m


class MotionRevisions(unittest.TestCase):
    def test_tiny_phase_tables(self):
        from tests.bench.v22_bridge_evidence import exhaustive
        self.assertEqual(exhaustive(), {"triples": 23779, "rows": 36, "incomplete": 12})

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

    def test_partial_cubes_preserve_incomparable_keys(self):
        # Sparse historical domains admit dependencies absent from a full
        # Cartesian cube. Compare every 4-row sample, output and new query
        # against exhaustive subsets of the actual quotient columns.
        cube = list(product(range(2), repeat=3))
        for rows in combinations(cube, 4):
            for answers in product((1, 2), repeat=4):
                for query in cube:
                    proof = m.project(rows, answers, query)
                    expected = []
                    for width in range(4):
                        for keys in combinations(range(len(proof["aliases"])), width):
                            if any(set(k) <= set(keys) for k in expected):
                                continue
                            raw = [proof["aliases"][i][0] - 1 for i in keys]
                            if all(answers[i] == answers[j] or any(rows[i][k] != rows[j][k] for k in raw)
                                   for i, j in combinations(range(4), 2)):
                                expected.append(keys)
                    self.assertEqual([tuple(i - 1 for i in alt["key"]) for alt in proof["alternatives"]], expected)

    def test_singleton_and_an_unrelated_joint_key(self):
        answers = [1, 2, 2, 1]
        rows = list(zip(answers, [2, 2, 9, 9], [1, 4, 1, 4], strict=True))
        conflict = m.project(rows, answers, [1, 2, 4])
        self.assertEqual(conflict["status"], "disagreement")
        self.assertIsNone(conflict["answer"])
        self.assertEqual([(a["key"], a["answer"]) for a in conflict["alternatives"]], [([1], 1), ([2, 3], 2)])
        limited = m.project(rows, answers, [1, 2, 4], limit=2)
        self.assertEqual((limited["status"], limited["answer"], limited["checked"]), ("limited", None, 2))
        self.assertEqual(m.project(rows, answers, [2, 2, 4])["answer"], 2)
        with self.assertRaises(ValueError):
            m.project(rows, answers, [2, 2, 4], limit=0)

    def test_independent_construction_and_divergence(self):
        def frame(y, top):
            a = np.zeros((16, 16), np.uint8)
            a[y:y + 4, 6:10] = 2
            a[y if top else y + 3, 6:10] = 1
            return a
        review = m.MotionReview()
        first, middle, last = frame(8, True), frame(4, True), frame(8, False)
        c = (1, -1, -1)
        review.observe("e1", c, first, middle)
        review.observe("e2", (2, -1, -1), middle, last)
        groups = {"e1": "a", "e2": "b"}

        def propose(origins=groups, **kwargs):
            return review.plan("reset", "e2", last, [c], origins, **kwargs)

        proposal = propose()
        trial = proposal["trial"]
        self.assertEqual((trial["kind"], trial["sources"], trial["forecast"]), ("assignment", ["e1", "e2"], []))
        self.assertGreater(trial["guaranteed"], 0)
        self.assertEqual(trial["proof_paths"], [["e1", "e2"]])
        for plan in (propose({}), propose({"e1": "a", "e2": "a"}), propose(remaining=1), propose(protected=True),
                     propose(mode="shadow")):
            self.assertIsNone(plan["trial"])
        self.assertIsNone(m.commitment(proposal, c))
        x = dict(status="defined", sources=["e1"], forecast=[], ref="x")
        y = dict(status="defined", sources=["e2"], forecast=[], ref="y")
        order = dict(version=2, control=False,
                     models=[dict(id=p["ref"], predictions=[dict(command=c, composition=p)]) for p in (x, y)])
        self.assertEqual(m.commitment(order, c)["proof_paths"], [["e1"], ["e2"]])
        y["forecast"] = [[0, 4, 8, 1, 2]]
        self.assertIsNone(m.commitment(order, c))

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

    def test_restoration_is_local_to_the_added_cells(self):
        before = np.array([[2, 0, 2]], dtype=np.uint8)
        joined = np.full_like(before, 2)
        final = np.array([[2, 7, 2]], dtype=np.uint8)
        exact = [b for b in m.bridges(before, [joined, before]) if b["arity"] == 4]
        self.assertTrue(exact[0]["restored"])
        self.assertEqual(exact[0]["unrestored"], [])
        changed = [b for b in m.bridges(before, [joined, final]) if b["arity"] == 8]
        self.assertFalse(changed[0]["restored"])
        self.assertEqual(changed[0]["unrestored"], [2])
        # An unrelated return of the same colour cannot repair the bridge.
        left = np.array([[2, 0, 2, 0, 2]], dtype=np.uint8)
        mid = np.array([[2, 2, 2, 0, 1]], dtype=np.uint8)
        right = np.array([[2, 7, 2, 0, 2]], dtype=np.uint8)
        new = m.bridges(left, [mid, right])
        self.assertEqual([b["unrestored"] for b in new if b["color"] == 2], [[2], [2]])
        self.assertTrue(all(b["restored"] for b in m.bridges(left, [mid, right], version=1)))
        self.assertFalse(m.bridges(before, [joined, before], version=1)[0]["restored"])
        with self.assertRaises(ValueError):
            m.bridges(left, [mid, right], version=0)

    def test_site_windows_and_later_nonrestoration(self):
        before = np.array([[1, 0, 0, 1]], dtype=np.uint8)
        middle = np.array([[1, 1, 1, 1]], dtype=np.uint8)
        partial = np.array([[1, 0, 1, 1]], dtype=np.uint8)
        final = np.array([[1, 5, 0, 1]], dtype=np.uint8)
        frames = [partial, middle, before, middle, final]
        plan = dict(version=2, control=False, models=[])
        x = m.measure(plan, (1, -1, -1), before, frames)
        self.assertNotIn("recovery", m.measure(plan, (1, -1, -1), before, frames, bridge_version=1))
        self.assertEqual(len(x["bridges"]), 4)
        self.assertTrue(all(not y["restored"] for y in x["bridges"]))
        self.assertFalse(x["recovery"]["control"])
        self.assertEqual(len(x["recovery"]["episodes"]), 2)
        for e in x["recovery"]["episodes"]:
            self.assertEqual(e["phases"], [2, 4])
            self.assertEqual(e["common"], [2, 4])
            self.assertEqual(e["original"], [3])
            self.assertEqual(e["unrestored"], [2])
            self.assertFalse(e["complete"])
            slots = {i: item for item in e["ports"] for i in item["sites"]}
            self.assertEqual(list(sorted(slots)), [1, 2, 3, 4])
            self.assertEqual(slots[3]["present"], [1, 2, 4])
            self.assertEqual(slots[2]["present"], [2, 4])
            self.assertEqual(slots[2]["returned"], [1, 3])
