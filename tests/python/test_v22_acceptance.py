from copy import deepcopy
import json
from tempfile import TemporaryDirectory
from pathlib import Path
import unittest

from scripts.v22_acceptance import PROFILE, capacity, read, summarize_laws, validate
from scripts.v21_collect import arguments


class V22Acceptance(unittest.TestCase):
    def test_wall_times_only_change_queue_order(self):
        from scripts.v22_acceptance import collection_order, launch_schedule

        games = ["first", "second", "third"]
        work = [(name, object()) for name in games]
        self.assertEqual(launch_schedule(work, None), (work, None))
        with TemporaryDirectory() as folder:
            root = Path(folder)
            for game, end in zip(games, (2, 12, 12)):
                path = root/game/"diagnostic.command.json"
                path.parent.mkdir()
                path.write_text(json.dumps(dict(start_ns=1, end_ns=end, extra="ignored")))
            ordered, schedule = launch_schedule(work, root)
            self.assertEqual(ordered, [work[1], work[2], work[0]])
            self.assertNotIn("ignored", json.dumps(schedule))
            self.assertIs(ordered[0], work[1])
            replies = [dict(game=name) for name, _ in ordered]
            self.assertEqual(collection_order(games, replies), [dict(game=name) for name in games])
            self.assertRaises(ValueError, collection_order, games, replies[:-1])
            self.assertRaises(ValueError, collection_order, games, replies[:-1] + [replies[0]])
            self.assertRaises(ValueError, launch_schedule, [work[0], work[0]], root)
            for start, end in ((1, 1), (2, 1), (True, 2), (1, 2.5)):
                path.write_text(json.dumps(dict(start_ns=start, end_ns=end)))
                self.assertRaises(ValueError, launch_schedule, work, root)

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


class ReviewDelayTests(unittest.TestCase):
    def test_receipt_clock_ignores_resets_and_records_unknown(self):
        from scripts.v22_review_timing import intervals, summarize
        rows = [dict(event=f"e{i}", step=i, action=[1, -1, -1], receipt=i*10, diagnosed=i*10+1,
                     adjudicated=21 if i < 3 else None, reviewed=100) for i in range(1, 4)]
        summary = summarize(intervals(rows))
        self.assertEqual(summary["reviewed"]["lag"], dict(count=3, median=1, p95=2, maximum=2))
        self.assertEqual(summary["adjudicated"]["lag"]["median"], .5)
        self.assertEqual(summary["adjudicated"]["unknown"], 1)
        self.assertEqual(summary["diagnosed"]["elapsed"]["p95_ms"], .000001)
        rows[-1].update(receipt=20, diagnosed=15)
        changed = summarize(intervals(rows))
        self.assertIsNone(changed["reviewed"]["lag"])
        self.assertEqual(changed["diagnosed"]["reasons"]["clock_inversion"], 1)
        self.assertIsNone(summarize([])["reviewed"]["elapsed"])

    def test_first_disposition_cannot_use_an_unrelated_or_earlier_reply(self):
        from scripts.v22_review_timing import linked_dispositions
        rows = [dict(event=f"e{i}", step=i) for i in range(1, 4)]
        first = dict(event="e2", step=2, window=False, status="deferred_by_priority")
        attempt = dict(id="a", submitted_at=1, first_disposition=first)
        deferred = dict(id="q", start=1, origin="e1", attempts=[attempt], owner="history")
        service = dict(id="z", start=1, origin="e1", attempts=["e1", "e3"], owner="service")
        waiting = dict(id="w", start=3, origin="e3", attempts=["e3"], owner="service")
        work = dict(problems=[deferred, service, waiting])
        observed = linked_dispositions(work, rows)
        self.assertEqual([a["first"] and a["first"]["status"] for a in observed],
                         ["deferred_by_priority", "reissued", None])
        for replacement in (dict(event="e3"), dict(step=1, event="e1"), dict(step=3)):
            attempt["first_disposition"] = dict(first, **replacement)
            with self.assertRaisesRegex(ValueError, "premature disposition"):
                linked_dispositions(work, rows)

    def test_timing_reader_binds_sources_and_recomputes_the_summary(self):
        import os
        from scripts.v21_capture_identity import file_digest
        from scripts.v22_health import identity
        from scripts.v22_health_watch import delays
        from scripts.v22_review_timing import ReviewTimes, batch, checked, measure

        root = Path(self.enterContext(TemporaryDirectory()))
        public = root/"public"
        def record(path, data, tick):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data))
            os.utime(path, ns=(tick, tick))

        times, events = ReviewTimes(), []
        chain = None
        times.mark(dict(action={"id": 0}), chain)
        self.assertFalse(times.markers)
        live = root/"grade/step-health"
        for i in (1, 2):
            e = dict(game="g", event=f"e{i}", step=i, action=[6, i, 0], response=f"blob{i}")
            link = dict(e, parent=chain)
            record(public/f"events/e{i}.json", {}, 100*i)
            record(public/f"decisions/c{i}.json", {}, 100*i-5)
            record(live/f"step-{i:06d}.json", link, 100*i+3)
            record(public/f"learning/cognitive-journal/e{i}-adjudication.json", {}, 100*i+7)
            events.append(dict(e, verdict="L", proof="p", settled_at=i, sequence=i, command=f"c{i}"))
            chain = identity(link)
            stamp = dict(event_id=e["event"], action=dict(id=6))
            times.mark(stamp, chain)
            with self.assertRaisesRegex(ValueError, "duplicate review"):
                times.mark(stamp, chain)
        task = dict(id="z", start=1, origin="e1", attempts=["e1", "e2"], owner="service")
        feedback = dict(game="g", ordinary=2, problems=[task])
        evidence = dict(actions=2, events=events, game="g")
        health = dict(game="g", actions=2, chain=chain, evidence=evidence)
        timing = measure(public, evidence, chain, times.markers, feedback=feedback)
        self.assertEqual(timing["by_action"]["6"]["disposition"]["lag"]["maximum"], 1)
        self.assertIsNone(timing["by_action"]["1"]["diagnosed"]["lag"])
        self.assertIn("独立复核", delays(timing["totals"]))
        folder = root/"checks"
        path = folder/"g/review-latency.json"
        record(path, timing, 300)
        record(folder/"g/reflection.json", dict(feedback_effects=feedback), 302)
        attempt = dict(game="g", health=health, public=str(public), review_latency=file_digest(path),
                       reflection=dict(feedback_effects=dict(effects=identity(feedback))))
        self.assertEqual(batch(folder, [attempt])["totals"], timing["totals"])
        os.utime(public/"events/e2.json", ns=(208, 208))
        with self.assertRaisesRegex(ValueError, "no longer matches"):
            batch(folder, [attempt])
        timing["totals"]["reviewed"]["lag"]["median"] = 12
        record(path, timing, 333)
        with self.assertRaisesRegex(ValueError, "changed latency summary"):
            checked(path, file_digest(path), health)
        first = live/"step-000001.json"
        record(first, dict(json.loads(first.read_bytes()), response="other"), 103)
        with self.assertRaisesRegex(ValueError, "unrelated step diagnosis"):
            measure(public, evidence, chain, times.markers)
