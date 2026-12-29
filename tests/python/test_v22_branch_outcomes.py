import unittest
from itertools import product

from tests.bench.v22_branch_outcomes import check_transfer, classify, outcome, partition, rolls


class SealedPayments(unittest.TestCase):
    def test_do_not_report_same_or_newly_missing_answers_as_gains(self):
        self.assertEqual(outcome(0,1,1),"gain")
        self.assertEqual(outcome(1,0,1),"loss")
        self.assertEqual(outcome(None,1,0),"added_wrong")
        self.assertEqual(outcome(1,None,1),"dropped_correct")
        self.assertEqual(outcome(None,None,None),"unknown")
        self.assertEqual(outcome(1,1,0),"same_wrong")

    def test_full_versus_partial_maps(self):
        matrix=[(7,0,5),(7,1,5),(7,0,3),(7,1,3)]
        for k in (1,2):
            for a,b in product(range(3),repeat=2):
                if a!=b:
                    self.assertEqual(check_transfer(matrix,[a,b,b],k),a)
            self.assertIsNone(check_transfer(matrix,[0,1,2],k))
        self.assertIsNone(check_transfer(matrix[:-1]+[(7,9,3)],[0,1,1],1))

    def test_independent_class_of_equality(self):
        self.assertEqual(partition([(1,1,9),(5,6,7),(1,1,9)]),[0,1,0])
        self.assertEqual(classify([1,1]),1)
        self.assertIsNone(classify([0,1]))
        self.assertIsNone(classify([]))

    def test_refuse_incomplete_or_rearranged_issuance(self):
        raw = [dict(kind=k,number=0,time_ns=i+42,value={}) for i,k in enumerate(
            ("dispatch","receipt","settlement"))]
        self.assertEqual(len(list(rolls(iter(raw)))),1)
        for broken in (raw[:2],raw[::-1],[*raw,*raw],[raw[0],dict(raw[1],time_ns=42),raw[2]]):
            with self.assertRaises(ValueError):
                list(rolls(iter(broken)))
