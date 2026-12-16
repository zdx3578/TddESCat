import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tddesc_tools.resource_watch import Changes, ResourceWatch, SolverPressure, process_metrics, watch_resources


class ResourceWatchTests(unittest.TestCase):
    def test_changes_are_bidirectional_and_track_separate_lanes(self):
        monitor = Changes()
        self.assertFalse(monitor.observe({"action.queries": 1614, "tree.cpu_percent": 90}))
        self.assertFalse(monitor.observe({"host.gpu0.gpu_percent": 10}))
        up, down = monitor.observe({"action.queries": 198094, "tree.cpu_percent": 0})
        self.assertEqual(up["previous"], 1614)
        self.assertEqual((up["direction"], down["direction"]), ("increase", "decrease"))
        self.assertFalse(monitor.observe({"action.queries": 189348}))
        self.assertTrue(monitor.observe({"host.gpu0.gpu_percent": 96}))

    def test_reused_pid_never_inherits_physical_io(self):
        old = {(1, 20): dict(rss=200, threads=1, ticks=2, read=24, write=1)}
        now = {(1, 21): dict(rss=80, threads=3, ticks=7, read=48, write=3)}
        self.assertNotIn("tree.read_bps", process_metrics(now, old, 2))
        now[(1, 20)] = dict(rss=200, threads=1, ticks=3, read=44, write=7)
        metrics = process_metrics(now, old, 2)
        self.assertEqual(metrics["tree.read_bps"], 10)
        self.assertEqual(metrics["tree.write_bps"], 3)
        self.assertEqual(metrics["tree.rss_bytes"], 280)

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
