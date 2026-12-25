from collections import Counter
import unittest

from tests.bench.v21_generated_counterexamples import classify, check_totals


def point(proposals, prior=()):
    return 4, (1, -1, -1), 2, 4, 3, 5, proposals, (*prior, *((None,) * (6 - len(prior))))


class CounterexampleLedger(unittest.TestCase):
    def test_bound_history_has_precedence(self):
        self.assertEqual(classify(point([-1] * 5 + [5], (1, 3, 2, 3))),
                         ("bound_site", "absent", "repaired"))
        self.assertEqual(classify(point([4] * 5 + [-1], (None, 2, 1))),
                         ("family_site", "only_wrong_values", "missing"))
        self.assertEqual(classify(point([-1] * 5 + [0])),
                         ("first_pair", "absent", "wrong_colour"))

    def test_disallow_current_or_future_step_and_false_gap(self):
        with self.assertRaisesRegex(ValueError, "original"):
            classify(point([5] * 5 + [-1]))
        for t in (0, 4, 5):
            with self.assertRaisesRegex(ValueError, "future"):
                classify(point([-1] * 6, (t,)))

    def test_checked_against_both_independent_cap_domains(self):
        numbers = Counter(unavailable=3, unavailable_steps=2, repaired=2, missing=1, cleared_steps=1, remaining_steps=1)
        pairs = dict(unavailable_true_edits=1, at_least_one_missing=1, new_hits=0, lost_hits=0, fixed=0, broken=0)
        residual = dict(unavailable=1, unavailable_steps=1)
        check_totals(numbers, numbers, residual, dict(pairs=pairs))
        for key in ("repaired", "unavailable", "cleared_steps", "lost_hits", "broken"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_totals(numbers + Counter([key]), numbers, residual, dict(pairs=pairs))
