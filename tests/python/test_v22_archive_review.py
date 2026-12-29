"""Preserve a failed publication verbatim when evaluating later diagnostic code."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tests.bench.v22_archive_review import (
    _check_charges, _embedded_status, _estimate, _native, _publication, _selection, _source, run,
)


class ArchiveReview(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "original"
        self.seal = dict(games=["first", "second"], commit="archive", budget=50)
        self.put("captures/collection-start.json", self.seal)
        self.rows = []
        for game in self.seal["games"]:
            case = self.root / "captures" / game
            public = case / game / "public"
            public.mkdir(parents=True)
            row = dict(game=game, commit="archive", budget=50, status="audited", capture=str(case),
                       public=str(public), original=dict(selected="initial"), stages={}, category_measurements={},
                       receipt_error="原始审计失败\n保留", health={"nested": [["原件"], {"unchanged": True}]})
            self.rows.append(row)
            self.put(f"checks/{game}/status.json", row)
        self.put("checks/collection.json", self.rows)
        self.put("captures/collection-end.json", dict(ending=self.seal, rows=self.rows))

    def put(self, name, body):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = (json.dumps(body, indent=2, ensure_ascii=False) + "\n").encode()
        path.write_bytes(raw)
        return sha256(raw).hexdigest()

    def test_original_failures_are_sealed_and_never_used_as_new_readings(self):
        frozen = _publication(self.root, self.seal)
        source, errors = _source(self.root, "first", frozen["statuses"]["first"], self.seal)
        self.assertEqual(errors, ["receipt_error"])
        self.assertNotIn("health", source)
        self.assertNotIn("receipts", source)
        self.assertEqual(frozen, _publication(self.root, self.seal))
        self.put("checks/first/status.json", dict(self.rows[0], receipt_error=""))
        with self.assertRaisesRegex(ValueError, "changed archived status"):
            _source(self.root, "first", frozen["statuses"]["first"], self.seal)
        with self.assertRaisesRegex(ValueError, "closing seal"):
            _publication(self.root, self.seal)

    def test_changed_closing_launch_duplicate_and_reordered_game(self):
        self.put("captures/collection-end.json", dict(ending=dict(self.seal, budget=300), rows=self.rows))
        with self.assertRaisesRegex(ValueError, "closing seal"):
            _publication(self.root, self.seal)
        self.put("captures/collection-end.json", dict(ending=self.seal, rows=self.rows))
        self.put("checks/collection.json", self.rows[::-1])
        with self.assertRaisesRegex(ValueError, "order"):
            _publication(self.root, self.seal)
        games = self.seal["games"]
        self.assertEqual(_selection(games, games[::-1]), games)
        for bad in (["first", "first"], ["missing"], ["../first"]):
            with self.assertRaisesRegex(ValueError, "unknown or repeated"):
                _selection(games, bad)

    def test_indented_hash_handles_a_split_closing_pair_and_rejects_truncated_rows(self):
        # Split the final brace and newline across separate blocks.
        raw = b'{"health":"' + b"a" * ((1 << 20) - 14) + b'"\n}\n'
        self.assertEqual(len(raw), (1 << 20) + 1)
        hashes = [sha256(), sha256()]
        self.assertEqual(_embedded_status(BytesIO(raw), *hashes), sha256(raw).hexdigest())
        for digest, pad in zip(hashes, (b"  ", b"    "), strict=True):
            self.assertEqual(digest.hexdigest(), sha256(pad + raw[:-1].replace(b"\n", b"\n" + pad)).hexdigest())
        with self.assertRaisesRegex(ValueError, "truncated original"):
            _embedded_status(BytesIO(raw[:-1]), sha256(), sha256())

    def test_audit_output_must_be_new_and_outside_original_even_through_symlinks(self):
        alias = self.root.parent / "alias"
        alias.symlink_to(self.root)
        for path in (self.root, self.root / "checks", alias / "new", self.root.parent):
            with self.assertRaisesRegex(ValueError, "fresh output"):
                run(self.root, path)
        self.assertFalse((self.root / "new").exists())
        with self.assertRaisesRegex(ValueError, "fresh output"):
            run(self.root, self.root.parent / "new", jobs=0)

    def test_foreign_game_attempt_or_failure_never_replaces_the_original(self):
        for changes in (dict(public=self.rows[1]["public"]), dict(commit="new"), dict(budget=300),
                        dict(status="failed"), dict(original=dict(selected="../external"))):
            row = deepcopy(self.rows[0])
            row.update(changes)
            digest = self.put("checks/first/status.json", row)
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "original collection"):
                _source(self.root, "first", digest, self.seal)

    def test_direct_native_census_keeps_its_own_build_and_window_checks(self):
        row = self.rows[0]
        out = self.root.parent / "archive-reinspection"
        out.mkdir()
        report = dict(commit="archive", diagnostic=dict(budget=50), actions=50, peak=1, resets=1, win=False)
        with patch("tests.bench.v22_archive_review.v22_window_archive.verify") as windows, \
                patch("tests.bench.v22_archive_review.inspect_case") as inspect:
            for altered in (dict(report, commit="current"), dict(report, diagnostic=dict(budget=300))):
                inspect.return_value = altered
                with self.assertRaisesRegex(ValueError, "foreign native"):
                    _native(self.root, out, row, self.seal)
                self.assertFalse((out / "native.json").exists())
            inspect.return_value = report
            self.assertEqual(_native(self.root, out, row, self.seal), dict(actions=50, peak=1, resets=1, win=False))
            windows.assert_called_with(self.root / "checks" / "first", self.seal, row)
            inspect.assert_called_with(Path(row["capture"]), "first")
            self.assertEqual(json.loads((out / "native.json").read_bytes()), report)

    def test_only_selected_attempt_earns_credit_but_every_charge_is_retained(self):
        census = dict(actions=43, resets=2, diagnostic=dict(attempt="transport-retry", earlier_charges=7))
        previous = dict(attempt="initial", selected=False, charged_actions=7, resets=1)
        chosen = dict(attempt="transport-retry", selected=True, charged_actions=43, resets=2)
        _check_charges(census, [previous, chosen])
        for attempts in ([chosen], [chosen, previous], [dict(previous, selected=True), chosen],
                         [previous, dict(chosen, attempt="initial")], [previous, dict(chosen, charged_actions=50)],
                         [previous, dict(chosen, resets=3)], [dict(previous, charged_actions=6), chosen]):
            with self.assertRaisesRegex(ValueError, "archive charges"):
                _check_charges(census, attempts)

    def test_schedule_uses_only_public_file_sizes_and_preserves_sealed_order(self):
        self.put("captures/first/first/public/checks/c2.json", {})
        self.put("captures/second/second/transport-retry/public/decisions/c2.json", [1, 2])
        self.put("captures/first/first/private/decisions/other.json", ["private"]*100)
        games = self.seal["games"]
        tasks = [(self.root, None, None, None, game, None) for game in games]
        scheduled = [t[4] for t in sorted(tasks, key=_estimate, reverse=True)]
        self.assertEqual(scheduled, ["second", "first"])
        self.assertEqual(_selection(games, scheduled), ["first", "second"])
