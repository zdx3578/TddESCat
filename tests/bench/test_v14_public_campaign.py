"""Two acceptance entrants share one campaign and cannot manufacture a passed P44."""

from concurrent.futures import ThreadPoolExecutor
import errno
import gzip
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Event, Lock
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import evaluate_public25 as campaign, v14_public_validation as oracle


class PublicCampaignTest(unittest.TestCase):
    def test_large_diagnostic_stream_preserves_full_report_and_atomic_replacement(self):
        payload = {"rows": [{"i": i, "text": "原始命令和回执", "nested": [True, None]} for i in range(12000)]}
        expected = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode()
        with TemporaryDirectory() as directory:
            output = Path(directory)
            oracle.write_diagnostic_report(output, payload)
            path = output / "diagnostic.json.gz"
            self.assertEqual(set(output.iterdir()), {path})
            self.assertLess(path.stat().st_size, len(expected))
            self.assertEqual(gzip.decompress(path.read_bytes()), expected)
            with self.assertRaises(TypeError):
                oracle.write_diagnostic_report(output, dict(payload, invalid=object()))
            self.assertEqual(set(output.iterdir()), {path})
            self.assertEqual(oracle.read_diagnostic_report(output), payload)
            oracle.write_diagnostic_report(output, {"final": True})
            self.assertEqual(oracle.read_diagnostic_report(output), {"final": True})

    def test_bounded_report_retains_the_full_payload_when_plain_storage_fails(self):
        payload={"environment_run":{"verified":True},"independent_verification":{"queries":["原回执"]*1000}}
        expected=(json.dumps(payload,ensure_ascii=False,indent=2)+"\n").encode()
        with TemporaryDirectory() as directory:
            output=Path(directory)
            real_replace=Path.replace

            def replace(source,destination):
                if destination.name=="diagnostic.json":
                    raise OSError(errno.ENOSPC,"test storage exhaustion")
                return real_replace(source,destination)

            with patch.object(Path,"replace",replace):
                oracle.write_diagnostic_report(output,payload)
            archive=output/"diagnostic.json.gz"
            self.assertEqual(set(output.iterdir()),{archive})
            self.assertEqual(gzip.decompress(archive.read_bytes()),expected)
            self.assertEqual(oracle.read_diagnostic_report(output),payload)

    def test_concurrent_entry_and_untrusted_win_rows(self):
        root = Path(__file__).resolve().parents[2]
        suite = campaign.read_task(root / "config/acceptance/arc_public25.toml")
        official = campaign.official_bundle(root, suite)
        if not official.is_dir():
            self.skipTest("official public catalog unavailable")
        with TemporaryDirectory() as directory:
            scratch = Path(directory) / "checkout"
            scratch.mkdir()
            subprocess.run(["git", "init", "-q", str(scratch)], check=True)
            subprocess.run(["git","-c","user.name=acceptance","-c","user.email=acceptance@localhost",
                            "commit","--allow-empty","-qm","isolated campaign test"],cwd=scratch,check=True)
            for path in ("config", "target", "python", "rust-toolchain.toml"):
                (scratch/path).symlink_to(root/path, target_is_directory=(root/path).is_dir())
            profile = root / "config/v14_public25.toml"
            synthetic_identity = {"isolated_test_build": True}
            counted, lock = [], Lock()
            busy, overlap = set(), []
            roster = suite["game_ids"]
            second_cpu_progress = Event()

            def reported(case, game, runtime, *, cpu=None):
                with lock:
                    counted.append(game)
                    if cpu in busy:
                        overlap.append((game, cpu))
                    busy.add(cpu)
                try:
                    if game == roster[0]:
                        if not second_cpu_progress.wait(timeout=5):
                            raise RuntimeError("An idle CPU did not advance its own queue")
                    elif game == roster[3]:
                        second_cpu_progress.set()
                finally:
                    with lock:
                        busy.discard(cpu)
                return {"game_id":game,"worker_exit":0,"verified":True,"state":"WIN","scorecard_win":True}
            def entrant(i):
                args = SimpleNamespace(agent=profile, output=scratch / f"request-{i}", bundle=official, workers=2)
                return campaign.shared_public_campaign(args)
            # The scratch git directory has no native toolchain of its own.
            runtime = campaign.runtime_paths(root)
            with (patch.object(campaign, "ROOT", scratch),
                  patch.object(campaign, "runtime_paths", return_value=runtime),
                  patch.object(campaign.os,"sched_getaffinity",return_value={0,1}),
                  patch.object(campaign,"learning_build_identity",return_value=synthetic_identity),
                  patch.object(campaign,"verify_compute_profile",return_value={"capabilities":{}}),
                  patch.object(campaign,"build_identity",return_value={"isolated_test_worker":True}),
                  patch.object(campaign,"evaluate_game",side_effect=reported)):
                with ThreadPoolExecutor(max_workers=2) as pool:
                    results = list(pool.map(entrant, (1,2)))
                shared, old = campaign.campaign_registries(scratch)
                pointer, = shared.glob("*/location.json")
                original = old/pointer.relative_to(shared)
                original.parent.mkdir(parents=True)
                pointer.rename(original)
                usage = results[0][1]/"disk-usage.json"
                before = usage.read_bytes()
                self.assertEqual(entrant(3), results[0])
                self.assertEqual(pointer.read_bytes(), original.read_bytes())
                self.assertEqual(usage.read_bytes(), before)
            self.assertEqual(results[0], results[1])
            self.assertCountEqual(counted, suite["game_ids"])
            self.assertEqual(overlap, [])
            status, selected = results[0]
            self.assertEqual(status,0)
            self.assertTrue((selected/"disk-usage.json").is_file())
            manifest=json.loads((selected/"manifest.json").read_bytes())
            self.assertEqual(manifest["ordinary_action_budget"],"unlimited")
            self.assertIsNone(manifest["wall_clock_budget_seconds"])
            with (patch.object(oracle,"learning_build_identity",return_value=synthetic_identity),
                  patch.object(oracle,"runtime_paths",return_value=runtime)):
                out = scratch/"raw-audit.json"
                fail = oracle.audit(scratch,SimpleNamespace(campaign=selected,output=out,agent=profile,bundle=official))
            audit=json.loads(out.read_bytes())
            self.assertEqual(fail,1)
            self.assertTrue(audit["fixed_current_build"])
            self.assertEqual((audit["P44"],audit["wins"],len(audit["unverified"])),("FAIL",0,25))


if __name__ == "__main__":
    unittest.main()
