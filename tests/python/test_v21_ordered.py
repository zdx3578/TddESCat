from copy import deepcopy
import unittest

import numpy as np

from scripts.v21_ordered import check_order, settle_order
from tests.bench.v21_ordered_audit import accumulate, check_julia, parse_order
from tests.bench.v21_ordered_cap import altered, expected, trajectories


class OrderedForecast(unittest.TestCase):
    def setUp(self):
        self.prior = np.zeros((4, 6), np.uint8)
        other = self.prior.copy()
        other[2, 4] = 3
        self.frames = [other, other, self.prior]
        self.command = (6, 3, 2)
        self.history = dict(edge=(self.command, self.prior, self.frames))
        self.order = dict(version=1, count=3, status="bound", sources=["edge"], counterexamples=[],
                          windows=[[[4, 2, 0, 3]], [], [[4, 2, 3, 0]]], unknown="none")

    def check(self, **kw):
        args = dict(order=self.order, prior=self.prior, net=set(), hold=False, available=self.history.keys(),
                    command=self.command, history=self.history)
        return check_order(**dict(args, **kw))

    def score(self, frames):
        return settle_order(self.order, self.prior, self.check(), frames, True)

    def test_return_and_early_disagreement(self):
        score = self.score(self.frames)
        self.assertEqual((score["matched"], score["transitions"], score["returned"]), (3, 3, 1))
        self.assertTrue(score["exact"])
        early = self.score([self.frames[0], self.prior, self.prior])
        self.assertTrue(early["endpoint"])
        self.assertFalse(early["exact"])
        self.assertEqual((early["first_error"], early["site"]), (2, [4, 2, 3, 0]))
        self.assertEqual((early["missed_returns"], early["false_returns"]), (1, 1))
        self.assertFalse(self.prior.any())

    def test_hold_and_missing_frame(self):
        self.assertEqual(self.score(self.frames + [self.prior])["missing"], 1)
        self.assertEqual(self.score(self.frames[:2])["extra"], 1)
        self.assertEqual(self.score(self.frames + [self.prior])["first_error"], 4)
        silent = dict(self.order, windows=[[], [], []], status="repeat")
        with self.assertRaises(ValueError):
            self.check(order=silent)
        self.assertEqual(len(self.check(order=silent,
                         history=dict(edge=(self.command, self.prior, [self.prior]*3)))), 3)
        with self.assertRaises(ValueError):
            self.check(order=dict(silent, status="bound"))

    def test_first_return_and_later_departure(self):
        later = self.frames[0].copy()
        later[2, 4] = 4
        order = dict(self.order, windows=self.order["windows"] + [[[4, 2, 0, 4]]], count=4)
        net = {(4, 2, 0, 4)}
        predicted = self.check(order=order, net=net, history=None)
        score = settle_order(order, self.prior, predicted, self.frames + [later], True)
        self.assertEqual(score["returns"], score["returned"])
        self.assertEqual(score["returns"], 1)
        self.assertTrue(score["exact"])

    def test_invalid_member_handoff_and_source(self):
        for f in (lambda q: q.update(sources=["future"]), lambda q: q.update(count=4),
                  lambda q: q["windows"][2][0].__setitem__(2, 1),
                  lambda q: q["windows"][0].append(q["windows"][0][0]),
                  lambda q: q["windows"][-1][0].__setitem__(-1, 1),
                  lambda q: q.update(unknown="content"), lambda q: q.update(status="isolated")):
            order = deepcopy(self.order)
            f(order)
            with self.assertRaises(ValueError):
                self.check(order=order)

    def test_scope_and_evidence_identity(self):
        unknown = dict(self.order, status="timing_conflict", windows=[], unknown="content")
        prediction = self.check(order=unknown)
        score = settle_order(unknown, self.prior, prediction, self.frames, True)
        self.assertEqual(score["status"], "unknown")
        self.assertNotIn("exact", score)
        with self.assertRaises(ValueError):
            self.check(command=(7, -1, -1))
        from collections import Counter
        totals = Counter()
        accumulate(totals, score, 3, False, False)
        self.assertEqual(totals["steps"], 1)
        self.assertEqual(totals["unpredicted_windows"], 3)
        self.assertEqual(totals["unpredicted_returns"], 1)
        self.assertEqual(totals["exact"], 0)
        boundary = settle_order(unknown, self.prior, prediction, self.frames, False)
        self.assertEqual(boundary, dict(status="boundary", actual=3))
        check_julia(["g", "1", "actual=3", "status=boundary"], boundary, "g", 1)
        with self.assertRaises(ValueError):
            check_julia(["g", "1", "actual=4", "status=boundary"], boundary, "g", 1)

    def test_order_wire_and_counterexample(self):
        item = dict(self.order, count="3", windows="4,2,0,3|.|4,2,3,0", sources="edge", counterexamples="")
        self.assertEqual(parse_order(item), self.order)
        key, phases = next(trajectories(set(), self.order["windows"]))
        self.assertEqual(phases, (1, 3))
        self.assertEqual(expected(key), (3, 2))
        self.assertEqual(expected(altered(key)), (2, 2, 2))
        with self.assertRaises(ValueError):
            parse_order(dict(item, windows="4,2,0,3||4,2,3,0"))
