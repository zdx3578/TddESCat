"""Pressure is a reason to inspect, never a proof of savings or a grant to act."""
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from unittest import TestCase

from scripts.v21_decision_pressure import audit_pressure, decision_evidence
from tddesc_tools.execution_pressure import PhaseReader
from tddesc_tools.review_service import ReviewService


class PressureTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.public = Path(folder.name)
        (self.public / "learning").mkdir()
        self.path = self.public / "learning" / "execution.jsonl"
        self.events = []
        self.records = []

    def decision(self, duration, requests, *, generation="first", root=None):
        index = len(self.events)
        command, before = f"c{index+1}", f"before{index}"
        event = dict(before_ref=before, command_ref=command, event_id=f"e{index}-{command}")
        self.events.append(event)
        start = not self.records or self.records[-1]["generation"] != generation
        for stage in (["startup"] if start else []) + ["observation", "ranking", "spatial", "programs",
                                                        "arbitration", "prediction", "seal"]:
            prev = self.records[-1] if self.records else None
            work = {}
            elapsed = 1
            if prev and prev["stage"] == "programs":
                work = dict(numeric_read_requests=requests, **(root or {}))
                elapsed = duration
            if stage == "ranking":
                work = dict(numeric_read_requests=2)
            row = dict(stage=stage, generation=generation, command=command, before=before,
                       sequence=1 if start else prev["sequence"]+1,
                       monotonic_ns=0 if start else prev["monotonic_ns"]+elapsed,
                       counters=work, previous_ns=None if start else elapsed, calls=[])
            self.records.append(row)
            start = False
        self.path.write_text("".join(json.dumps(r)+"\n" for r in self.records))
        return event

    def test_previous_stage_local_reads_and_generation(self):
        self.decision(10, 5)
        r = PhaseReader(self.public)
        r.refresh()
        self.decision(11, 1)
        self.decision(1, 11)
        self.decision(20, 12, root=dict(program_root_rankings_computed=1, program_root_rankings_reused=3,
                                      program_root_numeric_requests=8, program_root_numeric_requests_skipped=24))
        self.decision(41, 40, generation="restart")
        r.refresh()
        reports = decision_evidence(self.path.read_bytes().splitlines())
        self.assertEqual(r.decisions.reports, reports)
        self.assertEqual([x["focus"] for x in reports.values()], [None, None, None, "programs", None])
        case = reports["c4", "before3"]
        self.assertEqual((case["requests"], case["elapsed_ns"]), (14, 25))
        row = case["stages"][3]
        self.assertEqual((row["prior"], row["median_ns"], row["median_requests"]), (3, 10, 5))
        self.assertEqual((row["root"]["skipped"], row["root"]["saved_ns"]), (24, None))
        self.assertEqual(reports["c5", "before4"]["stages"][3]["prior"], 0)

    def test_program_projection_filters_ids_without_claiming_numeric_savings(self):
        counters = dict(program_private_rankings=2, program_menu_ids=8, program_excluded_ids=6,
                        program_ranked_ids=2, program_projected_rankings=2)
        self.decision(9, 5, root=counters)
        r = PhaseReader(self.public)
        r.refresh()
        independent = decision_evidence(self.path.read_bytes().splitlines())
        self.assertEqual(r.decisions.reports, independent)
        root = independent["c1", "before0"]["stages"][3]["root"]
        self.assertEqual(root["demand"], dict(calls=2, available_ids=8, evaluated_ids=2, excluded_ids=6))
        self.assertEqual((root["skipped"], root["saved_ns"]), (0, None))
        for change in (dict(program_menu_ids=9), dict(program_private_rankings=1), dict(program_excluded_ids=-2)):
            self.decision(7, 4, root=dict(counters, **change))
            with self.assertRaisesRegex(ValueError, "demand"):
                PhaseReader(self.public).refresh()
            with self.assertRaisesRegex(ValueError, "demand"):
                decision_evidence(self.path.read_bytes().splitlines())
            self.events.pop()
            del self.records[-7:]

    def test_false_savings_and_mixed_scope_rejected(self):
        self.decision(2, 4, root=dict(program_root_rankings_computed=1, program_root_rankings_reused=3,
                                    program_root_numeric_requests=3, program_root_numeric_requests_skipped=8))
        with self.assertRaisesRegex(ValueError, "reuse"):
            PhaseReader(self.public).refresh()
        with self.assertRaisesRegex(ValueError, "reuse"):
            decision_evidence(self.path.read_bytes().splitlines())
        self.records[4]["before"] = "unknown"
        with self.assertRaisesRegex(ValueError, "Mixed"):
            decision_evidence(map(json.dumps, self.records))

    def test_priority_moves_only_periodic_check_once_per_window(self):
        output = StringIO()
        service = ReviewService(self.public, dict(max_workers=1), output, None)
        service.log("start", decision_pressure_version=1)
        child = type("Worker", (), {"pid": 1})()
        for i in range(6):
            ev = self.decision(10+i, 10+i)
            ref = ev["event_id"]
            key = "dispatch/" + ref
            task = dict(kind="dispatch", event=ref, previous=ev["before_ref"])
            service.submit(key, task)
            service.actions.append(ref)
            service.inspect_decision(ev)
            self.assertEqual(service.queue.popleft(), (key, task, False))
            service.workers[child] = dict(ready=True, active=(key, task, False), attempt=i, since=monotonic())
            service.result(child, dict(attempt=i, result={"status": "verified"}, cpu=.1, elapsed=.2))
        self.assertEqual(list(service.rotation), ["dispatch/"+service.actions[i] for i in [5, 1, 0, 2, 3, 4]])
        rows = list(map(json.loads, output.getvalue().splitlines()))

        def audit(log):
            return audit_pressure(self.public, log, service.actions, service.tasks, True)
        report = audit(rows)
        self.assertEqual((report["prioritized"], report["rechecked"]), (2, 0))
        with self.assertRaisesRegex(ValueError, "Dropped"):
            audit([r for r in rows if r["kind"] != "priority_recheck"])
        with self.assertRaisesRegex(ValueError, "Missing"):
            audit([r for r in rows if r["kind"] != "decision_pressure"])
        sample = next(r for r in rows if r["kind"] == "decision_pressure")
        sample["profile"]["elapsed_ns"] += 1
        with self.assertRaisesRegex(ValueError, "Changed"):
            audit(rows)
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            audit_pressure(self.public, rows, [], {}, False)
        self.assertIsNone(audit_pressure(self.public, [dict(kind="start")], [], {}, False))

    def test_no_complete_ranking_requires_independent_probe_checkpoint(self):
        ref = "e-c1"
        row = dict(kind="decision_pressure", version=1, before="b", event=ref, command="c1", profile=None,
                   priority=None)
        ledger = [dict(kind="start", decision_pressure_version=1), row]
        (self.public/"decisions").mkdir()
        (self.public/"decisions"/"c1.json").write_text(json.dumps(
            dict(command_id="c1", before_ref="b", timing_seconds=dict(observation=1.2))))
        def audit():
            return audit_pressure(self.public, ledger, [ref], {"dispatch/"+ref: dict(previous="b")}, True)
        self.path.write_text("")
        with self.assertRaisesRegex(ValueError, "lost"):
            audit()
        self.path.write_text(json.dumps(dict(generation="g", stage="probe_checkpoint", command="c1", before="b"))+"\n")
        report = audit()
        self.assertFalse(report["actions"][0]["measured"])
        self.assertEqual(report["actions"][0]["scope"], "isolated_probe")

    def test_reuse_not_interpreted_as_construction(self):
        from tddesc_tools.execution_pressure import investigations
        profile = dict(exclusive_ns={}, work=dict(program_root_numeric_requests=3, program_root_rankings_reused=10,
                                                  numeric_read_requests=4, program_root_numeric_requests_skipped=30,
                                                  program_root_rankings_computed=1))
        self.assertEqual({(i["kind"], i["source"]) for i in investigations(profile, [], 0)},
                         {("request", "numeric_read_requests"), ("construction", "program_root_rankings_computed")})

    def test_growing_unfinished_forecast_does_not_create_a_second_decision(self):
        from scripts.v21_decision_pressure import decision_evidence
        from tddesc_tools.resource_watch import execution_tail
        self.decision(1, 2)
        self.decision(17, 7)
        last = self.records[-3:]
        self.records = self.records[:-3]
        base = self.records[-1]
        for elapsed, volume in [(10**9, 3), (3*10**9, 5)]:
            record = dict(base, program_sample=dict(start_ns=base["monotonic_ns"], elapsed_ns=elapsed),
                          previous_ns=base["monotonic_ns"]+elapsed-self.records[-1]["monotonic_ns"],
                          monotonic_ns=base["monotonic_ns"]+elapsed,
                          sequence=len(self.records)+1, counters={"numeric_read_requests": volume})
            self.records.append(record)
        self.path.write_text("".join(json.dumps(r)+"\n" for r in self.records))
        output = StringIO()
        service = ReviewService(self.public, dict(max_workers=1), output, None)
        service.phases.refresh()
        reports = list(map(json.loads, output.getvalue().splitlines()))
        self.assertEqual([(r["elapsed_ns"], r["requests"], r["review"]) for r in reports],
                         [(10**9, 3, "inspect_repeated_work"), (3*10**9, 8, "inspect_repeated_work")])
        self.assertTrue(all(r["kind"] == "program_progress" and not r["terminal"] for r in reports))
        self.assertEqual(len(service.phases.decisions.reports), 1)
        self.assertEqual(execution_tail(self.public)["interval_numeric_requests"], 5)
        with self.path.open("a") as stream:
            for row in last:
                row["monotonic_ns"] += 3*10**9
                row["sequence"] += 2
                stream.write(json.dumps(row)+"\n")
        service.phases.refresh()
        progress = []
        sealed = decision_evidence(self.path.read_bytes().splitlines(), progress=progress)
        self.assertEqual(sealed, service.phases.decisions.reports)
        self.assertEqual([r["requests"] for r in progress], [3, 8])
        self.assertEqual((sealed["c2","before1"]["requests"], sealed["c2","before1"]["elapsed_ns"]),
                         (17,3*10**9+22))
        with self.assertRaisesRegex(ValueError, "Unexpected program sample"):
            decision_evidence(self.path.read_bytes().splitlines())
        self.records[-1]["program_sample"]["elapsed_ns"] -= 1
        with self.assertRaisesRegex(ValueError, "sample clock"):
            decision_evidence(map(json.dumps, self.records), progress=[])
