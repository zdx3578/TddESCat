from copy import deepcopy
import io
import unittest
from unittest.mock import patch

from scripts import v22_revision_study as study
from tests.bench.v22_terminal_archive import collect_one, encode, exchange, requests, save_terminal, unpack


def group(n, cmd):
    action, x, y = cmd
    data = dict(x=x, y=y) if action == 6 else {}
    return [dict(kind="dispatch" if action else "reset", number=n, value=dict(action=cmd)),
            dict(kind="receipt", number=n, value=dict(action_input=dict(id=action, data=data))),
            dict(kind="settlement", number=n, value={})]


class Archive(unittest.TestCase):
    def setUp(self):
        self.sample = [*group(0, [0, -1, -1]), *group(1, [6, 4, 7]), dict(kind="window"),
                       *group(1, [0, -1, -1]), *group(2, [7, -1, -1])]

    def test_boundary_advances_one_event_only(self):
        rows = list(unpack(iter(self.sample), 2))
        self.assertEqual([r["action"] for r in rows], [[0, -1, -1], [6, 4, 7], [0, -1, -1], [7, -1, -1]])
        self.assertTrue(all(set(row) == {"action", "response"} for row in rows))

    def test_truncation_wrong_horizon_and_misnumbered_reset(self):
        for source, n in [(self.sample[3:], 2), (self.sample[:-1], 2), (self.sample, 3),
                          (self.sample, 1), (self.sample, True), (self.sample[1:], 2)]:
            with self.assertRaises(ValueError):
                list(unpack(iter(source), n))
        for index in (3, 4, 5, 7, 8, 9):
            source = deepcopy(self.sample)
            source[index]["number"] = 2
            with self.assertRaises(ValueError):
                list(unpack(iter(source), 2))

    def test_coordinate_must_match_and_be_well_typed(self):
        for x in (7, True, 64):
            rows = deepcopy(self.sample)
            rows[4]["value"]["action_input"]["data"]["x"] = x
            if x != 7:
                rows[3]["value"]["action"][1] = x
            with self.assertRaises(ValueError):
                list(unpack(rows, 2))

    def test_registered_population_keeps_original_horizon(self):
        stream, trace = iter([]), io.StringIO()
        with patch.object(study, "archive", return_value=stream) as capture, \
                patch.object(study, "replay_stream", return_value="done") as run:
            self.assertEqual(study.replay_game("g", "source", None, trace, version=8), "done")
            capture.assert_called_once_with("g", "source")
            run.assert_called_once_with("g", "source", None, trace, stream, 50, version=8)
        with self.assertRaisesRegex(ValueError, "open proof or incomplete archive"):
            study.replay_stream("g", "source", lambda _: {"verified": True}, trace, [], 300, version=8)


class Transcript(unittest.TestCase):
    def test_signed_order_and_reply_separation(self):
        viewed = []
        class Observation(dict):
            def __getitem__(self, key):
                if key == "response":
                    viewed.append(True)
                return super().__getitem__(key)

        stream = requests("source", [Observation(action=[1, -1, -1], response=dict(frame=["later"], game_id="g"))])
        sent = next(stream)
        self.assertEqual(viewed, [])
        self.assertEqual(sent, dict(op="issue", command=[1, -1, -1], sequence=0))
        close, end = list(stream)
        self.assertEqual(close["visible"], dict(frame=["later"]))
        self.assertEqual(close["event"], close["group"])
        wire, native = io.BytesIO(), io.BytesIO()
        replies = [dict(plan=17), dict(receipt=19), dict(verified=True)]
        sequence = [sent, close, end]
        totals = collect_one(native, io.BytesIO(b"".join(map(encode, replies))), sequence, wire)
        self.assertEqual(totals["requests"], 3)
        self.assertEqual(native.getvalue(), b"".join(map(encode, sequence)))
        wire.seek(0)
        self.assertEqual([exchange(wire, item) for item in sequence], replies)
        with self.assertRaises(ValueError):
            exchange(wire, end)
        for other in (close, dict(sent, sequence=1), dict(sent, command=[2, -1, -1])):
            wire.seek(0)
            with self.assertRaises(ValueError):
                exchange(wire, other)
        for response in (b"", b'{"verified":true}', b'{"verified":false}\n'):
            with self.assertRaises(ValueError):
                collect_one(io.BytesIO(), io.BytesIO(response), [end], io.BytesIO())

    def test_raw_messages_are_immutable_and_only_terminal_consumers_are_exported(self):
        keep = dict(purpose="terminal", method="m")
        items = [keep, dict(purpose="reuse", method="x"), dict(purpose="terminal", method=None)]
        plan = dict(calls=items, before="e", command=[1, -1, -1], sequence=3, seal="s", private="omit")
        paid = dict(uses=items, repairs=items, event="p", seal="s")
        row = dict(event="p", issue=dict(plan=plan), closed=dict(receipt=paid, boundary="continuous"),
                   checked=dict(role_terminal=1))
        original = deepcopy(row)
        extracted = save_terminal(row)
        self.assertEqual(row, original)
        self.assertNotIn("private", extracted["issue"]["plan"])
        self.assertEqual(extracted["issue"]["plan"]["calls"], [keep])
        self.assertEqual(extracted["closed"]["receipt"]["uses"], [keep])
        self.assertEqual(extracted["closed"]["receipt"]["repairs"], [keep])
        self.assertEqual(extracted["checked"], dict(role_terminal=1, regressed=0, improved=0))


