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
