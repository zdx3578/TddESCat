from copy import deepcopy
import unittest

import numpy as np

from scripts.v21_quantized_sweeps import check_quantized, resolve
from tests.bench.v21_meter_audit import choices, parse


class QuantizedSweeps(unittest.TestCase):
    def setUp(self):
        self.move = [1, -1, -1]
        self.click = [6, 0, 0]

        def image(k):
            a = np.zeros((5, 14), dtype=np.uint8)
            a[1:3, :] = 3
            a[1:3, :2*k] = 4
            return a

        ticks = [0, 1, 2, 2, 3, 4, 5]
        self.history = {}
        samples = []
        for i, (k, t) in enumerate(zip(ticks, ticks[1:])):
            self.history[str(i)] = (self.click if k == t else self.move, image(7*k//10), image(7*t//10))
            samples.append([int(i == 0), int(t == k), 0, t, 7*t//10])
        proof = dict(sources=list(self.history), samples=samples, lag=False, gated=True, external=False,
                     duration=10, phase=5)
        self.before = image(3)
        self.available = set(self.history)
        self.final = {(x, y, 3, 4) for y in (1, 2) for x in (6, 7)}
        self.sweeps = [dict(axis=[0, y, 1, 0, 14, 3, 4], q=6, delta=2, mode="quantized",
                            stride=2, active=3, distinct=3, observations=6) for y in (1, 2)]
        self.sweeps[0]["quantized"] = proof

    def check(self, **kwargs):
        args = dict(sweeps=self.sweeps, available=self.available, before=self.before, command=self.move,
                    prior=set(), final=self.final, history=self.history)
        return check_quantized(**dict(args, **kwargs))

    def test_history_and_branch(self):
        self.assertEqual(self.check()[2:], (3, 1, 10, 1))
        for row in self.sweeps:
            row["delta"] = 0
        self.assertEqual(self.check(command=self.click, final=set())[2:], (3, 0, 10, 0))
        with self.assertRaises(ValueError):
            self.check(command=self.click, prior={(0, 0, 0, 2)}, final=set())

    def test_rejects_changed_binding_tick_or_claim(self):
        for mutate in (
            lambda s: s[1]["axis"].__setitem__(1, 1),
            lambda s: s[1].update(delta=0),
            lambda s: s[0]["quantized"].update(duration=11),
            lambda s: s[0]["quantized"].update(phase=6),
            lambda s: s[0]["quantized"].update(gated=False),
            lambda s: s[0]["quantized"]["sources"].reverse(),
            lambda s: s[0]["quantized"]["samples"][2].__setitem__(3, 3),
            lambda s: s[0]["quantized"]["samples"][3].__setitem__(2, 1),
        ):
            altered = deepcopy(self.sweeps)
            mutate(altered)
            with self.assertRaises(ValueError):
                self.check(sweeps=altered)
        with self.assertRaises(ValueError):
            self.check(final=set())
        with self.assertRaises(ValueError):
            self.check(available=self.available-{"0"})
        self.history["1"][2][2, 0] = 0
        with self.assertRaises(ValueError):
            self.check()

    def test_evidence_insufficient(self):
        with self.assertRaises(ValueError):
            resolve(7, [[1, 0, 0, 0], [0, 0, 0, 1]])
        self.assertEqual(choices(7, 3, 2, 0, ((1, 0), (2, 1), (3, 2))), (11, 3, [8, 9, 10], [0]))
        self.assertEqual(parse("meter 11 3 3 8 9 10 next 0"), (11, 3, [8, 9, 10], [0]))
        with self.assertRaises(ValueError):
            parse("meter 11 3 3 8 9 next 0")
