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


class MovingSelector(unittest.TestCase):
    first, second = (1, -1, -1), (2, -1, -1)

    @staticmethod
    def panel(right, left_ink=1, right_ink=1, duplicate=False):
        image = [[0]*18 for _ in range(9)]
        for start in ([2, 11] if duplicate else [11 if right else 2]):
            for y in (1, 7):
                image[y][start:start+5] = [4]*5
        for x, ink in ((4, left_ink), (13, right_ink)):
            image[4][x] = image[5][x] = image[5][x+1] = ink
        return Screen(image)

    def history(self):
        f = self.panel
        frames = [f(False), f(False, 2), f(False), f(True), f(True, 1, 3), f(False, 1, 3),
                  f(False, 3, 3), f(False, 1, 3), f(True, 1, 3), f(True)]
        return [(str(i+1), (a, -1, -1), frames[i], frames[i+1])
                for i, a in enumerate([1, 2, 3, 2, 4, 2, 1, 3, 1])]

    def test_latest_opposite_write_at_the_uniquely_selected_site(self):
        rows = self.history()
        for n, action, writer, x in ((6, self.first, "6", 4), (8, self.first, "4", 13), (9, self.second, "9", 13)):
            with self.subTest(n=n):
                def predict(v, inverse=True):
                    return forecast(rows[:n], str(n), rows[n-1][-1], action, version=v, inverse=inverse)

                pred = predict(32)
                part, = [p for p in pred["parts"] if p["kind"] == "reversible"]
                self.assertEqual(pred["scope"], [str(i+1) for i in range(n)])
                self.assertEqual(part["binding"]["writer"], writer)
                self.assertEqual((part["binding"]["outbound"], part["binding"]["back"]), ("3", "5"))
                self.assertEqual({p[:2] for p in part["writes"]}, {(x, 4), (x, 5), (x+1, 5)})
                for off in (predict(31), predict(32, False)):
                    self.assertFalse(any("binding" in p for p in off["parts"]))

    def test_counterexample_ambiguity_and_scope_cuts(self):
        rows = self.history()

        def no_binding(history, screen=None, action=self.first):
            parts = []
            reversible(parts, history, screen or history[-1][-1], action, selectors=True)
            self.assertFalse(any("binding" in p for p in parts))

        no_binding(rows[2:6])
        no_binding(rows[:6], self.panel(False, 3, 3, True))
        no_binding(rows[:6], self.panel(False, 2, 3))
        no_binding(rows[:6], action=self.second)
        # The second command alone returned to the very first preimage.
        # Its inverse at this site would contradict the first observation.
        no_binding(rows[:6] + [("7", self.second, rows[5][-1], self.panel(False, 1, 3))])
        no_binding(rows[:6] + [("7", self.first, rows[5][-1], self.panel(False, 9, 3))], action=self.second)
        no_binding(rows[:6] + [("7", (5, -1, -1), rows[5][-1], self.panel(False, 2, 3))])
        no_binding(rows[:3] + [("4", self.second, rows[3][2], self.panel(True, 3, 1))] + rows[4:6])
