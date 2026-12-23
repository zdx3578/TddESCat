"""Preserve independently checked reports at the diagnostic publication boundary."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.v14_public_validation import summarize_capture


class CaptureSummary(unittest.TestCase):
    def test_disabled_empty_and_nonempty_are_distinct(self):
        reports = dict(action_effect_tasks=dict(checked=32), effect_invention=dict(used=0),
                       phase_routes=[], member_observer=dict(eligible=0))
        data = dict(game_id="test", physical_evidence={}, startup={}, per_action=[], timing_seconds={},
                    capability_evidence={}, distinction_uses={}, ordinary_actions=1, progress=0, WIN=False,
                    dispatch_sources={}, P45_confirmed_revisions=[], P46_current_ledger=[], action_parameter_reach={},
                    receipt_hashes=[])
        identity = dict(solver_sources={})
        result = dict(environment_run=dict(capture_seconds=1), solver_sources_at_end={},
                      independent_verification=dict.fromkeys(reports, "forged"))
        with TemporaryDirectory() as tmp, \
                patch("scripts.v18_public_pair.bounded_origin", return_value=dict(status="unverified")), \
                patch("scripts.v18_public_pair.observed_trace", return_value=[]), \
                patch("scripts.v18_public_pair.strategy_digest", return_value="test"):
            root = Path(tmp)
            (root / "agent.toml").write_text("")
            for mask in range(1 << len(reports)):
                active = {k: v for n, (k, v) in enumerate(reports.items()) if mask & (1 << n)}
                summary = summarize_capture(root, identity, result, root, data | active)["summary"]
                self.assertEqual({k: summary[k] for k in reports if k in summary}, active)
