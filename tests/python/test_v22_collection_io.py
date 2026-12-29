from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from scripts.v22_collection_io import (
    CollectionPublication, check_reference_contract, publish_rows, read_health, referenced, save_health,
    save_large, streamed, verify_health_references,
)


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
        from scripts.v22_acceptance import run_game

        self.references()
        row = self.rows[0]
        game = row["game"]
        report = read_health(self.root, row, self.seal)
        seal = self.seal
        public = self.captures/game/game/"public"
        summary = dict(row["receipts"], protocol=57)
        module = "scripts.v22_acceptance."
        save_large(self.checks/game/"reflection.json", {})
        with (patch(module+"collect_one", return_value=dict(status="audited", game=game, public=str(public))),
              patch(module+"inspect", return_value=summary),
              patch(module+"v22_health_review.Review") as reviewer,
              patch(module+"v22_reflection.review", return_value={"ok": True}) as reflection,
              patch(module+"v22_review_timing.measure", return_value={"actions": 9})):
            reviewer.return_value.finish.return_value = report
            saved = run_game((game, self.captures, self.checks, self.root, seal, 57))
        self.assertEqual(reflection.call_args.kwargs["health"], report)
        self.assertIn("review_latency", saved)
        self.assertNotIn("health", saved)
        self.assertEqual(saved, json.loads((self.checks/game/"status.json").read_bytes()))
        self.assertEqual(read_health(self.root, saved, seal), report)
