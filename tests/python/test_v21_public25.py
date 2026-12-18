from copy import deepcopy
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.v14_public_prefix import ordered_event_paths
from scripts.v21_native_report import VisibleContrasts, attach_windows, checked_terminal, visual_response
from scripts.v21_public25 import aggregate, batch, inspect_case


def sample():
    row = dict(game="a", commit="rev", build="solver", launch_build="hash", template="policy",
               config="config", overrides={}, state="NOT_FINISHED", win=False, scorecard_sha256="card",
               resets=1, levels=0, target_levels=2,
               diagnostic=dict(budget=1, remaining_budget=1, earlier_charges=0, attempt="initial",
                               unverified_questions=0),
               actions=1, peak=0, unique_clicks=0, menu_opportunities={2: 1, 6: 1},
               action_counts={2: 1}, control={"admitted": 1, "settled": 1},
               queried=dict(actions=1, proposals=1, selected=1, changed=0), windows=[dict(first=1, last=1)],
               trace=[dict(event="e", action={"id": 2}, boundary="continuous", levels=0, previous_level=0,
                           visual="transient_only", contrast={"kind": "first_view", "reference": None}, producer=False,
                           blockers={"unverified_binding": 2}, requests={"local_effect": 2}, changes={"first": 2})])
    domains = {str(i): dict(menus=int(i in (2, 6)), paid=int(i == 2), ready_menus=int(i == 2),
                            offered_menus=int(i == 2), distinct_commands=int(i == 2),
                            parameter_opportunities=4096 if i == 6 else int(i == 2), isolation_violations=0)
               for i in range(1, 8)}
    unit = dict(event="e", action={"id": 2}, boundary="continuous", binding="spatial_forecast")
    coverage = dict(ordinary=1, independent_model_complete=True, observations=[unit], domains=domains,
                    control_opportunities=dict(revisits=0, ready_grants=0, grants_without_reencounter=1,
                                               selections=0, paid=0), windows=[dict(start=1, end=1, domains=domains)])
    verified = dict(game="a", state="NOT_FINISHED", win=False, resets=1,
                    recorded_categories=1, action_coverage_v19=coverage, terminal_diagnosis=True,
                    scoped_control=dict(grants=1, scope_receipts=1, selected_adoptions=0, active_reencounters=0,
                                        eligible_reencounters=0, independently_refuted=0, unread_adoptions=0,
                                        ready_reencounters=0, grants_without_reencounter=1, confirmed_reencounters=0,
                                        independently_supported=0, withdrawals=[]))
    discovery = [dict(category=dict(target="e", phases=2, status="work_limit", conflict=["d", "e"]))]
    return row, verified, discovery


