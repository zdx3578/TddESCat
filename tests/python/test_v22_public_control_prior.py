import tempfile
from pathlib import Path
import unittest

from scripts.v22_operational import digest
from tests.bench.v22_public_control_prior import consumer, filename


class Prior(unittest.TestCase):
    def test_reuse_only_on_the_same_full_prior_reply(self):
        action = [6, 3, 1]
        caller = [2, -1, -1]
        marker = dict(state="ok", available=[2, 3])
        key = consumer("game", "p", action, marker, caller)
        target = digest(["game", digest(["p", action, marker]), caller])
        self.assertEqual(key, target)
        self.assertNotEqual(key, consumer("game", "p", action, dict(marker, available=[2]), caller))
        self.assertNotEqual(key, consumer("game", "p", [6, 1, 3], marker, caller))
        self.assertNotEqual(key, consumer("game", "q", action, marker, caller))

    def test_old_schedule_does_not_control_unrelated_filenames(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(filename(Path(tmp), "e"*64).name, "e"*64+".jsonl.gz")
            for s in ("../old", "", "e"*65):
                with self.assertRaises(ValueError):
                    filename(Path(tmp), s)


if __name__ == "__main__":
    unittest.main()
