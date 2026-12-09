import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from tddesc_tools.codex_feedback import FeedbackLedger


class CodexFeedbackTests(unittest.TestCase):
    def test_concurrent_claim_and_resume_preserve_one_owner(self):
        with TemporaryDirectory() as temporary:
            ledger = FeedbackLedger(temporary)
            window = dict(id="window", stage="committed", record="revision")
            finding = dict(contract="residual_opportunity", function="diagnosis_intervention",
                           semantic_version=2, build="base", window="window", event="action")
            sequence = ledger.publish(window, [finding])
            self.assertEqual(ledger.publish(window, [finding]), sequence)
            issue, = ledger.pending()["issues"]
            self.assertEqual(len(issue["occurrences"]), 1)
            args = [sys.executable, "-m", "scripts.v14_public_validation", "codex-feedback", "claim",
                    "--audit-dir", temporary, "--issue", issue["id"], "--version", str(issue["version"])]
            contenders = [subprocess.Popen([*args, "--consumer", name], stdout=subprocess.PIPE,
                                            stderr=subprocess.PIPE, text=True) for name in ("first", "second")]
            payloads = [p.communicate(timeout=30)[0] for p in contenders]
            self.assertEqual(sum(p.returncode == 0 for p in contenders), 1)
            owner = json.loads(next(output for output in payloads if output))
            resumed, = ledger.pending(owner["consumer"], acknowledge=sequence)["issues"]
            self.assertEqual(resumed["claim"], owner["claim"])
            self.assertEqual(ledger.pending(owner["consumer"])["notices"], [])

            second = ledger.claim(issue["id"], "resumed-in-new-session", version=issue["version"],
                                  replace_generation=owner["generation"])
            evidence = dict(stage="reproduced", version=issue["version"], evidence={"report": "replayed"})
            with self.assertRaisesRegex(ValueError, "superseded"):
                ledger.record(owner["claim"], evidence)
            recorded = ledger.record(second["claim"], evidence)
            self.assertEqual(ledger.record(second["claim"], evidence), recorded)
            self.assertEqual(ledger.pending(second["consumer"])["issues"][0]["status"], "reproduced")

    def test_consumer_recovers_durable_notices(self):
        with TemporaryDirectory() as temporary:
            ledger = FeedbackLedger(temporary)
            wait = dict(id="same-window", stage="transport", record=None)
            done = dict(id="same-window", stage="committed", record="revision-1")
            one = ledger.publish(wait, [], consumer="codex")
            two = ledger.publish(done, [], consumer="codex")
            self.assertEqual(ledger.pending("another")["notices"], [])
            self.assertEqual(ledger.pending("codex", acknowledge=one)["notices"][0]["sequence"], two)
            self.assertEqual(FeedbackLedger(Path(temporary)).pending("codex")["cursor"], one)


if __name__ == "__main__":
    unittest.main()
