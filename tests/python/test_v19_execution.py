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
