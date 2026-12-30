import unittest
from scripts.v22_fibre_invention import Graph,solve
from tests.bench.v22_fibre_controls import compare, obstruction, marginal_work, changed


def marked(a,b):
    return Graph(tuple(bytes((int(x),int(y))) for x,y in zip(a,b,strict=True)))


class FibreControls(unittest.TestCase):
    def test_necessity_and_pair_budget(self):
        a,b,c,d = (marked("0110","1001"),marked("0011","1100"),
                   marked("0110","2332"),marked("0011","2233"))
        rows = [(a,True),(b,False),(c,False),(d,True)]
        proofs = []
        term = solve(rows,solve(rows[:2]),certificates=proofs)
        self.assertEqual(len(proofs),2)
        for cert in proofs:
            witness = obstruction(cert,rows)
            self.assertEqual(len(witness["fixed"]),1)
            self.assertNotEqual(witness["positive"]["hit"],witness["negative"]["hit"])
            self.assertRaises(ValueError,obstruction,dict(cert,choice="00000000"),rows)
        eligible,whole = marginal_work(term,a)
        self.assertEqual((eligible,whole),(1,1))
        self.assertTrue(changed(term,solve(rows[:2])))

    def test_coverage_is_separate_from_avoided_errors(self):
        self.assertEqual(compare(None,0,0),"added_correct")
        self.assertEqual(compare(1,0,0),"gain")
        self.assertEqual(compare(1,0,1),"loss")
        self.assertEqual(compare(0,None,0),"dropped_correct")
        self.assertEqual(compare(0,None,1),"dropped_wrong")
        self.assertEqual(compare(0,1,None),"unknown")
        self.assertFalse(changed([1,"0110",True,False],[1,"0110",False,True]))
        self.assertTrue(changed([2,"01102332",True,False],[1,"0110",False,True]))
