"""实收、检查、监控和信用必须分开。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from types import SimpleNamespace

from scripts.v22_public_trajectory import guard, growth_prefix, horizon, pool, windows, group_prefixes


def row(i, checks=True, health=True):
    return dict(step=i, command=f"c{i+2:09d}", event=f"e-{i}", payment=checks,
                monitor=health, boundary="continuous", segment=1, source="test",
                action=[1, -1, -1], menu={"1":dict(menu=1, selected=1, legal=1, reported=0)},
                mode="hold", guard=dict(status="no_plan"), endpoint="fulfilled",
                ordered="unknown", transitions=2, restored=1, sites={}, progress=[0, 0])


class Trajectory(TestCase):
    def test_interval_belongs_to_previous_command_and_costs_do_not_double_count(self):
        from scripts import v22_public_costs as costs
        import json

        data = [dict(row(i),before="b"+str(i)) for i in range(1,7)]
        ticks = []
        for i,stage in enumerate(["startup","issue","closed"]):
            key = data[0 if i==0 else 1]
            ticks.append(dict(command=key["command"],before=key["before"],stage=stage,sequence=i+1,
                              generation="log",monotonic_ns=100+i*12,previous_ns=12 if i else None,
                              calls=[],counters={"work":i},reuse={}))
        group = dict(scopes=1,requests=3,first=2,same=1,eligible=1,reused=1,compared=0,
                     declined=0,unlicensed=0,unbound=0,invalidations=0,executions=2,
                     largest=dict(scope=1,source=1,last_use=3,uses=2))
        ticks[1]["reuse"]["body"] = group
        ticks[2]["reuse"]["body"] = dict(group,requests=2,same=0,eligible=0,reused=0,largest=None)
        def stream():
            return b"".join(json.dumps(t).encode()+b"\n" for t in ticks)
        report = costs.profile(data,stream()+b"{")
        self.assertEqual(report["status"],"partial")
        self.assertTrue(report["partial_tail"])
        self.assertEqual(report["steps"][0]["stages_ns"],{"startup":12})
        self.assertEqual(report["steps"][1]["stages_ns"],{"issue":12})
        self.assertEqual(report["steps"][0]["work"],{"work":1})
        self.assertEqual(report["summary"]["interval_ns"],24)
        self.assertEqual(report["summary"]["coverage"]["no_interval"],4)
        self.assertEqual([w["last"] for w in report["windows"]],[5,6])
        self.assertIsNone(report["steps"][5]["total_ns"])
        self.assertEqual(costs.profile(data,None)["status"],"missing")
        combined = costs.pool([report])
        self.assertEqual(combined["coverage"]["actions"],6)
        self.assertEqual(combined["work"]["work"],3)
        self.assertEqual(combined["reuse"]["body"]["requests"],5)
        self.assertEqual(combined["reuse"]["body"]["executions"],4)
        self.assertNotIn("largest",combined["reuse"]["body"])
        group["largest"]["uses"]=9
        with self.assertRaises(ValueError):
            costs.profile(data,stream())
        group["largest"]["uses"]=2
        report["windows"][0]["interval_ns"] = 35
        with self.assertRaises(ValueError):
            costs.pool([report])
        for key,wrong in [("previous_ns",13),("before","foreign"),("sequence",4)]:
            prior=ticks[1][key]
            ticks[1][key]=wrong
            with self.assertRaises(ValueError):
                costs.profile(data,stream())
            ticks[1][key]=prior
        with self.assertRaises(ValueError):
            costs.profile([data[0],dict(data[0],step=2)],stream())

    def test_unissued_command_cost_cannot_disappear_or_enter_the_paid_window(self):
        import json
        from scripts import v22_public_costs as costs
        paid = dict(row(1),before="first")
        points = []
        for i,(name,stage) in enumerate(((paid["command"],"startup"),("pending","prepare"),("pending","failed"))):
            points.append(dict(generation="o",sequence=i+1,command=name,before="first",
                               stage=stage,monotonic_ns=10*i,previous_ns=10 if i else None,
                               calls=[],counters={},reuse={}))
        raw = b"".join(json.dumps(t).encode()+bytes([10]) for t in points)
        a = costs.profile([paid],raw)
        self.assertEqual(a["windows"][0]["interval_ns"],10)
        self.assertEqual(a["outside"],[dict(command="pending",stages_ns={"prepare":10})])
        self.assertEqual(costs.pool([a])["outside_stages_ns"],{"prepare":10})
        self.assertIsNone(costs.pool([costs.profile([paid],None)])["outside_stages_ns"])
        a["outside"][0]["command"] = paid["command"]
        with self.assertRaises(ValueError):
            costs.pool([a])

    def test_compile_and_allocation_are_subsets_and_unobserved_search_has_no_zero_price(self):
        from scripts import v22_public_costs as costs
        from scripts.v22_unified_search import STAGES
        stages = {s:dict(elapsed_ns=13,compile_ns=4,allocated=50) for s in STAGES}
        stages["direct"] = dict(elapsed_ns=3,compile_ns=1,allocated=2)
        n = len(stages)-1
        report = costs.search(dict(version=2,costs=stages),2)
        self.assertEqual((report["direct_ns"],report["direct_compile_ns"],report["direct_bytes"]), (3,1,2))
        self.assertEqual((report["added_ns"],report["added_compile_ns"],report["added_bytes"]),(13*n,4*n,50*n))
        self.assertIsNone(costs.search(None,None))
        self.assertIsNone(costs.search(dict(status="boundary",source="a"),2))
        with self.assertRaises(ValueError):
            costs.search(dict(version=2,costs=stages),1)
        stages["direct"]["elapsed_ns"] = -1
        with self.assertRaises(ValueError):
            costs.search(dict(version=2,costs=stages),2)

    def test_unobserved_growth_is_not_zero(self):
        ledger = SimpleNamespace(unified_search=False, rows=[row(1)])
        profile = growth_prefix(ledger,"x",Path("."))
        self.assertEqual((profile["status"],profile["result"]),("unavailable",None))
        ledger.unified_search = SimpleNamespace(version=2)
        with self.assertRaises(ValueError):
            growth_prefix(ledger,"x",Path("."))
        ledger.rows = []
        profile = growth_prefix(ledger,"x",Path("."))
        self.assertEqual((profile["status"],profile["result"]),("no_receipt",None))

    def test_prefix_witnesses_require_both_paid_uses(self):
        from tests.python.test_v22_growth_report import example
        rows = example()
        for r in rows:
            r["decision"] = "d"+r["event"]
            r["unified_search"] = dict(status="boundary", counts=dict(boundary=1))
        ledger = SimpleNamespace(unified_search=SimpleNamespace(version=2), rows=rows[:5])
        a = growth_prefix(ledger,"x",Path("."))
        ledger.rows = rows
        b = growth_prefix(ledger,"x",Path("."))
        self.assertEqual(a["result"]["growth"]["local_chains"],0)
        self.assertEqual(b["result"]["growth"]["local_chains"],1)
        self.assertEqual([x["last"] for x in b["result"]["windows"]],[5,6])
        self.assertEqual([s["event"] for s in b["evidence"]],[r["event"] for r in rows])
        self.assertEqual(b["result"]["search"],{"boundary":6})
        for field in ("after_prefix","unified_search","decision"):
            saved = rows[1].pop(field)
            with self.assertRaises(ValueError):
                growth_prefix(ledger,"x",Path("."))
            rows[1][field] = saved
        # 第六笔已实收但缺独立检查时，不能用它补齐前五笔的结果。
        record = dict(game="x",original=dict(selected=True,charged_actions=6),
                      horizon=horizon([row(i,i<6) for i in range(1,7)]),
                      prefix_growth=a,valuations=None)
        data = group_prefixes([dict(record,original=dict(selected=False,charged_actions=6)),record])
        self.assertEqual(data["coverage"],dict(selected=1,unselected=1,charged=6,receipts=6,checked=5))
        self.assertEqual(data["verified"]["counts"]["local_chains"],0)
        self.assertIsNone(group_prefixes([])["verified"])
        with self.assertRaises(ValueError):
            group_prefixes([record,record])
        with self.assertRaises(ValueError):
            group_prefixes([dict(record,prefix_growth=b)])

    def test_receipt_without_check_charged_and_tail_not_valued(self):
        rows = [row(i, i < 6, i != 2 and i != 6) for i in range(1,7)]
        state = horizon(rows)
        self.assertEqual((6,5,1), (state["receipts"],state["checks"],state["monitored_prefix"]))
        self.assertEqual([2,6],state["missing_monitor"])
        self.assertEqual([6],state["missing_check"])
        a,b = windows(rows)
        self.assertEqual((1,5,5,4),(a["first"],a["last"],a["checks"],a["monitored"]))
        self.assertEqual((6,6,0,True),(b["first"],b["last"],b["checks"],b["tail"]))
        self.assertEqual(1,b["physical"]["whole"]["issued"])

    def test_interior_hole_rejected(self):
        for rows in ([row(1,False),row(2)], [row(1),row(3)], [row(1),row(1)]):
            with self.assertRaises(ValueError):
                horizon(rows)

    def test_keep_unconfirmed_and_failed_attempts_outside_observed(self):
        missing = dict(attempt="initial",status="no_history",original=dict(charged_actions=1))
        cases = [(dict(game="x",failure=None,charged=1,attempts=[missing]),[]),
                 (dict(game="y",failure={"step":1},charged=9,attempts=[]),[])]
        with TemporaryDirectory() as folder:
            report = pool(Path(folder),cases)
        self.assertEqual("failed",report["status"])
        self.assertEqual(10,report["counts"]["reported_charged"])
        self.assertEqual(0,report["counts"]["receipts"])
        self.assertEqual(1,report["counts"]["no_history"])

    def test_source_token_reuse_and_lost_attempt(self):
        case = dict(game="x",failure=None,charged=0,attempts=[])
        with TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                pool(Path(folder),[(case,[("guid","same")]),(dict(case,game="y"),[("guid","same")])])
            with self.assertRaises(ValueError):
                pool(Path(folder),[(dict(case,charged=1),[])])

    def test_lost_then_restored_is_still_damage(self):
        paid = dict(served=True,offer=dict(kind="prepare",plan=dict(holds=[[0,0,2]])))
        result = guard(paid,"continuous",[[[5]],[[2]]])
        self.assertEqual(("violated",1,[1,0,0,2,5]),
                         (result["status"],result["restored"],result["first"]))
        self.assertEqual("boundary",guard(paid,"level_boundary",[[[5]]])["status"])

    def test_no_guard_is_not_success(self):
        for served,plan,status in ((False,{},"unserved"),(True,{},"unknown"),
                                   (True,dict(protected=[]),"empty"),
                                   (True,dict(protected=[[0,0,2]]),"held")):
            issue = dict(served=served,offer=dict(kind="continue",plan=plan))
            self.assertEqual(status,guard(issue,"continuous",[[[2]]])["status"])

    def test_duplicate_or_out_of_range(self):
        for xs in ([[0,0,2],[0,0,2]],[[-1,0,2]],[[0,1,2]],[[0,0,True]]):
            issue = dict(served=True,offer=dict(kind="continue",plan=dict(protected=xs)))
            with self.assertRaises(ValueError):
                guard(issue,"continuous",[[[2]]])
