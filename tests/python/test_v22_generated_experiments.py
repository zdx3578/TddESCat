"""实验换令与真正同范围首用要独立判断。"""
from copy import deepcopy
import unittest

from tests.bench.v22_generated_experiments import contrast, payoff, select


class ReuseCheck(unittest.TestCase):
    def test_selects_all_paid_changed_experiments(self):
        matched = dict(kind="experiment", mode="changed", served=True, id="a")
        others = [dict(matched, id="b", mode="replicated"), dict(matched, id="c", kind="prepare"),
                  dict(matched, id="d", mode="indirect", served=False)]
        self.assertEqual(select([others[0], matched, *others[1:]]), [matched])
        self.assertEqual(select(others), [])

    def test_net_prediction_gain_can_be_negative(self):
        prior = dict(value=2, program="p", opened="e7")
        new = dict(value=9, id="q")
        result = payoff(prior, new, [2, 2, 9], "e8", "same")
        self.assertEqual((result["prior"], result["actual"], result["avoided"]), (1, 2, -1))
        self.assertEqual(result["opened"], "e7")
        new["value"] = 2
        self.assertEqual(payoff(prior, new, [9, 2], "e9", "same")["avoided"], 0)

    def test_different_input_domain_has_no_paired_gain(self):
        left = dict(matched=True, members=3, errors=1, prior_errors=3, progress=0, outside=4)
        right = dict(matched=True, members=3, errors=2, prior_errors=1, progress=1, outside=3)
        self.assertEqual(contrast(left, right), dict(fewer_errors=1, extra_progress=-1, outside_saved=-1))
        limited = deepcopy(right)
        limited["matched"] = False
        self.assertIsNone(contrast(left, limited)["fewer_errors"])
        left["members"] = 1
        with self.assertRaises(ValueError):
            contrast(left, right)
