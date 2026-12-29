"""Capacity never grants evidence for missing games or unsettled actions."""
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import v22_capacity as cap


def write(path, doc, when=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding="utf-8")
    if when is not None:
        os.utime(path, ns=(when, when))


def state(root):
    return {p: (p.stat().st_mtime_ns, sha256(p.read_bytes()).digest())
            for p in root.rglob("*") if p.is_file()}


class Capacity(unittest.TestCase):
    def setUp(self):
        workspace = TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = root = Path(workspace.name)
        self.game = game = "a-123"
        self.launch = dict(commit="1"*40, games=[game, "waiting"], budget=300, window_storage="json-gzip-v2")
        write(root/"manifest.json", dict(stage="public300", launch=self.launch))
        write(root/"captures/collection-start.json", self.launch)
        self.public = root/"captures"/game/game/"public"
        self.journal = self.public/"learning/cognitive-journal"
        self.execution = self.public/"learning/execution.jsonl"
        self.costs = root/"costs.json"
        cost = dict(payload_bytes={"json-gzip-v1": 100, "json-gzip-v2": 50}, numeric_claims=100,
                    window_bytes=40, other_bytes=10, review_seconds=dict.fromkeys(cap.COSTS, 1))
        self.ref = dict(scope="measured_public50_review_costs_v1", actions_per_game=50, commit="9"*40,
                        source="test", games=dict.fromkeys(self.launch["games"], cost))
        write(self.costs, self.ref)

    def actions(self, n, resets=(1,), pending=False):
        before, executions = None, []
        for seq in range(1, n+len(resets)+1):
            issued = (1_790_000_000+2*seq)*10**9
            cmd = "c%09d" % seq
            key = "e-123-"+cmd
            act = seq not in resets
            event = dict(command_ref=cmd, event_id=key, sequence=seq, before_ref=before,
                         version_refs=dict(game=self.game), action=dict(id=int(act)))
            write(self.public/"events"/(key+".json"), event, issued)
            if act:
                write(self.public/"commands"/(cmd+".json"), {}, issued)
                for kind in cap.PAYLOADS:
                    write(self.public/kind/(cmd+".json"), "a"*seq, issued)
                executions.append(dict(command=cmd, stage="persist_check", counters=dict(revision_numeric_claims=seq)))
            if not pending or seq < n+len(resets):
                write(self.journal/(key+"-settled.json"), dict(manifest="f"*64), issued+10**9)
            before = key
        self.execution.write_text("".join(json.dumps(row)+"\n" for row in executions))

    def observe(self, n=20, ref=None):
        return cap.calibrate(self.root, n, 300, reference=ref)

    def test_read_only_four_cuts_and_reset(self):
        self.actions(50, (1, 10))
        before = state(self.root)
        for n in cap.CUTS:
            result = self.observe(n, self.costs)
            self.assertEqual(result["observed_games"], [self.game])
            self.assertEqual(result["missing_games"], ["waiting"])
            self.assertEqual(result["reference"]["payload_basis"], "json-gzip-v2")
            self.assertEqual(result["games"]["waiting"]["status"], "not_started")
            self.assertEqual(result["scope"], "capacity_estimate_only")
            case = result["games"][self.game]
            self.assertEqual(case["resets"], 2)
            expected = [i for i in range(1, n+3) if i not in (1, 10)]
            self.assertEqual(case["series"]["numeric"], expected)
            self.assertEqual(case["series"]["payload"], [3*(i+2) for i in expected])
            self.assertEqual(sum(case["series"]["elapsed"]), 2*n+1)
            for mode, summary in result["observed_projection"].items():
                self.assertEqual(summary["games"], 1)
                scale = cap.project(case["series"]["payload"], 300, mode)/50
                self.assertEqual(summary["review_worker_seconds"]["windows"], scale)
                self.assertEqual(summary["review_ideal_seconds"], 6*scale)
                self.assertEqual(summary["claim_games"], 1)
        self.assertEqual(state(self.root), before)

    def test_incomplete_last_event_is_not_a_step(self):
        self.actions(20, pending=True)
        result = self.observe()
        self.assertEqual(result["observed_games"], [])
        self.assertEqual(result["games"][self.game]["settled"], 19)
        self.assertEqual(result["games"][self.game]["status"], "waiting")
        self.assertIsNone(result["observed_projection"]["recent"])

    def test_unreadable_future_does_not_change_the_settled_prefix(self):
        self.actions(21)
        result = self.observe()
        self.assertNotIn("review_worker_seconds", result["observed_projection"]["flat"])
        (self.public/"events/e-123-c000000022.json").write_bytes(b"[")
        with self.execution.open("ab") as stream:
            stream.write(b"broken trailing record\n")
        (self.public/"checks/c000000022.json").write_bytes(b"x"*20000)
        self.assertEqual(self.observe()["games"], result["games"])

    def test_missing_numeric_trace_stays_unknown(self):
        self.actions(20)
        lines = self.execution.read_text().splitlines()
        item = json.loads(lines[1])
        item["counters"].clear()
        self.execution.write_text("\n".join([lines[0], json.dumps(item), *lines[2:]])+"\n")
        result = self.observe(ref=self.costs)
        self.assertNotIn("numeric", result["games"][self.game]["series"])
        self.assertEqual(result["observed_projection"]["flat"]["claim_games"], 0)
        self.execution.unlink()
        self.assertNotIn("numeric", self.observe()["games"][self.game]["series"])

    def test_missing_payload_and_changed_event_disallow_projection(self):
        self.actions(20)
        (self.public/"checks/c000000005.json").unlink()
        self.assertEqual(self.observe()["games"][self.game]["status"], "unknown")
        self.actions(20)
        path = self.public/"events/e-123-c000000005.json"
        write(path, dict(json.loads(path.read_bytes()), before_ref=None))
        self.assertEqual(self.observe()["games"][self.game]["status"], "unknown")
        self.actions(20)
        with patch.object(cap, "settled", side_effect=[cap.settled(self.public, self.game, 20), ([], 0)]):
            self.assertEqual(self.observe()["games"][self.game]["status"], "unknown")

    def test_retry_and_linked_files(self):
        self.actions(20)
        retry = self.public.parent/"transport-retry/public"
        retry.parent.mkdir()
        self.public.rename(retry)
        (retry/"tmp").hardlink_to(retry/"checks/c000000002.json")
        (retry/"pointer").symlink_to(retry/"checks/c000000003.json")
        data = self.observe()["games"][self.game]
        self.assertEqual(data["attempt"], "transport-retry")
        (retry/"tmp").unlink()
        (retry/"pointer").unlink()
        self.assertEqual(data["series"], self.observe()["games"][self.game]["series"])

    def test_bound_source_horizons_and_reference(self):
        for games in (["../escape"], ["a-123", "a-123"], ["b-123"]):
            with self.assertRaises(ValueError):
                cap.calibrate(self.root, 20, 300, games)
        self.assertRaises(ValueError, cap.calibrate, self.root, 15, 300)
        self.assertRaises(ValueError, cap.calibrate, self.root, 20, 299)
        self.ref["games"][self.game]["review_seconds"]["verify"] = -1
        write(self.costs, self.ref)
        self.assertRaises(ValueError, self.observe, 20, self.costs)
        write(self.root/"captures/collection-start.json", dict(self.launch, commit="e"*40))
        self.assertRaises(ValueError, self.observe)

    def test_projection_on_fixed_linear_and_decreasing_series(self):
        for mode in cap.MODES:
            self.assertEqual(cap.project([2]*20, 20, mode), 40)
        for mode in ("linear", "recent"):
            self.assertEqual(cap.project(list(range(1, 21)), 300, mode), sum(range(1, 301)))
        self.assertEqual(cap.project(list(range(20, 0, -1)), 300, "recent"), 210+280*5.5)
        self.assertRaises(ValueError, cap.project, [1]*9, 20, "flat")
        self.assertRaises(ValueError, cap.project, [float("nan")]*20, 20, "flat")
