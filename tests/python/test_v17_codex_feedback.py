import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from tddesc_tools.codex_feedback import (
    FeedbackLedger, WITNESS_ISSUE, check_original_source, check_source_independence,
    new_build_discovery, original_opportunity,
)
from tddesc_tools.public_run import implementation_identity
from tddesc_tools.suite import learning_source_digest


class CodexFeedbackTests(unittest.TestCase):
    def test_commit_qualification_checks_the_actual_source_before_launch(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)

            def git(*args):
                return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

            git("init", "-q")
            (root / "python").mkdir()
            source = root / "python/entry.py"
            source.write_text("pass\n")
            (root / "gap/ActionCognition/bin").mkdir(parents=True)
            serve = root / "gap/ActionCognition/bin/serve.g"
            serve.write_text("1 + 1;\n")
            git("add", "python", "gap")
            git("-c", "user.name=Test", "-c", "user.email=test@example.org", "-c", "commit.gpgsign=false",
                "commit", "-qm", "建立本地源码基线")
            build = dict(source_sha256=learning_source_digest(root))
            self.assertEqual(implementation_identity(root, build), (git("rev-parse", "HEAD"), "verified"))
            self.assertEqual(implementation_identity(root, dict(source_sha256="")),
                             (None, "changed_during_build"))
            git("update-index", "--assume-unchanged", str(serve))
            old = serve.read_bytes()
            serve.write_text("2 + 2;\n")
            self.assertFalse(git("status", "--porcelain"))
            tampered = dict(source_sha256=learning_source_digest(root))
            self.assertNotEqual(tampered, build)
            self.assertEqual(implementation_identity(root, tampered), (None, "uncommitted_sources"))
            serve.write_bytes(old)
            git("update-index", "--no-assume-unchanged", str(serve))
            self.assertEqual(implementation_identity(root, build), (git("rev-parse", "HEAD"), "verified"))
            source.write_text("pass\npass\n")
            self.assertEqual(implementation_identity(root, build), (None, "uncommitted_sources"))
            git("update-index", "--assume-unchanged", "python/entry.py")
            self.assertFalse(git("status", "--porcelain"))
            changed = dict(source_sha256=learning_source_digest(root))
            self.assertEqual(implementation_identity(root, changed), (None, "uncommitted_sources"))
            git("update-index", "--no-assume-unchanged", "python/entry.py")
            git("add", "python")
            self.assertEqual(implementation_identity(root, build), (None, "uncommitted_sources"))

    def test_repair_build_requires_independent_confirmation(self):
        for status in ("committed", "awaiting_original", "passed_original"):
            version = dict(status=status, build="original", repair="patch")
            self.assertFalse(new_build_discovery(version, "original"))
            self.assertFalse(new_build_discovery(version, "patch"))
            self.assertTrue(new_build_discovery(version, "later"))

    def test_refutation_excludes_only_the_exact_new_finding(self):
        # Symbolic equality cases only, without a notice, receipt or ledger.
        repair = dict(build="patch", window="new", event="b-c2")
        check_source_independence([repair], "patch", "original_refuted", "new", "b-c2")
        for stage, source in (
                ("original_passed", repair),
                ("original_refuted", dict(repair, build="original")),
                ("original_refuted", dict(repair, event="b-c1")),
                ("original_refuted", dict(repair, build="original", window="old", event="b-c3"))):
            with self.assertRaisesRegex(ValueError, "reused"):
                check_source_independence([source], "patch", stage, "new", "b-c2")

    def test_official_catalog_alone_is_not_a_launch(self):
        catalog = json.loads((Path(__file__).resolve().parents[2]/"config/official-public25-sources.json").read_bytes())
        game = next(iter(catalog["games"]))
        with self.assertRaisesRegex(ValueError, "pinned"):
            check_original_source(catalog["games"][game], game, catalog)

    def test_an_empty_review_never_qualifies_a_repair(self):
        commit = "a" * 40
        report = dict(supervision=dict(implementation_commit=commit))
        with self.assertRaisesRegex(ValueError, "sealed"):
            original_opportunity(report, WITNESS_ISSUE, commit, "original_passed", "", "")
        report["supervision"]["launch_identity"] = "verified"
        report.update(audit_status="audited_prefix", windows=[])
        with self.assertRaisesRegex(ValueError, "opportunity"):
            original_opportunity(report, WITNESS_ISSUE, commit, "original_passed", "", "")
        with self.assertRaisesRegex(ValueError, "ingestion failure"):
            original_opportunity(report, WITNESS_ISSUE, commit, "original_refuted", "", "")

    @staticmethod
    def publish_issue(ledger, window, contract, *, consumer=None, build="base"):
        notice = dict(id=window, stage="committed", record=f"revision-{window}")
        finding = dict(contract=contract, function="diagnosis_intervention", semantic_version=2,
                       build=build, window=window, event=f"event-{window}")
        return ledger.publish(notice, [finding], consumer=consumer)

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

    def test_claim_next_competes_for_only_the_broadcast_issue(self):
        with TemporaryDirectory() as temporary:
            ledger = FeedbackLedger(temporary)
            self.publish_issue(ledger, "private", "unrelated", consumer="other")
            sequence = self.publish_issue(ledger, "broadcast", "shared", build=None)
            args = [sys.executable, "-m", "scripts.v14_public_validation", "codex-feedback", "claim-next",
                    "--audit-dir", temporary]
            names = ("first", "second")
            contenders = [subprocess.Popen([*args, "--consumer", name], stdout=subprocess.PIPE,
                                            stderr=subprocess.PIPE, text=True) for name in names]
            results = []
            for contender in contenders:
                output, error = contender.communicate(timeout=30)
                self.assertEqual(contender.returncode, 0, error)
                results.append(json.loads(output))
            owner, = [row for row in results if row is not None]
            self.assertEqual(owner["occurrences"][0]["sequence"], sequence)
            self.assertEqual(owner["generation"], 1)
            self.assertEqual(results[names.index(owner["consumer"])], owner)
            self.assertEqual(ledger.pending(owner["consumer"])["cursor"], 0)

    def test_claim_next_resumes_a_terminated_consumer_without_moving_its_cursor(self):
        with TemporaryDirectory() as temporary:
            ledger = FeedbackLedger(temporary)
            one = self.publish_issue(ledger, "first", "first-defect", consumer="codex")
            two = self.publish_issue(ledger, "second", "second-defect", consumer="codex")
            worker = """
import json, sys
sys.path.insert(0, sys.argv[2])
from tddesc_tools.codex_feedback import FeedbackLedger
row = FeedbackLedger(sys.argv[1]).claim_next('codex')
print(json.dumps(row), flush=True)
sys.stdin.read()
"""
            source = str(Path(__file__).resolve().parents[2]/"python/src")
            with subprocess.Popen([sys.executable, "-B", "-c", worker, temporary, source], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as client:
                try:
                    line = client.stdout.readline()
                    if not line:
                        self.fail("Feedback worker exited without a claim. " + client.stderr.read())
                    started = json.loads(line)
                finally:
                    client.terminate()
                    client.communicate(timeout=30)

            self.assertEqual(ledger.pending("codex")["cursor"], 0)
            self.assertEqual(started["occurrences"][0]["sequence"], one)
            ledger.pending("codex", acknowledge=two)
            restarted = FeedbackLedger(temporary)
            self.assertEqual(restarted.claim_next("codex"), started)
            restarted.record(started["claim"], dict(stage="reproduced", version=started["version"],
                                                   evidence={"report": "replayed"}))
            self.assertEqual(restarted.claim_next("codex"), dict(started, status="reproduced"))
            restarted.record(started["claim"], dict(stage="committed", version=started["version"],
                                                   commit="a" * 40, evidence={"functions": ["producer"]}))
            next_issue = restarted.claim_next("codex")
            self.assertEqual(next_issue["occurrences"][0]["sequence"], two)
            self.assertEqual(restarted.pending("codex")["cursor"], two)

    def test_claim_next_uses_only_visible_notices_for_the_reopened_build(self):
        with TemporaryDirectory() as temporary:
            ledger = FeedbackLedger(temporary)
            self.publish_issue(ledger, "old", "defect", consumer="former")
            first = ledger.claim_next("former")
            ledger.record(first["claim"], dict(stage="reproduced", version=first["version"],
                                               evidence={"report": "replayed"}))
            ledger.record(first["claim"], dict(stage="committed", version=first["version"],
                                               commit="a" * 40, evidence={"functions": ["producer"]}))
            sequence = self.publish_issue(ledger, "new", "defect", consumer="next", build="new-build")
            late = self.publish_issue(ledger, "late-old", "defect", consumer="former")
            separate = self.publish_issue(ledger, "separate", "defect", consumer="other", build="new-build")
            self.assertIn(late, [notice["sequence"] for notice in ledger.pending("former")["notices"]])
            self.assertIsNone(ledger.claim_next("former"))
            broadcast = self.publish_issue(ledger, "broadcast", "defect", build="new-build")
            current = ledger.claim_next("next")
            self.assertEqual(current["id"], first["id"])
            self.assertEqual(current["version"], first["version"] + 1)
            self.assertNotEqual(current["claim"], first["claim"])
            self.assertEqual([source["sequence"] for source in current["occurrences"]], [sequence, broadcast])
            with self.assertRaisesRegex(ValueError, "superseded"):
                ledger.record(first["claim"], dict(stage="reproduced", version=first["version"],
                                                   evidence={"report": "stale"}))

            replacement = ledger.claim(current["id"], "other", version=current["version"],
                                       replace_generation=current["generation"])
            resumed = FeedbackLedger(temporary).claim_next("other")
            self.assertEqual(resumed["claim"], replacement["claim"])
            self.assertEqual([source["sequence"] for source in resumed["occurrences"]], [separate, broadcast])
            self.assertIsNone(ledger.claim_next("next"))


if __name__ == "__main__":
    unittest.main()
