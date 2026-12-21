import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.bench.v21_operator_replay import take_capture


class CaptureIsolation(unittest.TestCase):
    def test_same_game_uses_separate_event_chains(self):
        with TemporaryDirectory() as directory:
            captures = []
            rows = {"shared": []}
            for name in ("first", "second"):
                root = Path(directory) / name
                captures.append(root)
                (root / "events").mkdir(parents=True)
                (root / "arc-source.json").write_text(json.dumps(dict(game_id="shared")))
                for i, action in enumerate((0, 5, 0, 3), 1):
                    before = name + str(i-1)
                    event = dict(action=dict(id=action), sequence=i, before_ref=before)
                    (root / "events" / f"{i}.json").write_text(json.dumps(event))
                    if action:
                        rows["shared"].append(dict(prediction=dict(before=before)))
            with self.assertRaises(ValueError):
                take_capture(rows, captures[1], 4)
            with self.assertRaises(ValueError):
                take_capture(rows, captures[0], 1)
            for capture in captures:
                bundle = take_capture(rows, capture, 4)
                self.assertEqual([r["prediction"]["before"] for r in bundle], [capture.name + i for i in "13"])
            self.assertEqual(rows, {})
            with self.assertRaises(ValueError):
                take_capture(rows, captures[0], 4)
