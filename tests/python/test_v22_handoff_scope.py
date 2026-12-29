"""A displaced command's old contract remains a fixed benchmark, never post-selected."""
from unittest import TestCase

from tests.bench.v22_handoff_scope import consequence, feasible


class Scope(TestCase):
    def setUp(self):
        self.commands = [[i, -1, -1] for i in (1, 2, 3)]
        self.first = ([[[7, 1, 0]]], [[[2, 1, 0]]], [[[2, 3, 0]], [[2, 1, 0]]])
        self.scope = dict(throughout=[[1, 0, 1]], endpoint=[[0, 0, 7]])
        self.goal = dict(goals=[[0, 0, 2]], holds=[[1, 0, 1]], output=[[0, 0, 7]])

    def test_target_and_old_identity_can_each_be_reachable_but_not_jointly(self):
        proof = feasible(self.commands, self.first, self.scope, self.goal)
        self.assertEqual(proof["reachable"], self.commands[1:])
        self.assertEqual(proof["joint"], [])
        self.assertEqual(proof["with_continuous"], [self.commands[1]])
        self.assertEqual(proof["conflicts"], [[0, 0, 2, 7]])
        self.assertEqual({atom["kind"] for atom in proof["core"]}, {"target", "endpoint"})
        self.assertTrue(all(r["witness"] in self.commands for r in proof["core"]))
        with self.assertRaises(ValueError):
            feasible(self.commands+[self.commands[0]], [*self.first, self.first[0]], self.scope, self.goal)
        with self.assertRaises(ValueError):
            feasible(self.commands, self.first[:-1], self.scope, self.goal)
        with self.assertRaises(ValueError):
            feasible(self.commands, self.first, self.scope, dict(self.goal, holds=[]))

    def test_later_repair_cannot_erase_the_first_deadline_or_issue_a_new_hold(self):
        first = self.first[1]
        outcome = consequence(self.scope, [[7, 1, 0]], first, [[[7, 1, 3]]], self.goal)
        self.assertEqual(outcome["lost_at_deadline"], [[0, 0, 7, 2]])
        self.assertEqual(outcome["recovered"], 1)
        self.assertEqual(outcome["restored"], 1)
        self.assertEqual(outcome["net_outside"], 1)
        self.assertFalse(outcome["compatible"])
        early = consequence(self.scope, [[7, 1, 0]], self.first[2], [[[7, 3, 0]]], self.goal)
        self.assertEqual(early["continuous_violations"], [[1, 1, 0, 1, 3]])
