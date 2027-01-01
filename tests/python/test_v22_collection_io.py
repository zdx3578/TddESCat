from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from scripts.v22_collection_io import (
    CollectionPublication, _health_members, check_reference_contract, publish_rows, read_health, referenced,
    save_health, save_large, streamed, table_digest, verify_health_references,
)
from scripts.v22_health import identity


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.seal = dict(budget=50, games=["甲", "beta"], scope="bounded_diagnostics",
                         step_health_version=1, window_storage="json-gzip-v2")
        self.rows = [dict(game=g, details=[dict(text='甲✓\n"🙂\x7f', passed=True), "é"],
                          selectors=Counter({1: 3, 6: 2}), pending=(i, None))
                     for i, g in enumerate(self.seal["games"])]
        self.batch = dict(complete=True, games=self.seal["games"],
                          collection_rows={r["game"]: r for r in self.rows}, window_archives={"x": []})
        self.checks = self.root/"checks"
        self.captures = self.root/"captures"
        self.ordinal = self.checks/"collection.json"
        self.closing = self.captures/"collection-end.json"
        self.summary = self.checks/"batch/summary.json"
        self.statuses = [self.checks/r["game"]/"status.json" for r in self.rows]
        self.documents = dict(zip(self.statuses, self.rows, strict=True))
        self.documents[self.ordinal] = self.rows
        self.documents[self.closing] = dict(ending=self.seal, rows=self.rows)
        self.documents[self.summary] = self.batch
        for file, value in self.documents.items():
            file.parent.mkdir(exist_ok=True, parents=True)
            file.write_bytes((json.dumps(value, indent=2, ensure_ascii=file == self.summary)+"\n").encode())

    def verify(self):
        publication = CollectionPublication(self.root, self.seal, self.rows)
        self.assertEqual(publication.closing(self.captures, self.seal), self.documents[self.closing])
        self.assertEqual(publication.read_batch(), self.batch)
        return publication

    def test_previous_bytes_and_chunk_boundaries(self):
        self.assertTrue(streamed(self.seal))
        self.assertFalse(streamed(dict(scope=self.seal["scope"])))
        for size in (1, 3, 17, 1 << 20):
            with patch("scripts.v22_collection_io.CHUNK", size):
                publish_rows(self.root, self.rows)
                publish_rows(self.root, self.rows, ending=self.seal)
                self.verify()
        for file, value in self.documents.items():
            previous = file.read_bytes()
            save_large(file, value, ascii_only=file == self.summary)
            self.assertEqual(previous, file.read_bytes())
        del self.batch["window_archives"]
        save_large(self.summary, self.batch, ascii_only=True)
        self.verify()

    def test_changed_or_reordered_rows_and_wrong_closure(self):
        publication = self.verify()
        with self.assertRaises(ValueError):
            publication.closing(self.captures, dict(self.seal, budget=300))
        with self.assertRaises(ValueError):
            publication.closing(self.checks, self.seal)
        for rows in (self.rows[::-1], self.rows[:-1], self.rows+self.rows, [self.rows[0]]*2):
            with self.assertRaises(ValueError):
                CollectionPublication(self.root, self.seal, rows)
        for path in self.documents:
            initial = path.read_bytes()
            for changed in (initial.replace(b'"1": 3', b'"1": 9', 1), initial[:-7]):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    path.write_bytes(changed)
                    self.verify()
            path.write_bytes(initial)

    def test_duplicate_native_body_and_forged_outer_fields(self):
        initial = self.summary.read_bytes()
        for altered in (initial.replace(b'"collection_rows": {', b'"omitted": {'),
                        initial[:-2]+b',"collection_rows":{}}\n',
                        initial[:-2]+b',"complete":true}\n'):
            self.summary.write_bytes(altered)
            with self.assertRaises(ValueError):
                self.verify()

    def test_nonfinite_and_symlinked_status_fail(self):
        self.statuses[0].unlink()
        self.statuses[0].symlink_to(self.statuses[1])
        with self.assertRaises(OSError):
            self.verify()
        with self.assertRaises(ValueError):
            save_large(self.summary, {"attempts": float("nan")})

    def test_collection_does_not_confer_missing_game_credit(self):
        from scripts.v21_public25 import SUITE, batch

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            games = tomllib.loads(SUITE.read_text())["game_ids"]
            rows = [dict(game=name, details=self.rows[0]["details"]) for name in games]
            seal = dict(self.seal, games=games)
            for row in rows:
                path = root/"checks"/row["game"]/"status.json"
                path.parent.mkdir(parents=True)
                save_large(path, row)
            (root/"captures").mkdir()
            save_large(root/"captures/collection-start.json", seal)
            publish_rows(root, rows)
            publish_rows(root, rows, ending=seal)
            publication = CollectionPublication(root, seal, rows)
            with patch("scripts.v21_public25.verifier_identity", return_value={}):
                self.assertFalse(batch(root/"captures", root/"checks/batch", publication=publication))
            summary = publication.read_batch()
            self.assertEqual(summary["verified"], 0)
            self.assertFalse(summary["complete"])
            self.assertEqual(summary["missing"], games)

    def references(self):
        self.seal.update(health_reference_version=1, effect_review_version=1)
        for row in self.rows:
            game = row["game"]
            prefix = sha256(game.encode()).hexdigest()
            row["receipts"] = dict(game=game, actions=9, last_prefix=prefix)
            row["health"] = dict(version=1, chain="a"*64, game=game, actions=9, details=row["details"],
                                 evidence=dict(row["receipts"]))
            path = self.checks/game/"health.json"
            with patch("scripts.v22_collection_io.CHUNK", 3):
                row["health_reference"] = save_health(path, row, self.seal)
            data = row.pop("health")
            expected = (json.dumps(data, indent=2, ensure_ascii=False)+"\n").encode()
            self.assertEqual(path.read_bytes(), expected)
            self.assertEqual(row["health_reference"]["sha256"], sha256(expected).hexdigest())
            self.assertEqual(read_health(self.root, row, self.seal), data)
        verify_health_references(self.root, self.rows, self.seal)

    def test_compact_independent_reports_bind_every_field_and_byte(self):
        from scripts.v14_public_validation import diagnostic_chunks
        self.references()
        for row in self.rows:
            path = self.checks/row["game"]/"health.json"
            prior = read_health(self.root, row, self.seal)
            prior["details"] = [["引号,\n  \"", {"x": 0, "y": False, "z": None}]]*257
            with patch("scripts.v22_collection_io.CHUNK", 3):
                ref = save_health(path, dict(row, health=prior), self.seal, compact=True)
                self.assertEqual(read_health(self.root, dict(row, health_reference=ref), self.seal), prior)
            data = path.read_bytes()
            self.assertEqual(data.count(b',\n  "'), len(prior)-1)
            self.assertEqual(sha256(data).hexdigest(), ref["sha256"])
            self.assertLess(len(data), len(b"".join(diagnostic_chunks(prior))))
            self.assertEqual(b"".join(diagnostic_chunks(prior, compact=True)),
                             (json.dumps(prior, ensure_ascii=False, separators=(",", ":"))+"\n").encode())
            path.write_bytes(data+b" ")
            with self.assertRaises(ValueError):
                read_health(self.root, dict(row, health_reference=ref), self.seal)


    def test_status_cannot_stand_in_for_a_missing_or_edited_original(self):
        self.references()
        one, two = self.rows
        path = self.checks/one["game"]/"health.json"
        original = path.read_bytes()
        for damaged in (original+b" ", original[:-1], original.replace(b"true", b"null")):
            path.write_bytes(damaged)
            with self.assertRaises(ValueError):
                verify_health_references(self.root, self.rows, self.seal)
        other = self.checks/two["game"]/"health.json"
        path.write_bytes(other.read_bytes())
        with self.assertRaises(ValueError):
            read_health(self.root, dict(one, health_reference=two["health_reference"]), self.seal)
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            read_health(self.root, one, self.seal)
        path.symlink_to(other)
        with self.assertRaises(OSError):
            read_health(self.root, one, self.seal)

    def test_every_member_boundary_and_unicode_preserve_bytes_and_types(self):
        source = {"evidence": {"events": [{"text": 'quoted,\n  "😀', "ok": True}, None]},
                  "large,\n  \"": ["甲", 1, 1.0, 0, -0.0, 1e-80, -1e+301, 10**70, {}, []],
                  "nested": {"d": [dict(inside="甲"), dict(inside="乙")]}}
        for indent in (2, None):
            data = (json.dumps(source, indent=indent, ensure_ascii=False)+"\n").encode()
            for size in (1, 2, 3, 4, 5, 6, 7, 63, len(data), len(data)+1):
                with patch("scripts.v22_collection_io.CHUNK", size):
                    report, length, digest = _health_members(BytesIO(data))
                self.assertEqual((identity(report), length, digest),
                                 (identity(source), len(data), sha256(data).hexdigest()))

    def test_unknown_bytes_concatenation_and_duplicate_body_members_even_when_resealed(self):
        self.references()
        row = self.rows[0]
        path = self.checks/row["game"]/"health.json"
        original = path.read_bytes()
        for damaged in (original[:-2], original+b"[]", original+original,
                        original.replace(b'"actions": 9', b'"actions": 9,\n  "actions": 9', 1),
                        original.replace(b'"last_prefix":', b'"last_prefix": "x", "last_prefix":'),
                        original.replace(b'"last_prefix":', b'"last_prefix": "x", "\\u006cast_prefix":'),
                        original.replace(b"true", b"1e999"), original.replace(b"true", b"NaN"),
                        original.replace(b"true", b"Infinity"), original.replace(b"true", b"\xff")):
            self.assertNotEqual(damaged, original)
            path.write_bytes(damaged)
            reference = dict(row["health_reference"], bytes=len(damaged), sha256=sha256(damaged).hexdigest())
            with patch("scripts.v22_collection_io.CHUNK", 4):
                with self.assertRaises(ValueError):
                    read_health(self.root, dict(row, health_reference=reference), self.seal)

    def test_large_event_table_rejects_damage_across_multiple_reads_and_changed_prefix(self):
        self.references()
        row = self.rows[0]
        path = self.checks/row["game"]/"health.json"
        report = read_health(self.root, row, self.seal)
        report["evidence"]["events"] = [dict(key=f"event{i:05d}", measurements=[True]*10) for i in range(5800)]
        data = (json.dumps(report, ensure_ascii=False, indent=2)+"\n").encode()
        self.assertGreater(len(data), 1 << 20)
        ref = dict(row["health_reference"], bytes=len(data), sha256=sha256(data).hexdigest())
        row = dict(row, health_reference=ref)
        path.write_bytes(data)
        self.assertEqual(read_health(self.root, row, self.seal), report)
        for name in (b"event00000", b"event02849", b"event05799"):
            path.write_bytes(data.replace(name, b"event99999"))
            self.assertRaises(ValueError, read_health, self.root, row, self.seal)
        changed = data.replace(row["receipts"]["last_prefix"].encode(), b"b"*64)
        path.write_bytes(changed)
        other = dict(ref, sha256=sha256(changed).hexdigest())
        self.assertRaises(ValueError, read_health, self.root, dict(row, health_reference=other), self.seal)

    def test_digest_matches_sorted_json_at_every_depth_and_detects_changed_rows(self):
        entries = [{"值": i, "text": "x,\n  \"👀", "p": [2.0, 0, 1, True, False, -0.0, None]} for i in range(1400)]
        payload = [{"extra": {"aa": {}}, "z": "tail", "": 1}, {"56": entries, "57": [], "a": {3: -2, 11: 0}}]
        expected = identity(payload)
        for depth in range(6):
            self.assertEqual(table_digest(payload, depth=depth), expected)
            for mixed in ([], {}, None, -0.0, (), [False, True], {"aa": [1e99]}, {"zero": ("甲",)}):
                self.assertEqual(table_digest(mixed, depth=depth), identity(mixed))
        for index in (0, len(entries)//2, -1):
            prior = entries[index]["值"]
            entries[index]["值"] = str(prior)
            self.assertNotEqual(table_digest(payload, depth=3), expected)
            entries[index]["值"] = prior
        self.assertRaises(ValueError, table_digest, {"bad": [float("nan")]}, depth=2)
        self.assertRaises(ValueError, table_digest, payload, depth=-1)

    def test_reference_fields_and_format_cannot_be_reassigned(self):
        check_reference_contract(self.seal, b"")
        self.references()
        row = self.rows[0]
        reference = row["health_reference"]
        for key, changed in (("chain", "f"*64), ("actions", 8), ("version", True), ("last_prefix", "e"*64),
                             ("health_version", True), ("sha256", "0"*64), ("bytes", 99), ("path", "foreign")):
            altered = dict(row, health_reference={**reference, key: changed})
            with self.subTest(key=key), self.assertRaises(ValueError):
                read_health(self.root, altered, self.seal)
        for altered in (dict(row, health={}), dict(row, receipts=dict(row["receipts"], actions=3)),
                        dict(row, receipts=dict(row["receipts"], last_prefix="f"*64)), dict(game=row["game"])):
            with self.assertRaises(ValueError):
                read_health(self.root, altered, self.seal)
        collector = b'launch["health_reference_version"] = 1'
        check_reference_contract(self.seal, collector)
        with self.assertRaises(ValueError):
            check_reference_contract(self.seal, b"")
        for value in (True, None, 0, 2, 1.0):
            with self.assertRaises(ValueError):
                referenced(dict(self.seal, health_reference_version=value))
        del self.seal["health_reference_version"]
        with self.assertRaises(ValueError):
            check_reference_contract(self.seal, collector)
        with self.assertRaises(ValueError):
            verify_health_references(self.root, self.rows, self.seal)

    def test_collector_uses_full_health_for_reflection_then_publishes_only_the_binding(self):
        from contextlib import nullcontext
        from scripts.v22_acceptance import run_game
        from tests.python.test_v22_prospective import Gate

        self.references()
        row = self.rows[0]
        game = row["game"]
        report = read_health(self.root, row, self.seal)
        seal = self.seal
        public = self.captures/game/game/"public"
        (public/"learning").mkdir(parents=True)
        (public/"learning/session.json").write_text(json.dumps(dict(frozen=False)))
        summary = dict(row["receipts"], protocol=57)
        module = "scripts.v22_acceptance."
        save_large(self.checks/game/"reflection.json", {})

        def review_receipts(*args, meta_session, **kwargs):
            # inspect notifies the method auditor for every public event,
            # including the initial reset and the last incomplete window.
            item = dict(frame=[[[0, 1], [2, 3]]])
            meta_session.audit((0, -1, -1), None, item, False)
            for _ in range(summary["actions"]):
                meta_session.audit((1, -1, -1), item, item, True)
            return summary

        with (patch(module+"collect_one", return_value=dict(status="audited", game=game, public=str(public))),
              patch(module+"inspect", side_effect=review_receipts),
              patch("scripts.v22_meta_session.configured", return_value=nullcontext(Gate())),
              patch(module+"v22_health_review.Review") as reviewer,
              patch(module+"v22_reflection.review", return_value={"ok": True}) as reflection,
              patch(module+"v22_review_timing.measure", return_value={"actions": 9})):
            reviewer.return_value.finish.return_value = report
            saved = run_game((game, self.captures, self.checks, self.root, seal, 57))
        self.assertEqual(saved["method_audit"]["counts"]["commands"], 9)
        self.assertEqual(saved["method_audit"]["tail"]["commands"], 4)
        self.assertEqual(saved["method_audit"]["transcript"],
                         sha256((self.checks/game/"method-audit.jsonl").read_bytes()).hexdigest())
        self.assertEqual(reflection.call_args.kwargs["health"], report)
        self.assertIn("review_latency", saved)
        self.assertNotIn("health", saved)
        self.assertEqual(saved, json.loads((self.checks/game/"status.json").read_bytes()))
        self.assertEqual(read_health(self.root, saved, seal), report)
