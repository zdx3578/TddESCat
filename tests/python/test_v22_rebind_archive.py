from unittest import TestCase

import numpy as np

from scripts.v22_rebind_trials import candidates, settlement
from tests.bench.v22_rebind_archive import Effects, material, probe, challenge
from tests.python.test_v22_rebind_trials import example


class EffectsTest(TestCase):
    def test_real_gains_and_real_losses_are_disjoint_counts(self):
        prefix, plan = example()
        claim = candidates(prefix, plan)
        actual = np.asarray([3, 4, 1])
        outcome = settlement(claim, actual, "a5")
        effects = Effects()
        tally = effects.add(prefix, plan, claim, outcome, actual)
        self.assertEqual(tally["plain"], 1)
        self.assertEqual(tally["strict"], 1)
        self.assertEqual(tally["combined"], 1)
        self.assertEqual(effects.roles["strict"]["wrong_right"], 1)
        self.assertEqual(effects.roles["strict"]["right_wrong"], 1)
        self.assertEqual(effects.roles["strict"]["refuted"], 1)
        self.assertEqual(len(probe(claim, outcome)), 5)
        self.assertEqual(challenge(prefix, plan, claim), 4)
        self.assertEqual(material(plan)["rows"][0]["sites"], [2, 3])
        self.assertTrue(effects.add(prefix, plan, claim, settlement(claim, None, "a5"), None)["boundary"])
        self.assertEqual(effects.roles["strict"]["unknown"], 1)

    def test_primary_never_claims_a_diagnostic_change(self):
        prefix, plan = example()
        claim = candidates(prefix, plan)
        claim["rows"][0]["mode"] = "diagnostic"
        actual = np.asarray([3, 4, 4])
        effects = Effects()
        tally = effects.add(prefix, plan, claim, settlement(claim, actual, "a5"), actual)
        self.assertEqual((tally["plain"], tally["strict"], tally["combined"]), (2, 2, 0))
        self.assertFalse(effects.roles["strict"])
        self.assertEqual(effects.roles["diagnostic"]["supported"], 1)
