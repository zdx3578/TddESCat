"""A binding is a testable hypothesis, even if its shape has a translated copy."""
from copy import deepcopy
import unittest

from scripts.v21_permutation_effects import chain_order, contour, propose
from scripts.v21_response_operator import Screen, forecast


class PermutationEffects(unittest.TestCase):
    def test_bent_path_preserves_equal_neighbours(self):
        points = ((1, 1), (3, 1), (5, 1), (5, 3), (5, 5), (3, 5), (1, 5), (1, 7), (1, 9), (3, 9), (5, 9))
        self.assertEqual(chain_order(set(points), points[2:]), points)
        for extra in ({(3, 3)}, {(11, 1), (13, 1), (11, 3), (13, 3)}, {(7, 5)}):
            self.assertFalse(chain_order(set(points) | extra, points))
        before = [[0]*9 for _ in range(11)]
        after = deepcopy(before)
        colors = [2, 2, 3, 4, 5, 6, 2, 1, 2, 3, 4]
        for i, (x, y) in enumerate(points):
            before[y][x] = colors[i]
            after[y][x] = colors[i-1]
        command = (6, 0, 0)
        old, new = Screen(before), Screen(after)
        history = [("e1", command, old, new)]
        self.assertIsNone(propose(history, new, command, parallel=True, lattice=True))
        law, _, _ = propose(history, new, command, parallel=True, lattice=True, chain=True)
        self.assertEqual(law[:3], ((1, 1), points, 1))
        self.assertIsNone(propose([("e1", command, Screen(after), new)], new, command, chain=True,
                                  parallel=True, lattice=True))
        self.assertIsNone(propose(history, new, command, parallel=True, lattice=True))
        history.append(("e2", command, new, Screen(after)))
        self.assertIsNone(propose(history, new, command, parallel=True, lattice=True, chain=True))

    def frames(self):
        board = [[0] * 11 for _ in range(9)]
        for y in (2, 6):
            board[y][0] = board[y-1][1] = board[y][1] = 5
            board[y][3:10:2] = [1, 2, 2, 3]
        after = deepcopy(board)
        after[2][3:10:2] = [2, 2, 3, 1]
        return Screen(board), Screen(after)

    def test_binding_retains_unmodified_intermediate_cells(self):
        old, new = self.frames()
        command = (6, 1, 2)
        translated = (6, 1, 6)
        history = [("1", command, old, new)]
        self.assertEqual(propose(history, new, command)[0][2], 3)
        p = forecast(history, "1", new, translated, version=5)
        self.assertEqual(p["scope"], ["1"])
        self.assertEqual(p["parts"][0]["writes"], [(3, 6, 1, 2), (7, 6, 2, 3), (9, 6, 3, 1)])
        self.assertEqual(p["parts"][0]["binding"], "translated")
        self.assertFalse(propose(history, new, (6, 0, 6)))
        wrong = deepcopy(new.pixels)
        wrong[6][1] = 8
        self.assertFalse(propose(history, Screen(wrong), translated))
        history.append(("2", translated, new, Screen(new.pixels)))
        self.assertFalse(propose(history, new, translated))

    def test_lines_cross_a_perimeter(self):
        points = {(x, y) for x in (1, 3, 5) for y in (1, 3, 5)} | {(7, 3)}
        loop = ((1, 1), (3, 1), (5, 1), (5, 3), (5, 5), (3, 5), (1, 5), (1, 3))
        self.assertEqual(contour(points, set(loop)), loop)
        self.assertEqual(len(contour(points, {(1, 3), (5, 3)})), 4)
        self.assertFalse(contour(points, {(1, 1), (1, 5), (5, 1), (3, 3)}))

    def test_clipped_corner_and_strip_holds(self):
        from scripts.v21_permutation_effects import lattice_contour, witnessed, exposure

        ring = ((4, 2), (6, 2), (8, 2), (10, 4), (12, 6), (12, 8), (12, 10), (10, 12),
                (8, 14), (6, 14), (4, 14), (2, 12), (0, 10), (0, 8), (0, 6), (2, 4))
        points = set(ring)
        for missing in ring[1::2]:
            self.assertEqual(lattice_contour(points | {(4, 4), (0, 2)}, points - {missing}), ring)
        self.assertFalse(lattice_contour(points | {(5, 2)}, points))
        self.assertFalse(lattice_contour(points, points | {(4, 4)}))
        self.assertFalse(lattice_contour({(i, i) for i in range(3)}, {(i, i) for i in range(3)}))

        def scene(n, t):
            frame = [[0]*16 for _ in range(18)]
            for i, (x, y) in enumerate(ring):
                frame[y][x] = (i-n) % len(ring) % 7 + 1
            frame[-1][:t] = [10]*t
            return Screen(frame)

        frames = [scene(i, t) for i, t in enumerate([14, 13, 13, 12])]
        history = [(str(i), (6, 0, 0), frames[i], frames[i+1]) for i in range(3)]
        self.assertIsNone(witnessed(history, frames[-1], independent=True))
        law = witnessed(history, frames[-1], independent=True, lattice=True)
        self.assertEqual(law[1:3], (ring, 1))
        self.assertIsNone(witnessed(history, frames[-1], independent=True))
        key, _, color = law[-1]
        self.assertEqual(exposure(history, frames[-1], key, color, lattice=True)[1]["loss"], [1, 0, 1])
        self.assertEqual(forecast(history, "2", frames[-1], (6, 0, 0), version=11)["parts"][0]["ring"], ring)

        screens = [scene(i, t) for i, t in enumerate([14, 14, 13, 13])]
        history = [(str(i), (6, i, 0), screens[i], screens[i+1]) for i in range(3)]
        command = history[-1][1]
        now = forecast(history, "2", screens[-1], command, version=21)
        self.assertEqual(len(now["parts"]), 2)
        self.assertEqual(now["parts"][1]["writes"], [(12, 17, 10, 0)])
        self.assertEqual(now["parts"][1]["exposure"]["shared"], dict(prior=0, next=1, period=2, complete=False))
        self.assertEqual(now["parts"][1]["exposure"]["sources"], ["0", "1", "2"])
        old = forecast(history, "2", screens[-1], command, version=20)
        self.assertEqual(now["parts"][:1], old["parts"])
        held = forecast(history, "2", screens[-1], command, version=25, rank_duration=False)
        self.assertEqual(held["version"], 25)
        self.assertEqual(held["parts"], now["parts"])
        withdrawn = forecast(history, "2", screens[-1], command, version=25, shared_clock=False)
        self.assertEqual(withdrawn["version"], 25)
        self.assertEqual(withdrawn["parts"], old["parts"])
        self.assertEqual(forecast(history, "2", screens[-1], command, version=20, shared_clock=True), old)
        mixed = [history[0], ("1", (1, -1, -1), screens[1], screens[2]), history[2]]
        for missing in (history[1:], mixed):
            self.assertEqual(forecast(missing, "2", screens[-1], command, version=21)["parts"], old["parts"])

    def test_parallel_lines_disambiguate_wrap_by_another_observation(self):
        from scripts.v21_permutation_effects import hypotheses, parallel_orders, witnessed

        sites = tuple((x, y) for y in (2, 7) for x in (2, 4, 8, 10))

        def frame(values):
            pixels = [[0]*13 for _ in range(11)]
            for (x, y), c in zip(sites, values, strict=True):
                pixels[y][x] = c
            for y in (2, 3, 7, 8):
                pixels[y][0] = 8
            return Screen(pixels)

        first = [1, 2, 3, 4, 1, 5, 6, 7]
        second = first[1:] + first[:1]
        a, b, c = frame(first), frame(second), frame(second[1:] + second[:1])
        together = frame(second[1:4]+second[:1]+second[5:]+second[4:5])
        key = (6, 0, 2)
        r, s, t = ("a", key, a, b), ("b", key, b, c), ("c", key, b, together)
        flags = dict(independent=True, lattice=True, parallel=True)
        self.assertFalse(hypotheses(a, b, lattice=True))
        self.assertEqual(len(hypotheses(a, b, lattice=True, parallel=True)), 2)
        self.assertIsNone(witnessed([r], b, **flags))
        self.assertEqual(witnessed([r, s], c, **flags)[1:3], (sites, 7))
        self.assertEqual(witnessed([r, t], together, **flags)[2], 6)
        self.assertIsNone(witnessed([r, s, t], c, **flags))
        self.assertEqual(propose([r, s], c, (6, 0, 7), **flags)[1:], (["a", "b"], "parallel_station"))
        self.assertIsNone(propose([r, s], c, (6, 0, 8), **flags))
        self.assertFalse(list(parallel_orders(sites[1:], sites[1:])))
        self.assertFalse(list(parallel_orders(sites, sites[:5])))

    def test_uncovered_projection_preserves_colour_membership(self):
        from scripts.v21_permutation_plans import uncovered_projections, transverse_masks

        ring = [(x, y) for y in (2, 7) for x in (2, 4, 8, 10)]
        plan = dict(status="unreachable", laws=[dict(ring=ring)], start=[(4, 5), (8, 9)], targets=[(8, 9), (4, 5)])
        self.assertFalse(uncovered_projections(plan, 0))
        plan["classes"] = [dict(start=[p], targets=[q]) for p, q in zip(plan["start"], plan["targets"])]
        self.assertEqual(uncovered_projections(plan, 0), {4, 8})
        self.assertFalse(uncovered_projections(dict(plan, status="limited"), 0))
        self.assertFalse(uncovered_projections(dict(plan, laws=[dict(ring=ring + [(4, 3)])]), 0))
        self.assertIn({(0, 0), (1, 0), (1, 1)}, transverse_masks({(0, 0), (0, 1), (1, 0)}))
