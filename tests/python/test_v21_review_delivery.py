"""Evidence for late inputs, replacement windows and physical duplicate work."""

from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from time import monotonic
from types import SimpleNamespace
from unittest import TestCase

from scripts.v21_review_delivery import audit_delivery
from tddesc_tools.review_service import ReviewService


class Worker:
    def __init__(self, pid):
        self.pid = pid


class ReviewDelivery(TestCase):
    def setUp(self):
        self.buffer = StringIO()
        self.review = service = ReviewService(Path("."), dict(max_workers=2, max_gap_seconds=8, review_seconds=30), self.buffer, None)
        service.log("start", review_delivery_version=1)
        self.ref = "e-real-c01"
        service.actions = [self.ref]
        self.window = dict(kind="window", start=1, end=1, manifest="m1", events=service.actions)
        self.key = "window/1/1"
        service.phases = SimpleNamespace(
            commands={"c01": "c01"}, stages={"c01": {"fit": 2}},
            window=lambda commands: dict(exclusive_ns={"fit": 2}, work={}, missing_commands=[]))
        self.dispatch = "dispatch/"+self.ref
        self.settle = "settlement/"+self.ref
        service.submit(self.dispatch, dict(kind="dispatch", event=self.ref))
        service.submit(self.settle, dict(kind="settlement", event=self.ref, manifest="s"))
        service.submit(self.key, self.window)

    def start(self, key, *, repeat=False):
        service = self.review
        task = service.tasks[key]
        service.attempts += 1
        child = Worker(10+service.attempts)
        state = dict(active=(key, task, repeat), attempt=service.attempts, since=monotonic(), ready=True)
        service.workers[child] = state
        service.log("review_request", obligation=key, pid=child.pid, repeat=repeat, attempt=service.attempts,
                    generation=service.generation[key])
        return child

    def finish(self, child, result=None):
        if result is None:
            result = dict(status="verified")
        state = self.review.workers[child]
        self.review.result(child, dict(attempt=state["attempt"], cpu=0.1, elapsed=0.2, result=result))

    def rotate(self, key):
        self.assertEqual(self.review.rotation[0], key)
        self.review.rotation.rotate(-1)
        self.review.log("review_rotation", obligation=key, generation=self.review.generation[key])
        return self.start(key, repeat=True)

    def close(self):
        self.review.log("end", physical_attempts=self.review.attempts)
        return list(map(json.loads, self.buffer.getvalue().splitlines()))

    def late(self):
        self.finish(self.start(self.dispatch))
        self.finish(self.start(self.key))
        self.assertFalse(self.review.scheduled)
        self.assertEqual(self.review.deferred_windows, {self.settle: self.key})
        self.finish(self.start(self.settle))
        self.assertEqual(self.review.scheduled, {self.key})
        self.assertFalse(self.review.deferred_windows)
        self.finish(self.rotate(self.settle))
        return self.close()

    def followups(self, rows):
        rows[0].update(review_outcomes_version=1)
        return audit_delivery(rows, True, outcomes=True)

    def test_completed_duplicate_is_not_new_evidence(self):
        rows = self.late()
        report = self.followups(rows)
        self.assertEqual(report["advanced_rechecks"], 1)
        self.assertEqual(report["outcome_counts"], {"rechecked": 1})
        item, = report["followups"]
        self.assertEqual((item["manifest"], item["attempt"], item["disposition"]), ("m1", 4, "duplicate"))
        self.assertRaises(ValueError, audit_delivery, rows, True)
        next(x for x in rows if x["kind"] == "computation_window")["route_reason"] = "already_next"
        self.assertRaises(ValueError, self.followups, rows)

    def test_waiting_is_not_rechecked_and_unmoved_is_not_promoted(self):
        self.finish(self.start(self.settle))
        self.finish(self.start(self.dispatch))
        self.finish(self.start(self.key))
        rows = self.close()
        item, = self.followups(rows)["followups"]
        self.assertEqual((item["status"], item["reason"], item["attempt"]),
                         ("closed_before_rotation", "already_next", None))

    def test_unchanged_focus_not_promoted(self):
        self.finish(self.start(self.dispatch))
        self.finish(self.start(self.settle))
        self.finish(self.start(self.key))
        self.review.submit(self.key, dict(self.window, manifest="m2"))
        self.finish(self.start(self.key))
        report = self.followups(self.close())
        stale, newer = report["followups"]
        self.assertEqual(stale["status"], "window_superseded")
        self.assertEqual((newer["reason"], newer["status"]), ("unchanged_focus", "not_requested"))
        self.assertEqual(report["advanced_rechecks"], 0)

    def test_rotation_lost_without_worker_never_counts_as_execution(self):
        self.finish(self.start(self.dispatch))
        self.finish(self.start(self.key))
        self.finish(self.start(self.settle))
        self.review.log("review_rotation", obligation=self.settle, generation=self.review.generation[self.settle])
        report = self.followups(self.close())
        self.assertEqual(report["outcome_counts"], {"queued_without_completion": 1})
        self.assertEqual(report["advanced_rechecks"], 0)

    def test_worker_loss_has_to_retain_recheck_credit_until_real_completion(self):
        self.finish(self.start(self.dispatch))
        self.finish(self.start(self.key))
        self.finish(self.start(self.settle))
        child = self.rotate(self.settle)
        self.review.log("worker_gap", pid=child.pid, current=self.review.workers[child]["active"])
        self.finish(self.start(self.settle, repeat=True))
        rows = self.close()
        report = self.followups(rows)
        self.assertEqual(report["advanced_rechecks"], 1)
        self.assertEqual(report["followups"][0]["attempt"], 5)
        partial = [x for x in rows if x.get("attempt") != 5]
        partial[-1]["physical_attempts"] = 4
        summary = self.followups(partial)
        self.assertEqual(summary["advanced_rechecks"], 0)
        self.assertEqual(summary["followups"][0]["status"], "worker_gap")

    def test_delayed_effective_input_wakes_once(self):
        rows = self.late()
        report = audit_delivery(rows, True)
        self.assertEqual(next(r["pending"] for r in rows if r["kind"] == "window"), [self.settle])
        self.assertEqual(report["dispositions"], dict(effective=3, duplicate=1))
        self.assertEqual(report["readers"], {"window": 2, "computation_window": 1})
        self.assertEqual(len(report["triggered"]), 1)
        self.assertEqual(report["triggered"][0]["attempt"], 4)
        self.assertEqual(report["triggered"][0]["manifest"], "m1")
        self.assertTrue(report["triggered"][0]["moved_forward"])
        self.assertEqual(report["rotations"], 1)
        self.assertEqual(report["worker_cpu_seconds"]["duplicate"], 0.1)
        self.assertEqual(report["currently_unread"], [])
        self.assertTrue(report["diagnostic_only"])
        for attempt in report["timeline"]:
            self.assertLessEqual(attempt["requested"], attempt["completed"])
            self.assertLessEqual(attempt["completed"], attempt["effective"])
            self.assertLessEqual(attempt["effective"], attempt["first_read"])

    def test_stale_reply_costs_without_rights(self):
        stale = self.start(self.key)
        self.review.submit(self.key, dict(self.window, manifest="m2"))
        self.finish(stale)
        self.assertNotIn(self.key, self.review.results)
        self.finish(self.start(self.dispatch))
        self.finish(self.start(self.key))
        self.finish(self.start(self.settle))
        report = audit_delivery(self.close(), True)
        self.assertEqual(report["dispositions"], dict(effective=3, superseded=1))
        self.assertEqual(report["worker_occupied_seconds"]["superseded"], .2)
        self.assertEqual({t["attempt"] for t in report["timeline"]}, {2,3,4})
        self.assertEqual(report["first_reads"], 3)

    def test_replaced_pending_and_valid_unread(self):
        self.finish(self.start(self.key))
        self.assertEqual(len(self.review.deferred_windows), 2)
        self.review.submit(self.key, dict(self.window, manifest="m2"))
        self.assertFalse(self.review.deferred_windows)
        self.finish(self.start(self.dispatch))
        self.finish(self.start(self.settle))
        self.assertFalse(self.review.scheduled)
        report = audit_delivery(self.close(), True)
        self.assertEqual(report["unread"], [2,3])
        self.assertEqual(report["first_reads"], 1)
        self.assertFalse(report["triggered"])

    def test_missing_changed_and_replayed_links_are_rejected(self):
        rows = self.late()
        for kind, field, bad in (("review_request", "pid", 1234), ("review_request", "generation", 7),
                                 ("checked", "superseded", True), ("review_admission", "current", True),
                                 ("review_rotation", "obligation", self.dispatch),
                                 ("review_read", "inputs", []), ("review_read", "first", [2]),
                                 ("review_read", "reader", "game_control")):
            index = next(i for i,r in enumerate(rows) if r["kind"] == kind)
            altered = deepcopy(rows)
            altered[index][field] = bad
            with self.subTest(kind=kind, field=field):
                for trial in (altered, rows[:index]+rows[index+1:], rows[:index]+[rows[index]]+rows[index:]):
                    with self.assertRaises(ValueError):
                        audit_delivery(trial, True)
        with self.assertRaises(ValueError):
            audit_delivery(rows, False)
        self.assertIsNone(audit_delivery([dict(kind="start")], False))
