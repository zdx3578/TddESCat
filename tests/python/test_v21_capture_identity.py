from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.v21_capture_identity import STAGES, attempt_ledger, budget, original_case, require_original
from scripts.v21_public25 import batch


class TestCaptureIdentity(unittest.TestCase):
    def test_failed_original_cannot_be_replaced_by_reaudit(self):
        with TemporaryDirectory() as tmp:
            capture = Path(tmp)
            game = "ls20-9607627b"
            path = capture / "diagnostic.json"
            (capture / "identity.json").write_text(json.dumps(dict(game=game, ordinary_action_budget=300)))
            data = dict(environment_run=dict(game_id=game), v18_origin=dict(status="unverified", stage="audit_game"),
                        budget_completed_or_won=False)
            path.write_text(json.dumps(data))
            commands = capture / game / "public/commands"
            commands.mkdir(parents=True)
            cmd = dict(command_id="c1", kind="action", completion="confirmed")
            (commands / "c1.json").write_text(json.dumps(cmd))
            original = original_case(capture, game)
            row = dict(game=game, budget=300, status="audited", stages=dict.fromkeys(STAGES, 0), original=original)
            with self.assertRaises(ValueError):
                require_original(original, game, 300, row)
            data.update(v18_origin=dict(status="verified_bounded_launch", earlier_charges=0), budget_completed_or_won=True)
            path.write_text(json.dumps(data))
            changed = original_case(capture, game)
            with self.assertRaises(ValueError):
                require_original(changed, game, 300, row)
            row["original"] = changed
            require_original(changed, game, 300, row)
            for k in STAGES:
                bad = deepcopy(row)
                bad["stages"][k] = 1
                with self.assertRaises(ValueError):
                    require_original(changed, game, 300, bad)
            (commands / "c1.json").write_text(json.dumps(dict(cmd, before_ref="foreign")))
            with self.assertRaises(ValueError):
                require_original(original_case(capture, game), game, 300, row)

    def test_quarantined_retry_is_charged_once(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i, directory in enumerate(("g/public/commands", "g/transport-retry/public/commands")):
                d = root / directory
                d.mkdir(parents=True)
                for n, kind in enumerate(("reset", "action", "action")):
                    cmd = dict(command_id=str(n), kind=kind,
                               completion="outcome_unknown" if not i and n == 2 else "confirmed")
                    (d / f"{n}.json").write_text(json.dumps(cmd))
            rows = attempt_ledger(root, "g", "transport-retry")
            self.assertEqual([(a["selected"], a["charged_actions"], a["unconfirmed"], a["resets"]) for a in rows],
                             [(False, 2, 1, 1), (True, 2, 0, 1)])
            original = dict(selected="transport-retry", attempts=rows, completed=True,
                            origin=dict(status="verified_bounded_launch", earlier_charges=2))
            status = dict(game="g", budget=4, status="audited", stages=dict.fromkeys(STAGES, 0), original=original)
            require_original(original, "g", 4, status)
            with self.assertRaises(ValueError):
                require_original(original, "g", 3, dict(status, budget=3))
            original["origin"]["earlier_charges"] = 0
            with self.assertRaises(ValueError):
                require_original(original, "g", 4, status)

    def test_profile_and_unfinished_collection(self):
        self.assertEqual(budget(), 300)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root / "settings.toml"
            p.write_text('schema_version=1\nscope="bounded_diagnostics"\nordinary_actions=true\n')
            with patch("scripts.v21_capture_identity.PROFILE", p), self.assertRaises(ValueError):
                budget()
            d = root / "cases"
            d.mkdir()
            (d / "collection-start.json").write_text("{}")
            with self.assertRaisesRegex(ValueError, "Incomplete collection"):
                batch(d, root / "reports")
            self.assertFalse((root / "reports/summary.json").exists())
