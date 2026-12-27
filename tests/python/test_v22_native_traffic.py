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

    def test_mode_rows_are_a_conserved_partition_not_additional_calls(self):
        def mode(index):
            return (f"action_cap_authority session=14 mode={index} requests=1 sent=30 "
                    "received=21 wall_ns=32\n").encode()
        old = self.log
        records = b"".join(map(mode, range(1, 6)))
        totals = old.replace(b"requests=4 sent=120 received=84 wall_ns=128",
                             b"requests=5 sent=150 received=105 wall_ns=160").replace(
                             b"requests=6 sent=190 received=144", b"requests=7 sent=220 received=165")
        log = records+totals
        (self.p/"solver.log").write_bytes(log)
        actual = verified_traffic(self.p, self.steps, ACTION_OPERATIONS, require_modes=True)
        self.assertEqual(set(actual["authority_modes"]), set("12345"))
        self.assertEqual(actual["sessions"][0]["calls"], 7)
        self.assertEqual(sum(a["requests"] for a in actual["operations"].values()), 7)
        self.assertEqual(actual["operations"]["authority"]["requests"], 5)
        self.assertNotIn("authority_modes", completed_sessions(old, ACTION_OPERATIONS)[14])
        for altered in (old, records, totals, mode(1)+log, totals+records,
                        log.replace(mode(2), b""), log.replace(mode(2), mode(32)),
                        log.replace(b"session=14", b"session=15", 1), log.replace(b"wall_ns=32", b"wall_ns=33", 1),
                        log.replace(b"sent=30", b"sent=28", 1), log.replace(b"received=21", b"received=23", 1)):
            with self.assertRaises(ValueError):
                completed_sessions(altered, ACTION_OPERATIONS, require_modes=True)
        for key in range(1, 6):
            (self.p/"solver.log").write_bytes(log.replace(mode(key), mode(12)))
            with self.assertRaisesRegex(ValueError, "Missing native issue"):
                self.verify()
        # A restart may close a real action in a different session.
        other = dict(slot=self.cmd, issued=14, sequence=1, session=21)
        (self.p/"learning"/"authority"/"closed"/(self.cmd+".json")).write_text(json.dumps(other))
        self.assertEqual(self.verify()["authority_modes"]["4"]["requests"], 1)

    def test_registered_transaction_domains_are_bounded_by_the_server(self):
        import re
        from scripts.v22_capabilities import AUTHORITY_TASKS
        source = Path(__file__).resolve().parents[2]/"gap/ActionCognition/gap/Transactions.gi"
        widths = json.loads(re.search(r'BindGlobal\("ACTransactionWidths",(\[.*?\])\);', source.read_text())[1])
        self.assertEqual(list(AUTHORITY_TASKS), list(range(1, 1+len(widths))))
        self.assertIn(6, AUTHORITY_TASKS[6])
        self.assertNotIn(6, AUTHORITY_TASKS[4])
