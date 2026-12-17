import unittest
from scripts.v19_execution import execution_intervals


class ExecutionTests(unittest.TestCase):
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
