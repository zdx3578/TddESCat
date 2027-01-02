"""Signed public transport tests. No environment internals or action control."""
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v22_prospective import audit, continuous, decision, serve
from tests.python.test_v22_meta_kernel import factor


class Gate:
    factor = staticmethod(factor)

    def report(self):
        return dict(test=True)


class ProspectTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.public = Path(temp.name)
        self.folder = self.public/"method-observer"
        for name in ("decisions", "commands", "events", "blobs", "predictions"):
            (self.public/name).mkdir()
        self.data = dict(game_id="sample", guid="one", levels_completed=0,
                         frame=[[[0]*64 for _ in range(64)]], state="NOT_FINISHED",
                         available_actions=[2, 6, 7])
        self.ref = None
        self.initial = self.confirm(2, dict(id=0))

    def confirm(self, seq, action):
        code = f"c{seq:09d}"
        ref = "e-0123456789abcdef-"+code
        info = dict(id=action["id"], data={k: v for k, v in action.items() if k != "id"})
        raw = json.dumps(dict(self.data, action_input=info)).encode()
        blob = sha256(raw).hexdigest()
        (self.public/"blobs"/blob).write_bytes(raw)
        command = self.public/"commands"/(code+".json")
        request = None
        if action["id"]:
            payload = json.loads(command.read_bytes())
            request = payload["request_sha256"]
            command.write_text(json.dumps(dict(payload, completion="confirmed", response_blob=blob,
                                               event_id=ref)))
        event = dict(event_id=ref, action=action, request_sha256=request, response_blob=blob,
                     completion="confirmed", command_ref=code, sequence=seq, before_ref=self.ref)
        if action["id"]:
            event["dispatch"] = payload["dispatch"]
        (self.public/"events"/(ref+".json")).write_text(json.dumps(event))
        self.ref = ref
        return ref

    def prepare(self, seq, action):
        code = f"c{seq:09d}"
        raw = json.dumps(dict(command_id=code, action=action, before_ref=self.ref, adjacent_effect=True))
        (self.public/"decisions"/(code+".json")).write_text(raw)
        body = dict(game_id="sample", guid="one")
        body.update({k: v for k, v in action.items() if k != "id"})
        text = json.dumps(body)
        (self.public/"predictions"/(code+".json")).write_text("{}")
        prior = json.loads((self.public/"events"/(self.ref+".json")).read_bytes())
        payload = dict(sequence=seq, command_id=code, kind="action", before_ref=self.ref,
                       prediction_ref=code,
                       request_sha256=sha256(text.encode()).hexdigest(), completion="prepared",
                       request_body=text, path="/api/cmd/ACTION"+str(action["id"]),
                       dispatch=dict(decision_sha256=sha256(raw.encode()).hexdigest(),
                                     format="public-action-dispatch/v1", before_response=prior["response_blob"],
                                     prediction_sha256=sha256(b"{}").hexdigest()))
        (self.public/"commands"/(code+".json")).write_text(json.dumps(payload))
        return code

    def messages(self):
        for seq, action in enumerate((dict(id=6, x=31, y=60), dict(id=7), dict(id=2),
                                      dict(id=0), dict(id=2), dict(id=2)), 3):
            if action["id"]:
                code = self.prepare(seq, action)
                yield "issue "+code
                line = json.loads((self.folder/"ledger.jsonl").read_bytes().splitlines()[-1])
                self.assertEqual(line["kind"], "issue")
                self.assertNotIn("outcome", line["record"])
                if action["id"] == 6:
                    self.assertEqual(line["record"]["command"], [6, 31, 60])
            self.data["frame"][-1][0][0] = seq % 2
            yield "confirm "+self.confirm(seq, action)
            anchor = json.loads((self.folder/"bindings.jsonl").read_bytes().splitlines()[-1])
            self.assertEqual(sha256((self.folder/"ledger.jsonl").read_bytes()).hexdigest(),
                             anchor["transcript"])
        yield "end"

    def test_play_and_different_audit_have_same_seals_and_tail(self):
        outgoing = StringIO()
        serve(self.public, self.initial, Gate(), self.messages(), outgoing)
        self.assertEqual(outgoing.getvalue().splitlines(), ["ready"]+["recorded"]*11+["closed"])
        report = audit(self.public, Gate())
        self.assertEqual(report["counts"]["commands"], 5)
        self.assertEqual(report["counts"]["aligned"], 4)
        self.assertEqual(report["segments"], 3)
        self.assertEqual(report["method_policy"],
                         dict(incremental="witness", compile_reads=True, choice="consensus"))
        rows = [json.loads(line) for line in (self.folder/"ledger.jsonl").read_bytes().splitlines()]
        self.assertEqual(sum("consensus" in r["record"] for r in rows if r["kind"] == "issue"), 4)
        self.assertEqual(sum("consensus" in r["record"] for r in rows if r["kind"] == "receipt"), 4)
        self.assertFalse(report["authority"])
        self.assertFalse(report["prospective"])
        self.assertFalse(report["tail"])
        source = self.folder/"report.json"
        original = source.read_bytes()
        altered = json.loads(original)
        altered.pop("method_policy")
        source.write_text(json.dumps(altered))
        with self.assertRaisesRegex(ValueError, "original implementation"):
            audit(self.public, Gate())
        source.write_bytes(original)
        anchors = self.folder/"bindings.jsonl"
        prior = anchors.read_bytes()
        anchors.write_bytes(prior.replace(b'"step":1', b'"step":2', 1))
        with self.assertRaises(ValueError):
            audit(self.public, Gate())
        anchors.write_bytes(prior)
        with (self.folder/"ledger.jsonl").open("ab") as stream:
            stream.write(b"tamper")
        with self.assertRaises(ValueError):
            audit(self.public, Gate())

    def test_unissued_or_modified_request_cannot_become_an_early_commitment(self):
        a = dict(id=6, x=10, y=22)
        code = self.prepare(3, a)
        with self.assertRaises(ValueError):
            decision(self.public, code, self.data, "different", prepared=True)
        command = self.public/"commands"/(code+".json")
        body = json.loads(command.read_bytes())
        body["request_body"] = json.dumps(dict(game_id="sample", guid="one", x=22, y=10))
        body["request_sha256"] = sha256(body["request_body"].encode()).hexdigest()
        command.write_text(json.dumps(body))
        with self.assertRaises(ValueError):
            decision(self.public, code, self.data, self.initial, prepared=True)
        self.prepare(3, a)
        self.confirm(3, a)
        with self.assertRaises(ValueError):
            decision(self.public, code, self.data, self.initial, prepared=True)

    def test_changed_prediction_or_native_report_invalidates_replay(self):
        serve(self.public, self.initial, Gate(), self.messages(), StringIO())
        path = self.public/"predictions"/"c000000003.json"
        path.write_text("[]")
        with self.assertRaisesRegex(ValueError, "altered decision"):
            audit(self.public, Gate())
        path.write_text("{}")
        report = self.folder/"report.json"
        data = json.loads(report.read_bytes())
        data["native"]["test"] = False
        report.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "method report"):
            audit(self.public, Gate())

    def test_explicit_abort_preserves_issue_without_manufacturing_a_report(self):
        outgoing = StringIO()
        code = self.prepare(3, dict(id=2))
        self.assertFalse(serve(self.public, self.initial, Gate(), ["issue "+code, "abort"], outgoing))
        self.assertEqual(outgoing.getvalue().splitlines(), ["ready", "recorded"])
        self.assertFalse((self.folder/"report.json").exists())
        rows = (self.folder/"bindings.jsonl").read_bytes().splitlines()
        self.assertEqual([json.loads(line)["kind"] for line in rows], ["reset", "issue"])
        with self.assertRaises(FileNotFoundError):
            audit(self.public, Gate())

    def test_missing_end_is_still_a_truncated_stream(self):
        with self.assertRaisesRegex(ValueError, "truncated observer stream"):
            serve(self.public, self.initial, Gate(), [], StringIO())
        self.assertFalse((self.folder/"report.json").exists())

    def test_isolation_and_unpaid_end(self):
        event = dict(action=dict(id=2))
        self.assertTrue(continuous(self.data, event, self.data, True))
        self.assertFalse(continuous(self.data, event, self.data, False))
        for change in (dict(state="WIN"), dict(full_reset=True), dict(guid="new"),
                       dict(levels_completed=1), dict(frame=[[[1]]])):
            self.assertFalse(continuous(self.data, event, dict(self.data, **change), True))
        code = self.prepare(3, dict(id=2))
        with self.assertRaises(ValueError):
            serve(self.public, self.initial, Gate(), ["issue "+code, "end"], StringIO())
        self.assertFalse((self.folder/"report.json").exists())


if __name__ == "__main__":
    unittest.main()