class NativeComparison(unittest.TestCase):
    @staticmethod
    def wire(seq, measure=1, nested=5, count=7, status=True, visits=2):
        from hashlib import sha256
        from tests.bench.v22_revision_compare import METERS
        log = io.BytesIO()
        for q in seq:
            op = q["op"]
            body = {k: measure for k in METERS[op]}
            if op == "issue":
                probe = dict(scheme="cata", visits=visits, ns=measure, bytes=measure)
                body["schedules"] = [dict(schedules=[probe])]
            if op == "close":
                body = dict(paid=dict(body, requests=count), receipt=dict(cost_ns=nested, valid=status))
            if op == "end":
                body["verified"] = status
            log.write(encode([sha256(encode(q)).hexdigest(), body]))
        log.seek(0)
        return log

    def test_only_driver_cost_is_exempt_even_in_a_partial_window(self):
        from tests.bench.v22_revision_compare import compare
        seq = [dict(op=op) for _ in range(6) for op in ("issue", "close")]
        row = compare([self.wire(seq), self.wire(seq, measure=2)], seq, 6)
        self.assertEqual([w["through"] for w in row["windows"]], [5, 6])
        self.assertEqual(row["scope"], "prefix_only")
        self.assertEqual(row["costs"][1]["settle_ns"], 12)
        self.assertEqual(row["costs"][1]["probe_cata_ns"], 12)
        self.assertNotEqual(*row["measurements"])
        for override in (dict(nested=6), dict(count=1), dict(status=1), dict(measure=True),
                         dict(measure=-1), dict(visits=3)):
            with self.assertRaises(ValueError):
                compare([self.wire(seq), self.wire(seq, **override)], seq, 6)
        with self.assertRaises(ValueError):
            compare([self.wire(seq), self.wire(seq)], seq, 7)

    def test_complete_comparison_requires_verified_end_and_no_tail(self):
        from tests.bench.v22_revision_compare import compare
        seq = [dict(op="issue"), dict(op="close"), dict(op="end")]
        with patch("tests.bench.v22_terminal_archive.HORIZON", 1):
            row = compare([self.wire(seq), self.wire(seq, measure=0)], seq)
            self.assertEqual(row["scope"], "native_messages")
            for variant in (seq[:-1], seq+[dict(op="issue")]):
                with self.assertRaises(ValueError):
                    compare([self.wire(seq), self.wire(variant)], seq)

    def test_diagnostic_reports_every_crossed_count_and_still_rejects_other_changes(self):
        from tests.bench.v22_revision_compare import compare
        seq = [dict(op=op) for _ in range(3) for op in ("issue", "close")]
        left, right = self.wire(seq), self.wire(seq, count=5, measure=2)
        row = compare([left, right], seq, 3, explain_traffic=True)
        self.assertEqual(row["scope"], "traffic_diagnostic")
        self.assertFalse(row["same_counts"] or row["complete"])
        self.assertNotIn("semantic", row)
        self.assertEqual(row["changed_requests"], [dict(step=k, requests=[7, 5]) for k in (1, 2, 3)])
        self.assertEqual([x["requests"] for x in row["windows"][0]["costs"]], [21, 15])
        for override in (dict(nested=6), dict(count=True), dict(count=-1), dict(status=1), dict(visits=3)):
            with self.assertRaises(ValueError):
                compare([self.wire(seq), self.wire(seq, **override)], seq, 3, explain_traffic=True)

    def test_fixed_kernel_history_across_parallelism(self):
        from tests.bench.v22_terminal_archive import kernel_sessions
        from tests.bench.v22_revision_compare import predecessors
        captures = {g: g.upper() for g in "fabcd"}
        plan = kernel_sessions(captures, 2)
        self.assertEqual(plan, kernel_sessions(captures, 1, 2))
        self.assertNotEqual(plan, kernel_sessions(captures, 1))
        for jobs, sessions in ((0, 2), (2, 1), (1, False), (1, 6), (True, 2)):
            with self.assertRaisesRegex(ValueError, "kernel grouping"):
                kernel_sessions(captures, jobs, sessions)
        reg = dict(scope="long_native_stream", captures=captures, jobs=1, sessions=2,
                   schedule=[[list(v) for v in row] for row in plan])
        self.assertEqual(predecessors(reg, "f", captures), ["a", "c"])
        legacy = dict(reg, jobs=2)
        del legacy["sessions"]
        self.assertEqual(predecessors(legacy, "f", captures), ["a", "c"])
        reg["schedule"][0].reverse()
        with self.assertRaisesRegex(ValueError, "cache context"):
            predecessors(reg, "f", captures)

    def test_context_binds_the_registered_stream_and_its_history(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from scripts.v21_capture_identity import file_digest
        from scripts.v21_collect import save
        from tests.bench.v22_revision_compare import registered_context
        captures = dict(a="one", b="two")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            reg = root/"registration.json"
            p = root/"b.jsonl.gz"
            p.write_bytes(b"wire")
            save(reg, dict(scope="long_native_stream", parent="revision", jobs=1, captures=captures,
                           schedule=[[["a", "one"], ["b", "two"]]]))
            save(root/"b.json", dict(source="two", registration=file_digest(reg), wire=file_digest(p)))
            self.assertEqual(registered_context(p, "b", captures)["predecessors"], ["a"])
            p.write_bytes(b"other")
            with self.assertRaisesRegex(ValueError, "wrong original"):
                registered_context(p, "b", captures)
            p.write_bytes(b"wire")
            reg.write_bytes(reg.read_bytes()+b" ")
            with self.assertRaisesRegex(ValueError, "wrong original"):
                registered_context(p, "b", captures)
