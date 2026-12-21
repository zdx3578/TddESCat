from copy import deepcopy
import unittest

from tests.bench.v21_operator_replay import reviewed_arbitration
from scripts.v21_form_probes import bound_trial, form_choice, form_probes, position
from scripts.v21_response_operator import Screen
from scripts.v21_operator_monitor import review_forecasts


class MatchedRoles(unittest.TestCase):
    def setUp(self):
        self.frame = [[1]*20 for _ in range(10)]
        for x, y, ink in ((2, 2, 3), (2, 5, 3), (9, 5, 3), (15, 5, 7)):
            self.frame[y][x] = ink
            if x > 2:
                self.frame[y-1][x] = self.frame[y+1][x] = ink
        self.tied = [(6, 2, 5), (6, 9, 5), (6, 15, 5)]
        self.leaders = {k: dict(question=f"q{i}", action=dict(id=6, x=k[1], y=k[2]), source="intervention",
                                reason="probe_visible_object", control=False) for i, k in enumerate(self.tied)}
        self.history = [("e1", (6, 2, 2), Screen(deepcopy(self.frame)), Screen(deepcopy(self.frame)))]

    def check(self):
        return form_probes(self.history, Screen(self.frame), self.leaders.values())

    def test_unissued(self):
        probes = self.check()
        self.assertEqual(set(probes), {(2, 5), (9, 5)})
        self.assertEqual(probes[(9, 5)]["peer"], (15, 5))
        for row in self.leaders.values():
            if position(row) in probes:
                row["form_probe"] = probes[position(row)]
        selected, trial = form_choice(self.leaders, self.tied)
        self.assertEqual(selected, self.tied[1])
        self.assertEqual(trial["peer"], "q2")
        self.assertIsNone(form_choice(self.leaders, self.tied[:2]))
        arb = dict(comparison=dict(form_experiment=trial), choice=self.leaders[selected])
        self.history[0][3].ticks = {}
        review = review_forecasts([], arb, dict(command=selected, version=39, before="e1"),
                                  (self.history, Screen(self.frame)))
        self.assertEqual(review["decisions"][0]["cause"], "form_experiment")
        self.assertIsNone(review["alternatives"][0]["unissued_outcome"])
        self.assertEqual(tuple(review["alternatives"][0]["prediction"]["command"]), self.tied[0])
        replay = reviewed_arbitration(dict(arb, candidates=list(self.leaders.values()), service_index=1))
        self.assertTrue(bound_trial(replay, self.leaders[selected]["action"]))
        for missing in self.leaders.values():
            self.assertFalse(bound_trial(dict(replay, candidates=[v for v in replay["candidates"] if v != missing]),
                                         self.leaders[selected]["action"]))
        wrong = deepcopy(replay)
        wrong["comparison"]["form_experiment"]["peer"] = "q1"
        self.assertFalse(bound_trial(wrong, self.leaders[selected]["action"]))
        self.assertFalse(bound_trial(replay, self.leaders[self.tied[0]]["action"]))
        self.leaders[self.tied[-1]]["control"] = True
        self.assertIsNone(form_choice(self.leaders, self.tied))

    def test_source_interval_and_reservations(self):
        self.history[0][-1].phases = [1, 0]
        self.assertFalse(self.check())
        self.history[0][-1].phases = None
        self.history[0][2].pixels[8][15] = 9
        self.assertFalse(self.check())
        self.history[0][2].pixels[8][15] = 1
        self.leaders[self.tied[1]]["pulse_probe"] = {}
        self.assertFalse(self.check())
        del self.leaders[self.tied[1]]["pulse_probe"]
        self.assertTrue(self.check())
        self.history.insert(0, ("e0", self.tied[-1], Screen(self.frame), Screen(self.frame)))
        self.assertFalse(self.check())

    def test_same_colour_and_rim(self):
        for frame in (self.frame, self.history[0][2].pixels, self.history[0][3].pixels):
            frame[3][15] = 8
        self.assertFalse(self.check())
        for frame in (self.frame, self.history[0][2].pixels, self.history[0][3].pixels):
            frame[3][15] = 1
            for y in range(4, 7):
                frame[y][15] = 3
        self.assertFalse(self.check())
