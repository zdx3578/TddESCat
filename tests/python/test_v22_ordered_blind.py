"""Strict timing, ancestral intervention and public group checks."""
import unittest

from scripts.v22_generated_methods import MethodReview
from scripts.v22_revision_study import withdrawn_copy
from tests.bench.v22_ordered_blind import independence, preconditions, strict_verdict
from tests.python.test_v22_ordered_revisions import material


class BlindTests(unittest.TestCase):
    def test_indirect_pending_reader_keeps_ancestry_across_a_second_gap(self):
        ledger = MethodReview(7)
        ledger.library.methods["rule"] = dict(parent=None, definition="join", arity=1)
        pending = ledger.library.delayed
        pending.parents = {"first": "rule", "second": None, "unused": "other"}
        pending.gaps["second"] = dict(parent=None, dependencies=["first"], events=["a"])
        pending.close({}, "b", True)
        self.assertEqual(pending.parents, {"first": "rule", "second": None})
        cut, _ = withdrawn_copy(ledger, "rule")
        self.assertNotIn("second", cut.library.delayed.gaps)
        pending.gaps.clear()
        ledger.active["literal"] = dict(method=None, events=["a"], sensors=[1, 4],
                                        dependencies=["first", "second"])
        pending.close(ledger.active, "b", True)
        cut, _ = withdrawn_copy(ledger, "rule")
        self.assertNotIn("literal", cut.active)
        self.assertIn("literal", ledger.active)

    def test_ancestor_erasure_includes_dependent_pending_and_confirmed_programs(self):
        a, b, d = material()
        old = MethodReview(7)
        old.library.methods["prior"] = dict(parent=None, definition="rule", arity=1)
        old.ordered.witnesses = [a, b]
        old.ordered.requests["job"] = d
        old.ordered.activate(15, set())
        self.assertIn("job", old.ordered.active)
        for paid in (False, True):
            old.ordered.active["job"]["paid"] = paid
            new, disabled = withdrawn_copy(old, "prior")
            self.assertEqual(disabled, ["prior"])
            self.assertNotIn("job", new.ordered.active)
            self.assertNotIn("job", new.ordered.requests)
            self.assertIn("job", old.ordered.active)

    def test_delayed_second_source_cannot_qualify_as_new_need(self):
        a, b, d = material()
        events = {"x": 2, "y": 7, "z": 5}
        case = preconditions([a, b], d, events)
        self.assertFalse(case["prior_failure"])
        self.assertFalse(case["prior_problem"])
        b.update(at=9)
        events["y"] = 4
        self.assertTrue(preconditions([a, b], d, events)["prior_problem"])
        d["roots"].append("early")
        events["early"] = 3
        result = preconditions([a, b], d, events)
        self.assertTrue(result["prior_failure"])
        self.assertFalse(result["prior_problem"])
        b["roots"].append("early")
        with self.assertRaises(ValueError):
            preconditions([a, b], d, events)

    def test_same_primitive_answer_does_not_prove_added_function(self):
        row = dict(prior_failure=True, prior_problem=True, distinct_row=True, new_context=True,
                   new_value=True, erased=True, denied=False, prepublished=True,
                   probe=False, status="supported", expected=5, closure=5)
        self.assertFalse(strict_verdict(row))
        self.assertTrue(strict_verdict(dict(row, closure=None)))
        for key in ("new_context", "prior_problem", "distinct_row", "erased", "prepublished"):
            self.assertFalse(strict_verdict(dict(row, closure=3, **{key: False})))
        for update in (dict(probe=True), dict(status="unknown"), dict(denied=True)):
            self.assertFalse(strict_verdict(dict(row, closure=3, **update)))

    def test_repeat_group_is_reconstructed_not_taken_from_the_invoice(self):
        before = dict(frame=[[[1]]], state="NOT_FINISHED", available_actions=[2],
                      levels_completed=0, win_levels=1)
        after = dict(before, frame=[[[2]]])
        event = dict(action=dict(id=2), event_id="third")
        decision = dict(repeat_confirmation=dict(group="earliest"))
        check = dict(coverage=dict(confirmation_group="earliest"))
        self.assertEqual(independence(event, decision, check, before, after), "earliest")
        with self.assertRaises(ValueError):
            independence(event, {}, check, before, after)
        check["coverage"]["confirmation_group"] = None
        self.assertIsNone(independence(event, {}, check, before, before))
        with self.assertRaises(ValueError):
            independence(event, {}, {}, before, before)
