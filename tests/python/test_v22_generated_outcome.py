"""Use only an actually paid immediate handoff to price a repeated subgoal."""

from unittest import TestCase

import numpy as np

from scripts.v22_generated_outcomes import assess_handoff, reconsider, fulfilled_scope
from scripts.v22_generated_routes import RouteReview, digest


class Handoff(TestCase):
    def setUp(self):
        self.arm = [1, -1, -1]
        self.caller = [2, -1, -1]
        self.click = [6, 5, 1]
        self.holds = [[3, 0, 3]]
        self.members = [[0, 0], [1, 0]]
        self.source = np.array([[1, 1, 4, 3]])
        self.plan = dict(caller=self.caller, holds=self.holds)
        self.effect = dict(id="a", members=self.members, phase=0, prior=2, value=1,
                           sources=["e1", "e4"], guards=[[0, 0, 2], [1, 0, 2], *self.holds])
        self.prepared = dict(before="e2", event="e3", prior=2, ready=0,
                             command=self.arm, effect=self.effect, plan=self.plan)
        self.outcome = assess_handoff(self.prepared, self.caller, "e4", [1, 1], 0)
        self.book = RouteReview()
        self.book.fulfilled[fulfilled_scope(self.effect, self.plan)] = self.outcome
        self.rows = [
            dict(command=self.click, effect=self.effect, plan=self.plan, scope="old", safety=[False, False, True]),
            dict(command=self.arm, effect=dict(self.effect, id="b", members=[[2, 0], [1, 0]]),
                 plan=self.plan, scope="new", safety=[False, False, True]),
        ]
        self.reads = {"e1", "e2", "e3", "e4", "e5"}

    def test_immediate_hits_are_separate_from_a_change_since_the_original_goal(self):
        self.assertEqual((self.outcome["prior"], self.outcome["ready"], self.outcome["hits"]), (2, 0, 2))
        self.assertEqual(self.outcome["net"], 0)
        changed = assess_handoff(dict(self.prepared, prior=0), self.caller, "e4", [1, 1], 0)
        self.assertEqual(changed["net"], 2)
        for caller, event, values in ((self.arm, "e4", [1, 1]), (self.caller, "e3", [1, 1]),
                                      (self.caller, "e4", [1]), (self.caller, "e4", [1, 2])):
            with self.assertRaises(ValueError):
                assess_handoff(self.prepared, caller, event, values, 0)

    def test_first_command_changed_same_consumer_target_and_hold(self):
        offer, proof = reconsider(self.book, self.source, self.rows, self.reads)
        self.assertEqual(offer["scope"], "new")
        self.assertEqual(proof["command"], self.click)
        self.assertEqual(proof["outcome"], self.outcome)
        self.assertEqual((proof["redirect"], proof["alternatives"]), ("new", 1))
        for ref in ("e2", "e3", "e4"):
            self.assertIsNone(reconsider(self.book, self.source, self.rows, self.reads - {ref})[1])
        self.book.reset()
        self.assertIsNone(reconsider(self.book, self.source, self.rows, self.reads)[1])

    def test_a_different_goal_guard_or_source_invalidates_prior_no_gain(self):
        old, _ = self.rows
        for alt in (dict(old, plan=dict(self.plan, holds=[])),
                    dict(old, plan=dict(self.plan, caller=self.arm)),
                    dict(old, effect=dict(self.effect, sources=["e1"])),
                    dict(old, effect=dict(self.effect, id=digest([0, 1])))):
            self.assertIsNone(reconsider(self.book, self.source, [alt], self.reads)[1])
        self.assertIsNone(reconsider(self.book, self.source+1, self.rows, self.reads)[1])
        for modified in (dict(self.effect, members=[[0, 0], [1, 0], [2, 0]]),
                         dict(self.effect, prior=4), dict(self.effect, phase=2), dict(self.effect, value=7)):
            self.assertNotEqual(fulfilled_scope(self.effect, self.plan), fulfilled_scope(modified, self.plan))

    def test_equal_opportunity_requires_same_extent_protection_and_safety(self):
        old, alt = self.rows
        for other in (dict(alt, plan=dict(self.plan, holds=[])), dict(alt, safety=[True, True, False]),
                      dict(alt, effect=dict(alt["effect"], members=[[2, 0]]))):
            pick, proof = reconsider(self.book, self.source, [old, other], self.reads)
            self.assertEqual(pick, old)
            self.assertEqual(proof["alternatives"], 0)
            self.assertIsNone(proof["redirect"])
        self.book.attempts["new"] = 1
        self.assertEqual(reconsider(self.book, self.source, self.rows, self.reads)[0], old)
