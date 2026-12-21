"""Use integer duration enumeration as an independent small-world oracle."""
from itertools import accumulate, product
import unittest

from scripts.v21_response_operator import Screen, forecast
from scripts.v21_stroke_clocks import interval, predict


class WholeStroke(unittest.TestCase):
    def test_rounding_interval_is_exact(self):
        for width in range(2, 10):
            for loss in product(range(3), repeat=5):
                if not 0 < sum(loss) < width:
                    self.assertIsNone(interval(loss, width))
                    continue
                possibilities = {n: (12*width+n)//(2*n)-sum(loss) for n in range(1, 10*width+1)
                                 if [(2*i*width+n)//(2*n) for i in range(1, 6)] == list(accumulate(loss))}
                expected = None if not possibilities else dict(
                    extent=width, lower=min(possibilities), upper=max(possibilities),
                    least=min(possibilities.values()), most=max(possibilities.values()))
                self.assertEqual(interval(loss, width), expected)
        outcome, model = predict([2, 2, 2, 3, 2, 2, 2, 2, 2, 2], 64)
        self.assertEqual((model["lower"], model["upper"], model["original"], outcome[0]), (30, 30, 3, 2))
        self.assertIsNone(predict([1, 2], None)[1])

    def test_rank_only_nonintegral_extrapolations_with_a_unique_shortest_repeat(self):
        for loss, n, answer in (([1, 2, 1, 1]*2, 50, 2), ([1, 1, 0, 1, 1, 1], 80, 1)):
            old, baseline = predict(loss, 64)
            point, model = predict(loss, 64, rank_duration=True)
            self.assertNotIn("ranking", baseline)
            self.assertEqual(model["ranking"]["duration"], n)
            self.assertEqual((model["original"], point[0]), (old[0], answer))
            self.assertNotEqual(model["least"], model["most"])
            self.assertTrue(model["changed"])
        point, model = predict([0, 1, 0, 1, 0], 64, rank_duration=True)
        self.assertIsNone(model["ranking"])
        self.assertEqual(point, (1, 2, None))

    def test_residual_changes_leave_the_permutation_in_place(self):
        def board(colors, loss):
            frame = [[0]*9 for _ in range(6)]
            frame[2][1::2] = colors
            frame[0][loss:] = [7]*(9-loss)
            return Screen(frame)

        a, b, c = board([1, 2, 3, 4], 0), board([2, 3, 4, 1], 1), board([3, 4, 1, 2], 3)
        key = (6, 1, 2)
        rows = [("a", key, a, b), ("idle", (6, 8, 1), b, Screen(b.pixels)), ("b", key, b, c)]
        self.assertFalse(any(p["kind"] == "permutation" for p in forecast(rows, "b", c, key, version=6)["parts"]))
        result = forecast(rows, "b", c, key, version=7)
        self.assertEqual([p["kind"] for p in result["parts"]], ["permutation", "strip"])
        exp = result["parts"][1]["exposure"]
        self.assertEqual((exp["sources"], exp["loss"]), (["a", "b"], [1, 2]))
        self.assertEqual(exp["stroke"]["lower"], 7)
        self.assertEqual(result["parts"][0]["colors"], [4, 1, 2, 3])

    def test_missing_extra_tick_refutes_strip_but_not_the_piece(self):
        from scripts.v21_response_operator import settle

        def result(row):
            return dict(frame=[[row, [1, 0, 2]]], game_id="test", guid="round", levels_completed=0,
                        state="NOT_FINISHED")

        event = dict(event_id="next", action={"id": 1})
        before = result([3, 3, 3])
        after = result([0, 0, 3])
        strip = dict(kind="strip", mode="advance", edge=1, size=1, box=(0, 0, 3, 1, 3), writes=[(0, 0, 3, 0)])
        stationary = dict(kind="translation", mode="hold", box=(2, 1, 1, 1, 2), writes=[])
        proposal = dict(version=7, parts=[strip, stationary], phase=None, status="forecast")
        checked = settle(proposal, event, before, after)
        self.assertEqual([p["status"] for p in checked["parts"]], ["refuted", "supported"])
        self.assertEqual(checked["score"]["missed"], 1)
        # Prior archives stored write-only checks.
        legacy = settle(dict(proposal, version=6), event, before, after)
        self.assertEqual(legacy["parts"][0]["status"], "supported")
