"""The same physical caller can be available without being licensed as a plan."""
from unittest import TestCase

from tests.bench.v22_dispatch_follow import exercise, permission, eligible_case, paired


class Follow(TestCase):
    def test_only_issued_direct_preparations_enter_the_frozen_opportunity_set(self):
        request = dict(kind="prepare", direct=True, served=True, changed=True, caller=[6, 1, 2])
        self.assertTrue(eligible_case(request))
        for key in ("direct", "served", "changed"):
            self.assertFalse(eligible_case(dict(request, **{key: False})))
        self.assertFalse(eligible_case(dict(request, kind="experiment")))
        self.assertFalse(eligible_case(None))

    def test_licensed_consumer_is_distinct_from_a_legal_measuring_action(self):
        self.assertEqual(permission("natural", 0, True, 2), dict(probe=True, applicable=True, reason="natural"))
        self.assertEqual(permission("natural", 1, True, 2),
                         dict(probe=True, applicable=False, reason="protected_loss"))
        self.assertEqual(permission("refuted", 0, True, 2),
                         dict(probe=True, applicable=False, reason="refuted"))
        for state in ("boundary", "unavailable", "divergent"):
            self.assertFalse(permission(state, 0, False, 2)["probe"])
        self.assertFalse(permission("natural", 0, True, 1)["probe"])
        self.assertRaises(ValueError, permission, "natural", 0, False, 2)

    def test_masked_or_equal_observation_has_no_invented_action_credit(self):
        result = dict(goal=dict(complete=True, compatible=True, achieved=4, net=0, net_outside=3, restored=4),
                      reading=dict(all=dict(avoided=-1, updated=2)), progress=0)
        evidence = dict(probe=True, applicable=True, reason="natural")
        a = exercise(result, evidence, "executed")
        self.assertTrue(a["bound"])
        self.assertTrue(a["actual_use"])
        self.assertEqual(a["net"], 0)
        self.assertEqual(a["restored"], 4)
        b = exercise(result, evidence, "expired")
        self.assertFalse(b["actual_use"])
        self.assertEqual(a["avoided"], -1)
        c = exercise(result, dict(evidence, applicable=False), None)
        self.assertFalse(c["bound"])
        self.assertEqual(paired(a, c)["bound"], 1)
        self.assertEqual(paired(a, b)["net"], 0)
        self.assertIsNone(paired(None, c))
        self.assertFalse(exercise(dict(result, goal=dict(result["goal"], compatible=False)), evidence, None)["bound"])
