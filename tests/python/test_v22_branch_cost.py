import unittest
from itertools import product

from tests.bench.v22_branch_cost import compiled, direct, price, rotations
from tests.bench.v22_branch_search import attach,evaluate,programs


class BranchCost(unittest.TestCase):
    def test_fastest_unpublished_consensus_preserves_entire_conditional_closure(self):
        b=attach(((4,0,3),(4,1,3),(4,0,7)),(6,5,5),(1,))
        for q in product((4,8),(0,1,3,-1),(3,7,-1)):
            y={evaluate(b,q,p) for p in programs(b)}-{None}
            a,n=direct(compiled(b),q,b"")
            self.assertEqual(a,next(iter(y)) if len(y)==1 else None)
            self.assertIn(n,(0,1,2))

    def test_measure_three_legitimate_denominators(self):
        self.assertEqual(price([(1,1,1,1),(0,1,1,2),(1,None,1,2),(None,1,None,1)]),
                         dict(calls=4,reads=6,delivered=3,measured=2,correct=1,wrong=1,unknown=1,
                              absent=1,equal=3))

    def test_equal_repetitions_in_each_slot(self):
        keys=("bound","direct","fresh")
        runs=rotations(keys)
        self.assertEqual(len(runs),3)
        self.assertTrue(all(set(r)==set(keys) for r in runs))
        self.assertTrue(all(set(c)==set(keys) for c in zip(*runs)))
