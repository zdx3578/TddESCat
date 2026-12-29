"""An unpaid changed question may queue itself. It cannot inherit another place."""
import unittest
from copy import deepcopy
from types import SimpleNamespace

from tests.bench.v22_purpose_queue import admit, next_slot, resume, same_use


def offer(q):
    return dict(question=q, action=dict(id=1), subject=[q], ready=True)


def plan(ident):
    return dict(kind="prepare", scope=ident, proof=ident+"-proof", command=[1, -1, -1],
                plan=dict(caller=[2, -1, -1], holds=[], wanted=[[0, 0, 1]]))


class Continuity(unittest.TestCase):
    def setUp(self):
        self.a = offer("old")
        self.b = offer("new")
        self.other = dict(offer("third"), action=dict(id=4))
        self.previous = SimpleNamespace(remaining={}, blocked=set(), endpoint_pending={}, round_number=4)
        self.arb = dict(ready=["old", "third"], served=["third"], blocked=[], round=5, ranking_ready=["old", "third"],
                        choice=self.other, candidates=[self.a, self.other])
        self.revised = dict(eligible=["new", "third"], choice=dict(action=dict(id=4), question="third"))
        self.pair = dict(before="p", event="e", segment=1, boundary="continuous")

    def advance(self, **kwargs):
        args = dict(prior=self.previous, arb=self.arb, original=self.a, proposed=self.b, changed=self.revised,
                    offers=[self.b, self.other], active=set(), row=self.pair, identity="pair")
        return next_slot(**dict(args, **kwargs))

    def test_new_ticket_must_have_earned_an_unpaid_slot(self):
        result = self.advance()
        self.assertEqual(result["remaining"], {"new": self.b})
        self.assertNotIn("old", result["remaining"])
        clock = SimpleNamespace(remaining={"old": self.a}, blocked=set(), endpoint_pending={}, round_number=5)
        restored = resume(result, clock, dict(before="e", segment=1), "pair")
        self.assertEqual(restored.remaining, {"new": self.b})
        self.assertEqual(clock.remaining, {"old": self.a})
        self.assertNotIn("new", self.previous.remaining)

    def test_older_parked_waiter_remains_parked(self):
        self.previous.blocked.add("old")
        self.assertTrue(admit(self.previous, "old", "new"))
        self.previous.blocked.add("new")
        self.assertFalse(admit(self.previous, "old", "new"))
        self.previous.blocked.remove("new")
        result = self.advance()
        self.assertEqual(result["blocked"], ["old"])
        self.assertEqual(result["remaining"], {"new": self.b})
        clock = SimpleNamespace(remaining={"old": self.a}, blocked=set(), endpoint_pending={}, round_number=5)
        restored = resume(result, clock, dict(before="e", segment=1), "pair")
        self.assertEqual(restored.blocked, {"old"})
        self.assertEqual(clock.blocked, set())

    def test_changed_command_question_readiness_or_service_ends_window(self):
        self.assertIsNone(self.advance(changed=dict(self.revised, choice=None)))
        self.assertIsNone(self.advance(changed=dict(self.revised, choice=dict(action=dict(id=1), question="new"))))
        self.assertIsNone(self.advance(changed=dict(self.revised, choice=dict(action=dict(id=4), question="other"))))
        self.assertIsNone(self.advance(changed=dict(self.revised, eligible=["new"])))
        self.assertIsNone(self.advance(arb=dict(self.arb, served=["old", "third"])))
        self.assertIsNone(self.advance(row=dict(self.pair, boundary="terminal")))
        self.assertIsNone(self.advance(active={"third"}))

    def test_no_older_queue_or_boundary_can_pay_this_use(self):
        result = self.advance()
        clock = SimpleNamespace(remaining={"old": self.a}, blocked=set(), endpoint_pending={}, round_number=5)
        args = dict(before="e", segment=1)
        self.assertIsNone(resume(result, clock, dict(args, before="foreign"), "pair"))
        self.assertIsNone(resume(result, clock, dict(args, segment=2), "pair"))
        self.assertIsNone(resume(result, clock, args, "new-proof"))
        clock.remaining["other"] = self.other
        self.assertIsNone(resume(result, clock, args, "pair"))
        foreign = deepcopy(self.previous)
        foreign.remaining["other"] = self.other
        self.assertIsNone(resume(result, foreign, args, "pair"))

    def test_only_same_command_and_caller_with_the_same_current_evidence(self):
        old, fresh = plan("a"), plan("b")
        key = same_use(old, fresh)
        self.assertTrue(key)
        self.assertIsNone(same_use(old, dict(fresh, command=[6, 3, 6])))
        self.assertIsNone(same_use(old, dict(fresh, plan=dict(fresh["plan"], caller=[4, -1, -1]))))
        self.assertNotEqual(same_use(old, dict(fresh, proof="rebound")), key)
        self.assertIsNone(same_use(old, dict(fresh, kind="experiment", plan=None)))
        self.assertIsNone(same_use(old, old))


if __name__ == "__main__":
    unittest.main()
