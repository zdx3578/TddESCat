"""The paired experiments must be derivable from their original sealed inputs."""
import gzip
from io import BytesIO
import json
from pathlib import Path
import unittest

from tests.bench.v21_inverse_receipts import Transcript, audit, predict, verify_export, verify_variation
from tests.bench.v21_inverse_review_run import verify_files


EVIDENCE = Path(__file__).resolve().parents[2] / "docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence"
INPUTS = EVIDENCE / "inverse-control"


class InterventionReceiptTests(unittest.TestCase):
    def setUp(self):
        with gzip.open(INPUTS/"committed.json.gz") as file:
            self.frozen = json.load(file)
        self.stage = self.frozen["stages"]["joint"]

    def test_public_prefix_and_all_returned_frames(self):
        verify_files(INPUTS)
        capture = EVIDENCE/"joint/live/lp85-305b61c3.jsonl.gz"
        actual = audit(INPUTS, capture)
        self.assertEqual(actual, json.loads((INPUTS/"control-check.json").read_bytes()))
        self.assertEqual((actual["workers"], actual["costs"]["tested_actions"]), (4, 165))
        self.assertEqual(actual["stats"]["transition"]["outside_errors"], 26)

    def test_detached_worker_and_count_fail(self):
        self.stage["purpose"]["count"] = "1"
        with self.assertRaises(ValueError):
            verify_export(self.stage)

    def test_equal_colours_do_not_hide_a_non_bijective_move(self):
        move = self.stage["moves"][self.stage["path"][0]-1]
        move[0] = move[1]
        with self.assertRaisesRegex(ValueError, "bijection"):
            list(predict(self.stage, self.stage))

    def test_window_reads_do_not_repair_a_stale_write(self):
        self.stage["steps"][1]["writes"][0][2] = -1
        with self.assertRaisesRegex(ValueError, "write"):
            list(predict(self.stage, self.stage))

    def test_control_contrast_has_exactly_one_changed_binding(self):
        trial = next(row for row in self.frozen["probes"] if row["kind"] == "one_binding")
        trial["path"][-1] = -1
        with self.assertRaisesRegex(ValueError, "first binding"):
            verify_variation(self.stage, trial)

    def test_replacement_receipt_is_not_a_new_dispatch(self):
        stream = BytesIO(b'{"kind":"receipt","time_ns":1}\n')
        with self.assertRaisesRegex(ValueError, "dispatch"):
            Transcript(stream).sample("test", 1, [2, -1, -1], {"available_actions": [2]}, 1)
