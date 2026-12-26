"""Verify a new input and its supporting receipts without consulting the solver."""
import unittest
from unittest.mock import patch

import numpy as np

from scripts.v21_transfer_audit import issued_prefixes
from tests.bench.v21_common_online import check_surround
from tests.bench.v21_unseen_protocol import Issue, Reply


class SectionEvidence(unittest.TestCase):
    def test_projection_and_independent_binding(self):
        command = (1, -1, -1)
        for axis in (1, 2):
            prior = np.zeros((10, 13), np.uint8)
            prior[0, 1] = 8
            end = prior.copy()
            end[0, 1:7] = 6
            end[4:6, :] = 5
            before = prior.copy()
            before[0, 0] = 9
            before[0, 2] = 6
            if axis == 2:
                prior, end, before = prior.T, end.T, before.T
            history = {k: (command, prior.copy(), end.copy()) for k in ("a", "b")}
            claim = dict(version=1, status="repeated", support=["a", "b"], band=[4, 5],
                         size=103, groups=4, origin=1, result=5)
            record = dict(axis=axis, value=5, sources=["a", "b"], surround=claim, mode="replaced", source="a")

            def audit(row, available=("a", "b")):
                check_surround(row, history, set(available), before, command, {(0, 0)})

            audit(record)
            for change in (dict(support=["a", "a"]), dict(origin=0), dict(groups=5),
                           dict(band=[5, 6]), dict(status="same"), dict(result=1)):
                with self.assertRaises(ValueError):
                    audit(dict(record, surround={**claim, **change}))
            for changes in (dict(source="b"), dict(sources=["a"]), dict(mode="unresolved"), dict(surround=None)):
                with self.assertRaises(ValueError):
                    audit({**record, **changes})
            with self.assertRaises(ValueError):
                audit(record, ("a",))
            history["b"][2][-1, -1] = 4
            with self.assertRaises(ValueError):
                audit(record)

    def test_public_boundary_not_reset_to_previous_step(self):
        def pair(step, action, colour, aligned=False, level=0):
            return (Issue(step, (action, -1, -1), {}),
                    Reply(step, ("NOT_FINISHED", level, 1, 1), (), aligned, bytes([colour])))

        rows = [*pair(0, 0, 4), *pair(1, 1, 2, True), *pair(2, 1, 7),
                *pair(2, 0, 8), *pair(3, 2, 1, level=1), *pair(4, 3, 5, True, 1)]
        with patch("tests.bench.v21_unseen_protocol.events", return_value=iter(rows)):
            stream = issued_prefixes("public")
            first = next(stream)
            self.assertEqual(first[3:6], ({}, {}, {}))
            self.assertEqual((first[6].previous, first[6].experienced, first[7].step), (None, set(), 0))
            second = next(stream)
            self.assertEqual(set(second[3]), {"1"})
            self.assertEqual(second[6].previous[:3], ("1", "0", (1, -1, -1)))
            index, _, frame, segment, level, orders, transport, prior = next(stream)
            self.assertEqual((transport.previous, transport.experienced, prior.step),
                             (None, {(1, -1, -1)}, 2))
            self.assertEqual((index, frame.item(), set(segment), set(level), set(orders)),
                             (3, 8, set(), {"1"}, {"1"}))
            self.assertEqual(level["1"][2].item(), 2)
            fourth = next(stream)
            self.assertEqual(fourth[3:6], ({}, {}, {}))
            self.assertEqual((fourth[6].previous, fourth[6].experienced, fourth[7].step),
                             (None, {(1, -1, -1)}, 3))
            self.assertIsNone(next(stream, None))
