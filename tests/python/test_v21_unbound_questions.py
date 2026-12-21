"""Only the lack of a bound public measurement can be certified here."""
from copy import deepcopy
import unittest

from scripts.v14_public_validation import checked_question_outcomes
from tests.bench.v14_numeric_process import checked_unbound_role


class UnboundQuestions(unittest.TestCase):
    def case(self, reason):
        source = "spatial" if reason.startswith("approach_") else "base"
        action = dict(id=6, x=13, y=43) if reason == "click_role_unproved" else dict(id=1)
        event = dict(action=action, before_ref="b", event_id="e", sequence=3)
        prior = dict(available_actions=[1, 6], frame=[[[0]*64 for _ in range(64)]])
        point = [2, 3] if source == "spatial" else [action["id"], action.get("x", -1), action.get("y", -1)]
        contract = dict(question="q", action=action, before_ref="b", queries=[], source=source,
                        subject=[reason, point], reason=reason, model=None)
        proposal = dict(action=action, reason=reason, question="q", subject=contract["subject"],
                        source=source, ready=True, control=False)
        decision = dict(task_arbitration=dict(candidates=[proposal]), question_contracts=[contract],
                        candidates=[dict(action=action, reason=reason, relation_reads=[], projected_sources=[])])
        if source == "spatial":
            decision["spatial_experiment"] = dict(id=1, reason=reason, reads=["a", "b"], role=[2, 5],
                                                  destination=point, frontier=point,
                                                  region_probe=dict(point=[2, 1], event="b", status="unresolved"))
        row = dict(question="q", source=source, event="e", before_ref="b", action=action, queries=[],
                   attempted=True, status="pending", reason="needs_observation")
        check = dict(question_settlement=dict(questions=[row]))
        return decision, check, event, prior

    def audit(self, args, refs=("a", "b")):
        return checked_question_outcomes(*args, {}, [], [], prediction=dict(event_reads=refs),
                                         receipt=lambda ref: (dict(sequence=1 if ref == "a" else 2), {}))

    def test_pending_is_distinct_from_support(self):
        for reason in ("click_role_unproved", "incomplete_effect_binding", "approach_untried_region_relation"):
            packet = self.case(reason)
            self.assertEqual(self.audit(packet), {"q": ("pending", "needs_observation")})
            damaged = deepcopy(packet)
            damaged[1]["question_settlement"]["questions"][0]["status"] = "resolved"
            with self.assertRaises(ValueError):
                self.audit(damaged)
            damaged = deepcopy(packet)
            damaged[0]["task_arbitration"]["candidates"][0]["control"] = True
            with self.assertRaises(ValueError):
                self.audit(damaged)
        packet = self.case("approach_untried_region_relation")
        with self.assertRaises(ValueError):
            self.audit(packet, ("b",))
        packet[0]["spatial_experiment"]["region_probe"]["point"] = [2, 6]
        with self.assertRaises(ValueError):
            self.audit(packet)
        self.assertFalse(self.audit(self.case("unknown_reason")))

    def test_recovery_is_unreadable_for_an_unbound_joint_part(self):
        claim = dict(kind="joint_support", claims=[dict(unbound=True, source_color=5)])
        q = dict(operand=["part", 1, ["role", 5]], expected=None, independent=False)
        result = dict(raw_value=None, raw_effect=None, observable=False, independent=False,
                      applicability="unknown", agreement="unresolved")
        self.assertEqual(checked_unbound_role(claim, q, result), "unresolved")
        for field, value in (("independent", True), ("applicability", "applicable"),
                             ("observable", True), ("raw_value", 5), ("raw_effect", False)):
            with self.assertRaises(ValueError):
                checked_unbound_role(claim, q, dict(result, **{field: value}))
        with self.assertRaises(ValueError):
            checked_unbound_role(claim, dict(q, operand=["part", 1, ["role", 1]]), result)
