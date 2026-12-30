"""A confirmed reset is usable as a previous image, never as an action result."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from scripts.v14_public_validation import semantic_digest
from scripts.v22_construct_effects import _relations, _task as construct_task
from scripts.v22_frame_sources import ResetFrames, check_binding
from scripts.v22_incremental_effects import _task
from tests.python import test_v22_incremental_effects as counts


class FrameSourceTests(TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.public = Path(root.name)
        raw = json.dumps({"frame": [[[2, 1], [1, 2]]]}).encode()
        self.blob = sha256(raw).hexdigest()
        (self.public / "blobs").mkdir()
        (self.public / "blobs" / self.blob).write_bytes(raw)
        self.event = dict(event_id="reset", action={"id": 0}, response_blob=self.blob, completion="confirmed")
        self.frames = ResetFrames(self.public)
        self.frames.observe(self.event, 0)
        component = "color-support-" + semantic_digest([(0, 0, 2), (1, 1, 2)])
        self.scope = ["visible-frame", "reset", "components-exact", component, "before"]
        table = dict(role="observation", scope=self.scope.copy(), closed=True, witnesses_complete=True,
                     completion_ref="closed", columns=[["RoleBefore", "before"]],
                     rows=[dict(valid=True, sources=["reset"])])
        self.body = dict(scope=self.scope.copy(), sources=["reset"], inputs=[table],
                         output=dict(deepcopy(table), completion_valid=True, completion_sources=["reset"]))

    def test_real_observation_requires_confirmed_receipt_pixel_support_and_bound_witnesses(self):
        self.assertEqual(self.frames.operand(self.body), ["reset", self.blob, self.scope])
        with self.assertRaisesRegex(ValueError, "repeated"):
            self.frames.observe(self.event, 0)
        for event in (dict(self.event, action={"id": 1}), dict(self.event, completion="pending")):
            with self.assertRaisesRegex(ValueError, "unconfirmed"):
                ResetFrames(self.public).observe(event, 0)
        for path, value in ((("sources",), ["reset", "paid"]), (("scope", 1), "foreign"),
                            (("scope", 3), "color-support-" + "0"*64), (("scope", 4), "after"),
                            (("inputs", 0, "scope", 1), "foreign"), (("inputs", 0, "role"), "prediction"),
                            (("inputs", 0, "columns", 0, 1), "after"), (("output", "completion_valid"), False),
                            (("output", "completion_sources"), ["paid"]), (("output", "closed"), False),
                            (("inputs", 0, "rows", 0, "sources"), ["paid"])):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "RESET"):
                target = changed = deepcopy(self.body)
                for k in path[:-1]:
                    target = target[k]
                target[path[-1]] = value
                self.frames.operand(changed)
        (self.public / "blobs" / self.blob).write_bytes(b"{}")
        frames = ResetFrames(self.public)
        frames.observe(self.event, 0)
        with self.assertRaisesRegex(ValueError, "blob changed"):
            frames.operand(self.body)

    def test_join_sources_obey_the_actual_cutoff_even_without_an_execution_proof(self):
        ops = self.public / "learning" / "operations"
        ops.mkdir(parents=True)
        raw = json.dumps(dict(family="relations", operation="Join", cutoff="paid", body=self.body)).encode()
        (ops / (sha256(raw).hexdigest() + ".json")).write_bytes(raw)
        positions = {"paid": 1}
        tables, physical = _relations(self.public, positions, {}, frames=self.frames)
        self.assertFalse(tables)
        self.assertEqual(physical["omissions"], {"no_pair_proof": 1})
        self.assertEqual(positions, {"paid": 1})
        with self.assertRaisesRegex(ValueError, "missing or future"):
            _relations(self.public, positions, {})
        future = ResetFrames(self.public)
        future.observe(self.event, 1)
        with self.assertRaisesRegex(ValueError, "future RESET"):
            _relations(self.public, positions, {}, frames=future)

    def hypothetical(self):
        scope = ["hypothetical-frame", "a"*64, *self.scope[2:]]
        layout = dict(shared=[[0, 0]], output=[0], distinct=[])
        types = dict(left=["RoleBefore"], right=["RoleBefore"])
        context = dict(types=types, layout=layout, before=scope[1], cutoff=1)
        join = dict(context=context, left=[["r"]], right=[["r"]], pairs=[[1, 1]], request="q")
        proof = {}

        def witness(kind, parents, detail):
            fields = dict(scope=scope, kind=kind, parents=parents, detail=detail, event_reads=[])
            key = "witness-"+semantic_digest(fields)
            proof[key] = fields
            return key

        def table(row, closed):
            return dict(role="observation", scope=scope, closed=True, witnesses_complete=True,
                        completion_ref=closed, columns=[["RoleBefore", "before"]], enumerated=True,
                        domain_complete=True, rows=[dict(valid=True, sources=[scope[1]], values=["r"], witness=row)])

        output = table(witness("and", ["a", "b"], [layout["shared"], [0], [], ["r", "r"]]),
                       witness("join_complete", ["c", "d"], layout))
        return dict(scope=scope, sources=[scope[1]], inputs=[table("a", "c"), table("b", "d")],
                    output=output, join=join, backend="scan", layout=layout, proof=proof)

    def inspect_join(self, body):
        ops = self.public / "learning" / "operations"
        ops.mkdir(parents=True, exist_ok=True)
        raw = json.dumps(dict(family="relations", operation="Join", cutoff="paid", body=body)).encode()
        file = ops / (sha256(raw).hexdigest() + ".json")
        file.write_bytes(raw)
        try:
            return _relations(self.public, {"paid": 1}, {}, frames=self.frames)
        finally:
            file.unlink()

    def test_hypothetical_math_is_verified_but_never_counts_as_an_action_sample(self):
        sample = self.hypothetical()
        events, ledger = self.inspect_join(sample)
        self.assertEqual(events, [])
        self.assertEqual(ledger["omissions"], {"hypothetical_only": 1})
        row, = ledger["hypothetical"]
        self.assertEqual((row["request"], row["correct"], row["values"], row["accounted"]), ("q", 1, 1, False))
        steps = [dict(event="paid", step=1)]
        summary = construct_task("44", [], steps, 5, ledger)
        self.assertEqual(summary["pending"], {"hypothetical_only": 1})
        self.assertEqual(summary["counts"].get("samples", 0), 0)
        self.assertFalse(summary["histories"])
        with self.assertRaisesRegex(ValueError, "credited hypothetical"):
            construct_task("44", [dict(row, event="paid")], steps, 5, ledger)
        with self.assertRaisesRegex(ValueError, "hypothetical count"):
            construct_task("44", [], steps, 5, dict(ledger, hypothetical=[]))
        for path, value in ((("sources",), ["paid"]), (("scope", 1), "reset"),
                            (("scope", 0), "visible-frame"), (("scope", 4), "after"),
                            (("inputs", 0, "rows", 0, "sources"), ["future"]),
                            (("join", "pairs"), []), (("proof",), {}),
                            (("inputs", 0, "columns", 0, 1), "after"),
                            (("output", "rows", 0, "valid"), False)):
            changed = deepcopy(sample)
            target = changed
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.inspect_join(changed)

    def test_count_summary_needs_a_separate_matching_reset_receipt(self):
        rows = counts.steps()
        table, = counts.IncrementalCounts().audit([counts.record()])
        proof = self.frames.operand(self.body)
        table.update(sources=["reset"], reset_frame=proof)
        rows[2]["counts"] = [table]
        task = _task(rows, 5, [], self.frames.entries)
        self.assertEqual(task["last_checked"], 4)
        self.assertEqual(task["counts"]["initialized"], 1)
        self.assertEqual(task["counts"]["used"], 0)
        for resets in ({}, {"reset": (3, self.blob)}, {"reset": (0, "foreign")}):
            with self.assertRaisesRegex(ValueError, "RESET"):
                _task(rows, 5, [], resets)
        with self.assertRaisesRegex(ValueError, "RESET"):
            check_binding(proof, ["paid"], 3, self.frames.entries)
        del table["reset_frame"]
        with self.assertRaisesRegex(ValueError, "foreign or future"):
            _task(rows, 5, [], self.frames.entries)
