import unittest

from scripts.v21_repaint_transfer import advancing_repaint
from scripts.v21_response_operator import Screen, forecast


def pixels(a, b, strips=(14,)):
    grid = [[0]*16 for _ in range(10)]
    for x, color in ((2, a), (6, b), (10, 1)):
        for y in (2, 3):
            grid[y][x:x+2] = [color]*2
    for i in strips:
        for y, color in enumerate((4, 1, 3)):
            grid[y][i] = color
    return grid


class RepaintTransfer(unittest.TestCase):
    def setUp(self):
        self.event = dict(action=dict(id=6, x=2, y=2), before_ref="p", event_id="a")
        self.prior = dict(game_id="sample", guid="one", levels_completed=1, frame=[pixels(3, 3)])
        self.after = dict(self.prior, levels_completed=2, frame=[pixels(4, 3), pixels(1, 1)])
        self.edge = dict(kind="recolor", box=(2, 2, 2, 2, 3), color=4, sources=["l", "r"])
        self.prediction = dict(status="forecast", command=(6, 2, 2), before="p", parts=[self.edge])
        self.old = advancing_repaint(self.event, self.prior, self.after, self.prediction)
        self.history = [("h1", (6, 2, 2), Screen(pixels(1, 1)), Screen(pixels(3, 1))),
                        ("h2", (6, 6, 2), Screen(pixels(3, 1)), Screen(pixels(3, 3)))]

    def test_exact_transition(self):
        self.assertEqual(self.old["advance"], "a")
        for patch in (dict(guid="two"), dict(levels_completed=1), dict(frame=[pixels(4, 3)]),
                      dict(frame=[pixels(4, 4), pixels(1, 1)]), dict(frame=[pixels(1, 1), pixels(4, 3)])):
            self.assertIsNone(advancing_repaint(self.event, self.prior, dict(self.after, **patch), self.prediction))
        for patch in (dict(sources=["l", "l"]), dict(precedent=self.old), dict(color=5)):
            prediction = dict(self.prediction, parts=[dict(self.edge, **patch)])
            self.assertIsNone(advancing_repaint(self.event, self.prior, self.after, prediction))

    def test_ambiguous_or_missing_strip_and_ablation(self):
        def predict(strips=(14,), *, version=44, transfer=True, x=2):
            current = Screen(pixels(3, 3, strips))
            current.precedent = self.old
            row = forecast(self.history, "h2", current, (6, x, 2), version=version, transfer=transfer)
            return [p for p in row["parts"] if p["kind"] == "recolor"]

        for missing in (predict(()), predict((12, 14)), predict(transfer=False), predict(version=43)):
            self.assertEqual(missing, [])
        part, = predict()
        self.assertEqual(part["color"], 4)
        self.assertEqual(part["sources"], ["a"])
        self.assertEqual(part["precedent"]["strip"], [(14, 0, 1, 1, 4), (14, 1, 1, 1, 1), (14, 2, 1, 1, 3)])
        local, = predict(x=10)
        self.assertEqual(local["color"], 3)
        self.assertNotIn("precedent", local)
