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
