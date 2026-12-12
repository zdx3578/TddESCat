"""Finite identity joins, order and cost arithmetic. No environment or receipts."""

from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.v18_replay_binding import bound_replay, matched_side, measured_costs, verified_equivalence
from tests.bench.v14_computation_process import digest


class ReplayBinding(unittest.TestCase):
    def test_failed_or_unknown_build_cannot_establish_equivalence(self):
        for flags in product((True, False, None, 1), repeat=3):
            self.assertIs(verified_equivalence(*flags), all(value is True for value in flags))

    def test_exactly_one_joint_match(self):
        words = [digest(word) for word in (["A", "B"], ["B", "A"], ["A"], ["A", "B", "C"])]
        domain = tuple(product(words, ("x", "y")))
        for left, right, target in product(domain, repeat=3):
            sides = {"baseline": left, "candidate": right}
            expected = [name for name, pair in sides.items() if target == pair]
            if len(expected) == 1:
                self.assertEqual(matched_side(*target, sides), expected[0])
            else:
                with self.assertRaises(ValueError):
                    matched_side(*target, sides)

    def test_missing_report_or_unsealed_prefix_has_no_result(self):
        with TemporaryDirectory() as tmp:
            for scope in ("sealed_bounded_prefix", "descriptive_only"):
                binding, h1, h2 = bound_replay(Path(tmp) / "absent", {}, {"scope": scope})
                self.assertEqual(binding["status"], "unknown")
                self.assertTrue(binding["reason"])
                self.assertIsNone(h1)
                self.assertIsNone(h2)
        self.assertEqual(bound_replay(None, {}, {}), ({"status": "not_supplied"}, None, None))


class MeasuredCosts(unittest.TestCase):
    def setUp(self):
        self.native = dict(user_seconds=1.25, system_seconds=0.5, wall_seconds=7.0, peak_rss_kib=42)
        self.rows = [dict(phase="cold" if i == 0 else "warm", elapsed=value,
                          cold_start_to_complete=3 if i == 0 else None,
                          metrics=dict(stage=dict(bytes=[i], seconds=[value], gc=[0])))
                     for i, value in enumerate([2, 0.25, 0.75])]

    def test_cold_and_warm_are_distinct(self):
        costs = measured_costs(self.native, self.rows, None)
        self.assertIsNone(costs["cold_and_warm_process_seconds"])
        self.assertEqual(costs["warm_median_seconds"], 0.5)
        self.assertEqual(costs["cpu_seconds"], 1.75)
        self.assertEqual(costs["cold_julia_seconds"], 2)
        self.assertEqual(costs["cold_process_to_first_replay"], 3)
        self.assertEqual(costs["process_wall_seconds"], 7)
        self.assertEqual(measured_costs(self.native, self.rows, 8), dict(costs, cold_and_warm_process_seconds=8))

    def test_missing_warm_or_unordered_samples(self):
        for rows in (self.rows[:1], self.rows[1:], self.rows[::-1], self.rows + self.rows):
            with self.assertRaises(ValueError):
                measured_costs(self.native, rows, 8)

    def test_unknown_or_invalid_measurements(self):
        for bad in (None, -1, True, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                measured_costs(dict(self.native, user_seconds=bad), self.rows, 8)
            with self.assertRaises(ValueError):
                measured_costs(self.native, [*self.rows, dict(self.rows[-1], elapsed=bad)], 8)
        for metrics in ({}, dict(stage=dict(bytes=[], seconds=[0], gc=[0]))):
            with self.assertRaises(ValueError):
                measured_costs(self.native, [*self.rows, dict(self.rows[-1], metrics=metrics)], 8)
