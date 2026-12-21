"""Preimage, inverse and abstention checks for irregular writes."""
import unittest

from scripts.v21_response_operator import Screen, forecast
from scripts.v21_reversible_effects import reversible


def board(ink, extra=0, strip=0):
    pixels = [[0]*14 for _ in range(9)]
    pixels[2][3] = pixels[3][3] = pixels[3][4] = ink
    pixels[0][0] = extra
    pixels[-1][:strip] = [5]*strip
    return Screen(pixels)


class ReversibleEffects(unittest.TestCase):
    def test_inverse_and_prior_counterexamples(self):
        a, b, later = board(3), board(7), board(3, 1)
        x, y = (3, -1, -1), (4, -1, -1)
        rows = [("one", x, a, b), ("two", y, b, a), ("three", (1, -1, -1), a, later)]

        def predict(history, action=x, version=23):
            return forecast(history, history[-1][0], history[-1][3], action, version=version)

        pred = predict(rows)
        self.assertEqual(pred["scope"], ["one", "two"])
        self.assertEqual(pred["parts"], [dict(kind="reversible", mode="replace", source="one", undo="two",
                                              writes=[(3, 2, 3, 7), (3, 3, 3, 7), (4, 3, 3, 7)], opposite=y)])
        self.assertEqual(predict(rows, version=22)["status"], "unbound")
        self.assertEqual(predict(rows[1:])["status"], "unseen")
        back = predict(rows + [("four", x, later, board(7, 1))], y)
        self.assertEqual(back["scope"], ["one", "two", "four"])
        self.assertEqual(back["parts"][0]["source"], "two")
        for changed in (rows + [("four", x, later, later)], rows[:2] + [("three", y, a, later)],
                        rows + [("four", x, later, board(9)), ("five", y, board(9), a)],
                        rows + [("four", (1, -1, -1), later, board(8))],
                        [rows[0], ("two", x, b, a)], [rows[0], ("two", y, b, later)]):
            self.assertFalse(any(p["kind"] == "reversible" for p in predict(changed)["parts"]))

    def test_independent_strip_required(self):
        a, b, c = board(3, strip=13), board(7, strip=12), board(3, strip=11)
        x, y = (3, -1, -1), (4, -1, -1)
        history = [("start", x, a, b), ("undo", y, b, c)]
        for parts in ([], [dict(kind="translation")], [dict(kind="strip", box=(0, 8, 11, 1, 5), edge=1)]):
            self.assertIsNone(reversible(parts, history, c, x))
        parts = [dict(kind="clock", box=(0, 8, 11, 1, 5), edge=2)]
        self.assertEqual(reversible(parts, history, c, x), ["start", "undo"])
        self.assertEqual(len(parts[-1]["writes"]), 3)
