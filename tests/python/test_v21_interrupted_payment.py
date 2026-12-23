"""The same transport receipt cannot be billed again after native writer loss."""
from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from tests.bench.v21_interrupted_payment import check_reports, compare, compare_prefix, verify_build


class InterruptedPayment(unittest.TestCase):
    def test_launcher_identity_is_not_the_interpreter_digest(self):
        recorded = dict(runtime_config={"sha256": "host"}, source_sha256="source",
                        compute_backends=dict(solver_python="environment", circuit_python="environment",
                                              factor_kernel="native"))
        local = dict(recorded, runtime_config={"sha256": "other-host"})
        self.assertTrue(verify_build(recorded, recorded)["same_runtime"])
        self.assertFalse(verify_build(recorded, local)["same_runtime"])
        for field in recorded["compute_backends"]:
            broken = deepcopy(local)
            broken["compute_backends"][field] = "executable"
            with self.assertRaises(ValueError):
                verify_build(recorded, broken)
        for broken in (dict(local, source_sha256="wrong"), dict(local, injected=True), {}):
            with self.assertRaises(ValueError):
                verify_build(recorded, broken)

    def test_separate_writer_resume_and_reopen(self):
        last = dict(event="e4", command="c4", evidence=dict(decision_sha256="d", check_sha256="q"))
        crash = dict(mode="sealed", pid=1, event="e4", command="c4", dispatch="prefix",
                     decision="d", digest="q", inode=400)
        resumed = dict(mode="resume", pid=2, watermark="e4", start="prefix", checkpoint="final", sent=0,
                       reprocessed=["e4"], commits=["settlement"], inode=400, windows=5, groups=4, paid=3)
        reopened = dict(resumed, mode="reopen", pid=3, start="final", reprocessed=[], commits=[],
                        compared="prices groups receipts generator invalid claims verdicts queue publications".split())
        check_reports(last, crash, resumed, reopened)
        check_reports(last, dict(crash, mode="published"), resumed, reopened)
        for index, corruptions in enumerate((
            [dict(mode="shutdown"), dict(digest="x"), dict(command="c3"), dict(event="e2"), dict(dispatch="p")],
            [dict(reprocessed=[]), dict(reprocessed=["e4", "e4"]), dict(commits=["settlement"]*2), dict(sent=1),
             dict(inode=100), dict(watermark="e5"), dict(start="other"), dict(pid=1)],
            [dict(pid=2), dict(pid=1), dict(inode=200), dict(sent=1), dict(commits=["settlement"]), dict(groups=1),
             dict(paid=4), dict(reprocessed=["e4"]), dict(compared=["claims"]), dict(checkpoint="new")],
        )):
            for change in corruptions:
                broken = [crash, resumed, reopened]
                broken[index] = dict(broken[index], **change)
                with self.assertRaises(ValueError):
                    check_reports(last, *broken)

    def test_per_epoch_delta_may_move_but_final_proof_chain_cannot(self):
        a = dict(counts={"N": 2, "L": 2}, confirmed="e", completed="e", latest={"event": "e"},
                 open={}, confirmed_actions=[{"event": x, "proof": "p" + x} for x in ("d", "e")],
                 confirmed_resets=[{"event": "c"}], unconfirmed_commands=[], unregistered_receipt=None,
                 committed_counts_match=True, ingestion_failure=None, closed=[])
        b = dict(a, closed=[{"event": "e"}])
        self.assertEqual(compare_prefix(a, a), compare_prefix(a, b))
        for field in set(a) - {"closed"}:
            broken = deepcopy(b)
            broken[field] = "substituted"
            with self.assertRaises(ValueError):
                compare_prefix(a, broken)
        for index in (0, 1):
            broken = deepcopy(b)
            broken["confirmed_actions"][index]["proof"] = "other"
            with self.assertRaises(ValueError):
                compare_prefix(a, broken)

    @unittest.skipUnless(os.getenv("TDDE_INTERRUPTED_PAYMENT"), "Requires the original and an interrupted native copy")
    def test_real_recovery_matches_each_public_command_and_price(self):
        source, out = map(Path, os.environ["TDDE_INTERRUPTED_PAYMENT"].split(os.pathsep))
        report = json.loads((out / "verified.json").read_bytes())
        replay = compare(source, out)
        self.assertEqual({k: report[k] for k in replay}, replay)
        self.assertEqual([r["exit"] for r in report["processes"]], [86 if report["mode"] == "sealed" else 87, 0, 0])
        self.assertGreater(replay["price_windows"], 0)
        self.assertEqual(replay["extra_dispatches"], 0)
        self.assertEqual(replay["reopen_commits"], 0)
