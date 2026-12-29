"""落选后再遇同令时，必须重验全成员与读取范围。"""
import unittest
from tests.bench.v22_generated_delay import next_matching, same_use


class Delay(unittest.TestCase):
    def test_next_matching_keeps_coordinates_and_skips_no_boundaries(self):
        old = [6, 5, 3]
        obs = dict(state="NOT_FINISHED", full_reset=False, levels_completed=1)
        rows = [dict(action=tuple(c), response=obs) for c in [old, [6, 5, 4], old]]
        self.assertEqual(next_matching(rows, 0, old), 2)
        self.assertIsNone(next_matching(rows[:2], 0, old))
        rows[1] = dict(action=(7, -1, -1), response=obs)
        self.assertIsNone(next_matching(rows, 0, old))

    def test_later_level_does_not_inherit_the_original_program(self):
        action = (2, -1, -1)
        obs = dict(state="NOT_FINISHED", full_reset=False, levels_completed=1)
        a = dict(action=action, response=obs)
        for end in (dict(obs, levels_completed=2), dict(obs, state="WIN"), dict(obs, full_reset=True)):
            b = dict(action=(3, -1, -1), response=end)
            self.assertIsNone(next_matching([a, b, a], 0, list(action)))

    def test_a_reappearing_action_can_have_a_different_role(self):
        c = [1, -1, -1]
        e = dict(id="p", phase=0, prior=2, value=3, members=[[0, 1], [1, 1]], guards=[[0, 1, 2]])
        self.assertTrue(same_use(c, e, dict(e)))
        self.assertFalse(same_use(c, e, None))
        for item in (dict(e, id="q"), dict(e, phase=1), dict(e, guards=[]), dict(e, members=[[0, 1]])):
            self.assertFalse(same_use(c, e, item))