class NativeBatch(unittest.TestCase):
    def test_reencounters_must_match_the_distinct_grants_in_the_menu(self):
        row, verified, discovery = sample()
        verified["scoped_control"]["active_reencounters"] = 1
        with self.assertRaisesRegex(ValueError, "Control opportunities"):
            attach_windows(row, verified, discovery)

    def test_contrast_uses_first_reference_for_each_command_and_view(self):
        index = VisibleContrasts()
        prior = dict(frame=[[[1]]], game_id="g", guid="s", state="NOT_FINISHED",
                     levels_completed=0, available_actions=[6, 1])

        def observe(name, x, frames, *, before=prior, **changes):
            event = dict(event_id=name, action=dict(id=6, x=x, y=0))
            after = dict(before, frame=[[[value]] for value in frames], **changes)
            result = index.observe(event, before, after)
            return result["kind"], result["reference"]

        self.assertEqual(observe("a", 0, [2, 3, 1]), ("first_view", None))
        self.assertEqual(observe("b", 1, [3, 2, 1]), ("new_command_different_process", "a"))
        self.assertEqual(observe("c", 1, [3, 2, 1]), ("repeat_identical", "b"))
        self.assertEqual(observe("d", 1, [3, 1]), ("repeat_different_process", "b"))
        self.assertEqual(observe("e", 2, [2, 3, 1]), ("new_command_identical", "a"))
        self.assertEqual(observe("f", 0, [2, 3, 4]), ("repeat_different_result", "a"))
        self.assertEqual(observe("g", 3, [2, 3, 1], available_actions=[6]), ("new_command_different_result", "a"))
        self.assertEqual(observe("h", 0, [2, 3, 1], before=dict(prior, available_actions=[6])), ("first_view", None))
        self.assertEqual(observe("i", 0, [2, 3, 1], before=dict(prior, available_actions=[1, 6])),
                         ("repeat_identical", "a"))

    def test_contrast_does_not_bridge_isolated_or_discontinuous_receipts(self):
        index = VisibleContrasts()
        prior = dict(frame=[[[1]]], game_id="g", guid="s", state="NOT_FINISHED",
                     levels_completed=0, available_actions=[1, 7])
        for command, change in [(0, {}), (7, {}), (1, dict(guid="other")), (1, dict(levels_completed=1)),
                                (1, dict(state="GAME_OVER")), (1, dict(frame=[[[1, 2]]]))]:
            event = dict(event_id="a", action=dict(id=1))
            self.assertEqual(index.observe(event, prior, prior)["kind"], "first_view")
            boundary = dict(event_id="b", action=dict(id=command))
            self.assertEqual(index.observe(boundary, prior, dict(prior, **change))["kind"], "excluded")

    @patch("scripts.v21_native_report.public_scorecard_win")
    def test_terminal_claims_need_receipt_and_scorecard(self, score):
        final = dict(game_id="a", state="NOT_FINISHED", levels_completed=0, win_levels=2)
        run = dict(requested_game_id="a", learned=dict(final))
        score.return_value = False, "card"
        self.assertFalse(checked_terminal(None, run, final)["win"])
        for key, value in (("state", "WIN"), ("levels_completed", 2), ("win_levels", 3)):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "last public"):
                checked_terminal(None, dict(run, learned=dict(final, **{key: value})), final)
        end = dict(final, state="WIN", levels_completed=2)
        run["learned"] = end
        with self.assertRaisesRegex(ValueError, "Unconfirmed victory"):
            checked_terminal(None, run, end)
        score.return_value = True, "card"
        self.assertTrue(checked_terminal(None, run, end)["win"])
        score.assert_called_with(None, "a", end)

    def test_window_and_environment_must_match_terminal(self):
        row, verified, discovery = sample()
        for field, value in (("state", "WIN"), ("win", True), ("resets", 2), ("game", "b")):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "Window verdict"):
                attach_windows(row, dict(verified, **{field: value}), discovery)
        attach_windows(row, verified, discovery)
        row.update(frozen=False, replay=True)
        identity = dict(game="a", agent_template="policy", launch_build={})
        environment = dict(state="NOT_FINISHED", scorecard_win=True, scorecard_sha256="card",
                           levels=0, target=2, peak_levels=0, resets=1)
        with (
            patch("scripts.v21_public25.load", return_value=identity),
            patch("scripts.v21_public25.read_diagnostic_report", return_value=dict(environment_run=environment)),
            patch("scripts.v21_public25.selected_public"),
            patch("scripts.v21_public25.summarize", return_value=row),
        ):
            with self.assertRaisesRegex(ValueError, "Environment result"):
                inspect_case(Path("."), "a")

    def test_retry_debits_do_not_become_observations(self):
        row, verified, discovery = sample()
        attach_windows(row, verified, discovery)
        row["diagnostic"].update(attempt="transport-retry", budget=5, earlier_charges=4)
        summary = aggregate(["a"], {"a": row}, [], {})
        self.assertTrue(summary["complete"])
        self.assertEqual((summary["actions"], summary["earlier_charges"], summary["charged_actions"]), (1, 4, 5))
        self.assertEqual(summary["retry_games"], 1)
        self.assertEqual(summary["patterns"], {"work_limit": 1})
        self.assertEqual(summary["contrasts"], {"first_view": 1})
        self.assertEqual(summary["games"]["a"]["windows"][0]["contrasts"], summary["contrasts"])
        self.assertEqual(summary["wins"], 0)
        for changed in (dict(attempt="initial"), dict(earlier_charges=5), dict(remaining_budget=2),
                        dict(earlier_charges=3, remaining_budget=2)):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                aggregate(["a"], {"a": dict(row, diagnostic=dict(row["diagnostic"], **changed))}, [], {})
        row["diagnostic"].update(earlier_charges=3, remaining_budget=2)
        with self.assertRaisesRegex(ValueError, "victory"):
            aggregate(["a"], {"a": dict(row, state="WIN")}, [], {})
        row.update(state="WIN", win=True, levels=2, peak=2)
        summary = aggregate(["a"], {"a": row}, [], {})
        self.assertEqual((summary["wins"], summary["charged_actions"]), (1, 4))

    def test_truncated_diagnostic_only_fails_its_game(self):
        with TemporaryDirectory() as temp:
            capture, output = Path(temp) / "cases", Path(temp) / "audit"
            game = "ls20-9607627b"
            directory = capture / game
            directory.mkdir(parents=True)
            (directory / "identity.json").write_text(json.dumps(dict(game=game)))
            (directory / "diagnostic.json.gz").write_bytes(gzip.compress(b"{}")[:-4])
            with patch("scripts.v21_public25.print"):
                self.assertFalse(batch(capture, output))
            summary = json.loads((output / "summary.json").read_bytes())
            self.assertIn(game, summary["errors"])
            self.assertEqual(len(summary["missing"]), 24)

    def test_transient_changes_and_isolation(self):
        event = dict(action=dict(id=6))
        prior = dict(frame=[[[1]]], game_id="g", guid="s", state="NOT_FINISHED", levels_completed=0)
        after = dict(prior, frame=[[[2]], [[1]]])
        self.assertEqual(visual_response(event, prior, after), "transient_only")
        self.assertEqual(visual_response(event, prior, prior), "unchanged")
        self.assertEqual(visual_response(event, prior, dict(after, frame=[[[2]]])), "final_changed")
        self.assertEqual(visual_response(event, prior, dict(after, levels_completed=1)), "level_boundary")
        self.assertEqual(visual_response(dict(action=dict(id=7)), prior, after), "isolated")

    def test_order_by_command_across_guid_changes(self):
        with TemporaryDirectory() as temp:
            events = Path(temp) / "events"
            events.mkdir()
            names = ["e-ffffffffffffffff-c000000002.json", "e-0000000000000000-c000000003.json"]
            for name in reversed(names):
                (events / name).touch()
            self.assertEqual([p.name for p in ordered_event_paths(Path(temp))], names)

    def test_uses_online_status_and_distinct_denominators(self):
        row, verified, discovery = sample()
        attach_windows(row, verified, discovery)
        summary = aggregate(["a", "b"], {"a": row}, ["b"], {})
        self.assertFalse(summary["complete"])
        self.assertEqual(summary["actions"], 1)
        self.assertEqual(summary["blockers"], {"unverified_binding": 2})
        self.assertEqual(summary["patterns"], {"work_limit": 1})
        self.assertEqual(summary["control"]["selected_adoptions"], 0)
        self.assertEqual(summary["queries"]["changed"], 0)
        self.assertEqual(summary["games"]["a"]["windows"][0]["untried"], [6])
        self.assertEqual(summary["parameter_coverage"]["6"]["parameter_opportunities"], 4096)
        self.assertEqual(summary["parameter_coverage"]["6"]["paid"], 0)

    def test_rejects_incomplete_or_detached_windows(self):
        row, verified, discovery = sample()
        with self.assertRaises(ValueError):
            attach_windows(deepcopy(row), verified, [])
        discovery[0]["category"]["target"] = "another"
        with self.assertRaisesRegex(ValueError, "detached"):
            attach_windows(row, verified, discovery)

    def test_rejects_mixed_builds_and_incomplete_census(self):
        a, verified, discovery = sample()
        attach_windows(a, verified, discovery)
        for field in ("commit", "launch_build", "template", "build", "overrides"):
            b = dict(a, game="b")
            b[field] = "other"
            with self.assertRaisesRegex(ValueError, "pool"):
                aggregate(["a", "b"], {"a": a, "b": b}, [], {})
        with self.assertRaisesRegex(ValueError, "census"):
            aggregate(["a"], {"a": dict(a, patterns={})}, [], {})
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            aggregate(["a", "b"], {"a": a}, ["a"], {})
