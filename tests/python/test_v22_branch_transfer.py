"""These checks are run before any unobserved SDK reply reaches the trial."""
from types import SimpleNamespace
from collections import Counter
import unittest

from tests.bench.v22_branch_transfer import (
    BLUEPRINT, SOURCE_LIST, agenda, attestation, normalized, prepare, proposal,
)
from tests.bench.v22_branch_search import attach, evaluate
from tests.bench.v22_branch_sdk import census,run
from tests.bench.v22_branch_study import account,select,unseen_input


def request():
    return dict(rows=[(4,0,9,6),(4,1,9,6),(4,0,8,6)], target=[1,0,0], purpose="X",
                id="holder", events=["a","b","c"], groups=["a","b","c"], sensors=[3],
                ports=[1,2], failure=dict(expected=1, issued=8, settled=9, row=3, event="c",
                                          ports=[1], program=["call","join",[["slot",0],["call","read",[["slot",1]]]]]))


class BranchTransfer(unittest.TestCase):
    def test_unseen_input_has_no_preselected_answer(self):
        t = request()
        task = normalized(t)
        self.assertEqual(set(task), {"rows","labels","old","events"})
        self.assertEqual(task["old"], [1])
        self.assertEqual(task["rows"], [(4,0,9),(4,1,9),(4,0,8)])
        self.assertEqual(task, normalized(dict(t, purpose="other", ports=[80,5])))
        self.assertRaises(Exception, normalized, dict(t, failure=dict(t["failure"], expected=0)))
        self.assertRaises(Exception, normalized, dict(t, groups=["a","a","c"]))
        self.assertRaises(Exception, normalized, dict(t, failure=dict(t["failure"], issued=10)))

    def test_residual_proof_strictness(self):
        t = request()
        b = attach(t["rows"], t["target"], [1])
        x = (4,2,8,6)
        p = proposal(b,x,b"",[2,1])
        self.assertEqual(p["new"], evaluate(b,x,(2,1)))
        self.assertIsNone(p["joined"])
        self.assertIsNone(p["old_first"])
        self.assertEqual(p["direct"], 0)
        self.assertEqual(p["local"]["answers"], [])
        self.assertEqual(p["full"]["answers"], [])
        self.assertRaises(Exception, proposal, b, x, b"", (1,1))
        self.assertIsNone(proposal(b,x,b"",[1,2])["new"])

    def test_donor_conditions(self):
        a = SimpleNamespace(purpose="x")
        self.assertIsNone(prepare(a, None))
        first = dict(role="a",terms=[[2,1]], roots=["a"])
        second = dict(role="b",terms=[[2,1]],roots=["b"])
        self.assertEqual(attestation(first, second), (2,1))
        self.assertRaises(Exception, attestation, first, dict(second,roots=["a"]))
        self.assertRaises(Exception, attestation, first, dict(second,role="a"))
        self.assertRaises(Exception, attestation, first, dict(second,terms=[[1,2]]))

    def test_no_repeated_or_forbidden_command(self):
        self.assertIsNone(agenda("id","game",1,[2,-1,-1],[2,6,7]))
        self.assertEqual(agenda("id","game",2,[1,-1,-1],[1,2,6,7]), [2,-1,-1])
        self.assertEqual(agenda("id","game",3,[1,-1,-1],[3,2,4]),
                         agenda("id","game",3,[1,-1,-1],[4,2,3]))
        self.assertRaises(Exception, agenda, "id","game",4,[1,-1,-1],[3,3])
        self.assertEqual(len({r[0] for r in SOURCE_LIST}), 3)
        self.assertEqual(BLUEPRINT["limit"], 50)

    def test_overlap_and_missing_commands_stay_in_denominators(self):
        reports = {str(i):dict(counts=Counter(obligations=i,attempted=i,supported=i)) for i in range(11)}
        c = census(reports)
        self.assertEqual(c["total"]["counts"]["no_obligation"],1)
        self.assertEqual(c["first"]["counts"]["attempted"],6)
        self.assertEqual(c["additional"]["counts"]["attempted"],49)
        self.assertEqual(c["omitted"],"10")
        self.assertEqual(c["without_largest"]["counts"]["supported"],45)

    def test_no_duplicate_vote_and_no_rewrite_of_failed_controls(self):
        unknown,zero,one = (dict(answer=a) for a in (None,0,1))
        self.assertIs(select([unknown,one]),one)
        self.assertIs(select([one,one]),one)
        self.assertIsNone(select([zero,one]))
        b=attach(((4,0,3),(4,1,3),(4,0,7)),(6,5,5),(1,))
        proof=proposal(b,(4,1,7),b"",[2,1])
        row=dict(proof=proof,controls=dict(concrete=None),new_context=True,new_argument=True,
                 prior_paid=True,first_reader=True,generation=1,answer=5,row=(4,1,7),majority=1)
        c=Counter()
        self.assertEqual(account(c,row,6),"refuted")
        self.assertEqual(c["transport_first_1_loss"],1)
        self.assertEqual(c["local_gap_refuted"],1)
        self.assertEqual(c["concrete_missing_refuted"],1)
        self.assertEqual(c["conditional_direct_ties"],1)
        self.assertEqual(account(c,row,None),"unknown")
        self.assertEqual(c["conditional_direct_ties"],1)

    def test_review_never_accepts_an_sdk(self):
        with self.assertRaises(ValueError):
            run("review",None,None,None,None,bundle="offline",seal="irrelevant")
        with self.assertRaises(ValueError):
            run("collect",None,None,None,None,bundle=None,seal="irrelevant")

    def test_equal_local_row_can_have_a_different_required_screen_input(self):
        same = (10,8450,10,10,10,10,12675,10)
        other = (10,4225,*same[2:])
        old = bytes([9]*19+[4])
        current = bytes([9]*19+[0])
        b = attach((same,other,other),(1,0,1),(1,),(old,old,current))
        self.assertEqual(b.fields,(1,-20))
        self.assertFalse(unseen_input(b,same,old))
        self.assertFalse(unseen_input(b,same,bytes([1]*19+[4])))
        self.assertTrue(unseen_input(b,same,current))
        self.assertIsNone(proposal(b,same,current,(2,1))["joined"])
        self.assertEqual(proposal(b,same,current,(2,1))["new"],1)
