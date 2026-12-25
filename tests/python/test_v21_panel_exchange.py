from copy import deepcopy
import unittest

import numpy as np

from scripts.v21_panel_exchange import check_exchange
from tests.python import test_v21_quantized_sweeps as meter


class PanelExchange(unittest.TestCase):
    def setUp(self):
        self.cmd = (6, 4, 3)
        a = np.zeros((6, 9), np.uint8)
        a[2:4, 2:4] = 4
        b = a.copy()
        b[2:4, 2:4] = 6
        self.history = dict(source=(self.cmd, a, b), other=((1, -1, -1), b, b))
        self.frame = b.copy()
        self.claim = dict(kind="exchange", status="issued", reads=list(self.history),
                          edits=[[0, x, y, 6, 4] for x in (2, 3) for y in (2, 3)],
                          held=[], support=["source"], counterexamples=[])

    def check(self, **kw):
        args = dict(claim=self.claim, sweeps=[], frame=self.frame, command=self.cmd, history=self.history)
        check_exchange(**dict(args, **kw))

    def test_read_and_member_integrity(self):
        self.check()
        for changes in (dict(reads=["source"]), dict(reads=["other", "source"]), dict(support=["other"]),
                        dict(edits=self.claim["edits"][:2]), dict(edits=self.claim["edits"]*2)):
            with self.assertRaises(ValueError):
                self.check(claim=dict(self.claim, **changes))
        with self.assertRaises(ValueError):
            self.check(command=(6, 3, 3))
        with self.assertRaises(ValueError):
            self.check(sweeps=[dict(axis=[2, 2, 1, 0, 2, 1, 2])])
        for y, x in ((1, 2), (2, 2)):
            frame = self.frame.copy()
            frame[y, x] = 7
            with self.assertRaises(ValueError):
                self.check(frame=frame)

    def test_loss_and_prior_contradiction(self):
        _, old, new = self.history["source"]
        with self.assertRaises(ValueError):
            self.check(history=dict(self.history, other=((1, -1, -1), new, old)))
        previous = dict(earlier=(self.cmd, new, old), **self.history)
        claim = dict(self.claim, reads=list(previous), support=["source", "earlier"])
        self.check(history=previous, claim=claim)
        previous["earlier"] = (self.cmd, new, new)
        with self.assertRaises(ValueError):
            self.check(history=previous, claim=claim)

    def test_meter_requires_whole_committed_exchange(self):
        clock = meter.QuantizedSweeps()
        clock.setUp()
        original = deepcopy(clock.sweeps)
        claim = dict(self.claim, edits=[[0, x, 4, 6, 4] for x in (2, 3)])
        final = clock.final | {tuple(e[1:]) for e in claim["edits"]}
        options = dict(bindings=[claim], final=final, command=clock.click, version=41)
        proof = clock.sweeps[0]["quantized"]
        proof["trigger"] = 1
        self.assertEqual(clock.check(**options)[2:], (3, 1, 10, 1))
        for changes in (dict(bindings=[]), dict(version=40), dict(final=clock.final),
                        dict(bindings=[dict(claim, status="conflict")]), dict(command=clock.move)):
            with self.assertRaises(ValueError):
                clock.check(**dict(options, **changes))
        for trigger in (True, 2, 0):
            proof["trigger"] = trigger
            with self.assertRaises(ValueError):
                clock.check(**options)
        for row in original:
            row["delta"] = 0
        with self.assertRaises(ValueError):
            clock.check(sweeps=original, **dict(options, final=final-clock.final))
