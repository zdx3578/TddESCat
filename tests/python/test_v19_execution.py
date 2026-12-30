import json
from pathlib import Path
from tempfile import TemporaryDirectory
from copy import deepcopy
import unittest
from scripts.v19_execution import execution_intervals


class ExecutionTests(unittest.TestCase):
    def test_partial_worker_timing(self):
        def observed(**counts):
            call = dict(worker="a", operation="sample_circuit", status="completed", counts=counts)
            start = dict(generation="g", command="c", before="b", monotonic_ns=5, sequence=1,
                         previous_ns=None, counters={}, calls=[], stage="startup")
            end = dict(start, sequence=2, previous_ns=4, monotonic_ns=9, calls=[call], stage="closed")
            return execution_intervals([start, end], {"c": "b"})["bridge"][0]["missing_service_reports"]

        self.assertEqual(observed(calls=2), 2)
        self.assertEqual(observed(calls=2, service_ns=0, service_reports=1), 1)
        self.assertEqual(observed(calls=2, service_ns=5, service_reports=2), 0)
        for invalid in [dict(service_ns=0), dict(service_reports=1),
                        dict(service_ns=1, service_reports=3), dict(service_ns=False, service_reports=1)]:
            with self.assertRaises(ValueError):
                observed(calls=2, **invalid)

    def test_query_mass_counters_are_work_not_timing(self):
        from scripts.v19_reflection_audit import checked_bridge_profile
        from tddesc_tools.execution_pressure import bridge_group, bridge_profile

        a = dict(generation="g", command="1", before="a", monotonic_ns=9, sequence=1,
                 previous_ns=None, counters={}, calls=[], stage="startup")
        counts = dict(calls=1, service_reports=1, service_ns=1,
                      mass_reports=1, mass_calls=4, mass_blocks=2, mass_values=18, mass_padding=240)
        call = dict(worker="w", operation="query_circuit", status="completed", counts=counts)
        b = dict(a, sequence=2, monotonic_ns=11, previous_ns=2, calls=[call], stage="closed")
        row = execution_intervals([a, b], {"1": "a"})
        self.assertEqual(row["circuit_work"]["mass_values"], 18)
        self.assertEqual(row["bridge"][0]["measurements"], {"service_ns": 1, "calls": 1, "service_reports": 1})
        profile = dict(bridge_timing=bridge_profile([bridge_group(a, call)]))
        checked_bridge_profile(profile, 2, [(a, call)])
        for bad in (dict(call, operation="sample_circuit"), dict(call, counts=dict(counts, mass_padding=239)),
                    dict(call, counts=dict(counts, mass_reports=2)), dict(call, counts=dict(counts, extra=1)),
                    dict(call, counts={k: v for k, v in counts.items() if k != "mass_calls"})):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    execution_intervals([a, dict(b, calls=[bad])], {"1": "a"})
                with self.assertRaises(ValueError):
                    checked_bridge_profile(profile, 2, [(a, bad)])

    def test_cutoff_belongs_to_previous_interval(self):
        a = dict(generation="g", command="1", before="a", monotonic_ns=9, sequence=1,
                 previous_ns=None, counters={}, calls=[], stage="startup")
        call = dict(worker="w", operation="train_circuit", status="completed", counts=dict(calls=2))
        b = dict(a, sequence=2, command="2", before="b", monotonic_ns=11, previous_ns=2,
                 counters={"early": 10}, calls=[call], stage="learning")
        c = dict(b, sequence=3, monotonic_ns=13, previous_ns=2, counters={"late": 8}, stage="closed")
        rows = [a, b, c, dict(a, generation="later", command="3")]
        first = execution_intervals(rows, {"1": "a"})
        self.assertEqual(first["stage_ns"], {"1": {"startup": 2}})
        self.assertEqual(first["work"], {"early": 10})
        self.assertEqual(first["bridge"][0]["missing_service_reports"], 2)
        self.assertEqual(first["ended"], {"g": "closed"})
        self.assertEqual(execution_intervals(rows, {"2": "b"})["work"], {"late": 8})
        self.assertEqual(execution_intervals(rows, {})["bridge"], [])

    def test_restart_and_sealing(self):
        a = dict(generation="a", command="c", before="b", monotonic_ns=5, sequence=1,
                 previous_ns=None, counters={}, calls=[], stage="startup")
        b = dict(a, monotonic_ns=12, sequence=2, previous_ns=7, stage="seal")
        d = dict(a, generation="d")
        e = dict(b, generation="d", stage="closed")
        result = execution_intervals([a, b, d, e], {"c": "b", "unpaid": "b"})
        self.assertEqual(result["incomplete"], ["a"])
        self.assertEqual(result["stage_ns"]["c"]["startup"], 14)
        self.assertEqual(result["missing_commands"], ["unpaid"])
        for broken in ([a, b, b], [b], [a, dict(b, previous_ns=6)], [a, dict(b, before="x")],
                       [a, dict(b, sequence=3)], [d, e, dict(e, sequence=3, monotonic_ns=19)]):
            with self.assertRaises(ValueError):
                execution_intervals(broken, {"c": "b"})


