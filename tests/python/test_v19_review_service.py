"""Native process and offline evidence checks. No environment dispatch."""

from contextlib import redirect_stderr
import io
import json
import os
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from tests.python import test_v14_public_evidence as evidence
from tddesc_tools.deep_review import coverage, inspect, residual_coverage, review_ledger
from tddesc_tools.resource_watch import ResourceWatch, checkpoint_reviews, execution_tail, watch_resources
from tddesc_tools.review_service import continuous_prefix, review_service, settings, target_capacity
from scripts.v21_review_delivery import audit_delivery

CONFIG = dict(resident_workers=1, max_workers=1, review_seconds=1, max_gap_seconds=3, catchup_seconds=6)


class ReviewTests(unittest.TestCase):
    def test_configs_capacity_and_no_opportunity(self):
        self.assertIsNone(settings({}))
        for invalid in (None, True, 0, -1, 1.0):
            with self.assertRaises(ValueError):
                settings(dict(introspection=dict(CONFIG, resident_workers=invalid)))
        with self.assertRaises(ValueError):
            settings(dict(introspection=dict(CONFIG, max_workers=1, resident_workers=2)))
        with self.assertRaises(ValueError):
            settings(dict(introspection=dict(CONFIG, extra=True)))
        cfg = settings(dict(introspection=CONFIG))
        capacity = target_capacity(cfg, {"event": 3}, {"event": 6}, {"event": (.5, 1)}, .5)
        self.assertEqual(capacity["target"], 5)
        self.assertGreater(capacity["cpu"]["rotation"], 0)
        unknown = target_capacity(cfg, {"event": 4}, {}, {})
        self.assertIsNone(unknown["demand_cores"])
        self.assertEqual(unknown["target"], cfg["resident_workers"])
        self.assertEqual(unknown["unmeasured"], ["event"])
        self.assertIsNone(coverage([])["decidable"])
        self.assertEqual(continuous_prefix("abcd", {"a", "c", "d"}), 1)
        self.assertEqual(continuous_prefix("abcd", set("abcd")), 4)

    def test_unresolved_and_contradiction_coexist(self):
        raw = dict(unresolved_residuals=[dict(event="e", reason="level_boundary"),
                                          dict(event="e", reason="model_check_unavailable")],
                   eligible_residuals=2, detected_residuals=1, missed_residuals=[["e", "q"]],
                   false_residual_reports=[], duplicate_residual_reports=[])
        result = residual_coverage(["e"], raw)
        self.assertEqual((result["due"],result["verified"],result["violated"],result["inconclusive"]), (3,0,1,2))
        self.assertEqual(result["status"], "violated")
        with self.assertRaises(ValueError):
            residual_coverage(["other"], raw)

    def test_sampler_records_failure_recovers_and_keeps_gap(self):
        with TemporaryDirectory() as temp, (Path(temp)/"watch").open("w+") as output:
            sampler = ResourceWatch(os.getpid(), output, interval=.01, public=None)
            def fail_then_return():
                if not sampler.errors:
                    raise ValueError("missing input")
                sampler.stop.set()
                sampler.last_success -= 1
                ResourceWatch.sample(sampler)
            with (patch.object(sampler,"sample",side_effect=fail_then_return), redirect_stderr(io.StringIO()),
                  patch("tddesc_tools.resource_watch.gpu_metrics",return_value={})):
                sampler.run()
            self.assertEqual((sampler.errors,sampler.gaps,sampler.samples), (1,1,1))
            self.assertEqual(sampler.health()["status"], "inconclusive")
            output.seek(0)
            rows = [json.loads(line) for line in output]
            self.assertEqual(rows[0]["unavailable"], ["sampler"])

    def test_execution_partial_line_and_checkpoint_routing(self):
        with TemporaryDirectory() as temp:
            p = Path(temp)
            (p/"learning").mkdir()
            row = dict(generation="abc",command="cmd",before="prev",sequence=3,stage="read",monotonic_ns=92)
            (p/"learning/execution.jsonl").write_text(json.dumps(row)+"\n"+'{"partial"')
            self.assertEqual(execution_tail(p), row)
            self.assertIn("inspect_walk_exceeding_decision", checkpoint_reviews(2,1,4_000_000_000,3_000_000_000,2))
            self.assertEqual(checkpoint_reviews(2,1,None,None,1), [])

    def test_dispatch_and_proof_cannot_be_swapped(self):
        example = evidence.VerifiedLedgerTests()
        example.setUp()
        self.addCleanup(example.doCleanups)
        job = dict(kind="settlement",event=example.after["event_id"],
                   manifest=json.loads((example.public/"learning/cognitive-current.json").read_bytes())["manifest"])
        self.assertEqual(inspect(example.public,job)["status"], "verified")
        example.write(example.check, {"event_ref": "other"})
        self.assertEqual(inspect(example.public,job)["status"], "violated")
        (example.public/example.check).unlink()
        self.assertEqual(inspect(example.public,job)["status"], "inconclusive")
        self.assertEqual(inspect(example.public,dict(kind="dispatch",event=example.after["event_id"],
                                                         previous=None))["status"], "violated")

    def test_native_restart_periodic_recheck_and_missing_tail(self):
        example = evidence.VerifiedLedgerTests()
        example.setUp()
        self.addCleanup(example.doCleanups)
        previous = json.loads((example.public/"blobs"/example.closed["dispatch"]).read_bytes())
        example.closed["dispatch"] = example.blob(dict(previous, cognitive_progress=dict(closed=[])))
        example.publish_verdict()
        state = dict(introspection=CONFIG, solver_source_sha256="build", implementation_commit="commit",
                     config_sha256="config", introspection_log="introspection-recheck.jsonl")
        with (TemporaryDirectory() as tmp, patch("tddesc_tools.resource_watch.gpu_metrics", return_value={}),
              redirect_stderr(io.StringIO())):
            root = Path(tmp)
            public = copytree(example.public, root/"public")
            with watch_resources(root/"grade", os.getpid(), "test", interval=.2) as sampler:
                with review_service(public, CONFIG, sampler, state) as review:
                    deadline = monotonic()+10
                    while not review.workers and monotonic()<deadline:
                        sleep(.03)
                    child = next(iter(review.workers))
                    child.kill()
                    while (len(review.results) < 3 or not review.worker_failures
                           or review.attempts < 4) and monotonic()<deadline:
                        sleep(.05)
            rows = [json.loads(line) for line in (root/"grade"/state["introspection_log"]).read_text().splitlines()]
            self.assertGreaterEqual(sum(r["kind"]=="worker_start" for r in rows), 2)
            self.assertTrue(any(r["kind"]=="checked" and r["repeat"] for r in rows))
            delivery = audit_delivery(rows, True, outcomes=True, followups=True, public=public)
            self.assertEqual(delivery['advanced_rechecks'], 0)
            self.assertFalse(delivery['followups'])
            self.assertEqual(delivery["attempts"], review.attempts)
            self.assertGreaterEqual(delivery["dispositions"]["duplicate"], 1)
            self.assertEqual(review.workers, {})
            self.assertEqual(review.summary["pending"], ["window/1/1"])
            self.assertEqual(review.summary["checker"], "inconclusive")
            self.assertEqual(review.summary["structural_checks"]["verified"], 3)

    def test_independent_ledger_missing_duplicate_and_conflict(self):
        report = dict(supervision=dict(config_sha256="a",solver_source_sha256="b",implementation_commit="c",
                                        introspection=CONFIG), confirmed_resets=[dict(event="r",response="x",command="q")],
                      windows=[],confirmed_ordinary=0, audited_head=dict(manifest="m"))
        start = dict(kind="start",version=1,config="a",build="b",implementation="c",settings=CONFIG,
                     checker="frozen",sampler="monitor")
        ready = dict(kind="ready",pid=12)
        due = dict(kind="due",obligation="dispatch/r",source=dict(event="r"))
        row = dict(kind="checked",obligation="dispatch/r",attempt=1,pid=12,repeat=False,superseded=False,
                   result=dict(status="verified",response="x",command="q"))
        end = dict(kind="end",manifest="m",ordinary=0,unique_outputs=1,physical_attempts=1,checker="observed")
        def check(*receipts):
            return review_ledger(iter([start,ready,due,*receipts,end]), report)
        self.assertEqual(check(row)["status"], "verified")
        self.assertEqual(check()["missing"], ["dispatch/r"])
        self.assertEqual(check(row,row)["duplicates"], ["dispatch/r"])
        self.assertEqual(check(dict(row,result=dict(row["result"], response="unrelated")))["status"], "violated")
