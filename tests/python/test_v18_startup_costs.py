"""Arithmetic on timestamps only. No captured session is required."""

import unittest

from scripts.v18_startup_costs import STAGES, partition_ns


class StartupCosts(unittest.TestCase):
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
