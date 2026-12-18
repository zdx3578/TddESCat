"""Guard the single-step public intervention boundary without running a game."""
import json
import unittest
from unittest.mock import Mock

from scripts.v21_round_outcomes import check_prefix, compare_results, dispatch, pixel_changes


class RoundOutcomes(unittest.TestCase):
    def setUp(self):
        self.prior = dict(state="NOT_FINISHED", available_actions=[1, 6], game_id="sample", guid="old",
                          frame=[[[1, 2]], [[3, 4]]], levels_completed=0)

    def test_replay_ignores_only_new_session_identity(self):
        original = json.dumps(self.prior)
        check_prefix(json.dumps(dict(self.prior, guid="new")), original)
        for change in (dict(state="GAME_OVER"), dict(game_id="another"), dict(levels_completed=1),
                       dict(available_actions=[1]), dict(frame=[[[2, 1]], [[3, 4]]])):
            with self.assertRaisesRegex(ValueError, "diverged"):
                check_prefix(json.dumps(dict(self.prior, **change)), original)

    def test_click_keeps_both_coordinates(self):
        execute = Mock()
        dispatch(execute, self.prior, dict(id=6, x=0, y=63), "decision")
        execute.assert_called_once_with(6, "decision", coordinates={"x": 0, "y": 63})

    def test_unavailable_actions_and_incomplete_commands_are_never_sent(self):
        execute = Mock()
        for action in (dict(id=0), dict(id=True), dict(id=3), dict(id=6, x=1), dict(id=1, x=0, y=0)):
            with self.assertRaises(ValueError):
                dispatch(execute, self.prior, action, "decision")
        with self.assertRaises(ValueError):
            dispatch(execute, dict(self.prior, state="WIN"), dict(id=1), "decision")
        execute.assert_not_called()

    def test_ordered_frames_are_distinct_from_final_state_and_progress(self):
        other = dict(self.prior, frame=[[[2, 1]], [[3, 4]]], available_actions=[6, 1])
        result = compare_results(self.prior, other)
        self.assertEqual(result, dict(same_frames=False, same_final=True, same_menu=True, same_state=True,
                                      level_difference=0))
        self.assertEqual(pixel_changes([[1, 2]], [[2, 1]]), 2)
        self.assertIsNone(pixel_changes([[1, 2]], [[1]]))
        self.assertIsNone(pixel_changes([[1, 2]], [[1, 2], [1, 2]]))
