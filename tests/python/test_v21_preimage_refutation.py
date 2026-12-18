"""Independent replay of the goal inverse, including unserved ranked proposals."""

from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from tests.bench.v14_policy_evidence import checked_projected_successor_reviews, observable_successor


class DirectReview(unittest.TestCase):
    def test_old_replay_remains_readable_but_current_omission_fails(self):
        prior = dict(frame=[[[0]]], game_id="scope", levels_completed=0, available_actions=[1])
        action = dict(id=1)
        fact = dict(game="scope", level=0, action=action, scopes=[observable_successor(prior)])
        goal = dict(preparation=dict(kind="observed_context"))
        candidate = dict(action=action, preparation_probe=dict(goal=goal, preimage=dict(preimage={})))
        decision = dict(task_arbitration=dict(candidates=[candidate]))
        args = (decision, {}, {}, prior, None, {"preceding": fact}, None)
        self.assertEqual(checked_projected_successor_reviews(*args), ())
        with self.assertRaisesRegex(ValueError, "omitted"):
            checked_projected_successor_reviews(*args, review_preimages=True)
        goal["preparation"]["kind"] = "joint_effect_values"
        checked_projected_successor_reviews(*args, review_preimages=True)


@unittest.skipUnless(os.environ.get("TD_TEST_PREIMAGE_REVIEW"), "set TD_TEST_PREIMAGE_REVIEW to Julia evidence")
class RealReaders(unittest.TestCase):
    def setUp(self):
        packet = json.loads(Path(os.environ["TD_TEST_PREIMAGE_REVIEW"]).read_text())
        self.records = packet["records"]
        self.event = packet["event"]
        self.ref = packet["ref"]
        self.fact = packet["fact"]
        self.ranked = packet["candidate"]
        self.probe = packet["probe"]

    def receipt(self, ref):
        row = self.records[ref]
        return row["event"], row["response"]

    def replay(self, probe, *, source="candidates", reads=None):
        row = dict(action=self.event["action"], preparation_probe=probe)
        arbitration = {}
        decision = dict(candidates=[self.ranked], task_arbitration=arbitration)
        if source == "question_contracts":
            decision[source] = [row]
        elif source == "choice":
            arbitration[source] = row
        else:
            arbitration[source] = [row]
        prior = self.receipt(self.event["before_ref"])[1]
        prediction = dict(event_reads=self.probe["preimage"]["reads"] if reads is None else reads)
        checked_projected_successor_reviews(decision, prediction, self.event, prior, self.receipt,
                                            {self.ref: self.fact}, None, review_preimages=True)

    def test_surviving_branch_and_refutation_are_both_required(self):
        for source in ("candidates", "choice", "question_contracts"):
            self.replay(self.probe, source=source)
            with self.assertRaises(ValueError):
                self.replay(self.probe, source=source,
                            reads=[r for r in self.probe["preimage"]["reads"] if r != self.ref])
        for change in (
            lambda p: p.pop("successor_review"),
            lambda p: p["successor_review"].update(history=[6]),
            lambda p: p["successor_review"]["outcomes"].pop(),
            lambda p: p["successor_review"]["outcomes"][0].update(event=None),
            lambda p: p["successor_review"]["outcomes"][1].update(event=self.ref),
            lambda p: p["successor_review"]["outcomes"][1]["successor"].update(actions=[1, 2]),
            lambda p: p["contracts"][0].update(rule=p["successor_review"]["outcomes"][0]["rule"]),
            lambda p: p["answer"]["reads"].remove(self.ref),
            lambda p: p["successor_review"]["outcomes"][0].update(reads=[self.event["event_id"]]),
        ):
            probe = deepcopy(self.probe)
            change(probe["preimage"]["preimage"])
            with self.assertRaises(ValueError):
                self.replay(probe)

    def test_temporal_and_command_scope(self):
        self.replay(self.probe)
        self.fact["action"] = dict(id=6, x=0, y=1)
        with self.assertRaises(ValueError):
            self.replay(self.probe)
