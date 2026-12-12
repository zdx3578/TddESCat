"""Finite command menus, policy edges and proof obligations, without environment fixtures."""

from copy import deepcopy
from itertools import product
import unittest

from scripts.v14_control_qualification import (
    PROVEN, REFUTED, UNKNOWN, checked_bound_suffix, checked_goal_menu, checked_goal_terminal,
    checked_joint_policy_edges, goal_binding_rows,
)
from scripts.v14_public_validation import semantic_digest
from tests.bench.v14_computation_process import action_key


class GoalBindings(unittest.TestCase):
    def setUp(self):
        self.a = dict(id=6, x=2, y=3)
        self.b = dict(id=6, x=2, y=4)
        self.goals = [dict(definition=name, goal_action=command) for name, command in (
            ("p", self.b), ("w", self.a), ("q", self.a), ("r", dict(id=3)), ("x", dict(id=1)))]
        self.link = dict(status="supported", feedback="supported", next_action=self.a,
                         event="predecessor", goal="g", root_command="root")
        self.menu = [3, 6]

    def test_legal_points_are_not_interchangeable(self):
        rows = goal_binding_rows(self.goals, self.link, self.menu)
        self.assertEqual(rows, [
            dict(action=dict(id=3), goals=["r"], continuation=None),
            dict(action=self.a, goals=["q", "w"], continuation=dict(root_command="root", previous="predecessor", goal="g")),
            dict(action=self.b, goals=["p"], continuation=None)])
        for action in (dict(id=6), dict(id=6, x=64, y=0), dict(id=6, x=False, y=1), dict(id=1)):
            with self.assertRaises(ValueError):
                goal_binding_rows([], dict(self.link, next_action=action), self.menu)

    def test_only_confirmed_links_request_an_additional_binding(self):
        for status, feedback in product(("supported", "refuted", "unread"),
                                        ("supported", "achieved", "withdrawn_public_goal_step")):
            rows = goal_binding_rows([], dict(self.link, status=status, feedback=feedback), self.menu)
            self.assertEqual(bool(rows), status == "supported" and feedback in ("supported", "achieved"))
            if rows:
                self.assertEqual(rows[0]["goals"], [])
                self.assertEqual(rows[0]["action"], self.a)

    def test_ranking_and_every_projected_root_keep_the_complete_binding(self):
        rows = goal_binding_rows(self.goals, self.link, self.menu)
        candidates = [dict(action=row["action"]) for row in rows]
        root = dict(state=1, actions=[action_key(row["action"]) for row in rows])
        proof = dict(enabled=[root], projected_inputs=dict(frontier=[]), versions={})
        decision = dict(public_goal_bindings=deepcopy(rows), candidates=candidates,
                        task_arbitration=dict(planning_proofs=dict(first=deepcopy(proof), second=proof)))
        checked_goal_menu(decision, rows)
        for invalid in (candidates[:1]+candidates[2:], candidates+[candidates[1]]):
            with self.assertRaises(ValueError):
                checked_goal_menu(dict(decision, candidates=invalid), rows)
        root["actions"].pop(1)
        with self.assertRaises(ValueError):
            checked_goal_menu(decision, rows)
        root["actions"] = []
        proof["projected_inputs"]["frontier"] = [1]
        with self.assertRaises(ValueError):
            checked_goal_menu(decision, rows)
        proof["versions"]["public-history-state-1"] = "history"
        checked_goal_menu(decision, rows)
        decision["public_goal_bindings"][1]["continuation"]["previous"] = "other"
        with self.assertRaises(ValueError):
            checked_goal_menu(decision, rows)

    def test_only_witnessed_endpoint_rejections_are_accepted(self):
        offer = dict(reason="offer_goal_action", link=self.link)
        blocked = [dict(reason="missing_control_proof")]
        lost = [dict(reason="missing_qualification")]
        checked_goal_terminal(offer, PROVEN, [], [])
        checked_goal_terminal(offer, PROVEN, [], blocked)
        checked_goal_terminal(offer, PROVEN, ["failure"], lost)
        for failed, rejected in (([], lost), (["failure"], []), (["failure"], blocked)):
            with self.assertRaises(ValueError):
                checked_goal_terminal(offer, PROVEN, failed, rejected)
        for result in (UNKNOWN, REFUTED):
            reason = dict(link=self.link, reason="goal_action_unavailable",
                          change=dict(event=self.link["event"], preparation=result))
            checked_goal_terminal(reason, result, [], [])
            for invalid in (offer, dict(reason, change=dict(event="unrelated", preparation=result))):
                with self.assertRaises(ValueError):
                    checked_goal_terminal(invalid, result, [], [])
            with self.assertRaises(ValueError):
                checked_goal_terminal(reason, PROVEN, [], [])

    def test_the_budget_must_reserve_the_final_goal_command(self):
        def check(row, remaining):
            checked_bound_suffix(row, [dict(rank=2)], None, remaining, None, None, None, None)

        loss = dict(reason="goal_suffix_unavailable", change=dict(rank=2, remaining=2))
        check(loss, 2)
        for invalid, remaining in ((dict(loss, reason="offer_next_step"), 2),
                                   (dict(loss, change={}), 2), (loss, 3), (dict(reason="offer_next_step"), 3)):
            with self.assertRaises(ValueError):
                check(invalid, remaining)

    def test_nonjoint_suffix_must_belong_to_the_original_graph(self):
        visible = dict(frame="ready", shape=[1, 1], actions=[6])
        edge = dict(rule="rule", expected={"output": 2}, target=2)
        binding = dict(state=1, action=[3, -1, -1], edges=[edge], receipts=[dict(rule="rule", reads=["port"])])
        proof = dict(projected_inputs=dict(views=[dict(visible, id=2)], bindings=[binding]), goal=[2],
                     versions={"rule": "version"})
        label = semantic_digest(visible)
        step = dict(before=1, after=2, belief=[1], next_belief=[2], action=binding["action"], rule="rule",
                    expected=edge["expected"], label=label, support_reads=["port"],
                    successor=dict(visible, history_version=None, prepares=True))

        def check(row):
            checked_joint_policy_edges([row], proof, lambda belief, action: ({label: {2}}, set()))

        check(step)
        for patch in (dict(rule="other"), dict(support_reads=[]), dict(next_belief=[1]),
                      dict(successor=dict(step["successor"], prepares=False))):
            with self.assertRaises(ValueError):
                check(dict(step, **patch))
