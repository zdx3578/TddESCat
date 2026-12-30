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
        match.assert_called_once_with(self.template, self.root, "unit", ordinary_cap=5,
                                      diagnostic_overrides=None, search_configuration=None)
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

    def test_exact_option_domain_at_both_ends_of_a_launch(self):
        from scripts.v18_public_pair import check_diagnostic_overrides

        for key in ("withhold_motion_priority_sequence", "withhold_regulation_sequence",
                    "withhold_motion_grant_sequence", "withdraw_click_sequence"):
            selected = {key: 23}
            live = dict(selected, max_ordinary_actions=24)
            check_diagnostic_overrides(selected, live)
            for bad in ({}, {key: True}, {key: -1}, {key: 0}, {key: 2**63}, {key: 22}):
                with self.assertRaises(ValueError):
                    check_diagnostic_overrides(bad, live)
            for changed in (dict(live, frozen_evaluation=True), dict(live, withdraw_scoped_use="other")):
                with self.assertRaises(ValueError):
                    check_diagnostic_overrides(selected, changed)
            with self.assertRaises(ValueError):
                check_diagnostic_overrides({key: 1}, {key: True})
        with self.assertRaises(ValueError):
            check_diagnostic_overrides({"unknown": 23}, {"unknown": 23})

    @patch("scripts.v18_public_pair.bounded_origin")
    @patch("scripts.v14_public_validation.same_public_projection", return_value=True)
    @patch("scripts.v14_public_validation.subprocess.run")
    def test_legacy_handoffs_only_when_absent_from_producer_and_truly_empty(self, blob, match, origin):
        from subprocess import CompletedProcess

        prior = dict(game_id="unit", receipt_hashes=[dict(ref="first")], ordinary_actions=5, scoped_uses={})
        refused = dict(self.original, v18_origin=dict(status="unverified", error="ValueError",
                                                     detail="Unexpected diagnostic override"),
                       effective_template_match=True, independent_verification=prior)
        self.identity.update(diagnostic_overrides={"withhold_motion_priority_sequence": 4}, git_commit="a" * 40)
        origin.return_value = self.origin
        old = b'def audit_game(public): return {"scoped_uses": scoped_audit.report()}'
        blob.return_value = CompletedProcess([], 0, old)
        empty = dict(boundaries=0, paid=0, waiting=0, rows=[])
        new = dict(prior, level_handoffs=empty)

        def read(audit):
            return repeat_failed_audit(self.root, self.identity, refused, self.root, audit, self.template)

        accepted = read(new)
        self.assertEqual(accepted["independent_verification"]["level_handoffs"], empty)
        self.assertNotIn("level_handoffs", prior)
        self.assertEqual(blob.call_args.args[0][-1], self.identity["git_commit"] + ":scripts/v14_public_validation.py")
        for altered in (dict(new, level_handoffs=dict(empty, paid=False)), dict(new, extra=1),
                        dict(new, level_handoffs=dict(empty, rows=[{}])), dict(new, scoped_uses=None),
                        {k: v for k, v in new.items() if k != "receipt_hashes"}):
            with self.assertRaisesRegex(ValueError, "original action audit"):
                read(altered)
        for code, source in ((1, old), (0, b""), (0, old + b', "level_handoffs": True')):
            blob.return_value = CompletedProcess([], code, source)
            with self.assertRaisesRegex(ValueError, "original action audit"):
                read(new)
        self.assertEqual(origin.call_count, 1)

    @patch("scripts.v18_public_pair.bounded_origin")
    @patch("scripts.v14_public_validation.same_public_projection", return_value=True)
    def test_refused_option_requires_exact_original_verdict_and_all_audit_values(self, match, origin):
        audit = dict(game_id="unit", receipt_hashes=[dict(ref="original")], ordinary_actions=5,
                     confirmations=dict(paid=[1, 2]))
        original = dict(self.original, v18_origin=dict(status="unverified", error="ValueError",
                                                     detail="Unexpected diagnostic override"),
                        effective_template_match=True, independent_verification=audit)
        recomputed = dict(audit, confirmations=dict(paid=(1, 2)))
        origin.return_value = self.origin

        def read(prior=original, current=recomputed):
            return repeat_failed_audit(self.root, self.identity, prior, self.root, current, self.template)

        for key in ("withhold_motion_priority_sequence", "withhold_regulation_sequence"):
            self.identity["diagnostic_overrides"] = {key: 4}
            self.assertTrue(read()["budget_completed_or_won"])
            self.assertFalse(original["budget_completed_or_won"])
            for prior in (dict(original, budget_completed_or_won=True), dict(original, effective_template_match=False),
                          dict(original, v18_origin=dict(original["v18_origin"], detail="another error"))):
                with self.assertRaisesRegex(ValueError, "original audit_game"):
                    read(prior)
            for forged in (dict(audit, receipt_hashes=[]), dict(audit, confirmations=dict(paid=[True, 2])),
                           dict(audit, extra=1), dict(audit, game_id="new")):
                with self.assertRaisesRegex(ValueError, "original action audit"):
                    read(current=forged)
        self.identity["diagnostic_overrides"] = {"withdraw_click_sequence": 4}
        with self.assertRaisesRegex(ValueError, "original audit_game"):
            read()
        self.assertEqual(match.call_count, 2)
        self.assertEqual(origin.call_count, 2)
