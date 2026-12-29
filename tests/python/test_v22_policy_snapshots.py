"""A policy refusal may be delivered later only while its original job is held."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zlib

from scripts.v22_numeric_effects import summarize
from scripts.v22_numeric_guards import Guards, rejections
from scripts.v22_policy_snapshots import frozen_input


class PolicySnapshots(unittest.TestCase):
    def file(self, name, value):
        path = self.public / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text(json.dumps(value))

    def blob(self, raw):
        key = sha256(raw).hexdigest()
        (self.public / "blobs" / key).write_bytes(raw)
        return key

    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.public = Path(directory.name)
        (self.public / "blobs").mkdir()
        self.sequence = {f"r{i}": i for i in range(1, 7)}
        self.events = {}
        self.steps = []
        for ref, i in self.sequence.items():
            event = dict(event_id=ref, before_ref=f"r{i-1}" if i > 1 else None, completion="confirmed",
                         action=dict(id=1), command_ref=f"c{i}", sequence=i, response_blob=f"response-{i}")
            self.events[ref] = event
            self.file("events/"+ref+".json", event)
            check = dict(event_ref=ref, coverage=dict(confirmation_group=ref, action=dict(id=1), before=event["before_ref"]))
            self.file(f"checks/c{i}.json", check)
            self.steps.append(dict(event=ref, step=i, group=ref, sequence=i, action=[1, -1, -1], segment=1))
        rows = [dict(event=f"r{i}", steps=[f"r{i+1}"], at=0, positive=i == 1, edges=[], controls=[],
                     outcomes=[], reads=[f"r{i}", f"r{i+1}"]) for i in (1, 3)]
        self.roots = {f"r{i}": f"r{i}" for i in range(1, 5)}
        self.partition = dict(version=1, snapshot="r4", rows=rows, roots=self.roots, components=[1, 2],
                              status="insufficient_groups", training=[], held=[], missing=[])
        self.source()
        for ref, phase in (("r4", "dispatch"), ("r5", "settled"), ("r5", "dispatch"), ("r6", "settled")):
            self.checkpoint(ref, phase)
        self.operation("r6")

    def source(self, *, snapshot="r4", missing=False, switched=False):
        nodes = []

        def put(node):
            nodes.append(node)
            return ["ref", len(nodes)]

        samples = put(["array", 1, [3], [1, 2, 3], None])
        agenda = put(["struct", 1, [None, samples]])
        entries = []
        for ref in self.roots:
            value = put(["dict", 1, list(self.events[ref].items())])
            entries.append(put(["named", ["event"], [value]]))
        if missing:
            entries.pop()
        history = put(["array", 1, [len(entries)], entries, None])
        groups = dict(self.roots, r3="r1") if switched else self.roots
        confirmations = put(["dict", 1, list(groups.items())])
        root = put(["named", ["agenda", "entries", "snapshot", "confirmation_groups"],
                    [agenda, history, snapshot, confirmations]])
        raw = json.dumps(dict(schema_version=1, types=[["type", "RelationAgenda"]], nodes=nodes, root=root)).encode()
        descriptor = dict(codec="zlib-gear-v1", chunks=[self.blob(zlib.compress(raw))], bytes=len(raw),
                          sha256=sha256(raw).hexdigest())
        self.file("learning/policy-inputs/r4.json", descriptor)

    def checkpoint(self, ref, phase, pending="r4.json"):
        nodes = [["named", ["run"], [["ref", 2]]], ["named", ["jobs"], [["ref", 3]]],
                 ["named", ["synthesis_input"], [pending]]]
        graph = dict(root=["ref", 1], nodes=3, page_size=128, pages=[self.blob(json.dumps(nodes).encode())])
        manifest = dict(event=ref, sequence=self.sequence[ref], changes=dict(phase=phase),
                        response=self.events[ref]["response_blob"], graph=graph)
        key = self.blob(json.dumps(manifest).encode())
        self.file(f"learning/cognitive-journal/{ref}-{phase}.json", dict(manifest=key))

    def operation(self, cutoff):
        record = dict(family="policy_sources", operation="insufficient_groups", cutoff=cutoff,
                      body=dict(partition=self.partition))
        raw = json.dumps(record).encode()
        self.file("learning/operations/"+sha256(raw).hexdigest()+".json", record)

    def test_delay_preserves_original_cut_and_the_delivery_time(self):
        self.assertEqual(frozen_input(self.public, self.sequence, "r4")["samples"], 3)
        self.assertFalse(list(rejections(self.public, dict(list(self.sequence.items())[:5]), True)))
        (cutoff, row), = list(rejections(self.public, self.sequence, False))
        self.assertEqual((row["snapshot"], cutoff, len(row["submission"]["checkpoints"])), ("r4", "r6", 4))
        saved = dict(row, step=6, event=cutoff)
        report = summarize("47", [saved], self.steps, [], 5)
        self.assertEqual(report["counts"]["delayed_refusals"], 1)
        for bad in ("snapshot", "recorded_at", "checkpoints"):
            changed = deepcopy(saved)
            changed["submission"][bad] = [] if bad == "checkpoints" else "r5"
            with self.assertRaisesRegex(ValueError, "unbound delayed"):
                summarize("47", [changed], self.steps, [], 5)
        del saved["submission"]
        with self.assertRaisesRegex(ValueError, "relocated"):
            summarize("47", [saved], self.steps, [], 5)

    def test_replaced_or_finished_job_cannot_lend_its_prefix(self):
        for ref, phase in (("r4", "dispatch"), ("r5", "settled"), ("r5", "dispatch"), ("r6", "settled")):
            self.checkpoint(ref, phase, None if ref == "r5" else "r3.json")
            with self.subTest(ref=ref, phase=phase), self.assertRaisesRegex(ValueError, "pending synthesis"):
                list(rejections(self.public, self.sequence, False))
            self.checkpoint(ref, phase)

    def test_missing_frame_or_changed_confirmation_invalidates_realigned_refusal(self):
        for change in (dict(snapshot="r3"), dict(missing=True), dict(switched=True)):
            self.source(**change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                list(rejections(self.public, self.sequence, False))

    def test_reported_before_launch(self):
        self.operation("r3")
        with self.assertRaisesRegex(ValueError, "relocated"):
            list(rejections(self.public, self.sequence, False))

    def test_corpus_cutoff_is_the_sample_count_not_an_event_number(self):
        part = dict(self.partition, status="separate", held=[1], training=[2])
        proof = dict(partition=part, initial=dict(status="determined"), rewrite=dict(status="verified"),
                     held_assessment=dict(status="verified", outcomes=["matched"]))
        layout = dict(synthesis="cvc5", determinacy=proof, atoms=dict(feature=True))
        episode = dict(body=dict(kind="RelationTest", layout=layout, children=[]), events=list(self.roots))
        packet = dict(episodes=[episode], cutoff=3, events=list(self.roots))
        path = "learning/job-000001/policy-corpus.json"
        self.file(path, packet)
        with patch("scripts.v22_numeric_guards.checked_policy_determinacy") as verify:
            outcomes = Guards(self.public).finish(self.sequence, self.steps, False)
            self.assertEqual(outcomes["r4"][0]["status"], "verified")
            verify.assert_called_once_with(self.public, self.sequence, "r4", layout, training=episode["events"])
            for change in (dict(cutoff="r4"), dict(cutoff=4), dict(events=[*self.roots, "r5"])):
                self.file(path, dict(packet, **change))
                with self.assertRaises(ValueError):
                    Guards(self.public).finish(self.sequence, self.steps, False)
            self.assertEqual(verify.call_count, 1)
