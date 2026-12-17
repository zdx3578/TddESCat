"""Negative controls for the independent reader of native reviewer ledgers."""

import copy
from collections import Counter
import unittest

from scripts.v19_reflection_audit import (
    bind_terminal, capacity, check_windows, compare_review, investigation_version, reconcile, route_checks,
    sampling, service, window_summary,
)
from tddesc_tools.deep_review import coverage
from tddesc_tools.execution_pressure import investigations


class ReflectionAuditTests(unittest.TestCase):
    def setUp(self):
        self.cfg = dict(resident_workers=1,max_workers=2,review_seconds=30,max_gap_seconds=8,catchup_seconds=60)
        self.plan = dict(cpu=dict(arrival=.25,backlog=.15,rotation=.1),
                         worker_seconds=dict(arrival=.2,backlog=.3,rotation=.2),
                         measured_utilization=.5,demand_cores=1,target=1)

    def test_cpu_and_worker_time_constrain_capacity_separately(self):
        self.assertEqual(capacity(self.plan,1),1)
        self.plan["worker_seconds"]["rotation"] = .51
        with self.assertRaises(ValueError):
            capacity(self.plan,1)
        self.plan["target"] = 2
        self.assertEqual(capacity(self.plan,1),2)
        self.plan["cpu"]["rotation"] = -.1
        with self.assertRaises(ValueError):
            capacity(self.plan,1)

    def test_skips_and_requests_do_not_displace_measured_construction(self):
        counters = dict(settled_queue_scans_skipped=120,contradictory_guards_skipped=60,
                        joint_domains_without_witnesses=70,contrast_rows_indexed=4,
                        source_requests=95,source_executions=2)
        profile = dict(exclusive_ns={},work=counters.copy())
        legacy = investigations(profile,[],0,version=1)
        self.assertEqual(legacy[0]["source"],"settled_queue_scans_skipped")
        revised = investigations(profile,[],0)
        self.assertEqual({i["kind"]:i["source"] for i in revised},
                         dict(request="source_requests",construction="contrast_rows_indexed"))
        self.assertEqual(profile["work"],counters)
        self.assertTrue(all(i["saved_ns"] is None for i in revised))
        with self.assertRaises(ValueError):
            investigations(profile,[],0,version=True)

    def test_router_version_is_sealed_by_the_launched_source(self):
        rows = [dict(kind="start"),dict(kind="computation_window")]
        previous = b"def investigations(profile, settlements, review_cost_ns):"
        current = b"INVESTIGATIONS_VERSION = 2\n"
        self.assertEqual(investigation_version(previous,rows),1)
        with self.assertRaises(ValueError):
            investigation_version(current,rows)
        for row in rows:
            row["investigation_version"] = 2
        self.assertEqual(investigation_version(current,rows),2)
        with self.assertRaises(ValueError):
            investigation_version(previous,rows)
        rows[-1]["investigation_version"] = 1
        with self.assertRaises(ValueError):
            investigation_version(current,rows)

    def test_partial_tree_coverage_is_preserved_even_with_reliable_timing(self):
        seq = [dict(kind="start",elapsed=0,role="supervisor",max_gap_seconds=8),
               dict(kind="sample",elapsed=2,missing=["task_io_partial"],values=dict(rss=10)),
               dict(kind="end",elapsed=3,samples=1,alerts=0,peaks=dict(rss=10),
                    coverage=dict(status="observed",samples=1,errors=0,gaps=0,output_failure=None))]
        result = sampling(seq,8)
        self.assertTrue(result["reliable"])
        self.assertEqual(result["partial_samples"],dict(task_io_partial=1))
        seq[-1]["elapsed"] = 11
        self.assertFalse(sampling(seq,8)["reliable"])
        seq[-1]["samples"] = 0
        with self.assertRaises(ValueError):
            sampling(seq,8)

    def test_checker_cannot_self_certify_missing_or_duplicate_attempts(self):
        pulse = dict(kind="heartbeat",elapsed_seconds=4,workers=1,active=0,pending=0,capacity=self.plan,
                     sampler=dict(status="observed"))
        rows = [dict(kind="start",host_limit=2),dict(kind="worker_start",pid=5),dict(kind="ready",pid=5),
                dict(kind="checked",obligation="dispatch/e",pid=5,attempt=1,repeat=False,cpu=.1,elapsed=.2,
                     latency_seconds=.3,elapsed_seconds=2),pulse,
                dict(kind="end",elapsed_seconds=5,physical_attempts=1,service=dict(dispatch=[1,.1,.2]),
                     worker_failures=0,peak_workers=1,checker="observed",last_error=None,close_wait_seconds=.1)]
        clean = service(rows,self.cfg)
        self.assertTrue(clean["on_duty"])
        self.assertEqual(clean["rotation_checks"]["status"],"no_opportunity")
        with self.assertRaises(ValueError):
            service([r for r in rows if r["kind"]!="ready"],self.cfg)
        with self.assertRaises(ValueError):
            service(rows[:4]+rows[3:],self.cfg)
        rows[-1]["elapsed_seconds"] = 13
        self.assertFalse(service(rows,self.cfg)["on_duty"])

    def test_reinspection_preserves_old_result_and_rejects_unrelated_changes(self):
        old = dict(status="verified",check="a")
        found = dict(old,status="violated",obligation_conflict="isolated_seed")
        self.assertEqual(compare_review(old,found,previous_checker=True),"isolated_seed")
        self.assertEqual(old["status"],"verified")
        with self.assertRaises(ValueError):
            compare_review(old,found,previous_checker=False)
        with self.assertRaises(ValueError):
            compare_review(old,dict(found,check="b"),previous_checker=True)

    def test_pressure_reviews_only_first_expensive_walk_in_each_window(self):
        names = ["a","b","c"]
        evidence = {e:dict(step=i,examined=20,walk_ns=2*10**9,total_ns=3*10**9,manifest=e)
                    for e,i in zip(names,(4,5,6),strict=True)}
        rows = {"settlement/"+e:dict(decision_seconds=1,queries=2) for e in names}
        tasks = {}
        result = route_checks(names,evidence,rows,tasks)
        self.assertEqual([r["inspect_owners"] for r in result],[True,False,True])
        self.assertEqual(set(tasks),{"owners/a","owners/c"})

    def test_missing_settlement_and_tail_are_both_due(self):
        tasks = {"settlement/a":None,"window/1/1":None}
        end = dict(kind="end",elapsed_seconds=5,unique_outputs=0,pending=list(tasks),conflicts=[],
                   structural_checks=coverage(["inconclusive","inconclusive"]))
        _,_,counts,backlog,_ = reconcile([end],tasks,{},None,reader=False,previous_checker=True)
        self.assertEqual((counts["due"],counts["verified"],len(backlog["pending"])),(2,0,2))
        end["pending"].pop()
        with self.assertRaises(ValueError):
            reconcile([end],tasks,{},None,reader=False,previous_checker=True)
        with self.assertRaises(ValueError):
            check_windows([dict(windows=[])],["a"],{}, {},reader=False)

    def test_parallel_window_and_delayed_result_use_distinct_watermarks(self):
        events = ["event"]
        dispatch = dict(status="verified")
        window = dict(status="verified",record="original")
        verdict = dict(status="verified",reported_answers={"unknown":5})
        early = {"dispatch/event":dispatch, "window/1/1":window}
        final = {**early,"settlement/event":verdict}
        interim = window_summary(events,1,early,False)
        self.assertEqual(interim["pending"],["settlement/event"])
        rows = [dict(kind="checked",superseded=False,obligation=k,result=v) for k,v in final.items()]
        rows.insert(2,dict(interim,kind="window"))
        rows.append(dict(kind="end",windows=[window_summary(events,1,final,False)]))
        results = check_windows(rows,events,final,Counter(),reader=False)
        self.assertEqual(results[0]["world_answers"],{"unknown":5})
        rows[2]["pending"] = []
        with self.assertRaises(ValueError):
            check_windows(rows,events,final,Counter(),reader=False)

    def test_final_model_cannot_bypass_missing_prefix_or_mismatch_ledger(self):
        windows = [dict(start=1,end=5,record="a"),dict(start=6,end=6,record="b")]
        report = dict(through="head",implementation="build",config="cfg",ordinary=6,ledger_sha256="log",
                      checker="v",sampler_sha256="samples",sampling=dict(samples=1),service=dict(physical_replies=12))
        events = list("abcdef")
        residual = [dict(windows[0],due=15,verified=14,violated=0,inconclusive=1,status="inconclusive",
                         unresolved=[dict(event="e",reason="model_check_unavailable")],inconsistent=[]),
                    dict(windows[1],due=3,verified=3,violated=0,inconclusive=0,status="verified",
                         unresolved=[],inconsistent=[])]
        audit = dict(status="verified",sha256="log",checker_version="v",sample_check=dict(sha256="samples",samples=1),
                     physical_replies=12,summary_match=True,ledger_closed=True,independent_residuals=residual)
        terminal = dict(scope="verified_bounded_launch",through="head",provenance=dict(config_sha256="cfg"),
                        origin=dict(commit="build",status="verified_bounded_launch"),
                        terminal_diagnosis=dict(final_verdicts=6,introspection=audit))
        result = bind_terminal(terminal,report,copy.deepcopy(windows),events,{})
        self.assertEqual(result,dict(independent_model=4,indexed_readable=6,independent_checks=4))
        with self.assertRaises(ValueError):
            bind_terminal(terminal,dict(report,ledger_sha256="forged"),copy.deepcopy(windows),events,{})
        residual[0]["unresolved"][0]["reason"] = "level_boundary"
        with self.assertRaises(ValueError):
            bind_terminal(terminal,report,copy.deepcopy(windows),events,{})
        result = bind_terminal(terminal,report,copy.deepcopy(windows),events,{"e":5})
        self.assertEqual(result,dict(independent_model=6,indexed_readable=4,independent_checks=6))
        residual.pop()
        with self.assertRaises(ValueError):
            bind_terminal(terminal,report,copy.deepcopy(windows),events,{"e":5})


if __name__ == "__main__":
    unittest.main()
