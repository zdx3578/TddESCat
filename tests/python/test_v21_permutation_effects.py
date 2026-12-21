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
