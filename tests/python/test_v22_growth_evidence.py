from copy import deepcopy
from unittest import TestCase

from scripts.v22_growth_evidence import summarize, comparison


def row(n, **more):
    return dict(step=n, event=f"e{n}", prefix=f"p{n}", before=f"e{n-1}", command=f"c{n}", **more)


def trial(n, previous=None, value=3, errors=None, **more):
    old = None if not previous else dict(event=f"e{previous}",binding=f"b{previous}")
    errors = [0] if errors is None else errors
    chosen = dict(event=f"e{n}",binding=f"b{n}",problem="a",path="new" if not previous else "reuse",
                  previous=old, confirmation=f"g{n}", origins=["g0"], sources=["e0"] if not previous else [old["event"]],
                  offered=[2,-1,-1], selected=[2,-1,-1], without=[2,-1,-1], result="supported" if not errors[0] else "refuted",
                  trigger="failure", ranked=True, served=True, changed=False, changed_question=False, separation="separate",
                  values=[value], errors=errors, sites=[1], ports=[2], actual=[3], peers=dict(original=1,unchanged=1,latest=None),
                  retained=None if errors[0] else 2, withdrawn=f"b{n}" if errors[0] else None, feedback=0, fallback=value,
                  candidates=[dict(trigger="failure",problem="a",status="matched",options=2,masked=0,aliases=0)])
    return row(n,search_experiment=dict(chosen, **more))


class Accounting(TestCase):
    def test_unanswered_and_whole_groups_are_distinct(self):
        counts = {comparison(a,b) for a in (None,0,1) for b in (None,0,3)}
        self.assertEqual(counts, {"both_missing","lost_correct","lost_wrong","added_correct",
                                  "added_wrong","both_right","regressed","improved","both_wrong"})
        self.assertEqual(comparison(1,20),"both_wrong")

    def test_require_later_paired_use_and_measure_initial_port_even_with_ties(self):
        first = trial(1)
        second = trial(6,1,values=[3,4],ports=[2,1],errors=[0,1],feedback=1,fallback=4)
        rows = [first,*[row(i) for i in range(2,6)],second]
        windows,s = summarize(rows)
        self.assertEqual([(w["first"],w["last"]) for w in windows],[(1,5),(6,6)])
        self.assertEqual((s["local_chains"],s["unique"],s["actions"]),(1,1,6))
        self.assertEqual(s["counts"]["first_port_original_improved"],2)
        self.assertEqual(s["counts"]["original_improved"],1)
        self.assertEqual(s["causes"],{"failure":1})
        self.assertIsNone(s["closure_rate"])
        self.assertIsNone(s["control_gain"])
        for amendment in (dict(confirmation="g1"),dict(changed=True),dict(path="new"),dict(feedback=0),
                          dict(sources=["else"]),dict(ports=[4,2]),dict(peers=dict(original=0,latest=0,unchanged=1))):
            alternate=deepcopy(rows)
            alternate[-1]["search_experiment"].update(amendment)
            self.assertEqual(summarize(alternate)[1]["local_chains"],0)
        for amendment in (dict(confirmation=None),dict(separation="unknown"),dict(served=False),
                          dict(candidates=[]),dict(origins=["g6"]),dict(errors=[1,0])):
            alternate=deepcopy(rows)
            alternate[-1]["search_experiment"].update(amendment)
            with self.assertRaises(ValueError):
                summarize(alternate)

    def test_reproof_is_not_evidence_of_a_net_gain(self):
        sequence = [trial(1,errors=[1]),trial(2,1,path="reproof")]
        _,s = summarize(sequence)
        self.assertEqual(s["recovery"],dict(experiment=1))
        self.assertIsNone(s["first_success"])
        self.assertEqual(s["counts"]["original_both_wrong"],1)
        self.assertEqual(s["first_recovery"]["loss"]["withdrawn"],"b1")
        self.assertEqual(s["first_recovery"]["reuse"]["binding"],"b2")

    def test_unserved_has_no_truth_and_no_counterfactual_payment(self):
        a=trial(1,served=False,ranked=False,result="not_issued",separation=None,feedback=None)
        r=summarize([a])[1]
        self.assertEqual(r["outcomes"],{"experiment_unserved":1})
        self.assertNotIn("independent",r["counts"])
        self.assertEqual(r["first_unresolved"]["first"]["event"],"e1")
        self.assertIsNone(r["first_success"])
        with self.assertRaises(ValueError):
            summarize([a,a])

    def test_direct_guard_preserved_and_recovery_uses_the_new_receipt(self):
        def part(n, cause, origin=None, used=False):
            r=dict(problem="p",status="checked",paths=dict(untouched=9),queries=[],trigger=cause,
                   witness=[1,2] if cause=="failure" else [], published=[1], revoked=[1] if cause=="failure" else [],
                   chain=None if not origin else dict(origin=f"e{origin}",receiver=f"e{n}",used=used,conditional_gain=used))
            return row(n,unified_search=r)
        steps=[part(1,"opportunity"),part(2,"none",1,True),part(3,"failure",1),part(4,"none",3,True)]
        _,s=summarize(steps)
        self.assertEqual(s["counts"]["direct_same"],2)
        self.assertEqual(s["recovery"],{"partition":1})
        self.assertIsNone(s["first_success"])
        self.assertEqual(s["first_recovery"]["loss"]["step"],3)
        self.assertEqual(s["first_recovery"]["reuse"]["step"],4)
        steps[-1]["unified_search"]["chain"]["origin"]="e1"
        self.assertFalse(summarize(steps)[1]["recovery"])
        self.assertEqual(summarize([])[0],[])