class SettlementTests(unittest.TestCase):
    @staticmethod
    def records(*, frozen=False, aborted=False):
        from tddesc_tools.execution_pressure import SETTLEMENT_PHASES

        phases = SETTLEMENT_PHASES
        if frozen:
            phases = phases[:4] + phases[7:]
        if aborted:
            phases = phases[:4]
        rows = [dict(phase=name, wall_ns=10, compile_ns=i, recompile_ns=0, gc_ns=2,
                     allocated_bytes=100-i, owner_lock_ns=0, owner_wait_read_ns=1,
                     missing_wait_reports=0, end_ns=20+10*i) for i, name in enumerate(phases)]
        start = dict(generation="g", command="c", before="b", monotonic_ns=5, sequence=1,
                     previous_ns=None, counters={}, calls=[], stage="startup", settlement_version=1)
        middle = dict(start, stage="settle_queries", sequence=2, monotonic_ns=10, previous_ns=5)
        end = dict(start, stage="failed" if aborted else "persist_check", sequence=3,
                   monotonic_ns=rows[-1]["end_ns"], previous_ns=10*len(rows),
                   calls=[dict(worker="w", operation="op", status="completed",
                               counts=dict(calls=len(rows), wait_read=len(rows)))],
                   settlement=dict(start_ns=10, complete=not aborted, phases=rows))
        return [start, middle, end]

    def test_settlement_replay_matches_window(self):
        from tddesc_tools.execution_pressure import PhaseReader, investigations

        for frozen, aborted in [(True, False), (False, False), (False, True)]:
            rows = self.records(frozen=frozen, aborted=aborted)
            evidence = execution_intervals(rows, {"c": "b"})
            summary = evidence["settlement_by_command"]["c"]
            self.assertEqual(summary["completed"], int(not aborted))
            self.assertEqual(summary["interrupted"], int(aborted))
            self.assertEqual(sum(v["wall_ns"] for v in summary["phases"].values()),
                             evidence["stage_ns"]["c"]["settle_queries"])
            with TemporaryDirectory() as tmp:
                public = Path(tmp)
                (public / "learning").mkdir()
                (public / "learning/execution.jsonl").write_text("".join(json.dumps(r)+"\n" for r in rows))
                live = PhaseReader(public).window(["c"])
                self.assertEqual(summary, live["settlement_timing"])
                targets = investigations(live, [], 0)
                self.assertEqual([r["source"] for r in targets if r["kind"] == "jit"],
                                 [rows[-1]["settlement"]["phases"][-1]["phase"]])
                self.assertEqual([r["source"] for r in targets if r["kind"] == "allocation"], ["source_setup"])

    def test_settlement_costs_are_bound_to_parent(self):
        rows = self.records()
        for fn in (lambda r: r[-1].pop("settlement"),
                   lambda r: r[-1].pop("settlement_version"),
                   lambda r: r[1].update(stage="unknown"),
                   lambda r: r[1].update(settlement_version=True),
                   lambda r: r[-1].update(command="other"),
                   lambda r: r[-1].update(calls=[]),
                   lambda r: r[-1]["settlement"].update(start_ns=9),
                   lambda r: r[-1]["settlement"]["phases"].pop(),
                   lambda r: r[-1]["settlement"]["phases"][1].update(phase="unknown"),
                   lambda r: r[-1]["settlement"]["phases"][1].update(wall_ns=11),
                   lambda r: r[-1]["settlement"]["phases"][1].update(allocated_bytes=True),
                   lambda r: r[-1]["settlement"]["phases"][1].update(owner_lock_ns=11)):
            bad = deepcopy(rows)
            fn(bad)
            with self.assertRaises(ValueError):
                execution_intervals(bad, {"c": "b"})
