"""An expensive checkpoint review must not starve the ordinary review clock."""
from collections import deque
from copy import deepcopy
from io import StringIO
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
import json

from scripts.v19_reflection_audit import service
from tddesc_tools.review_service import ReviewCadence, ReviewService


CFG = dict(max_workers=2, resident_workers=1, review_seconds=30, max_gap_seconds=8, catchup_seconds=60)


class ReviewCapacity(TestCase):
    def test_reserve_one_reviewer_for_receipts_and_rotation(self):
        review = ReviewService(Path("."), CFG, StringIO(), None)
        review.limit = 2
        walk = ("owners/a", dict(kind="owners"), False)
        later = ("owners/b", dict(kind="owners"), False)
        repeat = ("settlement/a", dict(kind="settlement"), True)
        review.queue = deque((walk,later,repeat))
        self.assertEqual(review.worker_target(1), 2)
        review.workers[1] = dict(active=review.next_check())
        self.assertEqual(review.next_check(), repeat)
        self.assertIsNone(review.next_check())
        self.assertEqual(list(review.queue), [later])
        review.workers[1]["active"] = None
        self.assertEqual(review.next_check(), later)
        review.workers[1]["active"] = later
        self.assertEqual(review.worker_target(1), 2)
        review.limit = 1
        self.assertEqual(review.worker_target(2), 1)
        review.workers[1]["active"] = None
        review.queue.append(walk)
        self.assertEqual(review.next_check(), walk)

    def test_ordinary_checks_do_not_hide_a_late_rotation(self):
        cadence = ReviewCadence()
        self.assertIsNone(cadence.measure(1.,CFG)["rotation_gap"])
        cadence.completed(3.,False)
        for i in range(7,42,7):
            self.assertTrue(cadence.measure(float(i),CFG)["timely"])
        cadence.completed(25.,False)
        self.assertFalse(cadence.measure(42.,CFG)["timely"])
        cadence.completed(49.63870543893427,True)
        self.assertEqual(cadence.measure(50.,CFG)["rotation_gap"],46.63870543893427)
        cadence.completed(51.,True)
        self.assertFalse(cadence.measure(52.,CFG)["timely"])

    def test_independent_review_rejects_hidden_delays_or_an_overbooked_worker(self):
        stream = StringIO()
        review = ReviewService(Path("."),CFG,stream,None)
        review.start = 0
        def emit(at, kind, **kw):
            with patch("tddesc_tools.review_service.monotonic", return_value=float(at)):
                review.log(kind, **kw)
        emit(0,"start",host_limit=2,review_cadence_version=1)
        emit(0,"worker_start",pid=1)
        emit(0,"ready",pid=1)
        emit(1,"checked",pid=1,repeat=False,attempt=1,obligation="dispatch/x",
             elapsed=.01,cpu=.01,latency_seconds=.1)
        for i in range(5,45,5):
            emit(i,"heartbeat",workers=1,active=1,busy_owners=0,pending=0,target=1,
                 sampler=dict(status="observed"),capacity=review.capacity(float(i)))
        emit(41,"end",service=dict(dispatch=[1,.01,.01]),physical_attempts=1,worker_failures=0,
             peak_workers=1,checker="observed",last_error=None,close_wait_seconds=.01)
        rows=list(map(json.loads,stream.getvalue().splitlines()))
        self.assertEqual(rows[-1]["checker"],"inconclusive")
        summary=service(rows, CFG)
        self.assertFalse(summary["on_duty"])
        self.assertEqual(summary["max_rotation_gap_seconds"], 40)
        for index, field, value, pattern in ((-1,"checker","observed","Late rotation"),
                                              (-2,"busy_owners",1,"displaced"),
                                              (-1,"cadence",{},"gap disappeared")):
            damaged=deepcopy(rows)
            damaged[index][field]=value
            with self.assertRaisesRegex(ValueError, pattern):
                service(damaged,CFG)
