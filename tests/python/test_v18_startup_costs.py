"""Arithmetic on timestamps only. No captured session is required."""

import unittest

from scripts.v18_startup_costs import ONLINE_POINTS, STAGES, partition_ns, process_intervals


class StartupCosts(unittest.TestCase):
    def test_process_counters_may_overlap(self):
        points = {k: [i, i * 3, i, i * 2] for i, k in enumerate(ONLINE_POINTS)}
        measured = process_intervals(points)
        self.assertEqual(list(measured), list(ONLINE_POINTS[1:]))
        for interval in measured.values():
            self.assertEqual(interval, dict(elapsed=1, compile=3, recompile=1, gc=2))
        for sample in (None, [4] * 3, [4, 12, 4, 5], [4, True, 4, 8], [2**64, 12, 4, 8]):
            with self.assertRaises(ValueError):
                process_intervals(dict(points, settled=sample))

    def test_exact_partition_independent_of_epoch(self):
        for epoch in (0, 1_800_000_000_000_000_000):
            times = {name: epoch + i * i for i, name in enumerate(STAGES)}
            segments = partition_ns(times)
            self.assertEqual(list(segments.values()), list(range(1, 2 * len(STAGES) - 1, 2)))
            self.assertEqual(sum(segments.values()), times["action"] - times["reset"])

    def test_each_boundary_is_required(self):
        times = {name: 100 + i for i, name in enumerate(STAGES)}
        for name in STAGES:
            missing = times.copy()
            del missing[name]
            with self.assertRaisesRegex(ValueError, f"missing_timestamp:{name}"):
                partition_ns(missing)
            for invalid in (None, True, 1.5):
                with self.assertRaisesRegex(ValueError, f"missing_timestamp:{name}"):
                    partition_ns({**times, name: invalid})

    def test_every_adjacent_pair_must_increase(self):
        times = {name: 10 * i for i, name in enumerate(STAGES)}
        for left, right in zip(STAGES, STAGES[1:]):
            for delta in (-1, 0):
                with self.assertRaisesRegex(ValueError, f"unordered_timestamps:{left}:{right}"):
                    partition_ns({**times, right: times[left] + delta})
