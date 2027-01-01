from copy import deepcopy
import unittest

from scripts.v22_operational import digest
from tests.bench.v22_response_sites import Ledger


def record(i=0, game="a"):
    b = dict(order=i,role=0,game=game)
    return dict(binding=b,id=digest(b),after="issued",rows=[
        [1,4,-1,4,4], [2,2,1,0,2], [3,-1,1,1,1], [4,1,1,-1,1]])


class SiteLedger(unittest.TestCase):
    def test_same_denominator(self):
        ledger=Ledger(("relative","composed","alternative"))
        ledger.add(record())
        ledger.add(record(1,"b"))
        summary=ledger.report()
        self.assertEqual(summary["balance"]["all"]["opportunities"],8)
        self.assertEqual(summary["balance"]["all"]["net_correct"],-2)
        group=summary["groups"]["a"]
        self.assertEqual(group["orders"],[dict(order=0,role=0,wrong=1,abandoned=1,earned=1)])
        self.assertEqual(group["alternatives"]["alternative"]["right_to_unknown_then_right"],1)
        self.assertEqual(group["alternatives"]["alternative"]["right_to_right_then_unknown"],1)

    def test_duplicates_and_missing_truth(self):
        def invalid(z):
            ledger=Ledger(("relative","composed","alternative"))
            with self.assertRaises(ValueError):
                ledger.add(z)
        z=record()
        duplicate=deepcopy(z)
        duplicate["rows"].append(z["rows"][0])
        invalid(duplicate)
        missing=deepcopy(z)
        missing["rows"][0][-1]=-1
        invalid(missing)
        changed=deepcopy(z)
        changed["binding"]["order"]=42
        invalid(changed)
        ledger=Ledger(("relative","composed","alternative"))
        ledger.add(z)
        with self.assertRaises(ValueError):
            ledger.add(z)
