"""Finite state invention on recurrent public readings, without a game simulator."""
from itertools import combinations
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
import os
import unittest

from scripts.v21_information_state import (
    EvidenceIndex, Register, advance, candidates, canonical_labels, evaluate, independently_minimize, signals, witnesses,
)
from tests.bench.v21_history_cap import Native
from tests.bench.v21_state_cuts import StateCuts, propose, refine


def example():
    before = ((0, 0, 1, 2), (1, 2), bytes([0, 1]))
    command = (1, -1, -1)
    motion = signals(command, before, bytes([1, 0]))
    idle = signals(command, before, before[2])
    return command, before, motion, idle


class Registers(unittest.TestCase):
    def test_time_and_reset(self):
        command, before, motion, idle = example()
        recovered = signals(command, before, bytes([1, 0])+before[2])
        self.assertEqual([recovered[k] for k in ("changed", "edits", "initial", "transient")], [0, 4, 2, 1])
        program = (Register("age", "restore", 2), Register("phase", "change", 2),
                   Register("seen", "hold", 1), Register("run", "edit", 2), Register("suffix", "changed", 2))
        stream = [(True, recovered), (False, motion), (False, idle), (True, idle)]
        out = list(evaluate(program, stream))
        self.assertEqual(out[0], ((-1, 0, 0, 0, ()), (0, 0, 0, 1, (0,))))
        self.assertEqual(out[1][1], (1, 1, 0, 2, (0, 2)))
        self.assertEqual(out[2][1], (2, 1, 1, 0, (2, 0)))
        self.assertEqual(out[3][0], out[0][0])
        self.assertEqual(out[1][1], advance(program, out[1][0], motion))
        with self.assertRaises(ValueError):
            list(evaluate(program, stream[1:]))
        for bad in (("phase", "all", 1), ("suffix", "answer", 1), ("run", "game", 1),
                    ("seen", "hold", True), ("suffix", "changed", 0)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Register(*bad)
        with self.assertRaises(ValueError):
            signals(command, before, b"x")

    def test_partition_deduplication_and_unknown(self):
        _, _, motion, idle = example()
        program, columns, counts = candidates([(True, idle), (False, motion), (False, idle)], [0, 1, 2], 2, 3)
        self.assertLess(len(program), counts["generated"])
        self.assertEqual(len(set(columns)), len(columns))
        self.assertEqual(list(witnesses([2, 2, None, 2], [5, 7, 8, 5])), [(0, 1), (3, 1)])
        self.assertEqual(canonical_labels([9, 9, 1, 3]), (1, 1, 2, 3))

    def test_rebuild_withdraws_evidence_and_reset_drops_phase(self):
        c, before, motion, idle = example()
        program = (Register("phase", "change", 2),)
        entries = [(before, c, "x"), (before, c, "y")]
        index = EvidenceIndex.rebuild(program, entries, [(True, motion), (False, idle)])
        self.assertEqual(index.offer(before, c), (None, "y", 2, 1))
        index.reset()
        self.assertEqual(index.offer(before, c), (None, "x", 2, 1))
        replacement = EvidenceIndex.rebuild(program, entries[:1], [(True, motion)])
        self.assertEqual(replacement.offer(before, c), ("x", None, 1, 0))
        self.assertEqual(replacement.offer(before, (2, -1, -1)), (None, None, 0, 0))

    def test_independent_cover_agrees_with_exhaustive_search(self):
        rng = Random(84)
        for _ in range(100):
            masks = [rng.randrange(32) for _ in range(7)]
            cost = sorted(rng.randint(1, 4) for _ in masks)
            exact, _ = independently_minimize(masks, cost, 5, 10000)
            goal = {j for j in range(5) if any(m >> j & 1 for m in masks)}
            direct = min((k, sum(cost[i] for i in indices), indices) for k in range(8)
                         for indices in combinations(range(7), k)
                         if all(any(masks[i] >> j & 1 for i in indices) for j in goal))
            self.assertEqual(direct, exact)


@unittest.skipUnless(os.getenv("V21_HISTORY_GAP") and os.getenv("V21_HISTORY_ROOTS"), "native GAP root not set")
class NativeCuts(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        gap = Path(os.environ["V21_HISTORY_GAP"])
        root = os.environ["V21_HISTORY_ROOTS"]
        self.solver = self.enterContext(StateCuts(gap, root, Path(temp)/"cuts.log"))
        self.native = self.enterContext(Native(gap, root, 3, 8, Path(temp)/"classes.log"))

    def test_product_and_missing(self):
        columns = [(1, 1, 2, 1), (1, 2, 1, 1), (1, 2, 1, 1)]
        edges = [(0, 1), (0, 2), (1, 2), (0, 3)]
        chosen, left, work = self.solver.solve(edges, columns, [1, 1, 2], 1000)
        self.assertEqual((chosen, left, work["products"]), ((0, 1), (3,), 1))
        chosen, left, work = self.solver.solve(edges, columns, [1, 1, 2], 1)
        self.assertEqual((chosen, left, work["verified"]), ((), tuple(range(4)), 0))
        with self.assertRaises(ValueError):
            self.solver.solve(edges, columns, [1, 1, 0], 100)

    def test_random_native_diagrams_match_the_independent_cover(self):
        rng = Random(190)
        for _ in range(25):
            n = rng.randint(3, 9)
            edges = list(combinations(range(n), 2))
            columns = [canonical_labels(rng.randrange(3) for _ in range(n)) for _ in range(6)]
            costs = sorted(rng.randint(1, 4) for _ in columns)
            chosen, left, work = self.solver.solve(edges, columns, costs, 10000)
            self.assertEqual(work["verified"], 1)
            self.assertEqual(left, tuple(i for i, (a, b) in enumerate(edges)
                                         if all(c[a] == c[b] for c in columns)))

    def test_counterexamples_drive_recurrent_separation(self):
        c, _, motion, idle = example()
        records = [("origin", c, "a"), ("origin", c, "b")]*3
        stream = [(i == 0, motion if i%2 == 0 else idle) for i in range(6)]
        program, _, before, after, pairs, residual = refine(self.native, self.solver, records, stream)
        self.assertEqual((len(program), before.counts["conflicts"], after.counts["conflicts"]), (1, 1, 0))
        self.assertEqual((len(pairs), residual), (9, []))
        short, reason, _, _, ids, _ = refine(self.native, self.solver, records, stream, max_pairs=2)
        self.assertEqual((short, len(ids), reason["pairs"], reason["status"]), ((), 2, 9, "pair_budget"))
        with self.assertRaises(ValueError):
            refine(self.native, self.solver, [(None, c, "a")], stream[:1])
        self.assertEqual(propose(self.solver, stream, pairs, max_pairs=1)[1]["status"], "pair_budget")
        self.assertEqual(propose(self.solver, [(True, idle)]*2, [(0, 1)])[1]["status"], "unseparated")
        self.assertEqual(propose(self.solver, stream, [])[1]["status"], "sufficient")
