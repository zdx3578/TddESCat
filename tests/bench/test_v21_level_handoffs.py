import copy
import json
import os
import unittest
from pathlib import Path

from scripts.check_v13_process import public_response
from scripts.v21_level_handoffs import LevelHandoffs, first_reader
from scripts.v21_scoped_claims import dispatch_uses
from tests.bench.v21_recheck_level import read


class LevelHandoffTest(unittest.TestCase):
    def test_boundary_waits_for_immediate_successor(self):
        before = dict(game_id="g", guid="u", levels_completed=1, state="NOT_FINISHED",
                      available_actions=[1, 3], full_reset=False)
        after = dict(before, levels_completed=2, available_actions=[4])
        event = dict(sequence=2, action=dict(id=3), event_id="e2", before_ref="e1")
        audit = LevelHandoffs()
        audit.observe(event, before, after, None)
        self.assertEqual(audit.report()["waiting"], 1)
        self.assertEqual(audit.pending["menu"], [4])
        self.assertEqual(audit.pending["old_menu"], [1, 3])
        reset = dict(sequence=3, action=dict(id=0), event_id="e3", before_ref="e2")
        with self.assertRaises(ValueError):
            audit.observe(dict(reset, before_ref="e1"), after, after, None)
        with self.assertRaises(ValueError):
            audit.observe(dict(reset, action=dict(id=3)), after, after, None,
                          decision=dict(before_ref="e2", action=dict(id=3)))
        audit.observe(reset, after, after, None)
        self.assertEqual(audit.report()["rows"][0]["status"], "reset_before_service")
        self.assertEqual(audit.report()["paid"], 0)
        self.assertEqual(audit.report()["waiting"], 0)
        audit.observe(dict(event, before_ref="e3", sequence=4, event_id="e4"),
                      after, dict(after, levels_completed=3, state="WIN"), None)
        self.assertIsNone(audit.pending)
        self.assertEqual(audit.report()["rows"][-1]["status"], "terminal")

    @unittest.skipUnless(os.getenv("TDDE_HANDOFF_ORIGINALS"), "requires original level-change receipts")
    def test_first_paid_readers_on_three_public_sessions(self):
        paths = [Path(x) for x in os.environ["TDDE_HANDOFF_ORIGINALS"].split(os.pathsep)]
        ls, lp, ft = map(read, paths)
        self.assertEqual([(r["paid"], r["waiting"]) for r in (ls, lp, ft)], [(1, 0), (2, 0), (1, 1)])
        consumers = [r["consumer"] for game in (ls, lp, ft) for r in game["rows"] if r["consumer"]]
        self.assertEqual([x["sequence"] for x in consumers], [32, 11, 28, 9])
        self.assertEqual([x["readers"] for x in consumers], [15, 2, 1, 4])
        self.assertTrue(all(not x["primary_control"] and not x["control_candidates"]
                            and not x["adopted_proofs"] and x["operator"]["status"] == "unseen"
                            for x in consumers))
        self.assertEqual([x["click"]["point"] for x in consumers[1:]], [[34, 25], [23, 41], [28, 38]])
        self.assertTrue(all(r["click"]["kind"] == "object" and r["click"]["grid"] == "frozen"
                            for r in consumers[1:]))
        origin = consumers[0]["spatial"]
        self.assertEqual(origin["origin"], [29, 40])
        self.assertEqual(origin["paid"]["after"], [29, 35])
        self.assertFalse(origin["permission"])
        validation, = consumers[0]["control_receipts"]
        self.assertEqual(validation["participation"], "accompanying_validation")
        self.assertEqual(validation["status"], "refuted")
        self.assertIsNone(validation["admitted"])

        public = paths[0]
        entries = [json.loads(f.read_bytes()) for f in (public / "events").glob("*.json")]
        prior = {e["event_id"]: (e, public_response(public, e)) for e in entries if e["sequence"] <= 32}
        boundary, = ls["rows"]
        event, response = prior[consumers[0]["event"]]
        name = event["command_ref"] + ".json"
        before = prior[event["before_ref"]][1]
        d, c = [json.loads((public / sub / name).read_bytes()) for sub in ("decisions", "checks")]
        uses = dispatch_uses(d)
        verified = {consumers[0]["reader"]: ("resolved", "spatial_transport_observed")}

        def check(x, y):
            return first_reader(boundary, x, y, event, before, response, prior.__getitem__, uses, verified=verified)

        self.assertTrue(check(d, c)["independently_checked"])
        for change in (lambda x, y: x["stationary_input"]["domain"]["reads"].pop(),
                       lambda x, y: x["spatial_experiment"].update(destination=[29, 35]),
                       lambda x, y: x["task_arbitration"]["choice"].update(control=True),
                       lambda x, y: x["task_arbitration"]["candidates"][0].update(return_receipt={"event": "old"}),
                       lambda x, y: x["response_operator"]["sources"].append(boundary["before"]),
                       lambda x, y: y["spatial_feedback"].update(after=[29, 40]),
                       lambda x, y: y["scoped_settlement"]["services"].pop(),
                       lambda x, y: y["scoped_settlement"].update(motion_application={"grant": "old"}),
                       lambda x, y: y["control_qualifications"][0].update(status="supported")):
            with self.subTest(change=change):
                x, y = copy.deepcopy((d, c))
                change(x, y)
                with self.assertRaises(ValueError):
                    check(x, y)
