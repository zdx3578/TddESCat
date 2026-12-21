from copy import deepcopy
import unittest

from scripts.v21_motion_companions import extend
from scripts.v21_response_operator import Screen


def pose(x, right, tick):
    frame = [[0] * 16 for _ in range(7)]
    side = 1 if right else -1
    for i in (2, 3):
        frame[i][x] = 3
        frame[i][x + side] = 4
    frame[3][x + 2 * side] = 4
    frame[6][:tick] = [5] * tick
    return Screen(frame)


def changes(a, b):
    return {(x, y, old, b.pixels[y][x]) for y, line in enumerate(a.pixels) for x, old in enumerate(line)
            if b.pixels[y][x] != old}


class MotionCompanions(unittest.TestCase):
    def setUp(self):
        self.input = pose(4, True, 2)
        self.output = pose(10, False, 2)
        self.part = dict(kind="translation", mode="move", box=(4, 2, 1, 2, 3), support=["x"],
                         writes=[(4, 2, 3, 0), (4, 3, 3, 0), (10, 2, 0, 3), (10, 3, 0, 3)])
        self.history = [("x", (3, -1, -1), pose(2, True, 0), pose(8, False, 1))]

    def run_model(self, others=()):
        parts = [self.part, *others]
        extend(parts, self.history, self.input)
        return [p for p in parts if p["kind"] == "companion"]

    def test_shift_rebinding_and_withdrawal(self):
        extra, = self.run_model()
        self.assertEqual(extra["sources"], ["x"])
        self.assertEqual(set(self.part["writes"]) | set(extra["writes"]), changes(self.input, self.output))
        self.assertFalse(self.run_model([dict(kind="clock", writes=extra["writes"][:1])]))
        self.assertFalse(self.run_model([self.part]))
        self.history.clear()
        self.assertFalse(self.run_model())

    def test_occluded_contradictory_or_unbalanced(self):
        earlier = deepcopy(self.input)
        self.input.pixels[2][9] = 8
        self.assertFalse(self.run_model())
        self.input = earlier
        self.history.append(("y", (3, -1, -1), self.input, self.output))
        self.part["support"].append("y")
        self.assertEqual(self.run_model()[0]["sources"], ["x", "y"])
        self.output.pixels[3][8] = 0
        self.assertFalse(self.run_model())
        self.output.pixels[2][8] = 4
        self.assertFalse(self.run_model())
