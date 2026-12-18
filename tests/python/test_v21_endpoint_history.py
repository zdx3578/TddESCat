"""A declared endpoint guard cannot infer history across ACTION7."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.check_v13_process import public_response
from scripts.v14_public_validation import (
    checked_endpoint_history_reinterpretations, transition_condition_continuous, transition_condition_history,
)
from scripts.v21_queries import check_protocol
from tests.bench.v14_construction_process import guard_reader
from tests.python.test_v21_prefix_isolation import fixture


class EndpointHistory(unittest.TestCase):
    def test_new_and_legacy_histories(self):
        receipt = fixture()[6]
        allowed = set("abcdefg")
        for typed in (False, True):
            def read(current, **kwargs):
                return transition_condition_history(current, 3, receipt, allowed, receipts=typed, **kwargs)

            self.assertEqual(len(read("f")), 3)
            self.assertEqual(len(read("f", command=1)), 1)
            self.assertEqual(read("f", command=7), [])
            self.assertEqual(read("e", command=1), [])
        event, actual = receipt("e")
        self.assertTrue(transition_condition_continuous(event, receipt("d")[1], actual))
        with self.assertRaisesRegex(ValueError, "Isolated endpoint"):
            checked_endpoint_history_reinterpretations(receipt("g")[0], dict(
                history_reinterpretations=[dict(event="e")],
                history_refinement=dict(status="refined", evidence=["c", "d"], context="scene", width=2, receipts=True)
            ), receipt, isolated_history=True)

    def test_binding_versions(self):
        marker = "endpoint_history_version"
        session = dict(unified_cognition_version=1, endpoint_history_version=1)
        normal = dict(session, query_batch={"transfer": False})
        for raw, decision in ((False, normal), (True, session)):
            check_protocol(session, decision, raw)
            with self.assertRaisesRegex(ValueError, "endpoint history version"):
                check_protocol(session, {k: v for k, v in decision.items() if k != marker}, raw)
            with self.assertRaisesRegex(ValueError, "endpoint history version"):
                check_protocol(dict(unified_cognition_version=1), decision, raw)
            for version in (None, False, True, 1.0, 2):
                with self.assertRaisesRegex(ValueError, "endpoint history version"):
                    check_protocol(session, dict(decision, endpoint_history_version=version), raw)
                with self.assertRaisesRegex(ValueError, "endpoint history version"):
                    check_protocol(dict(session, endpoint_history_version=version))

    def test_guard_reader_respects_capture_protocol(self):
        receipt = fixture()[6]
        events = {key: receipt(key)[0] for key in "abcdefg"}
        with TemporaryDirectory() as directory, patch(
                "tests.bench.v14_construction_process.public_response",
                side_effect=lambda _, row: receipt(row["event_id"])[1]):
            public = Path(directory)
            path = public / "learning/session.json"
            path.parent.mkdir()
            atom = dict(atom=["public_action_suffix", [5]], required=True)
            operand = dict(before="d", history_reads=["d"])
            for version in ({}, {"endpoint_history_version": 1}):
                path.write_text(json.dumps(version))
                read, *_ = guard_reader(public, events)
                self.assertIs(read(atom, "e", operand), None if version else True)
                events["e"]["action"]["id"] = 1
                self.assertIs(read(atom, "e", operand), True)
                events["e"]["action"]["id"] = 7

    @unittest.skipUnless(os.environ.get("TDDE_AR25_PREFIX") and os.environ.get("TDDE_BP35_PREFIX"),
                         "Optional archived AR25 and BP35 receipts")
    def test_verified_public_endpoints(self):
        for var, prefix, seq, previous in (("TDDE_AR25_PREFIX", "e-ff3dd39b6eace367", 23, 6),
                                           ("TDDE_BP35_PREFIX", "e-5930c4120e399e57", 78, 4)):
            public = Path(os.environ[var])

            def receipt(ref):
                row = json.loads((public / "events" / (ref + ".json")).read_bytes())
                return row, public_response(public, row)

            event, _ = receipt(f"{prefix}-c{seq:09}")
            self.assertEqual(event["action"], {"id": 7})
            ref = event["before_ref"]
            self.assertEqual(transition_condition_history(ref, 1, receipt, {ref}), [previous])
            self.assertEqual(transition_condition_history(ref, 1, receipt, {ref}, command=7), [])
            self.assertEqual(transition_condition_history(ref, 1, receipt, {ref}, command=7, receipts=True), [])
