"""Replay the published online timing contrast without calling the solver or the SDK."""
from collections import Counter
import copy
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest

from tests.bench.v21_inverse_review_run import verify_files
from tests.bench.v21_issued_timing import audit, bind_plan, encode, read, variations


DATA = Path(__file__).resolve().parents[2]/"docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence/issued-timing"


class TimingContrasts(unittest.TestCase):
    def test_all_cases_and_native_readings(self):
        verify_files(DATA)
        facts = audit(DATA, wire=False)
        self.assertEqual(facts["native"]["checked"], 2805)
        self.assertEqual(facts["actual"]["unissued"], 0)
        self.assertEqual(facts["actual"]["exact"], 10)
        self.assertEqual(facts["actual"]["frames"], 11)
        self.assertEqual(facts["costs"]["sessions"], 65)
        self.assertEqual(facts["costs"]["test_actions"], 656)
        results = facts["outcomes"]
        self.assertEqual(results["first_difference"], 3)
        self.assertEqual(results["selected"]["stable_through_finish"], 5)
        self.assertEqual(results["baseline"]["stable_through_finish"], 9)
        for name, size, wins in (("joint", 35, 35), ("swap", 24, 12), ("replace", 10, 0),
                                 ("first_then_finish", 2, 2)):
            self.assertEqual((results["groups"][name]["trials"], results["groups"][name]["completed"]), (size, wins))
        self.assertEqual(len(results["forced"]), 3)
        self.assertEqual(len({r["trial"] for r in results["forced"]}), 2)
        self.assertIn((4, -1, 24), [(r["at"], r["while_held"], r["finished_at"]) for r in results["forced"]])

    def test_first_command_is_bound_to_the_original_question(self):
        data = read(DATA/"committed.json")
        self.assertEqual(bind_plan(data), data["stages"]["issued"])
        for field in ("before", "step", "adopted", "issued"):
            bad = copy.deepcopy(data)
            bad["bound"]["control"][field] = None
            with self.assertRaises(ValueError):
                bind_plan(bad)

    def test_missing_data_cannot_be_a_zero_error(self):
        with TemporaryDirectory() as tmp:
            dest = Path(tmp)/"out"
            shutil.copytree(DATA, dest)
            suffix = read(dest/"continuation.json")
            suffix[0]["issued"] = "unpaired"
            (dest/"continuation.json").write_bytes(encode(suffix))
            with self.assertRaisesRegex(ValueError, "continuation"):
                audit(dest, wire=False)

    def test_neighborhood_counts_only_distinct_changes(self):
        original = (1, 1, 0, 2, 0)
        rows = list(variations(original, 3))
        self.assertEqual(len(rows), len(set(p for _, p in rows)))
        self.assertEqual(Counter(k for k, _ in rows), dict(replace=10, swap=8))
        for name, path in rows:
            diff = sum(x != y for x, y in zip(path, original, strict=True))
            if name == "replace":
                self.assertEqual(diff, 1)
            else:
                self.assertEqual(diff, 2)
                self.assertEqual(sorted(original), sorted(path))
