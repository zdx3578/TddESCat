from copy import deepcopy
import json
import unittest

from scripts.v22_generated_methods import MethodReview
from tests.bench.v22_branch_audit import RECORD


class FibreRuntime(unittest.TestCase):
    def setUp(self):
        self.rows = [w["source"] for w in json.loads(RECORD.read_bytes())["proofs"][:2]]

    def test_missing_or_premature_sources(self):
        live = MethodReview(8)
        for rows, seq in ((self.rows, 12), (self.rows[:1], 64), (self.rows[:1]*2, 64)):
            self.assertRaises(ValueError, live.fibre.install, rows, seq)
        for key, value in (("verified", self.rows[0]["test"]), ("actual", 77), ("through", 2)):
            bad = deepcopy(self.rows)
            bad[0][key] = value
            self.assertRaises(ValueError, live.fibre.install, bad, 64)
        source = live.fibre.install(self.rows, 64)
        self.assertEqual(source["term"], [1, "0011", True, False])
        self.assertRaises(ValueError, live.fibre.install, self.rows, 64)

    def test_protocol_does_not_trust_forecast_or_receipt(self):
        live = MethodReview(8)
        source = live.fibre.install(self.rows, 64)
        image = [[0]*64 for _ in range(64)]
        args = (65,"start","event","event",[2,-1,-1],image,[image],True)
        untouched = deepcopy(live)
        plan, receipt = live.simulate(*args)
        self.assertEqual(plan["fibre"]["source"], source["id"])
        self.assertEqual(receipt["fibre"]["uses"], [])
        for key, value in (("source", None), ("calls", [{"answer": 1}]), ("skipped", 1)):
            bad = deepcopy(plan)
            bad["fibre"][key] = value
            self.assertRaises(ValueError, deepcopy(untouched).verify, *args, bad, receipt)
        bad = deepcopy(receipt)
        bad["fibre"]["revisions"].append({"term": True})
        self.assertRaises(ValueError, deepcopy(untouched).verify, *args, plan, bad)
        untouched.verify(*args, plan, receipt)
        self.assertNotIn("fibre", MethodReview(7).simulate(*args)[0])
