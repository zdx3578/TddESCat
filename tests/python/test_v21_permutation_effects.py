"""A binding is a testable hypothesis, even if its shape has a translated copy."""
from copy import deepcopy
import unittest

from scripts.v21_permutation_effects import contour, propose
from scripts.v21_response_operator import Screen, forecast


class PermutationEffects(unittest.TestCase):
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
