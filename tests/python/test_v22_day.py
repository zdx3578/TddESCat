"""Cold Public25 admission, independent budgets and verified reviewer windows."""
from argparse import Namespace
from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
import tomllib
import unittest
from unittest.mock import patch

from scripts import evaluate_public25, v22_day as day
from scripts.evaluate_public25 import campaign_report


class Day(unittest.TestCase):
    def setUp(self):
        self.path = day.ROOT/"config/v22_public25_day.toml"
        self.settings = tomllib.loads(self.path.read_text())
        self.games = list(map(str, range(25)))
        self.start = 4*10**9
        self.end = self.start + day.DAY*10**9
        self.clock = dict(version=1, state="closed", seconds=day.DAY, clock="monotonic",
                          start_ns=self.start, start_unix=2.0, stop_ns=self.end+1, deadline_ns=self.end,
                          last_admitted_ns=self.end-1, admissions=7, issued=6, paid=6, reason="elapsed",
                          elapsed_ns=self.end+1-self.start)
        self.output = dict(state="NOT_FINISHED", confirmed_actions=6, actions=6, resets=2)

    def valid(self, **kw):
        return day.validate_clock(dict(self.clock, **kw), self.output, day.DAY, self.start-1, self.start+1)

    def test_per_game_clocks_tails_and_early_stop(self):
        self.assertTrue(self.valid())
        short = dict(stop_ns=self.start+99, elapsed_ns=99, last_admitted_ns=self.start+50)
        self.assertFalse(self.valid(reason="solver_stopped", **short))
        for change in (dict(seconds=3600), dict(last_admitted_ns=self.end), dict(deadline_ns=self.end+1),
                       dict(paid=5), dict(admissions=6), dict(state="settled"), dict(elapsed_ns=10),
                       dict(state="failed"), dict(failure="an error"),
                       dict(reason="quarantined"), dict(stop_ns=self.start+99, elapsed_ns=99),
                       dict(reason="win"), dict(start_ns=None), dict(start_unix=float("nan"))):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.valid(**change)
        self.output["state"] = "WIN"
        with self.assertRaises(ValueError):
            self.valid(reason="win")
        self.output["scorecard_win"] = True
        self.assertTrue(self.valid(reason="win", **short))

    def test_profile_matches_common_and_cpus_are_disjoint(self):
        pool = list(range(64)) + list(range(128, 192))
        cpus = day.slots(self.games, 25, pool, self.settings, self.path)
        chunks = [list(map(int, cpu.split(","))) for cpu in cpus]
        self.assertEqual(len(chunks), 25)
        self.assertEqual(sum(chunks, []), pool)
        self.assertEqual({len(group) for group in chunks}, {5, 6})
        for limited in (dict(max_ordinary_actions=50), dict(play_seconds=86399), dict(frozen_evaluation=True)):
            changed = deepcopy(self.settings)
            changed["execution"].update(limited)
            with self.assertRaises(ValueError):
                day.slots(self.games, 25, pool, changed, self.path)
        for games, workers, cores in ((self.games, 24, pool), (self.games[:1]*25, 25, pool),
                                      (self.games, 25, pool[:24])):
            with self.assertRaises(ValueError):
                day.slots(games, workers, cores, self.settings, self.path)

    def test_elapsed_and_all_games_won_are_independent(self):
        rows = [dict(game_id=g, verdict="NOT_WON", timed=dict(complete=True, audited=True,
                      clock=self.clock.copy(), counts={"commands": 6})) for g in self.games]
        self.assertTrue(day.summary(rows)["complete"])
        self.assertEqual(day.summary(rows)["counts"]["commands"], 150)
        campaign = campaign_report(self.games, {r["game_id"]: r for r in rows})
        self.assertEqual(campaign["status"], "FAIL")
        rows[0]["timed"]["clock"]["start_ns"] = self.end+1
        self.assertFalse(day.summary(rows)["complete"])
        rows[0]["timed"] = {"audited": False}
        self.assertEqual(day.summary(rows)["audited"], 24)
        self.assertFalse(day.summary(rows)["complete"])

    def test_review_counts_partial_windows_and_charges_time_once(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            def dump(name, rows):
                (folder/(name+".jsonl")).write_text("".join(json.dumps(row)+"\n" for row in rows))
            dump("ledger", [dict(kind="review", step=5, record=dict(commands=5))])
            dump("bindings", [dict(kind=k, step=i, time_ns=2*i+n, elapsed_ns=i, process_peak_kib=12)
                              for i in range(1, 7) for n, k in enumerate(("issue", "receipt"))])
            dump("costs", [dict(step=6, retained=False, elapsed_ns=3, rows=9)])
            report = dict(counts=dict(commands=6), tail=dict(commands=1))
            a, b, peak, windows = day.intervals(folder, report)
            self.assertEqual((a, b, peak), (2, 3, 12))
            self.assertEqual(windows[0]["cost"], dict(issue_ns=15, receipt_ns=15))
            self.assertEqual(windows[1]["cost"], dict(issue_ns=6, receipt_ns=6,
                             displaced_generation_ns=3, displaced_generation_rows=9))
            self.assertEqual(windows[1]["through"], 6)
            with self.assertRaises(ValueError):
                day.intervals(folder, dict(report, tail={}))
            dump("ledger", [])
            with self.assertRaises(ValueError):
                day.intervals(folder, report)

    def test_original_campaign_calls_each_native_case_once_and_refuses_recharge(self):
        with TemporaryDirectory() as tmp, ExitStack() as stack:
            base = Path(tmp)
            args = Namespace(agent=self.path, output=base/"campaign", workers=25, bundle=base)
            (base/"offline_public_games_manifest.json").write_text("{}")
            (base/"environment_files").mkdir()
            head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=day.ROOT, text=True).strip()

            def prepare(destination, games, *args):
                for game in games:
                    (destination/game/"grade").mkdir(parents=True)
                return self.path, self.path

            def dispatch(case, game, runtime, *, cpu):
                self.assertEqual(case.name, game)
                return dict(verified=True, worker_exit=0, state="NOT_FINISHED", game_id=game)

            for func, value in (("official_bundle", base), ("source_manifest", {"pin": True}),
                                ("verify_compute_profile", {}), ("compute_paths", {}),
                                ("learning_build_identity", {}), ("build_identity", {}),
                                ("worktree_digest", head), ("backend_receipts", {})):
                stack.enter_context(patch.object(evaluate_public25, func, return_value=value))
            stack.enter_context(patch("os.sched_getaffinity", return_value=set(range(80))))
            stack.enter_context(patch.object(day, "clean", return_value=head))
            stack.enter_context(patch.object(day, "launch", return_value="a"*64))
            stack.enter_context(patch.object(day, "reflection", return_value=dict(status="inconclusive")))
            stack.enter_context(patch.object(day, "review", return_value=dict(
                complete=True, audited=True, counts=dict(commands=6), clock=self.clock)))
            stack.enter_context(patch.object(evaluate_public25, "prepare_cases", side_effect=prepare))
            worker = stack.enter_context(patch.object(evaluate_public25, "evaluate_native_case",
                                                      side_effect=dispatch))
            retry = stack.enter_context(patch.object(evaluate_public25, "evaluate_game"))
            with patch("sys.stdout"):
                self.assertEqual(evaluate_public25.evaluate_campaign(args), 1)
            result = json.loads((args.output/"public25.json").read_bytes())
            manifest = json.loads((args.output/"manifest.json").read_bytes())
            self.assertEqual(result["finished"], 25)
            self.assertTrue(result["timed"]["complete"])
            self.assertEqual(result["timed"]["introspection"], {"inconclusive": 25})
            self.assertEqual(result["wins"], 0)
            self.assertEqual(manifest["wall_clock_budget_seconds"], 86400)
            self.assertEqual(manifest["ordinary_action_budget"], "unlimited")
            self.assertFalse(manifest["transport_retry"])
            self.assertEqual({item.args[1] for item in worker.call_args_list}, set(manifest["game_ids"]))
            with self.assertRaises(ValueError):
                evaluate_public25.evaluate_campaign(args)
            self.assertEqual(worker.call_count, 25)
            retry.assert_not_called()

    def test_failed_retest_requires_finished_failure_and_keeps_original_cpu_and_ledger(self):
        with TemporaryDirectory() as tmp, ExitStack() as stack:
            base = Path(tmp)
            old = base/"failed"
            old.mkdir()
            (base/"offline_public_games_manifest.json").write_text("{}")
            (base/"environment_files").mkdir()
            head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=day.ROOT, text=True).strip()
            games = evaluate_public25.read_task(day.ROOT/"config/acceptance/arc_public25.toml")["game_ids"]
            keys = [games[1], games[-2]]
            groups = dict(zip(games, day.slots(games, 25, range(100), self.settings, self.path), strict=True))
            original = dict(scope="cold_public25_day", execution_mode="native_host", transport_retry=False,
                            shared_evidence=False, method_authority=False, official_sources={"pin": True},
                            profile_sha256=day.digest(self.path), wall_clock_budget_seconds=day.DAY,
                            commit="c"*40, command_budget="unlimited", ordinary_action_budget="unlimited",
                            game_ids=games, cpu_assignment=groups)
            (old/"manifest.json").write_text(json.dumps(original))
            rows = {}
            for name in keys:
                (old/name/"grade").mkdir(parents=True)
                (old/name/"public").mkdir()
                closure = dict(game_id=name, verified=False, worker_exit=1, started=True,
                               confirmed_actions=12, timed=dict(complete=False))
                rows[name] = dict(closure, verdict="UNVERIFIED")
                (old/name/"grade/campaign-result.json").write_text(json.dumps(closure))
                (old/name/"public/supervision.json").write_text(json.dumps(
                    dict(implementation_commit=original["commit"], state="FAILED")))
            (old/"public25.json").write_text(json.dumps(campaign_report(games, rows)))

            def prepare(directory, selected, *args):
                self.assertEqual(list(selected), keys)
                for game in selected:
                    (directory/game/"grade").mkdir(parents=True)
                return self.path, self.path

            def dispatch(case, game, runtime, *, cpu):
                self.assertEqual(cpu, groups[game])
                return dict(game_id=game, state="NOT_FINISHED", verified=True, worker_exit=0)

            for func, value in (("official_bundle", base), ("source_manifest", {"pin": True}),
                                ("verify_compute_profile", {}), ("compute_paths", {}),
                                ("learning_build_identity", {}), ("build_identity", {}),
                                ("worktree_digest", head), ("backend_receipts", {})):
                stack.enter_context(patch.object(evaluate_public25, func, return_value=value))
            stack.enter_context(patch("os.sched_getaffinity", return_value=set(range(100))))
            stack.enter_context(patch.object(day, "clean", return_value=head))
            stack.enter_context(patch.object(day, "launch", return_value="a"*64))
            stack.enter_context(patch.object(day, "reflection", return_value=dict(status="verified")))
            stack.enter_context(patch.object(day, "review", return_value=dict(
                complete=True, audited=True, counts=dict(commands=6), clock=self.clock)))
            stack.enter_context(patch.object(evaluate_public25, "prepare_cases", side_effect=prepare))
            worker = stack.enter_context(patch.object(evaluate_public25, "evaluate_native_case", side_effect=dispatch))
            args = Namespace(agent=self.path, output=base/"new", workers=2, bundle=base, failed_from=old)
            for invalid in ([keys[0]]*2, [keys[0], games[3]], [], [keys[0]]):
                args.failed_game = invalid
                with self.assertRaises(ValueError):
                    evaluate_public25.evaluate_campaign(args)
            worker.assert_not_called()
            args.failed_game = keys
            before = {f: day.digest(f) for f in old.rglob("*") if f.is_file()}
            with patch("sys.stdout"):
                self.assertEqual(evaluate_public25.evaluate_campaign(args), 1)
            self.assertEqual(worker.call_count, 2)
            self.assertEqual(before, {f: day.digest(f) for f in old.rglob("*") if f.is_file()})
            self.assertFalse((args.output/"public25.json").exists())
            report = json.loads((args.output/"retest.json").read_bytes())
            launched = json.loads((args.output/"manifest.json").read_bytes())
            self.assertTrue(report["retest_complete"])
            self.assertFalse(report["timed"]["complete"])
            self.assertEqual(launched["game_ids"], keys)
            self.assertEqual(launched["prior_failure"]["commit"], original["commit"])
            self.assertEqual(launched["scope"], "cold_failed_retest")
            self.assertEqual(launched["workers"], 2)
            with self.assertRaises(ValueError):
                evaluate_public25.evaluate_campaign(args)

    def test_launch_must_match_the_pinned_profile_and_actual_case(self):
        with TemporaryDirectory() as tmp:
            case = Path(tmp)/"a"
            (case/"public").mkdir(parents=True)
            (case/"public/agent.toml").write_bytes(self.path.read_bytes())
            (case/"public/arc-source.json").write_text(json.dumps(dict(game_id="a")))
            expected = dict(commit="0"*40, learning_build={"source_sha256": "1"*64},
                            wall_clock_budget_seconds=86400)
            origin = dict(launch_identity="verified", state="FINISHED", implementation_commit=expected["commit"],
                          learning_build=expected["learning_build"], launch_mode="fresh",
                          execution_mode="native_host", config_sha256="b"*64)
            with patch.object(day, "original_run_status", return_value=origin):
                self.assertEqual(day.launch(case, dict(game_id="a"), expected), "b"*64)
                for change in (dict(commit="2"*40), dict(learning_build={}), dict(wall_clock_budget_seconds=1)):
                    with self.assertRaises(ValueError):
                        day.launch(case, dict(game_id="a"), dict(expected, **change))
                with self.assertRaises(ValueError):
                    day.launch(case, dict(game_id="b"), expected)

    def test_failed_worker_records_primary_diagnostic_and_never_receives_credit(self):
        with TemporaryDirectory() as tmp, patch.object(day, "original_run_status", return_value={"state": "FAILED"}):
            case = Path(tmp)
            (case/"grade").mkdir()
            (case/"public").mkdir()
            path = case/"public/play-clock.json"
            path.write_text(json.dumps(dict(self.clock, state="failed", failure="failed dispatch", paid=5)))
            row = day.finish(case, dict(verified=False, game_id="a"), {})
            timed = row["timed"]
            self.assertIn("FAILED", timed["error"])
            self.assertEqual(timed["diagnostic"]["failure"], "failed dispatch")
            self.assertEqual(timed["diagnostic"]["paid"], 5)
            self.assertFalse(timed["audited"] or timed["complete"])
            self.assertEqual(day.summary([row])["unverified"], 1)
            path.write_text("{")
            bad = day.finish(case, dict(verified=False, game_id="a"), {})["timed"]
            self.assertIn("FAILED", bad["error"])
            self.assertIn("diagnostic_error", bad)

    def test_missing_audit_keeps_real_verdict_but_denies_day_credit(self):
        with TemporaryDirectory() as tmp:
            case = Path(tmp)
            (case/"grade").mkdir()
            result = day.finish(case, dict(verified=True, game_id="a", state="NOT_FINISHED"), {})
            self.assertTrue(result["verified"])
            self.assertFalse(result["timed"]["audited"])
            self.assertEqual(result["introspection"]["status"], "missing")
            self.assertEqual(result, json.loads((case/"grade/campaign-result.json").read_bytes()))


if __name__ == "__main__":
    unittest.main()
