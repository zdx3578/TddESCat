"""Independent replay of native scene-method audit packets against the source archives."""

from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.check_v13_process import public_response
from tests.bench.v14_computation_process import action_key
from tests.bench.v21_scene_method import anchor, checked_method, checked_method_feedback, method_feedback, run


class SourceFit(unittest.TestCase):
    def test_only_a_failed_calibration_may_change_axis_or_role(self):
        first = {"a": (1, 1), "b": (2, 8), "fixed": (13, 10), "other": (14, 11)}
        second = dict(first, a=(3, 2), b=(4, 8))
        third = dict(second, a=(4, 3), b=(6, 8))
        program, values, version = anchor(first, second, third)
        self.assertEqual((version, program["subject"], program["axis"], values), (2, "a", 2, [-9, -8, -7]))
        for alternative in (dict(third, a=(4, 5)), {k: v for k, v in third.items() if k != "a"}):
            program, values, version = anchor(first, second, alternative)
            self.assertEqual((version, program["subject"], program["axis"], values), (2, "b", 1, [-11, -9, -7]))
        original, _, version = anchor(first, second, dict(third, a=(5, 3)))
        self.assertEqual((version, original["subject"], original["axis"]), (1, "a", 1))
        self.assertEqual(anchor(first, second)[0], original)
        del third["fixed"]
        with self.assertRaisesRegex(ValueError, "stationary reference"):
            anchor(first, second, third)

    def test_no_fit_does_not_open_the_heldout_receipt(self):
        def read(index):
            self.assertLess(index, 3)
            frame = [[0]*9 for _ in range(5)]
            frame[1][(1, 3, 4)[index]] = 5
            frame[3][7] = 8
            return (dict(event_id=index, before_ref=index-1, action=dict(id=1), sequence=index),
                    dict(frame=[frame], game_id="fit", guid="scope", state="NOT_FINISHED",
                         available_actions=[1], levels_completed=0))

        with self.assertRaisesRegex(ValueError, "fitting moving role"):
            run([0, 1, 2, 3], read, source=True)

    @unittest.skipUnless(os.environ.get("TD_TEST_SCENE_FALLBACK"), "set TD_TEST_SCENE_FALLBACK to Julia v2 evidence")
    def test_frozen_v2_proposal_and_wrong_version(self):
        fixture = json.loads(Path(os.environ["TD_TEST_SCENE_FALLBACK"]).read_text())
        note = fixture["note"]

        def receipt(ref):
            row = fixture["records"][ref]
            return row["event"], row["response"]

        packet = note["scene_method"]
        event, current = receipt("v5")
        self.assertEqual(checked_method_feedback(note, event, current, receipt, True),
                         dict(value=-2, status="supported", answer=True))
        for axis in ("width", "height"):
            changed = deepcopy(current)
            frame = changed["frame"][-1]
            if axis == "width":
                for row in frame:
                    row.append(0)
            else:
                frame.append([0]*len(frame[0]))
            self.assertEqual(checked_method_feedback(note, event, changed, receipt, True),
                             dict(value=None, status="unread", answer=None))
            changed["frame"].extend(current["frame"])
            self.assertEqual(checked_method_feedback(note, event, changed, receipt, True)["status"], "unread")
            with self.assertRaisesRegex(ValueError, "changed command, scene"):
                run(["v3", "v4", "v5"], lambda ref: (event, changed) if ref == "v5" else receipt(ref))
        prior = receipt("v4")[1]
        prior["available_actions"].append(3)
        with self.assertRaisesRegex(ValueError, "menu change"):
            checked_method_feedback(note, event, current, receipt, True)
        prior["available_actions"].pop()
        for change in (lambda p: p["method"].update(version=1),
                       lambda p: p["method"].update(use="control"),
                       lambda p: p["method"].update(axis=2),
                       lambda p: p["definition"]["program"].update(axis=2),
                       lambda p: p.update(intercept=1)):
            altered = deepcopy(packet)
            change(altered)
            with self.assertRaises(ValueError):
                checked_method(altered, receipt)
        # Make the first axis fit steps one and two. It fails on the third
        # while y still works, so the method must fail before reading a target.
        frame = receipt("v2")[1]["frame"][-1]
        frame[3][5], frame[3][4] = frame[3][4], 0
        with self.assertRaisesRegex(ValueError, "third receipt"):
            checked_method(packet, receipt)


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
                before = self.rows[event["before_ref"]][1]
                self.assertEqual(method_feedback(packet, event, before, actual, True), case["actual"])
                self.assertEqual(method_feedback(packet, event, before, actual, False)["status"], "unread")
                self.assertEqual(case["actual"]["status"], "supported" if key == "support" else "refuted")
                self.assertEqual(self.data[key]["active"], key == "support")

    def test_poisoned_method_or_target(self):
        source = self.data["discovery"]["calibration"]
        for change in (lambda p: p["method"].update(use="control"),
                       lambda p: p["method"].update(version=2),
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
