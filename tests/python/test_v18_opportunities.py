"""Finite incidence algebra only. No environment, events or receipts."""
import unittest

from scripts.v14_public_validation import EffectPreparationAudit
from tests.bench.check_real_public import checked_opportunities


class OpportunityTest(unittest.TestCase):
    def test_only_a_compatible_leader_can_serve_a_linked_goal(self):
        action = dict(id=1)
        ordinary = dict(question="o", action=action, source="base")
        goal = dict(question="g", action=action, source="public_goal", goal_continuation=True,
                    planning_service=dict(linked=True, binding=False))
        history = dict(question="h", action=action, source="relation")

        def check(offers, required=()):
            return checked_opportunities(offers, {(1, -1, -1): offers}, {p["question"] for p in offers},
                                         dict(comparison_before=None, remaining_actions=4,
                                              history_continuations=required, branch_continuations=[]))

        self.assertIsNone(check([ordinary]))
        self.assertEqual(check([ordinary, goal])["eligible"], [2])
        clash = check([ordinary, goal, history], ["h"])
        self.assertEqual(clash["conflict"]["selected"], [1, 2])
        self.assertEqual(clash["eligible"], [2])
        self.assertEqual([w["source"] for w in clash["conflict"]["deletion"]], [3, 2])
        original = check([history, dict(ordinary, receipt_goal=True)], ["h"])
        self.assertEqual(original["eligible"], [2])
        self.assertEqual(original["conflict"]["status"], "covered")

    def test_unlimited_and_bounded_budgets(self):
        counters = EffectPreparationAudit(dict(execution=dict(max_public_commands="unlimited")))
        self.assertEqual(counters.remaining(), 2**63-1)
        counters = EffectPreparationAudit(dict(execution=dict(max_public_commands=9, max_ordinary_actions=6)))
        counters.commands, counters.ordinary = 6, 2
        self.assertEqual(counters.remaining(), 3)


if __name__ == "__main__":
    unittest.main()
