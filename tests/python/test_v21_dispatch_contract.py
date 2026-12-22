"""An exception needs both the public measurement and the original open checkpoint."""
import json
import os
from pathlib import Path
from unittest import TestCase

from scripts.v21_dispatch_contract import ASSUMPTION, UNREAD, checked_probe_origin, raw_measurement


class DispatchContract(TestCase):
    def setUp(self):
        self.session = dict(dispatch_registration_version=1, frozen=False, family_audit_version=1, role_binding_version=4)
        self.decision = dict(dispatch_registration_version=1, before_ref="b", action=dict(id=2),
                             isolated_probe=dict(version=1, before="b", unfinished=["a", "c"],
                                                 input="public_legal_actions_and_binding",
                                                 reason="unfinished_endpoint_fit", unread=list(UNREAD)),
                             family_searches=[], role_readout_scopes=[])
        self.prediction = dict(assumptions=[ASSUMPTION], event_reads=["b"], guard_truth="unknown", binding=[],
                               action=dict(id=2), enumeration_complete=False, model_version="public-question")

    def test_refuse_hidden_read_and_spurious_waiver(self):
        def valid(decision, prediction):
            return raw_measurement(self.session, decision, prediction)
        self.assertTrue(valid(self.decision, self.prediction))
        for field in UNREAD:
            with self.subTest(field=field), self.assertRaises(ValueError):
                valid(dict(self.decision, **{field: []}), self.prediction)
        for patch in (dict(event_reads=["b", "a"]), dict(assumptions=[]), dict(action=dict(id=1)),
                      dict(guard_truth="proven"), dict(enumeration_complete=True)):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                valid(self.decision, dict(self.prediction, **patch))
        for patch in (dict(before="c"), dict(unfinished=[]), dict(unfinished=["c", "a"]), dict(unread=[])):
            with self.assertRaises(ValueError):
                valid(dict(self.decision, isolated_probe=dict(self.decision["isolated_probe"], **patch)), self.prediction)
        ordinary = dict(dispatch_registration_version=1)
        self.assertFalse(valid(ordinary, {}))
        self.assertFalse(raw_measurement({}, {}, {}))
        with self.assertRaises(ValueError):
            valid(ordinary, self.prediction)
        with self.assertRaises(ValueError):
            valid({}, {})

    def test_open_receipts_must_match(self):
        progress = dict(completed="a", open={"c": {}, "a": {}}, independent={"before": "b"})
        checked_probe_origin(self.session, self.decision, progress, "b")
        clean = dict(completed="b", open={})
        checked_probe_origin(self.session, {}, clean, "b")
        for change in (dict(progress, independent=None), clean, dict(progress, open={"a": {}})):
            with self.assertRaises(ValueError):
                checked_probe_origin(self.session, self.decision, change, "b")

    def test_julia_declaration(self):
        path = os.getenv("TDDE_ISOLATED_PROBE")
        if not path:
            self.skipTest("Set TDDE_ISOLATED_PROBE from the Julia recovery contract test")
        rows = json.loads(Path(path).read_bytes())
        self.assertTrue(raw_measurement(rows["session"], dict(rows["isolated"], action=dict(id=2)), self.prediction))
        self.assertFalse(raw_measurement(rows["session"], rows["ordinary"], {}))
