"""Independent replay of native scene-method audit packets against the source archives."""

from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.check_v13_process import public_response
from tests.bench.v14_computation_process import action_key
from tests.bench.v21_scene_method import checked_method, method_feedback


@unittest.skipUnless(os.environ.get("TD_SCENE_METHOD_AUDIT"), "set TD_SCENE_METHOD_AUDIT to Julia audit evidence")
class Transfer(unittest.TestCase):
    def setUp(self):
        data = json.loads(Path(os.environ["TD_SCENE_METHOD_AUDIT"]).read_text())
        self.data = data
        self.rows = {}
        for ref, root in data["receipts"].items():
            public = Path(root)
            event = json.loads((public / "events" / (ref+".json")).read_bytes())
            self.assertEqual(event["event_id"], ref)
            self.rows[ref] = event, public_response(public, event)

    def replay(self, packet):
        return checked_method(packet, self.rows.__getitem__, archived=True)

    def test_rebound_readings(self):
        for key in ("support", "refutation"):
            for case in self.data[key]["outcomes"]:
                packet = self.replay(case["packet"])
                event, actual = self.rows[case["event"]]
                self.assertEqual(packet["method"], self.data["discovery"]["method"])
                self.assertEqual(packet["sources"], self.data["discovery"]["sources"])
                self.assertEqual(event["before_ref"], packet["targets"][-1])
                self.assertEqual(action_key(event["action"]), packet["command"])
                self.assertEqual(method_feedback(packet, actual, True), case["actual"])
                self.assertEqual(method_feedback(packet, actual, False)["status"], "unread")
                self.assertEqual(case["actual"]["status"], "supported" if key == "support" else "refuted")
                self.assertEqual(self.data[key]["active"], key == "support")

    def test_poisoned_method_or_target(self):
        source = self.data["discovery"]["calibration"]
        for change in (lambda p: p["method"].update(use="control"),
                       lambda p: p["method"].update(subject=source["code"]["subject"]),
                       lambda p: p["definition"]["program"].update(reference=source["code"]["reference"]),
                       lambda p: p["definition"]["program"].update(threshold=source["code"]["threshold"]),
                       lambda p: p.update(intercept=source["intercept"]),
                       lambda p: p["sources"].pop(),
                       lambda p: p["targets"].pop(1),
                       lambda p: p["command"].__setitem__(0, 0),
                       lambda p: p["preimage"].update(lower=not p["preimage"]["lower"])):
            row = deepcopy(self.data["support"]["outcomes"][-1]["packet"])
            change(row)
            with self.assertRaises(ValueError):
                self.replay(row)
        case = self.data["refutation"]["outcomes"][-1]
        broken = deepcopy(case["packet"])
        broken["targets"].append(case["event"])
        with self.assertRaisesRegex(ValueError, "counterexample"):
            self.replay(broken)


@unittest.skipUnless(os.environ.get("TD_TEST_SCENE_CHOICE"), "set TD_TEST_SCENE_CHOICE to Julia proposal evidence")
class MethodProposal(unittest.TestCase):
    def test_frozen_experiment_and_counterfactual_changes(self):
        from tests.bench.v14_policy_evidence import checked_observable_distinction
        rows = json.loads(Path(os.environ["TD_TEST_SCENE_CHOICE"]).read_text())
        def receipt(ref):
            record = rows["records"][ref]
            return record["event"], record["response"]

        found = rows["method"]
        event, response = receipt(found["event"])
        _, prior = receipt(event["before_ref"])

        def check(note, feedback):
            return checked_observable_distinction(note, feedback, event, prior, response, receipt, None)

        self.assertEqual(check(rows["frozen"], found), (True, True))
        for poison in (lambda n: n["event_reads"].remove("r2"),
                       lambda n: n["scene_method"].update(answer=not n["scene_method"]["answer"]),
                       lambda n: n["scene_method"].update(expected=n["scene_method"]["expected"]+1),
                       lambda n: n["scene_method"]["method"].update(use="control")):
            note = deepcopy(rows["frozen"])
            poison(note)
            with self.assertRaises(ValueError):
                check(note, found)
        changed = deepcopy(found)
        changed["scene_method"]["value"] += 1
        with self.assertRaises(ValueError):
            check(rows["frozen"], changed)
