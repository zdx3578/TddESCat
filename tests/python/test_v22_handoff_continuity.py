"""独立计算准备前的目标、两笔实收与每一帧的保护。"""
from copy import deepcopy
from unittest import TestCase

from scripts.v22_handoff_continuity import Pairs, totals
from scripts.v22_public_trajectory import guard


def stages(protected=True):
    plan = dict(caller=[2,-1,-1],holds=[[1,0,4]],wanted=[[0,0,5]],sources=["a"])
    if protected:
        plan["protected"] = plan["holds"]
    effect = dict(id="f",value=2,phase=0,prior=5,members=[[0,0]],sources=["a"])
    return [dict(kind=k,command=[i,-1,-1],plan=deepcopy(plan),effect=deepcopy(effect),
                 proof="t",opened=None if i==1 else "e1") for i,k in enumerate(("prepare","continue"),1)]


def enter(t, offer, before, frames, step, *, boundary="continuous", payment="checked", served=True):
    issue = dict(offer=offer,served=served)
    row = dict(step=step,command=f"c{step}",event=f"e{step}",before=f"e{step-1}",action=offer["command"],
               prefix=f"p{step}",decision="d",payment=payment,progress=[0,0],boundary=boundary,
               guard=guard(issue,boundary,frames))
    t.consume(row,issue,before,frames)


class BothLegs(TestCase):
    def test_recreating_preparation_input_is_not_improvement(self):
        a,b = stages()
        t = Pairs("initial")
        enter(t,a,[[2,4]],[[[5,4]]],1)
        enter(t,b,[[5,4]],[[[2,4]]],2)
        r, = t.finish()
        self.assertTrue(r["restores_original"])
        self.assertFalse(r["new_group"])
        self.assertTrue(r["group_after"])
        self.assertEqual(r["target_change"],0)
        self.assertEqual(r["first"]["lost"],1)
        self.assertEqual(totals([r])["completed"],1)

    def test_second_leg_lost_and_restored_guard(self):
        a,b = stages()
        t = Pairs("initial")
        enter(t,a,[[1,4]],[[[5,4]]],1)
        enter(t,b,[[5,4]],[[[2,0]],[[2,4]]],2)
        r, = t.finish()
        self.assertTrue(r["new_group"])
        self.assertFalse(r["protected_new_group"])
        self.assertEqual(r["external"]["restored"],1)
        self.assertEqual(r["second"]["outside_edits"],2)
        self.assertEqual(r["second"]["outside_final"],0)
        self.assertEqual(r["status"],"damaged")

    def test_missing_declaration_and_missing_payment_do_not_authorize(self):
        for declared,price in ((False,"s"),(True,None),(False,None)):
            a,b = stages(declared)
            t = Pairs("initial")
            enter(t,a,[[1,4]],[[[5,4]]],1)
            enter(t,b,[[5,4]],[[[2,4]]],2,payment=price)
            r, = t.finish()
            self.assertEqual(r["external"]["status"],"held")
            self.assertIsNone(r["protected_new_group"])
            self.assertTrue(r["new_group"])
            self.assertEqual(totals([r])["protected_new_group"],0)

    def test_do_not_bind_unrelated_commands(self):
        for key,value in (("opened","other"),("effect",dict(stages()[1]["effect"],id="new")),
                          ("command",[6,2,1]),("plan",dict(stages()[1]["plan"],sources=["z"]))):
            a,b = stages()
            t = Pairs("initial")
            enter(t,a,[[1,4]],[[[5,4]]],1)
            b[key]=value
            with self.assertRaises(ValueError):
                enter(t,b,[[5,4]],[[[2,4]]],2)

    def test_preserve_tail_expiry_unserved_and_boundary(self):
        for end in ("tail","expired","boundary"):
            t = Pairs("initial")
            a,b = stages()
            enter(t,a,[[1,4]],[[[5,4]]],1)
            if end!="tail":
                enter(t,b,[[5,4]],[[[2,4]]],2,served=end!="expired",
                      boundary="continuous" if end=="expired" else "level_boundary")
            r, = t.finish()
            self.assertEqual(r["status"],end)
            self.assertIsNone(r["new_group"])

    def test_failed_preparation_has_no_second_leg(self):
        a,b = stages()
        t = Pairs("initial")
        enter(t,a,[[1,4]],[[[5,0]],[[5,4]]],1)
        with self.assertRaises(ValueError):
            enter(t,b,[[5,4]],[[[2,4]]],2)
        self.assertEqual(t.finish()[0]["status"],"damaged")

    def test_control_losses_negative_and_no_duplicate_credit(self):
        t = Pairs("initial")
        a,b = stages()
        enter(t,a,[[2,4]],[[[5,4]]],1)
        enter(t,b,[[5,4]],[[[0,4]]],2)
        with self.assertRaises(ValueError):
            enter(t,b,[[0,4]],[[[2,4]]],3)
        r, = t.finish()
        self.assertEqual((r["status"],r["lost_group"],r["target_change"]),("refuted",True,-1))
        self.assertEqual(totals([r])["net_members"],-1)

    def test_empty_external_members_and_consumed_internal_hold(self):
        a,b = stages()
        for issue in (a,b):
            issue["plan"].update(holds=[[0,0,5]],protected=[])
        t = Pairs("initial")
        enter(t,a,[[5,4]],[[[5,4]]],1)
        enter(t,b,[[5,4]],[[[2,4]]],2)
        r, = t.finish()
        self.assertEqual(r["external"]["status"],"empty")
        self.assertTrue(r["new_group"])
        self.assertIsNone(r["protected_new_group"])

    def test_missing_declared_phase_does_not_obtain_credit(self):
        a,b = stages()
        for issue in (a,b):
            issue["effect"]["phase"]=2
        t = Pairs("initial")
        enter(t,a,[[1,4]],[[[5,4]]],1)
        enter(t,b,[[5,4]],[[[2,4]]],2)
        r, = t.finish()
        self.assertEqual(r["status"],"missing_phase")
        self.assertTrue(r["group_after"])
        self.assertIsNone(r["protected_new_group"])

    def test_exact_terminal_achievement(self):
        t = Pairs("retry")
        a,b = stages()
        enter(t,a,[[1,4]],[[[5,4]]],1)
        enter(t,b,[[5,4]],[[[2,4]]],2)
        r, = t.finish()
        self.assertEqual((r["new_group"],r["protected_new_group"],r["target_change"]),(True,True,1))
        self.assertEqual(totals([r])["protected_new_group"],1)
