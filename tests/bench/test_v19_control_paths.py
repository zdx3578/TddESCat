import unittest

from tests.bench.v19_control_paths import spatial_opportunities


class SpatialOpportunities(unittest.TestCase):
    def test_only_later_matching_offers_can_adopt(self):
        issued = [dict(step=2, scope="x", issued="grant")]
        same = dict(step=2, scope="x", grant=None, ready=True, paid=True)
        other = dict(same, step=3, scope="y")
        self.assertFalse(spatial_opportunities([same, other], issued)["later_matches"])
        unserved = dict(same, step=4, grant="grant", paid=False)
        paid = dict(unserved, step=5, paid=True)
        rejected = dict(same, step=6, refuted=True, ready=False, paid=False)
        report = spatial_opportunities([same, other, unserved, paid, rejected], issued)
        self.assertEqual([r["step"] for r in report["later_matches"]], [4, 5, 6])
        self.assertEqual((report["ready_adoptions"], report["paid_adoptions"]), (2, 1))
        for invalid in (dict(same, grant="grant"), dict(other, grant="grant"), dict(paid, grant="missing")):
            with self.assertRaises(ValueError):
                spatial_opportunities([invalid], issued)
        with self.assertRaises(ValueError):
            spatial_opportunities([], issued * 2)
