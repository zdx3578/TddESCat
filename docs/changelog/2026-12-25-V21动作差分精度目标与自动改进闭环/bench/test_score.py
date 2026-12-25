"""Checks of the grading definitions only. No synthetic game or training source."""
import unittest
from score import edits, measure, gate
from readiness import assess

class GradingRules(unittest.TestCase):
    def test_outside_or_duplicate_or_wrong_before(self):
        for claim in ("0,0,1,2 0,0,1,3","0,0,9,2","1,0,1,2","0,0,1,1","0,0,1,256",""):
            with self.subTest(claim=claim),self.assertRaises(ValueError):
                edits(claim,[1],1,1)

    def test_wrong_pixel_value(self):
        status,counts=measure("0,0,1,2",{(0,2)},{(0,3)})
        self.assertEqual(status,"wrong_value_involved")
        self.assertEqual((counts["wrong"],counts["missed"],counts["edit_distance"]),(1,1,1))

    def test_silence(self):
        for raw,empty,changed in (("unknown","empty_unknown","silent"),("hold","empty_certified","false_hold")):
            self.assertEqual(measure(raw,set(),set())[0],empty)
            status,counts=measure(raw,set(),{(0,0)})
            self.assertEqual((status,counts["nonempty"],counts["missed"],counts["exact"]),(changed,1,1,0))

    def test_threshold(self):
        counts=dict(changed=237899,nonempty=5753,written=237900,hits=226005,exact=5466)
        self.assertTrue(gate(counts,[95])[95]["pass_prediction"])
        for field in ("hits","exact","written"):
            modified=dict(counts)
            modified[field]+=1 if field=="written" else -1
            self.assertFalse(gate(modified,[95])[95]["pass_prediction"])

    def test_no_opportunity(self):
        counts=dict(changed=0,nonempty=0,written=0,hits=0,exact=0)
        self.assertFalse(gate(counts,[90])[90]["pass_prediction"])

    def test_regression_above_floor(self):
        counts=dict(changed=100,nonempty=100,written=100,hits=95,exact=90,continuous=125)
        pairs=dict(unavailable_true_edits=0,all_true_edits_available=100)
        target=dict(recall=95,precision=95,exact=90)
        self.assertTrue(assess(counts,counts,target,pairs)["passed"])
        self.assertFalse(assess(counts,dict(counts,exact=91),target,pairs)["passed"])
        with self.assertRaises(ValueError):
            assess(counts,dict(counts,nonempty=99),target,pairs)

if __name__=="__main__":
    unittest.main()
