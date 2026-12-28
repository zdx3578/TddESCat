from copy import deepcopy
import json
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest

from scripts.v22_acceptance import PROFILE, capacity, read, summarize_laws, validate
from scripts.v21_collect import arguments


class V22Acceptance(unittest.TestCase):
    def test_law_summary_reads_the_actual_json_encoding(self):
        with TemporaryDirectory() as d:
            report = Path(d)
            ledger = report/"one"/"receipts"
            ledger.mkdir(parents=True)
            (ledger/"law_history.json").write_text('{"laws": {}, "unique": 0}')
            totals = summarize_laws(report, [dict(game="one")])
            self.assertEqual(totals["shared_laws"], 0)
            self.assertEqual(json.loads((report/"stability.json").read_bytes())["games"], 1)

    def test_frozen_search(self):
        spec = read(PROFILE)
        validate(PROFILE, spec)
        for section, field, value in (("search", "max_action_coordinates", 511),
                                      ("search", "allow_full_frame_context", False),
                                      ("search", "history_lengths", [0]),
                                      ("resources", "mode", "isolated"),
                                      ("stages", "public50", 49), ("stages", "public300", 305),
                                      ("versions", "cap", "0.1")):
            attempt = deepcopy(spec)
            attempt[section][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate(PROFILE, attempt)

    def test_one_budget_per_complete_main_loop(self):
        profile = read(PROFILE)
        for stage in ("public50", "public300"):
            period = profile["stages"][stage]
            solver = PROFILE.parent/profile["solver"]
            cmd = arguments("diagnostic", "id", Path("out"), Path("check"),
                            bundle=Path("bundle"), limit=period, agent=solver)
            self.assertEqual(cmd[3:6], ["-m", "scripts.v14_public_validation", "diagnostic"])
            self.assertEqual(cmd[cmd.index("--agent")+1], str(solver))
            self.assertEqual(int(cmd[cmd.index("--budget")+1]), period)
            self.assertNotIn("max_ordinary_actions", read(solver)["execution"])
            self.assertNotIn("--julia-opt-level", cmd)

    def test_capacity_only_changes_parallelism(self):
        policy = read(PROFILE)["resources"]
        cpu = dict(cores=8, available=200 << 30)
        ram = dict(cores=128, available=39 << 30)
        self.assertEqual(capacity(policy, cpu, None, "public50"), 2)
        self.assertEqual(capacity(policy, ram, 20, "public300"), 3)
        self.assertEqual(capacity(policy, ram, 1, "public50"), 1)
        with self.assertRaises(ValueError):
            capacity(policy, ram, -1, "public50")
        with self.assertRaises(ValueError):
            capacity(policy, dict(cpu, available=6 << 30), 1, "regression")

    def test_peak_changes_refill_only(self):
        from scripts.v22_acceptance import admission_limit
        policy = read(PROFILE)["resources"]
        low = policy["reserve_gib"] + policy["per_game_gib"]
        large = policy["reserve_gib"] + policy["peak_tree_gib"]
        self.assertEqual(admission_limit(policy, (low << 30)-1, 25), 0)
        self.assertEqual(admission_limit(policy, low << 30, 25), 1)
        self.assertEqual(admission_limit(policy, large << 30, 25), 1)
        self.assertEqual(admission_limit(policy, (large + 14) << 30, 25), 3)
        self.assertEqual(admission_limit(policy, (large + 14) << 30, 2), 2)
        self.assertEqual(admission_limit(policy, 1024 << 30, 6), 6)
        with self.assertRaisesRegex(ValueError, "estimates"):
            admission_limit(dict(policy, peak_tree_gib=0), 10 << 30, 2)

    def test_pressure_waits_without_reissuing_or_reordering_games(self):
        from concurrent.futures import Future
        from unittest.mock import patch
        from scripts.v22_acceptance import dispatch_public, run_game

        class Pool:
            def __init__(self):
                self.jobs = []

            def submit(self, func, item):
                self.jobs.append((func, item))
                future = Future()
                future.set_result(dict(game=item[0], charge=item[1]))
                return future

        def last_first(futures, **_):
            # Complete one worker, starting with the last dispatched game.
            chosen = next(reversed(futures))
            return {chosen}, set(futures)-{chosen}

        with TemporaryDirectory() as d:
            journal, pool = Path(d)/"dispatch.json", Pool()
            work = [(game, 300) for game in ("a", "b", "c", "d", "e")]
            readings = [dict(available=gib << 30) for gib in (12, 97, 9, 22, 110)]
            with (patch("scripts.v22_acceptance.resources", side_effect=readings),
                  patch("scripts.v22_acceptance.sleep") as pause,
                  patch("scripts.v22_acceptance.wait", side_effect=last_first)):
                result = dispatch_public(pool, work, 3, read(PROFILE)["resources"], journal)
            pause.assert_called_once()
            self.assertEqual(pool.jobs, [(run_game, item) for item in work])
            self.assertEqual(result, [dict(game=g, charge=n) for g, n in work])
            raw = json.loads(journal.read_bytes())
            self.assertEqual(raw["completed"], list("cbaed"))
            self.assertEqual([r["start"] for r in raw["decisions"]], [[], list("abc"), [], [], list("de")])
            self.assertEqual([r["active"] for r in raw["decisions"]], [0, 0, 2, 1, 0])

    def test_dispatch_rejects_crossed_results(self):
        from concurrent.futures import ThreadPoolExecutor
        from unittest.mock import patch
        from scripts.v22_acceptance import dispatch_public
        with TemporaryDirectory() as d, ThreadPoolExecutor(max_workers=1) as pool:
            with (patch("scripts.v22_acceptance.resources", return_value=dict(available=100 << 30)),
                  patch("scripts.v22_acceptance.run_game", return_value=dict(game="foreign")),
                  self.assertRaisesRegex(ValueError, "Misrouted")):
                dispatch_public(pool, [("original", 50)], 1, read(PROFILE)["resources"], Path(d)/"dispatch.json")

    def test_native_collector_pid_and_order(self):
        import os
        from scripts.v22_acceptance import collectors
        with collectors(2) as processes:
            self.assertNotEqual(processes.submit(os.getpid).result(), os.getpid())
            self.assertEqual(list(processes.map(abs, [-4, -1, -2], chunksize=1)), [4, 1, 2])

    def test_collector_reports_unverified_attempts(self):
        import tempfile
        from unittest.mock import patch
        from scripts.v22_acceptance import run_game
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root/"x").mkdir()
            with patch("scripts.v22_acceptance.collect_one", return_value=dict(status="unsealed")):
                r = run_game(("x", root, root, root, {}, 56))
                self.assertEqual(r, {"status": "unsealed"})
                self.assertTrue((root/"x/status.json").exists())
