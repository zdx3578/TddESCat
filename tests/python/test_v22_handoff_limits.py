"""Control-transfer bounds use only the current observable and earlier paid commands."""
from copy import deepcopy
from unittest import TestCase

from tests.bench.v22_handoff_limits import potential


class TransferLimit(TestCase):
    def setUp(self):
        self.item = dict(command=[6, 7, 0], consumer=[1, -1, -1], goals=[[0, 0, 2], [1, 0, 2]],
                         output=[[0, 0, 1], [1, 0, 1]], holds=[[2, 0, 4]], program="x", scope="s")
        self.history = [dict(action=a, event=f"e{i}", response=dict(frame=[[f]], levels_completed=0,
                        full_reset=False, state="NOT_FINISHED")) for i, (a, f) in enumerate([
                            ([0, -1, -1], [1, 1, 4]), ([6, 7, 0], [2, 2, 4]), ([1, -1, -1], [1, 1, 4])])]
        self.reads = {"e0", "e1", "e2"}

    def test_preexisting_terminal_goal_cannot_pay_for_an_unrelated_preparation(self):
        result = potential(self.history, self.item, self.reads, ["e1", "e2"])
        self.assertEqual((result["lower"], result["upper"]), (-2, 0))
        self.assertEqual(result["earlier"], [["e0", "e1", "e2"]])
        self.assertFalse(result["room"])
        other = deepcopy(self.history)
        other[-1]["response"]["frame"][-1][0][0] = 7
        revised = potential(other, self.item, self.reads, ["e1", "e2"])
        self.assertEqual((revised["lower"], revised["upper"]), (-1, 1))
        self.assertEqual(revised["earlier"], [])
        self.assertTrue(revised["room"])
        self.assertFalse(revised["control"])

    def test_only_aligned_real_effects_with_the_same_coordinates_are_previous_returns(self):
        for i, key, value in ((1, "levels_completed", 1), (2, "state", "GAME_OVER"), (1, "full_reset", True),
                              (1, "frame", [[[2, 2, 7]], [[2, 2, 4]]]), (0, "frame", [[[1, 7, 4]]])):
            raw = deepcopy(self.history)
            raw[i]["response"][key] = value
            self.assertEqual(potential(raw, self.item, self.reads, ["e1", "e2"])["earlier"], [])
        for commands in ([6, 0, 7], [6, 6, 0], [5, -1, -1]):
            item = dict(self.item, command=commands)
            self.assertEqual(potential(self.history, item, self.reads, ["e1", "e2"])["earlier"], [])
        for support in ([], ["e1"], ["e2"]):
            self.assertEqual(potential(self.history, self.item, self.reads, support)["earlier"], [])

    def test_no_deleting_a_hold_or_inventing_future_sources(self):
        for field, changed in (("goals", []), ("output", [[0, 0, 1]]), ("output", [[0, 0, 1], [0, 0, 1]]),
                               ("holds", [[2, 0, 5]])):
            with self.assertRaises(ValueError):
                potential(self.history, dict(self.item, **{field: changed}), self.reads, ["e1", "e2"])
        with self.assertRaises(ValueError):
            potential(self.history, self.item, self.reads, ["e1", "future"])
