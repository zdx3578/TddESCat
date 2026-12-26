import json
from pathlib import Path
import unittest

from tests.bench.v21_native_history import checked, review


EVIDENCE = Path(__file__).resolve().parents[2] / "docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence"
LOGS = EVIDENCE / "native-history"
REFERENCE = EVIDENCE / "surround-generated"


class NativeHistoryTests(unittest.TestCase):
    def test_every_batch(self):
        expected = json.loads((LOGS / "results.json").read_bytes())
        self.assertEqual(json.loads(json.dumps(review(LOGS, REFERENCE))), expected)

    def test_perturbation(self):
        raw = (LOGS / "native-4-third.log").read_text()
        answers = json.loads((REFERENCE / "third/review.json").read_bytes())
        lines = raw.splitlines()
        for damaged in (raw.replace("action_cap ", "skipped "),
                        raw.replace("native_quotients=", "native_quotients=0 extra="),
                        raw.replace('"rebuilt":2', '"rebuilt":0', 1),
                        raw.replace('"wrong":', '"wrong":100000,"invalid":', 1),
                        "\n".join([lines[0], *lines]), "\n".join([lines[0], *lines[:-1]])):
            self.assertNotEqual(raw, damaged)
            with self.assertRaises(ValueError):
                checked(damaged, answers)
        answers["methods"]["generated"]["exact"] -= 1
        with self.assertRaisesRegex(ValueError, "freeze"):
            checked(raw, answers)
