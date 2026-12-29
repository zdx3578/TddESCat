import unittest

from tests.bench.v22_conditional_report import distinct, adoption, line


class Reporting(unittest.TestCase):
    def test_menu_comparison_must_not_claim_new_action_for_changed_question(self):
        indexes = dict(original=0, proposed=1, candidate=1, baseline=1, removed=2)
        self.assertFalse(distinct(indexes, "candidate", "baseline"))
        self.assertTrue(distinct(indexes, "candidate", "original"))
        self.assertIsNone(distinct(dict(indexes, baseline=None), "candidate", "baseline"))

    def test_conditional_success_requires_first_deadline_and_actual_natural_binding(self):
        origin = dict(status="natural", throughout=0, endpoint=0, goal=True)
        final = dict(complete=True, newly_complete=True)
        self.assertTrue(adoption(origin, final))
        self.assertFalse(adoption(dict(origin, status="rejected"), final))
        self.assertFalse(adoption(dict(origin, endpoint=1), final))
        self.assertFalse(adoption(origin, dict(final, newly_complete=False)))
        self.assertIsNone(adoption(origin, None))

    def test_comparable_exposure_not_multiplied_by_number_of_cuts(self):
        entry = dict(labels={"candidate": 1, "denied-0": 0, "denied-1": 0, "denied-2": 2, "baseline": 1})
        self.assertEqual(line(entry,"candidate","denied-"), [0,2])


if __name__ == "__main__":
    unittest.main()
