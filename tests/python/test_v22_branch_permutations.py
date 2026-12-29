import itertools
import unittest

from tests.bench.v22_branch_permutations import binary_completion, quotient_closure, compare, obstruction
from tests.bench.v22_branch_audit import certificate
from tests.bench.v22_branch_outcomes import check_transfer


class FiniteCounterexample(unittest.TestCase):
    def test_exhaustive_masks_agree_with_maximal_set_theorem(self):
        for rows in itertools.product(((1,1),(2,1),(1,2),(2,2)), repeat=3):
            data=[[4,*r] for r in rows]
            y=[1,0,1]
            f=[bytes([i//2]) for i in range(3)]
            q=[4,2,2]
            a=quotient_closure(data,y,f,q,b"\x00")
            b=certificate(data,y,f,q,b"\x00")
            self.assertEqual(a["uniform"],b["global_values"])
            self.assertEqual(a["prefix"],b["prefix_values"])
            self.assertEqual(a["masks"],1<<a["classes"])

    def test_partial_bijection_is_already_a_binary_completion(self):
        base=[(0,7,8),(0,7,4),(0,3,8)]
        for y in itertools.product((0,1),repeat=3):
            if len(set(y))==1:
                continue
            for x,z in itertools.product((7,3,55),(8,4,99)):
                matrix=base+[(0,x,z)]
                self.assertEqual(binary_completion(matrix,y),check_transfer(matrix,y,1))
                self.assertEqual(binary_completion(matrix,y),check_transfer(matrix,y,2))
        self.assertRaises(ValueError,binary_completion,base+[(0,3,4)],[1,2,3])

    def test_absent_and_refuted_are_distinct(self):
        self.assertEqual(compare(None,0,0),"new_correct")
        self.assertEqual(compare(1,0,None),"unknown")
        self.assertEqual(compare(1,0,1),"loss")
        self.assertEqual(compare(1,0,0),"gain")
        self.assertEqual(compare(1,1,0),"tied_wrong")
        self.assertEqual(compare(None,None,0),"absent")

    def test_one_extra_raw_column_falsifies_the_prefix_impossibility(self):
        rows=[[0,1,3],[0,2,3],[0,1,4]]
        q=[0,2,4]
        y=[0,1,1]
        w=obstruction(rows,y,[b"\x01",b"\x02",b"\x01"],q,b"\x01",0)
        self.assertEqual(w[0]["blocked_by"],[2])
        self.assertRaises(ValueError,obstruction,rows,y,[b"\x01",b"\x02",b"\x02"],q,b"\x01",0)
