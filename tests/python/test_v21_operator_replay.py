from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tests.bench.v21_operator_replay import domain_opportunity, take_capture, verify_domain_probe


class CaptureIsolation(unittest.TestCase):
    def test_same_game_uses_separate_event_chains(self):
        with TemporaryDirectory() as directory:
            captures = []
            rows = {"shared": []}
            for name in ("first", "second"):
                root = Path(directory) / name
                captures.append(root)
                (root / "events").mkdir(parents=True)
                (root / "arc-source.json").write_text(json.dumps(dict(game_id="shared")))
                for i, action in enumerate((0, 5, 0, 3), 1):
                    before = name + str(i-1)
                    event = dict(action=dict(id=action), sequence=i, before_ref=before)
                    (root / "events" / f"{i}.json").write_text(json.dumps(event))
                    if action:
                        rows["shared"].append(dict(prediction=dict(before=before)))
            with self.assertRaises(ValueError):
                take_capture(rows, captures[1], 4)
            with self.assertRaises(ValueError):
                take_capture(rows, captures[0], 1)
            for capture in captures:
                bundle = take_capture(rows, capture, 4)
                self.assertEqual([r["prediction"]["before"] for r in bundle], [capture.name + i for i in "13"])
            self.assertEqual(rows, {})
            with self.assertRaises(ValueError):
                take_capture(rows, captures[0], 4)


class DomainEnrolment(unittest.TestCase):
    def test_enrol_before_asking_for_explanations(self):
        history = [("e1", (6, 5, 7), None, None), ("e2", (2, -1, -1), None, None)]
        self.assertEqual(domain_opportunity(history, dict(id=5)), "other")
        self.assertEqual(domain_opportunity(history, dict(id=6, x=5, y=7)), "repeat")
        self.assertEqual(domain_opportunity(history, dict(id=6, x=7, y=5)), "fresh")
        self.assertEqual(domain_opportunity([], dict(id=6, x=5, y=7)), "fresh")

    def test_unexplained_loss_of_permission_cannot_vanish(self):
        original = dict(scope=["a"], status="forecast")
        outcome = dict(status="refuted", event="e")
        row = dict(prediction=dict(version=47), check=dict(status="abstained"),
                   domain_probe=dict(version=2, opportunity="fresh", original=original), domain_removed=outcome)
        def audit(record, *, legacy=False):
            counts = Counter()
            verify_domain_probe(record, "fresh", original, outcome, counts, legacy=legacy)
            return counts
        counts = audit(row)
        self.assertEqual(counts, dict(domain_fresh=1, domain_no_proof=1, without_domain_refuted_to_abstained=1))
        for change in (dict(domain_removed=None), dict(domain_probe=None),
                       dict(domain_probe=dict(row["domain_probe"], opportunity="repeat")),
                       dict(domain_probe=dict(row["domain_probe"], original=dict(original, scope=[])))):
            with self.assertRaises(ValueError):
                audit(dict(row, **change))
        with self.assertRaises(ValueError):
            audit(row, legacy=True)
        old = dict(row, domain_removed=None)
        del old["domain_probe"]
        with self.assertRaises(ValueError):
            audit(old)
        self.assertEqual(audit(old, legacy=True), dict(legacy_domain_log=1))

    def test_unrequested_and_boundary(self):
        original = dict(scope=[], status="unseen")
        boundary = dict(status="boundary", event="e")
        row = dict(prediction={}, check=boundary, domain_removed=boundary,
                   domain_probe=dict(version=2, opportunity="fresh", original=original))
        counts = Counter()
        verify_domain_probe(row, "fresh", original, boundary, counts)
        self.assertEqual(counts["without_domain_boundary_to_boundary"], 1)
        row.update(domain_probe=dict(version=2, opportunity="repeat", original=None), domain_removed=None)
        verify_domain_probe(row, "repeat", None, None, counts)
        self.assertEqual(counts["domain_fresh"], 1)
        row["prediction"]["domain"] = {"reason": "invented"}
        with self.assertRaises(ValueError):
            verify_domain_probe(row, "repeat", None, None, counts)
