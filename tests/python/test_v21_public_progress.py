from pathlib import Path
import json
from tempfile import TemporaryDirectory
import tomllib
import unittest
from unittest.mock import patch

from scripts.v21_public_progress import SUITE, check_manifest, episodes, intervention, progress, split_windows
from scripts.v21_queries import prefix_events


class PublicProgress(unittest.TestCase):
    def manifest(self):
        return dict(game_ids=tomllib.loads(SUITE.read_text())["game_ids"],
                    command_budget="unlimited", ordinary_action_budget="unlimited",
                    wall_clock_budget_seconds=None, execution_mode="native_host", commit="abc", solver_source_sha256="src")

    def test_rejects_diagnostic_and_partial_suites(self):
        manifest = self.manifest()
        self.assertEqual(len(check_manifest(manifest)), 25)
        for field, value in (("command_budget", 301), ("ordinary_action_budget", 300),
                             ("game_ids", manifest["game_ids"][:-1]), ("wall_clock_budget_seconds", 7200)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                check_manifest(dict(manifest, **{field: value}))

    def test_frontier_does_not_close_the_tail_or_extend_a_short_game(self):
        unit = dict(pattern="initial", blockers=[], answers=[], selected=0, changed=False, proposals=0, levels=0,
                    served=0, service=[], action=dict(id=1), changes=[], state="NOT_FINISHED")
        later = dict(unit, pattern="refined", blockers=["missing", "missing"], answers=["separated"],
                     selected=1, changed=True, proposals=2, levels=1, served=1,
                     service=[dict(action=dict(id=i), ready=True, in_round=i==1, reopened=i==2) for i in (1, 2)])
        short = split_windows([unit]*299)
        self.assertFalse(short["reached_300"])
        self.assertFalse(short["windows"][-1]["complete"])
        self.assertIsNone(short["later"]["peak_levels"])
        result = split_windows([unit]*300 + [later])
        self.assertTrue(result["reached_300"])
        self.assertEqual(result["first_300"]["actions"], 300)
        self.assertEqual(result["first_300"]["changed"], 0)
        self.assertEqual(result["later"]["changed"], 1)
        self.assertEqual(result["later"]["blockers"], {"missing": 2})
        self.assertEqual(result["windows"][-1]["first"], 301)
        self.assertEqual(result["windows"][-1]["last"], 301)

    def test_reset_comparison_and_unserved_proposals(self):
        def click(i, x):
            return dict(step=i, pattern="new_input", blockers=[], answers=[], selected=0, changed=False,
                        proposals=1, service=[dict(action=dict(id=2), ready=True, in_round=False, reopened=True)],
                        served=0, action=dict(id=6, x=x, y=3),
                        primary="probe_visible_object", changes=["inputs_changed"], levels=0, state="NOT_FINISHED")

        a = [click(1, 1), dict(click(2, 2), state="GAME_OVER")]
        b = [click(3, 1), click(4, 3)]
        ledger = [dict(event="initial"), *a, dict(event="restart"), *b, dict(event="tail")]
        first, second, empty = episodes(ledger, a+b)
        self.assertEqual(first["game_over_steps"], [2])
        self.assertIsNone(first["same_command_prefix"])
        self.assertEqual(second["same_command_prefix"], 1)
        self.assertEqual((second["first"], second["last"]), (3, 4))
        self.assertEqual(second["primary_when_unserved"], {"probe_visible_object": 2})
        self.assertEqual(second["offered_actions"], {2: 2})
        self.assertEqual(second["dispatched_actions"], {6: 2})
        self.assertEqual(second["candidate_ready"], 2)
        self.assertEqual(second["in_round"], 0)
        self.assertEqual(second["reopened"], 2)
        self.assertEqual(second["reopened_in_round"], 0)
        with self.assertRaisesRegex(ValueError, "proposal history"):
            split_windows([dict(b[0], service=[])])
        self.assertEqual(empty["actions"], 0)
        self.assertIsNone(empty["first"])
        self.assertIsNone(empty["same_command_prefix"])
        with self.assertRaises(ValueError):
            episodes(ledger[1:], a+b)

    def test_pinned_prefix_ignores_later_writes_and_rejects_swap(self):
        with TemporaryDirectory() as temp:
            public = Path(temp)
            events = public / "events"
            events.mkdir()
            event = dict(event_id="e-ff-c000000002", sequence=2, command_ref="c000000002", response_blob="a")
            (events / (event["event_id"]+".json")).write_text(json.dumps(event))
            (events / "e-aa-c000000003.json").write_text("{")
            row = dict(event=event["event_id"], response="a", sequence=2, command="c000000002")
            self.assertEqual(prefix_events(public, [row]), [event])
            for key in row:
                with self.subTest(key=key), self.assertRaises(ValueError):
                    prefix_events(public, [dict(row, **{key: "mismatch"})])
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                prefix_events(public, [row]*3)

    def test_isolated_command_is_not_a_missing_query(self):
        row = dict(step=1, event="e", receipt=dict(action=dict(id=7), public=dict(after=dict(levels_completed=0, state="NOT_FINISHED"))),
                   audit=dict(recursive_discovery=dict(category=dict(target="e", status="isolated"))))
        self.assertEqual(intervention(row, {}, {"e": {"id": 7}})["proposals"], 0)
        row["receipt"]["action"]["id"] = 2
        with self.assertRaisesRegex(ValueError, "Missing"):
            intervention(row, {}, {})
        self.assertTrue(intervention(row, {}, {"e": {"id": 2}})["isolated_dispatch"])
        with self.assertRaisesRegex(ValueError, "Missing"):
            intervention(row, {}, {"e": {"id": 7}})

    def test_pending_and_failed_games_are_not_audited(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = self.manifest()
            (root / "manifest.json").write_text(json.dumps(manifest))
            with patch("scripts.v21_public_progress.inspect", side_effect=[
                    ValueError("detached"), dict(status="audited_prefix", reviewed=299, pending=1, reached_300=False),
                    *[dict(status="no_committed_snapshot")]*23]):
                result = progress(root)
            self.assertEqual(result["errors"], manifest["game_ids"][:1])
            self.assertEqual(result["audited_games"], 1)
            self.assertEqual(result["reviewed"], 299)
            self.assertEqual(result["reached_300"], 0)
