"""Paid observer timing excludes resets, last unflushed anchors and incomplete rounds."""
from hashlib import sha256
from io import BytesIO
import json
import unittest

from tests.bench.v22_prefix_costs import arbitration, intervals


def line(**values):
    return json.dumps(values).encode() + b"\n"


def stream(actions):
    journal = links = b""
    for step, action in enumerate(actions, start=1):
        for kind, delay in (("issue", 30), ("receipt", 70)):
            journal += line(kind=kind, step=step, record=dict(command=[action]))
            if kind == "receipt" and step % 5 == 0:
                journal += line(kind="review", step=step)
            links += line(kind=kind, step=step, command=str(step), time_ns=step*100+delay,
                          elapsed_ns=10, transcript=sha256(journal).hexdigest())
    return links, journal


class CostTests(unittest.TestCase):
    def test_windows_do_not_double_count_observer_execution(self):
        anchors, journal = stream([1, 2, 7, 5, 6])
        windows = []
        counts, samples, _, digest = intervals(BytesIO(anchors), BytesIO(journal), 5, windows)
        self.assertEqual(counts["receipts"], 5)
        self.assertEqual(samples, [100, 100])
        self.assertEqual(windows, [(170, 220), (470, 520)])
        self.assertEqual(counts["pre_issue"], 100)
        self.assertEqual(counts["dispatch_gap"], 60)
        self.assertEqual(digest, sha256(journal).hexdigest())

    def test_unverified_tail_never_pays_and_interior_corruption_fails(self):
        anchors, journal = stream([1, 2, 3])
        counts, samples, end, _ = intervals(BytesIO(anchors), BytesIO(journal[:-11]), 3)
        self.assertEqual((counts["unverified_tail"], counts["unobserved"], end, samples), (1, 1, 270, [100]))
        with self.assertRaises(ValueError):
            intervals(BytesIO(anchors), BytesIO(journal.replace(b"[1]", b"[4]")), 3)

    def test_only_intersections_count_and_unfinished_arbitration_is_excluded(self):
        log = line(stage="first", generation=1, monotonic_ns=100, previous_ns=None)
        log += line(stage="middle", generation=1, monotonic_ns=200, previous_ns=100)
        log += line(stage="last", generation=1, monotonic_ns=510, previous_ns=310,
                    arbitration=dict(complete=False))
        log += line(stage="later", generation=1, monotonic_ns=560, previous_ns=50)
        r = arbitration(BytesIO(log), 550, [(170, 220), (470, 520)])
        self.assertEqual(r["pre_issue_stages"], {"first": 30, "middle": 60})
        self.assertEqual(r["count"], 0)
