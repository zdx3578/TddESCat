"""Small integer expressions and actual local arithmetic timings only."""
from time import monotonic_ns
from unittest import TestCase

from scripts.v18_scalar_work import check_scalar_stream, replay_scalar, scalar_columns


class ScalarColumns(TestCase):
    def test_ordered_and_implicit_columns(self):
        self.assertEqual(scalar_columns("17", []), ())
        self.assertEqual(scalar_columns("5", ["a"]), ("a", ""))
        self.assertEqual(replay_scalar("5", ["a"], [7, 2]), 5)
        self.assertEqual(replay_scalar("5", ["", "a"], [2, 7]), -5)
        self.assertEqual(replay_scalar("4", ["a", "a"], [2, 2]), 4)
        self.assertIsNone(replay_scalar("4", ["a", "a"], [None, None]))
        for values in ([2, 3], [2], [2, False], [None, 0], [2, 2, 2]):
            with self.assertRaises(ValueError):
                replay_scalar("4", ["a", "a"], values)

    def test_exact_natural_codes_and_limits(self):
        self.assertEqual(replay_scalar("6", [], [2**62, 2**62]), 2**124)
        self.assertEqual(replay_scalar("17", [], []), 1)
        for code, ports in (("01", []), ("-2", []), (str(2**128), []),
                            ("0", ["x"]*33), ("0", ["é"*513])):
            with self.assertRaises(ValueError):
                scalar_columns(code, ports)

    def test_actual_arithmetic_stream(self):
        rows, known = [], {}
        for a, b in ((9, 4), (6, 1), (9, 4), (4, 9), (9, 4)):
            start = monotonic_ns()
            source = known.get((a, b))
            lookup = monotonic_ns()
            if source is None:
                answer = a - b
                value = monotonic_ns()
                known[a, b] = len(rows)+1
            else:
                answer = int(rows[source-1]["result"])
                value = lookup
            rows.append(dict(code="5", ports=["a", "b"], values=[a, b], result=str(answer),
                             source=source, start_ns=start, lookup_ns=lookup, value_ns=value, stop_ns=monotonic_ns()))
        report = check_scalar_stream(rows)
        self.assertEqual((report["requests"], report["evaluations"], report["hits"]), (5, 3, 2))
        self.assertEqual(report["wall_ns"], sum(r["stop_ns"]-r["start_ns"] for r in rows))
        for changed in (dict(source=2), dict(source=3), dict(source=True), dict(result="0"),
                        dict(source=None), dict(ports=["b", "a"]), dict(value_ns=0)):
            with self.assertRaises(ValueError):
                check_scalar_stream([*rows[:-1], rows[-1] | changed])
        with self.assertRaises(ValueError):
            check_scalar_stream(rows*103)
