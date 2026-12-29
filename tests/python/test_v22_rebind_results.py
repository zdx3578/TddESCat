from unittest import TestCase

from scripts.v22_rebind_trials import candidates
from tests.bench.v22_rebind_results import Masks, delta
from tests.python.test_v22_rebind_trials import example


class Results(TestCase):
    def test_only_initial_mask_estimate_requires_two_per_maximal_profile(self):
        prefix, old = example()
        r, = candidates(prefix, old)["rows"]
        # Both matches are unanimous despite distinct identities. A paid
        # prediction may be issued even when the screening count missed it.
        self.assertFalse(Masks.missed(prefix, dict(r, path=[[0, 1, 1]])))
        prefix.samples[2].prior[0] = 1
        self.assertTrue(Masks.missed(prefix, dict(r, path=[[0, 1, 1]])))
        self.assertFalse(Masks.missed(prefix, dict(r, path=[])))
        self.assertFalse(Masks.missed(prefix, dict(r, path=[[0, 1, 3]])))

    def test_no_effect_claim_without_a_full_denominator(self):
        v = dict(supported=1, refuted=1, unseen=2, cells=4, wrong_right=2, right_wrong=1, wrong_wrong=1)
        self.assertEqual(delta(v)["net"], 1)
        self.assertRaises(ValueError, delta, dict(v, cells=3))
        self.assertRaises(ValueError, delta, dict(v, refuted=2))
