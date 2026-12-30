"""An accepted historical read may provide a new full vector, never a partial answer."""
from copy import deepcopy
from unittest import TestCase

import numpy as np

from scripts.v22_generated_reads import Prefix
from scripts.v22_phase_availability import settle_availability
from tests.bench.v22_observation_colours import Later, alert, candidate, prepare
from tests.python.test_v22_phase_availability import B, CMD, history, payment, plan


def recorded():
    early, init = history()
    a = plan(early, init)
    contrary = payment("e2", "e3", B, [B, B, B])
    _, children = settle_availability(a, init, "e3", contrary)
    observed = Prefix([*early.samples, contrary], np.array([B], dtype=np.uint8), CMD)
    b = plan(observed, children)
    first = payment("e3", "e4", B, [B, [5, 7, 8], B])
    out, _ = settle_availability(b, children, "e4", first)
    returned = Prefix([*observed.samples, first], np.array([B], dtype=np.uint8), CMD)
    return returned, children[0], out["uses"][0], first


class ColourTrials(TestCase):
    def test_select_full_request_and_omit_only_recovered_vector(self):
        p, origin, use, sample = recorded()
        q = alert(origin, use, sample, 4)
        self.assertEqual(q["sites"], [1, 2])
        self.assertEqual(q["observed"], [5, 7])
        self.assertEqual(q["difference"], 1)
        fresh = candidate(p, q)
        self.assertEqual(fresh["value"], [5, 7])
        self.assertEqual(candidate(p, q, omitted="e4")["value"], [1, 1])
        self.assertRaises(ValueError, candidate, p, q, omitted="e2")
        pre = prepare(p, q)
        self.assertTrue(pre["permission"]["value"])
        self.assertEqual(pre["values"]["separate"], [5, 7])
        self.assertEqual(pre["values"]["without"], [1, 1])
        self.assertIn("e4", pre["separate"]["active"])
        self.assertNotIn("e4", pre["without"]["active"])
        self.assertRaises(ValueError, prepare, p.with_command([2, -1, -1]), q)
        self.assertRaises(ValueError, prepare, p, dict(q, sites=[2]))

    def test_a_future_frame_cannot_change_a_frozen_request(self):
        p, origin, use, sample = recorded()
        for present in (True, False):
            test = Later()
            test.receive(origin, use, sample, 4)
            self.assertFalse(test.issue(p.with_command([2, -1, -1]), dict(phases=[]), [], 5))
            pre = test.issue(p, dict(phases=[]), [], 6)
            assert len(pre) == 1
            before = deepcopy(pre)
            answer = payment("e4", "e5", B, [B, [5, 7, 8], B] if present else [B])
            test.settle(pre, answer, set())
            self.assertEqual(pre, before)
            self.assertEqual(test.counts["appeared"], int(present))
            self.assertEqual(test.counts["unavailable"], int(not present))
            self.assertEqual(test.counts["causal_groups"], int(present))
            self.assertFalse(test.pending)

    def test_an_existing_role_is_never_claimed_as_a_fresh_reader(self):
        p, origin, use, sample = recorded()
        test = Later()
        test.receive(origin, use, sample, 4)
        other = dict(phases=[dict(members=[[0, 0]], phase=2)])
        pre = test.issue(p, other, [], 5)
        self.assertEqual(pre[0]["coverage"], "partial")
        test.settle(pre, payment("e4", "e5", B, [B, [5, 7, 8], B]), set())
        self.assertEqual(test.counts["causal_groups"], 0)
        self.assertRaises(ValueError, alert, origin, dict(use, colours=[5, 9]), sample, 4)
        self.assertRaises(ValueError, alert, dict(origin, prior=0), use, sample, 4)
        self.assertRaises(ValueError, alert, origin, use, payment("e3", "e4", B, [B]), 4)

    def test_one_full_vector_cannot_become_several_independent_payments(self):
        p, origin, use, sample = recorded()
        test = Later()
        test.receive(origin, use, sample, 4)
        pre = test.issue(p, dict(phases=[]), [], 5)
        test.settle(pre, payment("e4", "e5", B, [B, [5, 7, 8], B]), set())
        result = test.report()
        self.assertEqual(result["effects"][0]["sites"], [1, 2])
        self.assertEqual(result["effects"][0]["payment"], "e5")
        self.assertEqual(result["counts"]["causal_events"], 1)
        self.assertEqual(result["counts"]["causal_sources"], 1)
        self.assertEqual(result["counts"]["offer_same"] + result["counts"]["offer_different"], 1)
