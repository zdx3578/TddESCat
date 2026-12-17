import json
import unittest

from tests.bench.v19_spatial_probe import digest, next_action, projection


class SpatialProbeTest(unittest.TestCase):
    def test_frozen_reader_and_fresh_session(self):
        obs = dict(game_id="g", guid="s", levels_completed=0, state="NOT_FINISHED",
                   available_actions=[2, 6], frame=[[[4]], [[7]]])
        raw = json.dumps(obs).encode()
        read = dict(id=2, ref=f"1-{digest(raw)}", choice=dict(id=2))
        self.assertEqual(next_action(raw, read, 0, "g"), 2)
        for bad in (dict(id=6, choice=None), dict(id=1, choice=None), dict(choice=dict(id=4)), dict(ref="old")):
            with self.assertRaises(ValueError):
                next_action(raw, dict(read, **bad), 0, "g")
        self.assertEqual(projection(raw), projection(json.dumps(dict(obs, guid="fresh"))))
        self.assertNotEqual(projection(raw), projection(json.dumps(dict(obs, frame=[[[7]]]))))
        boundary = json.dumps(dict(obs, levels_completed=1)).encode()
        final = dict(levels_completed=1, state=obs["state"], ref=f"2-{digest(boundary)}")
        self.assertIsNone(next_action(boundary, final, 1, "g"))
        with self.assertRaises(ValueError):
            next_action(boundary, dict(final, id=2), 1, "g")

    def test_all_levels_rebind_and_failure_retry(self):
        obs = dict(game_id="g", guid="s", levels_completed=2, state="NOT_FINISHED",
                   available_actions=[2, 6], frame=[[[1]]])
        raw = json.dumps(obs).encode()
        d = dict(id=2, levels_completed=2, ref=f"2-{digest(raw)}", choice=dict(id=2))
        self.assertEqual(next_action(raw, d, 1, "g", all_levels=True), 2)
        for override in (dict(levels_completed=1), dict(id=0), dict(id=6, choice=None)):
            with self.assertRaises(ValueError):
                next_action(raw, dict(d, **override), 1, "g", all_levels=True)
        raw = json.dumps(dict(obs, state="GAME_OVER")).encode()
        retry = dict(id=0, levels_completed=2, ref=f"3-{digest(raw)}",
                     reason="retry_with_new_evidence", revisions=1)
        self.assertEqual(next_action(raw, retry, 2, "g", all_levels=True), 0)
        for override in (dict(revisions=0), dict(id=False), dict(id=1), dict(reason="no_change")):
            with self.assertRaises(ValueError):
                next_action(raw, dict(retry, **override), 2, "g", all_levels=True)
        win = json.dumps(dict(obs, state="WIN")).encode()
        with self.assertRaises(ValueError):
            next_action(win, dict(retry, ref=f"3-{digest(win)}"), 2, "g", all_levels=True)

    def test_victory_requires_the_same_card_and_public_terminal(self):
        from tests.bench.v19_spatial_probe import validate_win
        env = dict(completed=True, levels_completed=3)
        run = dict(env, state="WIN")
        final = dict(state="WIN", levels_completed=3, win_levels=3)
        validate_win(env, run, final)
        for override in (dict(state="GAME_OVER"), dict(levels_completed=2), dict(completed=False)):
            with self.assertRaises(ValueError):
                validate_win(env, dict(run, **override), final)
        with self.assertRaises(ValueError):
            validate_win(env, run, dict(final, win_levels=4))
