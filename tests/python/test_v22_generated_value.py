"""同机会实收比较、动作归属及未执行后继不补账。"""
from collections import Counter, defaultdict
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from scripts.v22_generated_routes import value_counts
from scripts.v22_generated_value import ValueReview, context, dominates, exposure
from scripts.v22_operational import digest


class PaidRoutes(TestCase):
    base = np.array([[1, 1, 3]], np.uint8)
    ready = np.array([[2, 2, 3]], np.uint8)
    flash = np.array([[2, 2, 9]], np.uint8)
    menu = [1, 2, 6]
    effect = dict(members=[[0, 0], [1, 0]], prior=2, value=1, phase=0, guards=[[2, 0, 3]])
    arm = dict(kind="prepare", scope="a", command=[1, -1, -1], effect=effect,
               safety=[True, True, False], plan=dict(caller=[2, -1, -1], holds=[[2, 0, 3]]))
    click = dict(arm, scope="b", command=[6, 2, 1])

    def pair(self, review, arm, first, frames, *, execute=True):
        domain = context(arm, self.base, self.menu, 0)
        proof = dict(seal="pre", alternative=None, prior=dict(context=domain))
        before, opened, event = (str(first+k) for k in range(3))
        order = dict(valuation=proof, before=before, served=True, changed=True, offer=arm)
        receipt = dict(event=opened, progress=0, damage=[], boundary="continuous", handoff=dict(status="ready"),
                       closed=[], reused=[])
        partial = review.settle(order, receipt, self.base, frames, None)
        self.assertEqual(partial["completed"], [])
        demand = dict(offer=dict(kind="continue"), valuation=proof, served=execute, changed=False)
        return review.settle(demand, dict(receipt, event=event), self.ready, [self.base],
                             dict(event=opened, effect=self.effect))

    def test_first_command_owns_later_outcome(self):
        self.assertEqual(exposure(self.base, [self.flash, self.ready], self.effect["members"]),
                         dict(outside=0, touched=1, windows=2))
        review = ValueReview()
        record = self.pair(review, self.arm, 0, [self.flash, self.ready])
        result = defaultdict(Counter)
        value_counts(dict(valuation=record, priced_redirect=False), result.__getitem__)
        self.assertEqual(set(result), {1})
        self.assertEqual(result[1]["value_prepare_actions"], 2)
        self.assertEqual(result[1]["value_prepare_displaced"], 1)
        self.assertEqual(result[1]["value_prepare_windows"], 2)
        self.assertEqual(result[1]["value_prepare_net"], 0)
        self.assertEqual(result[1]["value_prepare_complete"], 1)
        no_use = self.pair(review, self.click, 2, [self.ready], execute=False)
        self.assertEqual(no_use["completed"], [])
        self.assertEqual(no_use["unpriced"][0]["reason"], "expired")
        value_counts(dict(valuation=no_use, priced_redirect=False), result.__getitem__)
        self.assertEqual(result[6], Counter(value_unpriced=1))

    def test_same_origin_coverage_and_complete_order(self):
        review = ValueReview()
        self.pair(review, self.arm, 0, [self.flash, self.ready])
        self.pair(review, self.click, 2, [self.ready])
        reads = set("01234")
        book = SimpleNamespace(attempts=Counter(a=1, b=1))

        def describe(p, history=reads):
            return review.descriptor(book, p, self.base, self.menu, 0, history)

        old, new = map(describe, [self.arm, self.click])
        self.assertTrue(dominates(new["history"], old["history"]))
        # A loss on any other axis, including level progress, blocks replacement.
        adverse = dict(new["history"], lower=[0, 1, -1, 0, 0, 0, 0, -2, -1, -1])
        self.assertFalse(dominates(adverse, old["history"]))
        self.assertIsNone(describe(self.click, reads-{"3"})["history"])
        book.attempts["b"] += 1
        self.assertIsNone(describe(self.click)["history"])
        book.attempts["b"] -= 1
        claim = dict(version=1, before="4", authority=False, prior=old, alternative=new, compared=1)
        issue = dict(offer=self.click, before="4", rested=[], valuation=dict(claim, seal=digest(claim)))

        def verify():
            review.verify(book, dict(generated_route=issue), self.base, self.menu, 0, (), {}, None, reads)

        with patch("scripts.v22_generated_outcomes.preparations", return_value=[self.arm, self.click]):
            verify()
            with self.assertRaises(ValueError):
                issue["offer"] = self.arm
                verify()
            issue["offer"] = self.click
            with self.assertRaises(ValueError):
                issue["valuation"]["authority"] = True
                issue["valuation"]["seal"] = digest(dict(claim, authority=True))
                verify()
