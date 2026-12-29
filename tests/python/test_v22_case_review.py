"""Closed assessments must stay independent, ordered and traceable."""
from hashlib import sha256
from copy import deepcopy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts.v21_public25 import _review_native
from scripts.v22_case_review import review_cases, source_bytes, verify_schedule
from scripts.v22_evidence_effects import _review_attempt


def _echo(work):
    game, label = work
    return dict(game=game, label=label)


def _wrong(work):
    return dict(game="different")


class ClosedReviews(TestCase):
    def test_reordered_native_workers_return_the_original_order_and_report_their_own_costs(self):
        with TemporaryDirectory() as folder:
            captures = Path(folder) / "captures"
            journal = Path(folder) / "review.json"
            tasks = [("a", 1), ("b", 2), ("c", 3)]
            for game, length in tasks:
                path = captures / game / game / "public" / "checks"
                path.mkdir(parents=True)
                (path / "c.json").write_bytes(b"x" * length)
            retry = captures / "a/a/transport-retry/public/predictions"
            retry.mkdir(parents=True)
            (retry / "c.json").write_text("xxxx")
            self.assertEqual(source_bytes(captures, "a"), 5)
            expected = review_cases(captures, tasks, _echo, 1)
            with patch("scripts.v22_acceptance.resources", return_value=dict(available=128 << 30)):
                actual = review_cases(captures, tasks, _echo, 2, journal)
            self.assertEqual(actual, expected)
            records = json.loads(journal.read_bytes())
            self.assertEqual(records["decisions"][0]["start"], ["a", "c"])
            self.assertCountEqual(records["completed"], ["a", "b", "c"])
            self.assertEqual(records["review_costs"].keys(), {"a", "b", "c"})
            for game, cost in records["review_costs"].items():
                self.assertNotEqual(cost["pid"], os.getpid())
                self.assertGreaterEqual(cost["ended_ns"], cost["started_ns"])
                self.assertEqual(cost["public_input_bytes"], source_bytes(captures, game))
                self.assertGreater(cost["process_peak_kib"], 0)
            sizes = {game: source_bytes(captures, game) for game, _ in tasks}
            end = max(r["ended_ns"] for r in records["review_costs"].values())
            self.assertEqual(verify_schedule(records, sizes, 2, records["policy"], 0, end), end)
            for change in (
                lambda row: row["review_costs"].pop("b"),
                lambda row: row["review_costs"]["a"].update(public_input_bytes=4),
                lambda row: row["review_costs"]["a"].update(cpu_ns=-1),
                lambda row: row["review_costs"]["c"].update(ended_ns=end+1),
                lambda row: row["decisions"][0].update(limit=1),
                lambda row: row["decisions"][0]["start"].reverse(),
                lambda row: row["completed"].append("b"),
            ):
                invalid = deepcopy(records)
                change(invalid)
                with self.assertRaises(ValueError):
                    verify_schedule(invalid, sizes, 2, records["policy"], 0, end)

    def test_duplicate_invalid_and_misrouted_reviews_fail(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for jobs in (0, True, -1, 1.5):
                with self.assertRaises(ValueError):
                    review_cases(root, [("a", 1)], _echo, jobs)
            with self.assertRaises(ValueError):
                review_cases(root, [("a", 1), ("a", 2)], _echo, 2)
            with self.assertRaisesRegex(ValueError, "Different reviewed game"):
                review_cases(root, [("a", 1)], _wrong, 2)

    def test_missing_case_stays_a_failure_with_no_output_report(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            result = review_cases(root, [("a", root / "a", root, None)], _review_native, 2)
            self.assertIn("FileNotFoundError", result[0]["error"])
            self.assertFalse((root / "a.json").exists())

    def test_archive_must_be_verified_before_native_census(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            seal = {"budget": 50}
            original = {"game": "a"}
            with (patch("scripts.v21_public25.windows.verify", side_effect=ValueError("changed archive")) as check,
                  patch("scripts.v21_public25.inspect_case") as census):
                result = _review_native(("a", root/"captures/a", root, (seal, original)))
                self.assertEqual(result, dict(game="a", error="ValueError: changed archive"))
                check.assert_called_once_with(root/"checks/a", seal, original)
                census.assert_not_called()

    def test_attempt_worker_reopens_original_status_and_health_before_replay(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            case = root / "checks/a"
            case.mkdir(parents=True)
            raw = json.dumps(dict(game="a", health=dict(actions=50))).encode()
            task = "a", root, {}, sha256(raw).hexdigest()
            (case / "status.json").write_bytes(raw + b" ")
            with self.assertRaisesRegex(ValueError, "changed game report"):
                _review_attempt(task)
            (case / "status.json").write_bytes(raw)
            (case / "health.json").write_text('{"actions":49}')
            with self.assertRaisesRegex(ValueError, "replaced game report"):
                _review_attempt(task)
            (case / "health.json").write_text('{"actions":50}')
            with patch("scripts.v22_evidence_effects.verify_attempt", return_value=["attempt"]) as replay:
                self.assertEqual(_review_attempt(task), dict(game="a", attempts=["attempt"]))
                replay.assert_called_once_with(root, json.loads(raw), {})
