"""Denominator and provenance checks using the immutable pre-upgrade record."""
from pathlib import Path
import json
import unittest

from scripts.v21_queries import check_protocol, historical


class BlockedQueries(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[2]
        source, = (root / "docs/changelog").glob("2026-12-17-V20*/验收/ls20-bindings.json")
        self.archive = json.loads(source.read_bytes())

    def test_first_binding_wakes_original_consumers(self):
        result = historical(self.archive)
        self.assertEqual((result["requests"], result["attempts"], result["interventions"]), (40, 24, 0))
        self.assertEqual(result["refusals"], dict(missing_target_producer=9, competing_measurement_successors=15))
        self.assertEqual(result["expression_branches"], "unavailable")
        transitions = [(c["command"], c["first_bound"], c["variants"][0]) for c in result["changes"]]
        self.assertEqual(transitions, [((1,), 2, 0), ((2,), 3, 0), ((4,), 7, 0)])

    def test_duplicate_and_future_support_rejected(self):
        self.archive["checks"].append(self.archive["checks"][0])
        with self.assertRaisesRegex(ValueError, "Duplicated"):
            historical(self.archive)
        self.archive["checks"].pop()
        row = next(c for c in self.archive["checks"] if c["primary"])
        row["primary"]["support"].append(row["step"])
        with self.assertRaisesRegex(ValueError, "future"):
            historical(self.archive)

    def test_one_live_protocol_and_offline_history(self):
        key = "unified_cognition_version"
        check_protocol({}, {})
        check_protocol({key: 1}, {key: 1}, raw=True)
        check_protocol({key: 1}, {key: 1, "query_batch": {"transfer": False}})
        with self.assertRaises(ValueError):
            check_protocol({key: 1, "frozen": True, "frozen_relation_version": 1}, {key: 1})
        for value in (True, False, 0, None, "1", 2, 1.0):
            with self.subTest(value=value), self.assertRaises(ValueError):
                check_protocol({key: value}, configured=1)
            with self.subTest(value=value), self.assertRaises(ValueError):
                check_protocol({key: 1}, {key: value}, raw=True)
        with self.assertRaises(ValueError):
            check_protocol({}, configured=1)
