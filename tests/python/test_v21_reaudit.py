"""A new report must never turn a bad launch or a contradictory verdict into a pass."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.v14_public_validation import repeat_failed_audit


class RecheckBoundary(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.template = self.root / "template.toml"
        self.template.write_bytes(b"[execution]\n")
        self.identity = dict(agent_template=sha256(self.template.read_bytes()).hexdigest(), game="unit")
        failed = dict(error="IndexError", detail="tuple index out of range")
        self.original = dict(environment_run=dict(budget_ordinary_actions=5), independent_verification=failed,
                             v18_origin=dict(status="unverified", stage="audit_game", **failed),
                             budget_completed_or_won=False)
        self.origin = dict(status="verified_bounded_launch", attempt_completed_or_won=True)

    def read(self, result=None):
        return repeat_failed_audit(self.root, self.identity, self.original if result is None else result,
                                   self.root, dict(ordinary_actions=5), self.template)

    @patch("scripts.v18_public_pair.bounded_origin")
    @patch("scripts.v14_public_validation.same_public_projection", return_value=True)
    def test_recheck_cannot_replace_or_modify_a_report(self, match, origin):
        saved = deepcopy(self.original)
        origin.return_value = self.origin
        check = self.read()
        self.assertTrue(check["budget_completed_or_won"])
        self.assertEqual(saved, self.original)
        self.assertNotIn("error", check["independent_verification"])
        for bad in (check, dict(saved, effective_template_match=False),
                    dict(saved, budget_completed_or_won=True), dict(saved, independent_verification={}),
                    dict(saved, v18_origin=dict(saved["v18_origin"], stage="environment"))):
            with self.assertRaisesRegex(ValueError, "original audit_game"):
                self.read(bad)
        match.assert_called_once_with(self.template, self.root, "unit", ordinary_cap=5, diagnostic_overrides=None)
        origin.assert_called_once()

    @patch("scripts.v18_public_pair.bounded_origin")
    @patch("scripts.v14_public_validation.same_public_projection", return_value=True)
    def test_original_launch_template_and_attempt_are_mandatory(self, match, origin):
        for failed in (dict(self.origin, status="unverified_replay"),
                       dict(self.origin, status="different_commit"),
                       dict(self.origin, attempt_completed_or_won=False)):
            origin.return_value = failed
            with self.assertRaisesRegex(ValueError, "original launch"):
                self.read()
        match.return_value = False
        with self.assertRaisesRegex(ValueError, "configuration"):
            self.read()
        match.return_value = True
        self.template.write_bytes(b"[changed]\n")
        with self.assertRaisesRegex(ValueError, "configuration"):
            self.read()
        self.assertEqual(origin.call_count, 3)
