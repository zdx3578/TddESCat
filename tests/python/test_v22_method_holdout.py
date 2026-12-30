from unittest import TestCase

from copy import deepcopy

from scripts.v22_operational import digest
from tests.bench.v22_method_holdout import (capsule, check_offer, check_receipt, exclude, expected_offers,
                                            generate, same_local, tally)


class MethodHoldout(TestCase):
    def test_source_family_excluded_before_merging_alternate_support(self):
        a = capsule(3,[dict(fields=[1],event="hidden",witness=[401,402])])
        b = capsule(3,[dict(fields=[2,3],event="other",witness=[2,1])])
        records = [("aa-1",a),("aa-2",b),("bb-1",a)]
        self.assertEqual(exclude("aa-3",records),[a])
        self.assertEqual(exclude("bb-1",records),[a,b])
        self.assertEqual(exclude("aa-1",records[:2]),[])
        self.assertEqual(a,(3,((1,),)))

    def test_malformed_or_redundant_clause(self):
        for fields in ([[]],[[0]],[[1,3]],[[1,True]],[[1],[1,2]],[[1],[1]],[[2,1]]):
            with self.assertRaises(ValueError):
                capsule(2,[dict(fields=v) for v in fields])

    def test_program_uses_a_local_proof_and_preserves_all_ties(self):
        x=(4,((1,3),(2,4)))
        self.assertEqual(generate([],x),[])
        self.assertEqual(generate([[1],[3]],x),[[1,2],[1,4],[2,3],[3,4]])
        self.assertEqual(generate([[2,4]],x),[[1,2,4],[2,3,4]])

    def test_issue_must_be_prior_and_unaltered(self):
        rule = (2,((1,),))
        issue = dict(sequence=3,seal="digest",plans=[dict(fields=[])])
        expected = expected_offers([rule],issue,2,{1:"r2"})
        self.assertEqual(1,expected["selected"])
        payload = dict(i=3,source="digest",rules=None,reset=False,offer=deepcopy(expected))
        check_offer(dict(body=payload,seal=digest(payload)),expected,issue,False,[rule])
        payload["offer"]["selected"] = None
        with self.assertRaises(ValueError):
            check_offer(dict(body=payload,seal=digest(payload)),expected,issue,False,[rule])

    def test_first_gain_later_use_and_withdrawal(self):
        issue = dict(plans=[dict(fields=[])],reads=["r1"])
        record = dict(previous="local",trial="conflict",alternatives=[],method=dict(valid=None))
        known = {}
        def replay(event,pixel):
            blocks = ([1,1],[((1,3,7),),(pixel,)],[1,1],[],[])
            offer = expected_offers([(3,((1,),))],issue,3,known)
            return check_receipt(offer,issue,record,blocks,known,event)
        self.assertIsNone(replay("r2",(2,3,7))["used"])
        with self.assertRaises(ValueError):
            replay("r2",(2,3,7))
        issue["reads"].append("r2")
        self.assertEqual(1,replay("r3",(2,3,7))["used"])
        self.assertEqual([1,2],replay("r4",(1,4,7))["tests"][0]["witness"])
        self.assertFalse(known)

    def test_same_result_changes_must_not_hide_changed_local_proof(self):
        x = dict(record=dict(value=[1],costs=1))
        same_local(deepcopy(x), dict(record=dict(value=[1],costs=2)))
        with self.assertRaises(ValueError):
            same_local(deepcopy(x), dict(record=dict(value=[2],costs=1)))

    def test_local_fallback_and_repeated_alias_do_not_gain(self):
        cases=[dict(valid=True,covered=False,enabled=False,used=False),
               dict(valid=True,covered=True,enabled=True,used=False),
               dict(valid=True,covered=False,enabled=True,used=True),
               dict(valid=True,covered=False,enabled=True,used=False)]
        self.assertEqual(tally(cases),dict(eligible=4,valid=4,independent=3,usable=2,used=1,restricted=0))
