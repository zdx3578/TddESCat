"""Finite incidence algebra only. No environment, events or receipts."""
import unittest

from scripts.v14_public_validation import EffectPreparationAudit
from tests.bench.check_real_public import checked_opportunities


class OpportunityTest(unittest.TestCase):
    def test_joint_service_is_invariant_to_renaming(self):
        def audit(offers, history=()):
            groups = {(i, -1, -1): [x for x in offers if x["action"]["id"] == i] for i in [1, 2]}
            ready = {x["question"] for x in offers}
            return checked_opportunities(offers, groups, ready,
                dict(comparison_before=None, remaining_actions=4, revision_service_version=3,
                     history_continuations=history, branch_continuations=sorted(ready)))

        prepare = dict(question="aa", action=dict(id=1), source="spatial", control=False,
                       visual_continuation=dict(next=dict(prepares=True)))
        for name in ("00", "ff"):
            check = dict(question=name, action=dict(id=2), source="relation", control=False)
            result = audit([prepare, check])
            self.assertEqual(result["eligible"], [2])
            self.assertEqual(result["unserved_by_priority"], [0, 0, 0, 1, 0, 0])
            self.assertEqual(audit([check, prepare], ["aa"])["eligible"], [2])
            self.assertEqual(audit([check, dict(prepare, control=True)])["eligible"], [1, 2])
            simultaneous = dict(check, question="bb", action=dict(id=1))
            self.assertEqual(audit([check, prepare, simultaneous])["eligible"], [2, 3])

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

    def test_protected_service_matches_the_selected_conflict_row(self):
        from scripts.v18_capability_evidence import protected_service

        def alternative(q, a):
            return dict(question=q, action=dict(id=a), source="relation", ready=True)
        first, second, other = alternative("a", 1), alternative("b", 1), alternative("c", 2)
        offers = [first, second, other]
        ready = {"a", "b", "c"}
        groups = {(1, -1, -1): offers[:2], (2, -1, -1): offers[2:]}
        for required in (["a", "b"], ["a", "b", "c"]):
            votes = dict(comparison_before=None, remaining_actions=4, choice=first, ranking_ready=sorted(ready),
                         history_continuations=[], branch_continuations=required, service_vote_version=1,
                         candidates=offers, served=["a", "b"])
            duties = checked_opportunities(offers, groups, ready, votes)
            votes["comparison"] = dict(opportunities=duties)
            use = protected_service(votes, ["a", "b"])
            self.assertEqual(use["necessary_tickets"], ["a", "b"])
            self.assertEqual(use["unserved"], [] if len(required)==2 else ["3:branch:c"])
            with self.assertRaises(ValueError):
                protected_service(dict(votes, served=["a"]), ["a"])
            with self.assertRaises(ValueError):
                protected_service(votes, ["a"])


if __name__ == "__main__":
    unittest.main()
