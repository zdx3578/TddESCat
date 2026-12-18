"""Check scene-query provenance, set-valued readings and the frozen command preimage."""

from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_scene_dimensions import checked_scene_dimensions, value
from tests.bench.v14_computation_process import canonical
from tests.bench.v14_policy_evidence import checked_observable_distinction


class RoleDistance(unittest.TestCase):
    def test_ambiguous_inputs_and_signed_boundary(self):
        program = dict(subject=canonical([[0, 0, 3]]), reference=canonical([[0, 0, 2]]),
                       axis=1, threshold=-2, lower=True)
        self.assertIs(value(program, [[3, 0, 2, 0, 0]]), True)
        self.assertIs(value(program, [[0, 3, 2, 0, 0]]), False)
        self.assertIsNone(value(program, [[3, 0, 2, 0, 3]]))
        self.assertIsNone(value(program, [[3, 0, 0, 0, 0]]))
        self.assertIs(value(program, [[3, 0, 3, 0, 2]]), True)


@unittest.skipUnless(os.environ.get("TD_TEST_SCENE_DIMENSION"), "set TD_TEST_SCENE_DIMENSION to Julia evidence")
class SceneReplay(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(Path(os.environ["TD_TEST_SCENE_DIMENSION"]).read_text())
        self.source = self.data["source_row"]
        self.decision = dict(abstract_query_obligations=self.data["columns"], policy=self.data["note"])

    def receipt(self, ref):
        row = self.data["records"][ref]
        return row["event"], row["response"]

    def replay(self, decision, *, reads=None):
        e, prior = self.receipt(self.data["ref"])
        if reads is None:
            reads = [self.source["event"]]
        checked_scene_dimensions(decision, dict(event_reads=reads), dict(sequence=e["sequence"]+1), prior,
                                 self.receipt, lambda _: dict(abstraction_feedback=self.source))

    def test_held_out_input_and_proposed_experiment(self):
        self.replay(self.decision)
        actual = self.data["feedback"]
        event, response = self.receipt(actual["event"])
        prior = self.receipt(event["before_ref"])[1]
        note = self.data["note"]
        self.assertEqual(checked_observable_distinction(note, actual, event, prior, response, self.receipt, None),
                         (True, True))
        changed = deepcopy(actual)
        changed["scene_query"]["status"] = "refuted"
        with self.assertRaises(ValueError):
            checked_observable_distinction(note, changed, event, prior, response, self.receipt, None)
        self.assertIn(self.data["note"]["question"], [r["question"] for r in self.data["with_query"]])
        with self.assertRaises(ValueError):
            self.replay(self.decision, reads=[])
        for mutate in (lambda p: p.update(command=[7, -1, -1]),
                       lambda p: p["definition"]["program"].update(threshold=0),
                       lambda p: p["witness"]["edges"][0].update(targets=[]),
                       lambda p: p["witness"]["edges"][0].update(targets=[3]),
                       lambda p: p["witness"]["pixels"].clear(),
                       lambda p: p["unread"].append(1)):
            decision = deepcopy(self.decision)
            mutate(decision["abstract_query_obligations"][0]["gap"]["query"]["scene_dimension"])
            with self.assertRaises(ValueError):
                self.replay(decision)


@unittest.skipUnless(os.environ.get("TD_TEST_SCENE_CHOICE"), "set TD_TEST_SCENE_CHOICE to Julia contrast evidence")
class SceneChoice(unittest.TestCase):
    def test_directional_probe_and_both_public_feedbacks(self):
        from scripts.v21_scene_dimensions import derive, scene_feedback
        packet = json.loads(Path(os.environ["TD_TEST_SCENE_CHOICE"]).read_text())
        legacy, directed = packet["legacy"], packet["directed"]
        self.assertEqual(legacy["command"], [1, -1, -1])
        self.assertEqual(directed["command"], [2, -1, -1])
        self.assertNotEqual(legacy["question"], directed["question"])
        self.assertNotIn("scene_distinction", legacy)
        marker = directed["scene_distinction"]
        self.assertEqual(derive(packet["source"]), marker["definition"])
        for outcome, pixels in zip(("support", "refutation"), packet["frames"][1:], strict=True):
            observed = scene_feedback(marker, dict(frame=[pixels], state="NOT_FINISHED"), True)
            self.assertEqual(observed, packet[outcome]["scene_query"])
