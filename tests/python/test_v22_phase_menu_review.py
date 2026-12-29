"""Native production observations compared with the frozen pre-observation rule."""
from copy import deepcopy
from unittest import TestCase

from scripts.v22_phase_projection import audit_projection, settle_projection
from tests.bench.v22_phase_menu_review import enroll, example, verify_claim, verify_payment
from tests.bench.v22_phase_projection import prepare, settle
from tests.python.test_v22_projection_receipts import fixture, sample


class MenuReview(TestCase):
    def test_locked_selection_distinguishes_development_case(self):
        study = enroll()
        self.assertEqual([r["prior_net"] for r in study["cases"]], [575, 45, 36])
        self.assertEqual([r["development"] for r in study["cases"]], [False, False, True])
        self.assertFalse(study["history_input"])

    def test_program_support_and_mode_are_independently_bound(self):
        prefix, original = fixture()
        plan = prepare(prefix, original["phases"])
        verify_claim(plan, original["phase_projection"])
        for key, value in (("joint", 0), ("active", []), ("path", [[3, 2]]), ("value", [1, 1]),
                           ("status", "unknown"), ("program", "different")):
            ticket = deepcopy(original["phase_projection"])
            ticket["rows"][0][key] = value
            self.assertRaises(ValueError, verify_claim, plan, ticket)
        self.assertRaises(ValueError, verify_claim, plan, None)
        self.assertRaises(ValueError, verify_claim, plan, dict(original["phase_projection"], control=True))
        verify_claim(dict(rows=[]), None)
        self.assertRaises(ValueError, verify_claim, dict(rows=[]), original["phase_projection"])

    def test_equally_correct_totals_cannot_swap_missing_frames_and_unanswered_questions(self):
        prefix, original = fixture()
        plan = prepare(prefix, original["phases"])
        observed = sample(2, [[2, 2]])
        paid = settle_projection(audit_projection(prefix, original, (), strict=True), observed)
        expected = settle(plan, [[[2, 2]]])
        verify_payment(expected, paid)
        paid["cells"]["raw"]["unknown"] -= 1
        paid["cells"]["raw"]["right_missing"] += 1
        self.assertRaises(ValueError, verify_payment, expected, paid)
        self.assertRaises(ValueError, verify_payment, expected, None)

    def test_tuple_difference_does_not_count_unchanged_sites_or_charge_absent_frames(self):
        prefix, original = fixture()
        plan = prepare(prefix, original["phases"])
        first, second = sorted(plan["rows"], key=lambda r: r["phase"])
        first["candidate"] = first["raw"] = [5, 2]
        second["candidate"] = second["raw"] = [5, 3]
        event = dict(event_id="e2", before_ref="e1")
        cases = {}
        result = example(plan, 2, event, [[[5, 2]]], True, cases)
        self.assertEqual(result, dict(fixed=1, unknown=1))
        self.assertEqual(cases["fixed"]["actual"], 5)
        self.assertIsNone(cases["unknown"]["actual"])
        self.assertEqual(example(plan, 2, event, [[[1, 2]], [[3, 3]]], True, {}),
                         dict(both_wrong=1, added=1))
        self.assertEqual(example(plan, 2, event, [[[5, 2]]], False, {}), dict(boundary=2))
