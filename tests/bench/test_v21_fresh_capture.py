from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.bench.v21_fresh_capture import commands, jobs, write_new
from tests.bench.v21_fresh_sources import preregistration


class TestFreshCapture(unittest.TestCase):
    def test_predeclared_single_collection(self):
        root, bundle = Path("/fresh"), Path("/fixtures")
        plan = jobs(root, bundle)
        self.assertEqual([(x["stage"], x["game"]) for x in plan],
                         [(g["stage"], name) for g in preregistration()["groups"] for name in g["games"]])
        self.assertEqual(len(set(x["path"] for x in plan)), 15)
        for job in plan:
            game = job["game"]
            per_game = commands(job, root/"logs"/game)
            self.assertEqual(list(per_game), ["capture", "verified", "audit", "invention", "membership", "checkpoints"])
            start = per_game["capture"]
            self.assertEqual(start[start.index("--budget")+1], "20")
            self.assertEqual(start[start.index("--game")+1], game)
            case = root/"cases"/game
            self.assertEqual(start[start.index("--output")+1], case)
            self.assertEqual(start[start.index("--bundle")+1], str(bundle))
            for key, cmd in per_game.items():
                self.assertEqual("diagnostic" in cmd, key == "capture")
                if key not in ("capture", "verified"):
                    self.assertEqual(cmd[-1], case/game/"public")
            self.assertTrue({"--check-windows", "--recheck-context", "--recheck-categories",
                             "--recheck-discovery"}.issubset(per_game["verified"]))

    def test_sealed_before_dispatch(self):
        with TemporaryDirectory() as root:
            path = Path(root)/"batch.json"
            write_new(path, {"version": 1})
            with self.assertRaises(FileExistsError):
                write_new(path, {"version": 2})
