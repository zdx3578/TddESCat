"""Two acceptance entrants share one campaign and cannot manufacture a passed P44."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import zlib
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import evaluate_public25 as campaign, v14_public_validation as oracle
from scripts.v14_public_prefix import choose_prefix, freeze_prefix


class PublicCampaignTest(unittest.TestCase):
    def test_prefix_copies_only_frozen_dependencies(self):
        with TemporaryDirectory() as temp:
            src=Path(temp)/"capture"
            def put(name, value):
                path=src/name
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(value if isinstance(value,bytes) else json.dumps(value).encode())
            def blob(value):
                data=value if isinstance(value,bytes) else json.dumps(value).encode()
                ref=hashlib.sha256(data).hexdigest()
                put("blobs/"+ref,data)
                return ref
            for f in ("supervision.json","agent.toml","arc-source.json","supervisor.lock"):
                put(f,b"{}")
            known=blob(b"source pixels")
            graph=json.dumps({"nodes":[["ref",{"blob":known}]]}).encode()
            compressed=blob(zlib.compress(graph))
            manifest=blob({"owners":{"run":{"codec":"zlib-gear-v1","chunks":[compressed],"bytes":len(graph),
                                               "sha256":hashlib.sha256(graph).hexdigest()}}})
            events=[]
            responses=[]
            for seq, action in enumerate((0,1,2),1):
                cmd=f"c{seq:09}"
                ref="e-test-"+cmd
                response=blob({"state":"NOT_FINISHED","marker":seq})
                responses.append(response)
                request=json.dumps({"action":action})
                sha=hashlib.sha256(request.encode()).hexdigest()
                put(f"commands/{cmd}.json",{"sequence":seq,"completion":"confirmed","request_sha256":sha,
                                            "request_body":request,"response_blob":response})
                event={"before_ref":events[-1]["event_id"] if events else None, "event_id":ref,"command_ref":cmd,
                       "sequence":seq,"action":{"id":action},"response_blob":response,"request_sha256":sha}
                put(f"events/{ref}.json",event)
                put(f"predictions/{cmd}.json", {"action":event["action"]})
                if action:
                    put(f"checks/{cmd}.json",{})
                    put(f"decisions/{cmd}.json",{})
                    put(f"learning/cognitive-journal/{event['before_ref']}-dispatch.json",{"manifest":manifest})
                events.append(event)
            subset=choose_prefix(src,1)
            self.assertEqual(subset,events[:2])
            kept=Path(temp)/"prefix"
            freeze_prefix(src,kept,subset)
            self.assertTrue((kept/"blobs"/known).is_file())
            self.assertTrue((kept/"blobs"/compressed).is_file())
            self.assertFalse((kept/"blobs"/responses[-1]).exists())
            self.assertFalse((kept/"commands/c000000003.json").exists())
            self.assertEqual(json.loads((kept/"predictions/c000000001.json").read_bytes()), {"action":{"id":0}})
            self.assertFalse((kept/"predictions/c000000003.json").exists())
            (src/"checks/c000000002.json").unlink()
            self.assertIsNone(choose_prefix(src,1))
            put("checks/c000000002.json",{})
            (src/"predictions/c000000001.json").unlink()
            self.assertIsNone(choose_prefix(src,1))

    def test_concurrent_entry_and_untrusted_win_rows(self):
        root = Path(__file__).resolve().parents[2]
        suite = campaign.read_task(root / "config/acceptance/arc_public25.toml")
        official = campaign.official_bundle(root, suite)
        if not official.is_dir():
            self.skipTest("official public catalog unavailable")
        with TemporaryDirectory() as directory:
            scratch = Path(directory)
            subprocess.run(["git", "init", "-q", str(scratch)], check=True)
            subprocess.run(["git","-c","user.name=acceptance","-c","user.email=acceptance@localhost",
                            "commit","--allow-empty","-qm","isolated campaign test"],cwd=scratch,check=True)
            for path in ("config", "target", "python"):
                (scratch/path).symlink_to(root/path, target_is_directory=True)
            profile = root / "config/v14_public25.toml"
            synthetic_identity = {"isolated_test_build": True}
            counted, lock = [], Lock()
            def reported(case, game, runtime):
                with lock:
                    counted.append(game)
                return {"game_id":game,"worker_exit":0,"verified":True,"state":"WIN","scorecard_win":True}
            def entrant(i):
                args = SimpleNamespace(agent=profile, output=scratch / f"request-{i}", bundle=official, workers=2)
                return campaign.shared_public_campaign(args)
            with (patch.object(campaign, "ROOT", scratch),
                  patch.object(campaign,"learning_build_identity",return_value=synthetic_identity),
                  patch.object(campaign,"verify_compute_profile",return_value={"capabilities":{}}),
                  patch.object(campaign,"build_identity",return_value={"isolated_test_worker":True}),
                  patch.object(campaign,"evaluate_game",side_effect=reported)):
                with ThreadPoolExecutor(max_workers=2) as pool:
                    results = list(pool.map(entrant, (1,2)))
            self.assertEqual(results[0], results[1])
            self.assertCountEqual(counted, suite["game_ids"])
            status, selected = results[0]
            self.assertEqual(status,0)
            manifest=json.loads((selected/"manifest.json").read_bytes())
            self.assertEqual(manifest["ordinary_action_budget"],"unlimited")
            self.assertIsNone(manifest["wall_clock_budget_seconds"])
            with patch.object(oracle,"learning_build_identity",return_value=synthetic_identity):
                out = scratch/"raw-audit.json"
                fail = oracle.audit(scratch,SimpleNamespace(campaign=selected,output=out,agent=profile,bundle=official))
            audit=json.loads(out.read_bytes())
            self.assertEqual(fail,1)
            self.assertTrue(audit["fixed_current_build"])
            self.assertEqual((audit["P44"],audit["wins"],len(audit["unverified"])),("FAIL",0,25))


if __name__ == "__main__":
    unittest.main()
