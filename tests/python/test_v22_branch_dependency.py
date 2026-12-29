import unittest

from tests.bench.v22_branch_dependency import prior_answers, reissued, verify_new_step


class AmendmentControls(unittest.TestCase):
    def setUp(self):
        self.r=[[9,2,9,0],[9,3,9,1],[9,3,5,0]]
        self.x=[9,2,5,1]
        self.f=[bytes([a]) for a in (2,3,4)]

    def test_retained_two_column_fails_without_counterexample(self):
        out=prior_answers(self.r,[1,0,1],self.f,self.x,b"\x02",[1,2])
        self.assertEqual(out["conditioned"],1)
        self.assertEqual(out["transport"],[0,0])
        self.assertIsNone(out["joined"])
        self.assertEqual(out["repeated"],[])

    def test_same_program_input_is_not_new(self):
        out=prior_answers(self.r+[self.x],[1,0,1,0],self.f+[b"\x08"],self.x,b"\x02",[1,2])
        self.assertEqual(out["repeated"],[3])
        self.assertEqual(out["full_screen_repeat"],[])
        self.assertEqual(out["joined"],0)
        self.assertEqual(out["full"],[0,1])
        self.assertEqual(out["local"],[0])
        self.assertEqual(out["conditioned"],0)

    def test_same_recipe_and_local_inputs_win_over_fresh_background(self):
        a=dict(query=[9,1,2,3],fields=[1,2],visible=b"\x00")
        b=dict(a,visible=b"\x01")
        c=dict(a,query=[9,1,2,8])
        self.assertEqual(reissued(a,b)["same_role"],True)
        self.assertEqual(reissued(a,c)["same_local"],False)
        self.assertEqual(reissued(a,c)["same_role"],True)
        self.assertRaises(ValueError,reissued,a,dict(a,fields=[1,3]))
        f=dict(a,fields=[1,-1])
        self.assertEqual(reissued(f,dict(f,visible=b"\x05"))["same_role"],False)

    def test_unbound_auxiliary_payment_rejected(self):
        a=dict(source="teacher",instance="q",member=2,answer=0,row=[9,2,2],call_id="c")
        pay=dict(key="q",actual=1,amendment={"closed":"old"})
        k=verify_new_step(a,pay,b"\x02\x09",True)
        self.assertEqual((k["expected"],k["actual"],k["status"]),(0,1,"refuted"))
        self.assertRaises(ValueError,verify_new_step,a,pay,b"\x02\x08",True)
        self.assertRaises(ValueError,verify_new_step,a,pay,b"\x02\x09",False)
        self.assertRaises(ValueError,verify_new_step,a,dict(pay,key="wrong"),b"\x02\x09",True)
