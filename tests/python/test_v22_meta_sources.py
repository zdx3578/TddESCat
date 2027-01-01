"""Finite source domains, joint obstructions, and issued repair receipts."""
from collections import Counter
from dataclasses import replace
from itertools import product
from random import Random
import unittest

from scripts.v22_meta_factor import Law
from scripts.v22_meta_kernel import Offer, Program, Ticket
from scripts.v22_meta_sources import Positions, SourceLearning, discover, obstruction, select
from scripts.v22_relational_learner import Descent
from scripts.v22_view_construction import Binding, subsets
from tests.python.test_v22_meta_kernel import COMMAND, factor


def ticket(event, before, candidates=(), cmd=COMMAND):
    programs = tuple(Offer(((i,), (1,)), Program((Law((i,), ()),), (event-1,)), bytes(column))
                     for i, column in enumerate(candidates))
    return Ticket(event, cmd, bytes(before), programs, None, None)


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.grid = Binding((2, 2))
        self.native = Descent(factor)

    def test_minima_against_all_occurrences_and_omissions(self):
        grid = self.grid
        for trace in product(range(2), repeat=8):
            index = Positions(grid)
            frames = trace[:4], trace[4:]
            index.open(ticket(1, frames[0]))
            index.open(ticket(2, frames[1]))
            for i, point in enumerate(grid.keys):
                for value in (0, 1, 2):
                    matches = {}
                    for step, frame in enumerate(frames):
                        for j, candidate in enumerate(frame):
                            if candidate != value:
                                continue
                            other = grid.keys[j]
                            losses = tuple(k for k, (a, b) in enumerate(zip(
                                (1, *point), (step, *other), strict=True)) if a != b)
                            matches.setdefault(losses, []).append((step, j))
                    expected = {k for k in matches if not any(set(a) < set(k) for a in matches)}
                    observed = index.minima(i, value)
                    self.assertEqual(expected, set(observed))
                    for mask, (step, j, n) in observed.items():
                        self.assertIn((step, j), matches[mask])
                        self.assertEqual(n, len(matches[mask]))

    def test_sparse_reads_against_occurrences_without_fibre_indexes(self):
        rng = Random(1049)
        cases = [((2, 2), (x[:4], x[4:])) for x in product(range(2), repeat=8)]
        for shape in ((1,), (7,), (3, 2), (2, 1, 3)):
            n = len(Binding(shape).keys)
            for _ in range(8):
                cases.append((shape, [rng.choices((0, 2, 129, 255), k=n) for _ in range(4)]))
        for shape, frames in cases:
            grid = Binding(shape)
            state = Positions(grid)
            for step, frame in enumerate(frames):
                state.open(ticket(step+1, frame))
                for dropped in subsets(1+len(shape)):
                    domain = frames[:step] if 0 in dropped else (frame,)
                    expected = []
                    for site, key in enumerate(grid.keys):
                        other = {image[i] for image in domain for i, point in enumerate(grid.keys)
                                 if frame[site] != image[i] and all(k in dropped or x == y
                                    for k, (x, y) in enumerate(zip(point, key, strict=True), 1))}
                        expected.append(other.pop() if len(other) == 1 else None)
                    self.assertEqual(state.read(dropped), tuple(expected))
                    self.assertIs(state.read(dropped), state.read(dropped))

    def test_time_and_spatial_alternative_of_different_sizes(self):
        index = Positions(self.grid)
        index.open(ticket(1, [7, 0, 0, 0]))
        index.open(ticket(2, [0, 0, 0, 7]))
        self.assertEqual(set(index.minima(0, 7)), {(0,), (1, 2)})
        self.assertEqual(index.minima(0, 2), {})
        self.assertEqual(index.read((0,))[0], 7)
        self.assertEqual(index.read((1, 2))[0], 7)
        index.open(ticket(3, [0, 0, 3, 7]))
        self.assertIsNone(index.read((1, 2))[0])
        self.assertEqual(index.minima(0, 7)[(0,)][0], 0)

    def test_all_supported_obstructions_are_irreducible(self):
        def common(rows):
            allowed = 7
            for _, mask in rows:
                allowed &= mask
            return allowed

        for supports in product(range(1, 8), repeat=4):
            rows = tuple(enumerate(supports))
            core = obstruction(rows, 7)
            self.assertEqual(bool(core), not common(rows))
            if core:
                self.assertFalse(common(core))
                for j in range(len(core)):
                    self.assertTrue(common(core[:j]+core[j+1:]))
        self.assertEqual(len(obstruction(enumerate([0, 3, 5, 6]), 7)), 3)

    def test_union_without_single_source_and_deletion(self):
        index = Positions(self.grid)
        item = ticket(1, [0]*4, [[1, 0, 0, 0], [0, 1, 0, 0]])
        target = bytes([1, 1, 0, 0])
        index.open(item)
        repair, record = discover(item, target, index, self.native, Counter())
        self.assertFalse(record["missing"])
        self.assertEqual(len(record["joint"]), 2)
        self.assertEqual(repair.emit(item, index), target)
        self.assertIsNone(repair.emit(replace(item, offers=item.offers[:-1]), index))
        self.assertTrue(self.native.proofs)
        renamed = ticket(2, [3]*4, [[2, 3, 3, 3], [3, 2, 3, 3]])
        index.open(renamed)
        self.assertEqual(repair.emit(renamed, index), bytes([2, 2, 3, 3]))

    def test_selects_all_sufficient_keys_including_multi_way_relations(self):
        f = self.grid
        for other in product(range(2), repeat=4):
            columns = bytes(4), bytes(other), bytes(reversed(other))
            for target in product(range(2), repeat=4):
                feasible = any(other) and all(t in row for row, t in zip(
                    zip(*columns, strict=True), target, strict=True))
                programs = select(f, columns, bytes(target), self.native, Counter())
                self.assertEqual(bool(programs), bool(feasible))
                for p in programs:
                    self.assertFalse(any(set(q.fields) < set(p.fields) for q in programs))
                    self.assertEqual(p.emit(f, columns), bytes(target))
        with self.assertRaises(ValueError):
            select(f, [bytes(4), bytes([1]*4)], bytes([1]*4), Descent(lambda *_: None), Counter())

    def test_no_new_constant_and_ambiguous_sources_abstain(self):
        index = Positions(self.grid)
        item = ticket(1, [0, 1, 2, 3])
        index.open(item)
        p, record = discover(item, bytes([8, 1, 2, 3]), index, self.native, Counter())
        self.assertIsNone(p)
        self.assertEqual(record["absent"], (0,))
        p, record = discover(item, bytes([3, 1, 2, 3]), index, self.native, Counter())
        self.assertIsNone(p)
        self.assertEqual(record["ambiguous"], [0])

    def test_renaming_validation_payment_and_scoped_refutation(self):
        model = SourceLearning(self.grid, factor)
        for n, (a, b) in enumerate(((0, 1), (2, 3), (4, 5)), 1):
            x = model.issue(ticket(n, [a, a, b, b]))
            self.assertEqual(x.use, n == 3)
            self.assertEqual(x.validation, 2 if n == 3 else None)
            if x.use:
                self.assertEqual(x.answer, bytes([b, b, a, a]))
            payment = model.settle(x, bytes([b, b, a, a]), True)
            self.assertEqual(payment["net"], int(n == 3))
        self.assertTrue(model.active[COMMAND].validated)
        other = model.issue(ticket(4, [1, 1, 0, 0], cmd=(4, -1, -1)))
        self.assertIsNone(other.candidate)
        model.settle(other, other.ticket.before, True)
        contrary = model.issue(ticket(5, [0, 0, 1, 1]))
        result = model.settle(contrary, contrary.ticket.before, False)
        self.assertEqual(result["net"], -1)
        self.assertEqual(result["refuted"], contrary.rule)
        self.assertNotIn(COMMAND, model.active)
        later = model.issue(ticket(6, [10, 10, 11, 11]))
        self.assertFalse(later.use)
        self.assertEqual(model.settle(later, bytes([11, 11, 10, 10]), True)["blocked"], contrary.rule)

    def test_first_and_last_support_and_rebuild(self):
        model = SourceLearning(self.grid, factor)
        for n, cmd in enumerate((COMMAND, (4, -1, -1), COMMAND), 1):
            a, b = 2*n, 2*n+1
            q = model.issue(ticket(n, [a, a, b, b], cmd=cmd))
            model.settle(q, bytes([b, b, a, a]), False)
        self.assertEqual(set(model.active[COMMAND].proofs), {1, 3})
        model.withdraw(1)
        self.assertEqual(set(model.active[COMMAND].proofs), {3})
        model.withdraw(3)
        self.assertNotIn(COMMAND, model.active)
        q = model.issue(ticket(4, [8, 8, 9, 9]))
        with self.assertRaises(ValueError):
            model.withdraw(3)
        with self.assertRaises(ValueError):
            model.settle(replace(q), bytes(4), True)
        model.settle(q, bytes([9, 9, 8, 8]), True)
        self.assertEqual(set(model.active[COMMAND].proofs), {4})
        self.assertIsNone(model.active[COMMAND].validated)
        with self.assertRaises(ValueError):
            model.settle(q, bytes(4), True)


if __name__ == "__main__":
    unittest.main()
