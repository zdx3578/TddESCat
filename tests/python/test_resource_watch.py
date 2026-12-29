import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
from threading import Lock
import unittest
from unittest.mock import patch

from tddesc_tools.resource_watch import (Changes, ResourceWatch, SolverPressure, _read_proc, io_scope_changes,
                                         process_metrics, process_tree, query_metrics, review_targets, watch_resources)


class ResourceWatchTests(unittest.TestCase):
    def test_tree_reads_all_tasks_and_distinguishes_partial_records(self):
        def stat(start, threads=1):
            fields = [0]*22
            fields[11:13] = [2, 3]
            fields[17], fields[19], fields[21] = threads, start, 4
            return "1 (name ) has spaces) "+" ".join(map(str, fields))

        files = {}
        for pid, tasks in ((1, [1, 2]), (3, [3])):
            base = f"/proc/{pid}"
            files[f"{base}/stat"] = stat(pid+100, len(tasks))
            files[f"{base}/io"] = "read_bytes: 32\nwrite_bytes: 52\n"
            for tid in tasks:
                prefix = f"{base}/task/{tid}"
                files[f"{prefix}/stat"] = stat(tid+100)
                files[f"{prefix}/io"] = f"read_bytes: {tid*10}\nwrite_bytes: {tid*3}\n"
                files[f"{prefix}/children"] = "3" if tid < 3 else ""
        names = {"/proc/1/task": ["1", "2"], "/proc/3/task": ["3"]}
        with patch("tddesc_tools.resource_watch.os.listdir", side_effect=names.__getitem__), \
                patch("tddesc_tools.resource_watch._read_proc", side_effect=files.__getitem__):
            tree, missing = process_tree(1)
            self.assertFalse(missing)
            self.assertEqual(sorted(tree), [(1, 101), (3, 103)])
            self.assertEqual(tree[1, 101], dict(ticks=5, threads=2, rss=4*os.sysconf("SC_PAGE_SIZE"),
                read=32, write=52, tasks={(1, 101): dict(read=10, write=3), (2, 102): dict(read=20, write=6)}))
            self.assertEqual(tree[3, 103]["tasks"], {(3, 103): dict(read=30, write=9)})
            del files["/proc/1/task/2/io"]
            self.assertEqual(process_tree(1)[1], {"task_io_partial"})
            del files["/proc/3/stat"]
            self.assertEqual(process_tree(1)[1], {"task_io_partial", "process_tree_partial"})

    def test_long_task_children_read_to_end(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"children"
            contents = " ".join(str(i) for i in range(1, 15000))
            path.write_text(contents)
            self.assertEqual(_read_proc(path), contents)

    def test_proc_gate_keeps_elapsed_gap_and_releases_before_gpu(self):
        gate = Lock()

        def tree(pid):
            self.assertTrue(gate.locked())
            return {}, {"task_io_partial"}

        def gpu():
            self.assertFalse(gate.locked())
            return {}

        with tempfile.TemporaryDirectory() as directory, patch("sys.stderr", new=io.StringIO()), \
                patch("tddesc_tools.resource_watch.gpu_metrics", side_effect=gpu), \
                patch("tddesc_tools.resource_watch.process_tree", side_effect=tree), \
                (Path(directory)/"log").open("w+") as stream:
            watch = ResourceWatch(os.getpid(), stream, interval=2, public=None, tree_gate=gate)
            watch.last_success -= 5
            watch.sample()
            self.assertEqual(watch.health()["status"], "inconclusive")
            self.assertEqual(watch.gaps, 1)
            stream.seek(0)
            row = next(json.loads(line) for line in stream)
            self.assertEqual(row["missing"], ["task_io_partial"])
            self.assertGreaterEqual(row["io_accounting"]["tree_wait_ns"], 0)

    def test_query_metrics_require_integer_timing_even_without_pending_identities(self):
        vote = dict(action=[1,-1,-1], attempts=[], total=0, expanded=0, deferred=0)
        decision = dict(action=dict(id=1), count_branch_demand_version=1, count_partition_version=1,
                        scalar_work=dict(version=2, competition=[vote],
                                         physical=dict(evaluations=0,saved=0,calls=0,checks=0),
                                         projection=dict(covered=0,reused=0,rejected=0,verified=0)))
        changes = Changes()
        self.assertEqual(changes.observe(query_metrics(decision)), [])
        stats = dict(postponed=12, restored=12, restore_ns=34567)
        vote.update(attempts=[dict(demand=dict(partition=stats))],total=16,deferred=16)
        metrics = query_metrics(decision)
        self.assertEqual(metrics["ranking.restored.identities"],12)
        self.assertEqual(metrics["ranking.restore.ns"],34567)
        self.assertTrue(all(type(v) is int for k,v in metrics.items() if k.startswith("ranking.")))
        stats.update(postponed=500, restored=200, restore_ns=12_000_000)
        alerts = changes.observe(query_metrics(decision))
        self.assertIn("compare_deferred_identities_and_restoration_cost", review_targets(alerts))
        self.assertEqual({r["metric"] for r in alerts}, {"ranking.postponed.identities",
                         "ranking.unbuilt.identities", "ranking.restored.identities", "ranking.restore.ns"})
        for bad in (0.0, -1):
            stats["restore_ns"] = bad
            with self.assertRaisesRegex(ValueError, "physical costs"):
                query_metrics(decision)

    def test_checkpoint_failure_never_advances_pressure_or_reports_health(self):
        stream = io.StringIO()
        watch = ResourceWatch(os.getpid(), stream, interval=2, public=Path("."))
        watch.samples = 1
        bad = dict(event="e", graph=dict(nodes=8), changes=dict(phase="dispatch"),
                   cognitive_progress=dict(counts=dict(N=1)))
        def fail():
            watch.pressure.changes.observe({"dispatch.nodes": 8, "new.unsupported": 0})
        with patch.object(watch.pressure, "poll", side_effect=fail):
            watch.checkpoints()
        self.assertEqual(watch.pressure.changes.history, {})
        watch.pressure.observe("ok", bad)
        self.assertEqual([json.loads(line)["kind"] for line in stream.getvalue().splitlines()],
                         ["coverage_gap", "checkpoint"])
        self.assertEqual(watch.health()["checkpoint_errors"], 1)
        self.assertEqual(watch.health()["status"], "inconclusive")

    def test_program_selection_requires_coordinates_and_preserves_transfers(self):
        from tddesc_tools.resource_watch import program_metrics
        other = dict(action=[6,1,4], projection=dict(programs=3,transferred=1))
        click = dict(action=[6,4,1], projection=dict(programs=5,transferred=4))
        decision = dict(action=dict(id=6,x=4,y=1), scalar_work=dict(competition=[other]),
                        scalar_supplement=dict(work=dict(competition=[click])))
        metrics = program_metrics(decision)
        self.assertEqual(metrics["projection_programs.candidate.operations"],8)
        self.assertEqual(metrics["projection_programs.selected.operations"],5)
        self.assertEqual(metrics["projection_programs.outside_action.operations"],3)
        self.assertEqual(metrics["projection_programs.transferred.operations"],5)
        self.assertEqual(metrics["projection_programs.selected_transfers.operations"],4)
        self.assertIn("compare_candidate_selected_and_transferred_programs",
                      review_targets([{"metric": k} for k in metrics]))
        with self.assertRaises(ValueError):
            program_metrics(dict(decision, scalar_supplement=None))
        with self.assertRaises(ValueError):
            program_metrics(dict(decision, scalar_work=dict(competition=[click])))
        for changed in (-1, 6, True):
            click["projection"]["transferred"] = changed
            with self.assertRaises(ValueError):
                program_metrics(decision)

    def test_live_query_breakdown_uses_sealed_counts_and_preserves_older_decisions(self):
        decision = dict(effect_declarations_storage=dict(count=198094))
        self.assertEqual(query_metrics(decision), {"action.queries": 198094})
        decision["query_composition"] = dict(queries=198094, count_queries=197670,
                                             role_count_queries=180270, translations=220)
        metrics = query_metrics(decision)
        self.assertEqual(metrics["action.role_count.queries"], 180270)
        self.assertEqual(metrics["action.translation.queries"], 220)
        decision["query_composition"]["role_count_queries"] = 198094
        with self.assertRaises(ValueError):
            query_metrics(decision)

    def test_changes_are_bidirectional_and_track_separate_lanes(self):
        monitor = Changes()
        self.assertFalse(monitor.observe({"action.queries": 1614, "tree.cpu_percent": 90}))
        self.assertFalse(monitor.observe({"host.gpu0.gpu_percent": 10}))
        up, down = monitor.observe({"action.queries": 198094, "tree.cpu_percent": 0})
        self.assertEqual(up["previous"], 1614)
        self.assertEqual((up["direction"], down["direction"]), ("increase", "decrease"))
        self.assertFalse(monitor.observe({"action.queries": 189348}))
        self.assertTrue(monitor.observe({"host.gpu0.gpu_percent": 96}))

    def test_role_count_pressure_routes_a_change_even_with_constant_total(self):
        records = []
        watcher = SolverPressure(Path("."), lambda kind, **data: records.append(dict(kind=kind, **data)))
        for i, roles in enumerate((0, 800)):
            decision = dict(effect_declarations_storage=dict(count=1000), decision_seconds=1,
                            query_composition=dict(queries=1000, count_queries=900,
                                                   role_count_queries=roles, translations=100),
                            task_arbitration={"choice": {"source": "spatial"}})
            raw = json.dumps(decision).encode()
            receipt = dict(action=dict(id=1), command_ref="cmd",
                           dispatch=dict(decision_sha256=hashlib.sha256(raw).hexdigest()))
            epoch = dict(event="e", graph=dict(nodes=1), changes=dict(phase="source_semantics"),
                         cognitive_progress=dict(counts=dict(N=i)))
            with patch("scripts.v14_public_prefix.read_public_file",
                       side_effect=[(json.dumps(receipt).encode(), None), (raw, None)]):
                watcher.observe(str(i), epoch)
        alert, = [r for r in records if r["kind"] == "alert"]
        self.assertEqual(alert["changes"][0]["metric"], "action.role_count.queries")
        self.assertIn("inspect_role_count_expansion", alert["review"])
        self.assertEqual(alert["query_composition"]["translations"], 100)

    def test_projection_and_competition_are_separate_from_receipt_counts(self):
        work = dict(version=2, physical=dict(calls=200, evaluations=16, checks=2, saved=184),
                    projection=dict(covered=96, verified=6, reused=90, rejected=0),
                    competition=[dict(total=2000, expanded=12, deferred=1988)])
        decision = dict(effect_declarations_storage=dict(count=1000), scalar_work=work)
        values = query_metrics(decision)
        self.assertEqual(values["action.queries"], 1000)
        self.assertEqual(values["ranking.expanded.queries"], 12)
        self.assertEqual(values["ranking.deferred.queries"], 1988)
        self.assertEqual(values["ranking.reused.reads"], 90)
        self.assertEqual(values["ranking.evaluation.operations"], 16)
        tracker = Changes()
        tracker.observe(values)
        work["competition"] = [dict(total=2000, expanded=2000, deferred=0)]
        work["physical"].update(evaluations=200, saved=0, checks=0)
        work["projection"].update(covered=0, verified=0, reused=0, rejected=2)
        changes = tracker.observe(query_metrics(decision))
        self.assertEqual(set(review_targets(changes)), {"inspect_competing_predictions",
                         "inspect_meter_projection_and_rejections", "inspect_scalar_evaluation_and_verification"})
        work["projection"]["covered"] = 1
        with self.assertRaises(ValueError):
            query_metrics(decision)

    def test_counts_candidates_separately_and_keeps_phase_ownership(self):
        plan = dict(aliases=94, bodies=6, verified=10, reused_rows=40)
        work = dict(version=2, physical=dict(evaluations=2, saved=1, calls=3, checks=1),
                    projection=dict(covered=0, verified=0, reused=0, rejected=0),
                    competition=[dict(total=100, expanded=12, deferred=88, projection=plan),
                                 dict(total=7, expanded=7, deferred=0)])
        decision = dict(effect_declarations_storage=dict(count=7), scalar_work=work)
        metrics = query_metrics(decision)
        self.assertEqual(metrics["ranking.total.queries"], 107)
        self.assertEqual(metrics["ranking.projection.bodies.rows"], 13)
        self.assertEqual(metrics["ranking.projection.aliases.rows"], 94)
        self.assertEqual(metrics["ranking.projection.reused.rows"], 40)
        self.assertEqual(metrics["action.queries"], 7)
        plan["aliases"] -= 1
        with self.assertRaises(ValueError):
            query_metrics(decision)
        records = []
        watcher = SolverPressure(Path("."), lambda kind, **data: records.append(data))
        watcher.head, watcher.phase = "old", "source_semantics"
        epoch = dict(event="new", graph=dict(nodes=500), cognitive_progress=dict(counts=dict(N=7)),
                     changes=dict(phase="event_fit", examined=40, reachable=90, sealed=800),
                     parent_timing=dict(manifest="old", total_before_publication_ns=4*10**9,
                                        stages_ns=dict(encode_nodes_ns=10**9)))
        watcher.observe("current", epoch)
        values = records[-1]["values"]
        self.assertEqual(values["event_fit.examined.nodes"], 40)
        self.assertEqual(values["event_fit.reachable.nodes"], 90)
        self.assertEqual(values["event_fit.sealed.hits"], 800)
        self.assertEqual(values["source_semantics.encode_nodes.checkpoint_seconds"], 1)
        self.assertNotIn("event_fit.checkpoint_seconds", values)

    def test_reused_pid_never_inherits_physical_io(self):
        old = {(1, 20): dict(rss=200, threads=1, ticks=2, tasks={(1, 20): dict(read=24, write=1)})}
        now = {(1, 21): dict(rss=80, threads=3, ticks=7, tasks={(1, 21): dict(read=48, write=3)})}
        self.assertNotIn("tree.read_bps", process_metrics(now, old, 2))
        now[(1, 20)] = dict(rss=200, threads=1, ticks=3, tasks={(1, 20): dict(read=44, write=7)})
        metrics = process_metrics(now, old, 2)
        self.assertEqual(metrics["tree.read_bps"], 10)
        self.assertEqual(metrics["tree.write_bps"], 3)
        self.assertEqual(metrics["tree.rss_bytes"], 280)

    def test_wait_does_not_bill_child_bytes_to_parent_twice(self):
        parent = (3, 17)
        child = (4, 18)
        old = {parent: dict(rss=1, threads=1, ticks=7, read=1, write=5, tasks={parent: dict(read=1, write=5)}),
               child: dict(rss=2, threads=1, ticks=3, read=12, write=80, tasks={child: dict(read=12, write=80)})}
        now = {parent: dict(rss=1, threads=1, ticks=8, read=17, write=91, tasks={parent: dict(read=5, write=11)})}
        detail = {}
        values = process_metrics(now, old, 2, io_detail=detail)
        self.assertEqual(values["tree.write_bps"], 3)
        self.assertEqual(values["tree.read_bps"], 2)
        self.assertEqual(detail, dict(surviving=1, left=1, entered=0, wait_inclusive_read_bytes=16,
                                      wait_inclusive_write_bytes=86, surviving_read_bytes=4, surviving_write_bytes=6))
        now[parent]["tasks"] = {(3, 21): dict(read=51, write=110)}
        self.assertNotIn("tree.write_bps", process_metrics(now, old, 2))
        now[parent]["tasks"] = {}
        self.assertNotIn("tree.read_bps", process_metrics(now, old, 2))

    def test_unattributed_bytes_alert_is_separate_from_live_rate(self):
        detail = dict(wait_inclusive_write_bytes=8388608, surviving_write_bytes=0)
        self.assertEqual(io_scope_changes(detail, 2), {"write": dict(wait_inclusive=8388608, surviving=0)})
        self.assertFalse(io_scope_changes(dict(detail, surviving_write_bytes=8388608), 2))
        del detail["surviving_write_bytes"]
        self.assertIsNone(io_scope_changes(detail, 2)["write"]["surviving"])
        self.assertFalse(io_scope_changes({}, 2))

    def test_timeout_without_finalization_and_separate_phase_clocks(self):
        records = []
        p = SolverPressure(None, lambda kind, **data: records.append(dict(kind=kind, **data)))
        def observe(step, status):
            epoch = dict(event="event", graph=dict(nodes=100 if step == 1 else 2100),
                         changes=dict(phase="event_fit"),
                         cognitive_progress=dict(counts=dict(N=step), open={"event": dict(status=status)}))
            if step > 1:
                epoch["parent_timing"] = dict(manifest="earlier", total_before_publication_ns=12_000_000_000)
            p.observe(str(step), epoch)
        observe(1, "T")
        p.head, p.phase = "earlier", "dispatch"
        observe(2, "T")
        self.assertEqual(sum(r.get("reason") == "cognitive_timeout" for r in records), 1)
        self.assertEqual(records[-1]["reason"], "solver_work_change")
        self.assertEqual(records[-2]["values"]["dispatch.checkpoint_seconds"], 12)

    def test_missing_sensor_and_stale_marker_do_not_mean_zero_utilization(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            with (path/"log").open("w+") as stream, patch("tddesc_tools.resource_watch.gpu_metrics",
                    side_effect=subprocess.TimeoutExpired("nvidia-smi", 1.5)), patch("sys.stderr", new=io.StringIO()):
                monitor = ResourceWatch(os.getpid(), stream, interval=2, public=path)
                monitor.sample()
                monitor.progress -= 70
                monitor.sample()
                stream.seek(0)
                data = [json.loads(line) for line in stream]
            self.assertIn("gpu_sampler_timeout", {row.get("reason") for row in data})
            self.assertIn("no_new_receipt_or_checkpoint", {row.get("reason") for row in data})
            sample = next(row for row in data if row["kind"] == "sample")
            self.assertIn("host_gpu", sample["missing"])
            self.assertNotIn("host.gpu0.gpu_percent", sample["values"])

    def test_native_sidecar_closes_on_exception(self):
        with tempfile.TemporaryDirectory() as directory, patch("tddesc_tools.resource_watch.gpu_metrics", return_value={}):
            with self.assertRaises(RuntimeError):
                with watch_resources(Path(directory), os.getpid(), "test") as watcher:
                    self.assertIsNotNone(watcher)
                    raise RuntimeError("interruption")
            log, = Path(directory).glob("resources-test-*.jsonl")
            rows = [json.loads(line) for line in log.read_text().splitlines()]
            self.assertEqual([rows[0]["kind"], rows[-1]["kind"]], ["start", "end"])
