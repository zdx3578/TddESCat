"""Check original native operation traffic without a live solver."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts.v22_native_traffic import completed_sessions, verified_traffic
from scripts.v21_action_category import ACTION_OPERATIONS
from scripts.v22_capabilities import TRAFFIC_TASKS


class TrafficTests(TestCase):
    def setUp(self):
        self.p = Path(self.enterContext(TemporaryDirectory()))
        self.cmd = "c000000002"
        self.steps = [dict(command=self.cmd, action=(1, -1, -1))]
        self.log = (b"worker loaded\n"
                    b"action_cap_work session=14 operation=authority requests=4 sent=120 received=84 wall_ns=128\n"
                    b"action_cap_work session=14 operation=join_support requests=2 sent=70 received=60 wall_ns=33\n"
                    b"action_cap session=14 requests=6 sent=190 received=144 quotient_blocks=2 native_quotients=1 factors=0 hits=0\n")
        (self.p/"solver.log").write_bytes(self.log)
        for side, data in (("issued", dict(issue=4, command=[1, -1, -1])), ("closed", dict(sequence=5))):
            root = self.p/"learning"/"authority"/side
            root.mkdir(parents=True)
            (root/(self.cmd+".json")).write_text(json.dumps(dict(session=14, slot=self.cmd, **data)))

    def verify(self):
        return verified_traffic(self.p, self.steps, ACTION_OPERATIONS)

    def test_session_total_is_not_a_dispatch_count(self):
        self.assertTrue(TRAFFIC_TASKS.keys() <= set(ACTION_OPERATIONS))
        self.assertNotIn("authority", TRAFFIC_TASKS)
        got = self.verify()
        self.assertEqual(got["issued"], 1)
        self.assertEqual(got["sessions"][0]["calls"], 6)
        self.assertEqual(got["operations"]["join_support"], dict(requests=2, sent=70, received=60, wall_ns=33))
        self.assertEqual(got["uncovered"], 0)
        self.steps += self.steps
        self.assertRaises(ValueError, self.verify)

    def test_unrelated_session_and_missed_terminal_metrics(self):
        (self.p/"solver.log").write_bytes(self.log.replace(b"session=14", b"session=18"))
        got = self.verify()
        self.assertEqual(got["operations"], {})
        self.assertEqual((got["missing"], got["excluded"], got["uncovered"]), ([14], [18], 1))
        self.steps[0]["action"] = [4, -1, -1]
        self.assertRaises(ValueError, self.verify)

    def test_invalid_bytes_order_width_and_sequence(self):
        first = self.log.splitlines(keepends=True)[1]
        for raw in (self.log + first, first + self.log, self.log + self.log, first,
                    self.log.replace(b"sent=190", b"sent=191"), self.log.replace(b"requests=6", b"requests=7"),
                    self.log.replace(b"join_support", b"fabricated"), self.log.replace(b"wall_ns=33", b"wall_ns=-1")):
            with self.assertRaises(ValueError):
                completed_sessions(raw, ACTION_OPERATIONS)
        (self.p/"solver.log").write_bytes(self.log.replace(b"requests=4", b"requests=2").replace(
            b"requests=6", b"requests=4"))
        self.assertRaises(ValueError, self.verify)
