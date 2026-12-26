from collections import Counter
from copy import deepcopy
import unittest

from scripts.v22_receipts import aggregate, prediction, ratios, route_contrast, window_edges
from scripts.v22_timing import distribution, measure


def interval(seq, start, duration, stage="ready", command="a", generation="first"):
    return dict(sequence=seq, monotonic_ns=start, previous_ns=duration, stage=stage, command=command,
                generation=generation, counters={}, reuse={})


class ReceiptTests(unittest.TestCase):
    def test_timing_distributions_and_open_tail(self):
        self.assertIsNone(distribution([]))
        times = distribution([n*10**6 for n in range(1, 21)])
        self.assertEqual((times["p95_ms"], times["median_ms"], times["max_ms"]), (19, 10.5, 20))
        events = [interval(1, 100, None), interval(2, 200, 100, "programs", "b"),
                  interval(3, 400, 200, "programs", "b"), interval(1, 20, None, generation="resumed")]
        spans, tails = measure(events)
        self.assertEqual([r["command"] for r in spans], ["a", "b"])
        self.assertEqual(sum(r["elapsed_ns"] for r in spans), 300)
        self.assertEqual(len(tails), 2)
        for key, value in (("sequence", 4), ("previous_ns", 199), ("generation", "other"),
                           ("monotonic_ns", 100), ("settlement", {"phases": [], "start_ns": 200})):
            mutated = deepcopy(events)
            mutated[2][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                measure(mutated)

    def test_empty_change_with_ordered_restoration(self):
        initial = dict(frame=[[[0, 1]]])
        current = dict(frame=[[[0, 1]], [[2, 1]], [[0, 1]]])
        truth, windows, restored = window_edges(initial, current)
        self.assertEqual((truth, windows, restored), (set(), [0, 1, 1], 1))
        ticket = dict(forecast=dict(edits=[[0, 0, 0, 0, 2]]), generation={})
        diff, counts = prediction(ticket, truth)
        self.assertEqual(sum(map(len, diff.values())), 0)
        self.assertEqual(counts["false_empty"], 1)
        self.assertEqual(ratios(counts)["false_alarm"], 1)
        self.assertIsNone(ratios(counts)["recall"])

    def test_unknown_source_removal_credit(self):
        arb = dict(source_replay=dict(contrasts=[
            dict(source="operational", late=None, replay=dict(choice=None), changed_command=None)]))
        self.assertIsNone(route_contrast(arb, [1, -1, -1])["early"])
        arb["source_replay"]["contrasts"][0]["changed_command"] = True
        with self.assertRaises(ValueError):
            route_contrast(arb, [1, -1, -1])

    def test_action_and_game_denominators(self):
        def game(name, **scores):
            return dict(game=name, partial=False, counts=Counter(scores), rates=ratios(scores), actions=7,
                        peak=0, by_action={a: dict(counts=Counter(issued=1)) for a in range(1, 8)},
                        consumption=0, plans=0)
        rows = [game("a", hits=1, predicted=1), game("b", hits=0, predicted=5), game("c")]
        report = aggregate(rows)
        self.assertEqual(report["rates"]["precision"], 1/6)
        self.assertEqual(report["game_means"]["precision"], dict(games=2, mean=0.5))
        self.assertEqual(report["by_action"][5]["issued"], 3)
        with self.assertRaises(ValueError):
            aggregate(rows+rows[:1])
        rows[-1]["partial"] = True
        with self.assertRaises(ValueError):
            aggregate(rows)
