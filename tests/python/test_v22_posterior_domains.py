"""Independent model membership, direct service, and the stricter indirect ordering contract."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from scripts.v22_growth_effects import summarize
from scripts.v22_growth_routes import digest, information


def inputs():
    designs, offers = [], []
    report = dict(job=dict(schema_digest="schema",targets=[3]),members={
        "a":dict(posterior="post-a"),"b":dict(posterior="post-b")})
    for i, mid in enumerate(("a","b"),1):
        table = [[m,0.0,"supported"] if m == mid else [m,None,"excluded"] for m in ("a","b")]
        version = digest(dict(generation="g",weights=table,prior_events=[]))
        members = [dict(id=mid,posterior_ref="post-"+mid,weight=1.)]
        axes = dict(scope="g",metric="structure_and_parameter_information",targets=[3],covered_members=members,
                    weight_version=version,model_ref="model")
        domain = digest(axes)
        design = dict(axes,action=dict(id=i),information_route_version=1,weight_events=[],weights=table,
                      before_ref="pre",schema_digest="schema",comparison_domain=domain,question_scope="q",
                      unresolved=[],unit="nats",qualification="model_domain_estimate", value=0.5)
        comparison = dict(unit="nats",target=domain)
        offers.append(dict(action=design["action"],source="circuit",subject="q",question="q"+mid,
                           reason="test_circuit_structure",unit="nats",comparison_domain=comparison,ready=True,
                           comparison_scope=digest(comparison),information=design["value"]))
        designs.append(design)
    decision = dict(information_designs=designs,task_arbitration=dict(candidates=offers,ranking_ready=["qb"]))
    return decision, report


def replay(decision, report, *, scored=False, action=3):
    with patch("scripts.v22_growth_routes.route_replay",return_value=dict(scored=scored)):
        return information(dict(before_ref="pre",action=dict(id=action)),decision,{},dict(available_actions=[1,2,3]),
                           {},{},{},True,model_read=lambda ref:report)["routing"]


class PosteriorDomains(unittest.TestCase):
    def test_indirect_and_direct_are_distinct(self):
        decision, report = inputs()
        result = replay(decision, report)
        self.assertEqual([r["rank_reads"] for r in result["versions"]],[0,1])
        self.assertNotIn("version",result)
        with self.assertRaisesRegex(ValueError,"mixed indirect"):
            replay(decision, report, scored=True)

    def test_forecast_follows_issued_domain(self):
        decision, report = inputs()
        a,b = decision["information_designs"]
        decision["circuit_prediction"] = dict(a,digest="f")
        with self.assertRaisesRegex(ValueError,"changed paid information"):
            replay(decision,report,action=2)
        decision["circuit_prediction"] = dict(b,digest="f")
        result = replay(decision,report,action=2)
        self.assertEqual(result["version"],b["weight_version"])
        self.assertNotEqual(result["version"],a["weight_version"])

    def test_corrupt_or_different_posteriors(self):
        decision, report = inputs()
        for mutate in (lambda d,p: d.update(schema_digest="other"),
                       lambda d,p: d["covered_members"][0].update(posterior_ref="wrong"),
                       lambda d,p: d["covered_members"][0].update(weight=0.3),
                       lambda d,p: d.update(question_scope="q2"),
                       lambda d,p: d.update(weight_version="future"),
                       lambda d,p: p.update(comparison_scope="wrong"),
                       lambda d,p: d.update(unresolved=["missing"]),
                       lambda d,p: p.update(action=dict(id=3))):
            trial = deepcopy(decision)
            mutate(trial["information_designs"][1],trial["task_arbitration"]["candidates"][1])
            with self.assertRaises(ValueError):
                replay(trial, report)

    def test_rank_read_of_sibling_never_pays_revision(self):
        vs = replay(*inputs())["versions"]
        steps = [dict(step=i,event=i,segment=1,action=[3],before=i-1,group=i) for i in (1,2,3)]
        def row(i, **changes):
            route = dict(before=i-1,direct=2,ready=2,rank_reads=1,variants=0,elapsed_ns=0,allocated=0,
                         selected=False,alternative=[3],question="a",without="a",eligible="x",eligible_without="x")
            return dict(event=i,step=i,branches=[],routing=dict(route,**changes))
        rows = [row(1,version="old",model="model",revised=vs[0]["version"],consumer="reader"),row(2,versions=vs)]
        result = summarize("53",rows,steps[:2],5)
        self.assertEqual(result["counts"]["later_ranking_opportunities"],1)
        self.assertIsNone(result["revisions"][0]["reuse"])
        rows.append(row(3,versions=[dict(vs[0],rank_reads=1)]))
        result = summarize("53",rows,steps,5)
        self.assertEqual(result["counts"]["reused"],1)
        self.assertEqual(result["revisions"][0]["reuse"],3)
