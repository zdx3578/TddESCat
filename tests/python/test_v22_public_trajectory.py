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
