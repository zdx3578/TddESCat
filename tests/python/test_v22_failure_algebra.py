"""Protocol, proof, leakage and denial checks on finite terms, no mock game."""
from itertools import product
from unittest import TestCase
from unittest.mock import patch

from scripts import v22_failure_algebra as algebra
from tests.bench import v22_failure_reduce as reduced
from tests.bench import v22_failure_teaching as teacher
from tests.bench.v22_failure_sets import Gate
from tests.bench.v22_failure_sources import Locations, relative_sources
from tests.bench.v22_failure_transfer import Predictor


class ProofTests(TestCase):
    def test_lost_distinction_is_a_closed_obstruction(self):
        rows = ((3, 7, 7), (6, 2, 4))
        wanted = (3, 4)
        proof = next(algebra.failures(rows, wanted))
        sample = algebra.Diagram(rows)
        self.assertNotIn(wanted, algebra.total_maps(sample, algebra.closure(sample, [])))
        for missing in ("inverse", "image"):
            self.assertIsNone(algebra.separate(proof, set(algebra.PRIMITIVES) - {missing}))
        _, term = algebra.separate(proof)
        self.assertIn(wanted, algebra.total_maps(sample, algebra.closure(
            sample, [(sample.evaluate(term)[1], term)])))

    def test_reducer_works_with_both_old_calls_denied(self):
        with patch.object(algebra, "failures", reduced.forbid), \
             patch.object(algebra, "separate", reduced.forbid), \
             patch.object(teacher, "learn_one", reduced.forbid):
            reduced.repair.cache_clear()
            tasks = list(reduced.solve(((3, 7, 7), (6, 2, 4), (0, 0, 0)), (3, 4, 0)))
            self.assertEqual(len(tasks), 1)
            self.assertEqual(tasks[0][0], (0, 1))
            self.assertIsNotNone(tasks[0][2])

    def test_more_than_pairs(self):
        # Every pair shares a program, the triple does not.
        self.assertEqual(list(reduced.cores((3, 5, 6), 3)), [(0, 1, 2)])

    def test_arbitrary_cores_against_brute_force(self):
        for success in product(range(8), repeat=3):
            unique = tuple(dict.fromkeys(success))
            sets = set()
            for mask in range(1 << len(unique)):
                subset = tuple(success.index(unique[index]) for index in algebra.indices(mask))
                if reduced.unanswerable(subset, success, 7) and all(
                        not reduced.unanswerable(tuple(row for row in subset if row != removed),
                                                 success, 7) for removed in subset):
                    sets.add(subset)
            self.assertEqual(set(reduced.cores(success, 3)), sets)

    def test_one_unavailable_role_does_not_hide_another_failure(self):
        found = list(reduced.solve(((0, 0, 0), (1, 2, 2), (3, 4, 5)), (6, 1, 5)))
        self.assertEqual({item[0] for item in found}, {(0,), (1, 2)})
        self.assertIsNone(next(item for item in found if item[0] == (0,))[2])

    def test_permutation_equivariance(self):
        data = ((11, 3, 3), (90, 5, 23))
        expected = tuple(reduced.solve(data, (11, 23)))
        transformed = tuple(tuple(str(value) for value in row) for row in data)
        self.assertEqual(expected, tuple(reduced.solve(transformed, ("11", "23"))))

    def test_same_shape_cannot_choose_opposite_roles(self):
        result = list(reduced.solve(((7, 4, 7), (1, 0, 1)), (7, 0)))
        self.assertEqual(len(result), 1)
        self.assertIsNone(result[0][2])

    def test_output_must_be_total_single_valued(self):
        base = algebra.Diagram(((1, 2), (2, 3)))
        self.assertIsNone(base.output(0))
        self.assertIsNone(base.output(base.columns[0] | base.columns[1]))
        with self.assertRaises(ValueError):
            base.evaluate(("minus", ("image", ("slot", 0)), ("slot", 1)))

    def test_transfer_requires_real_variation(self):
        term = ("minus", ("slot", 1), ("slot", 0))
        self.assertIsNone(algebra.generalize(term, term))
        self.assertIsNone(algebra.generalize(term, ("union", ("slot", 2), ("slot", 1))))
        self.assertIsNone(algebra.generalize(term, ("minus", ("slot", 2), ("slot", 2))))
        pattern = algebra.generalize(term, ("minus", ("slot", 2), ("slot", 1)))
        self.assertEqual(algebra.instantiate(pattern, (1, 0)), term)

    def test_evidence_disjointness_and_withdrawal(self):
        from types import SimpleNamespace
        def root(game, start, evidence):
            return SimpleNamespace(term=("minus", ("slot", start), ("slot", start + 1)),
                                   frames=(evidence,), game=game)
        original = root("one", 0, "frame-a")
        other = root("two", 1, "frame-b")
        self.assertTrue(teacher.derive((original, other)))
        self.assertFalse(teacher.derive((original, other), {"one"}))
        self.assertFalse(teacher.derive((original, root("two", 1, "frame-a"))))
        self.assertFalse(teacher.derive((original, root("one", 1, "frame-b"))))

    def test_native_disagreement_is_fatal(self):
        gate = object.__new__(Gate)
        gate.table = algebra.Diagram(((1, 2),))
        gate.registers = {}
        gate.call = lambda *args: ["1", "point", "2"]
        with self.assertRaisesRegex(ValueError, "noncommuting"):
            gate.compute(("slot", 0))


class ReplayTests(TestCase):
    @staticmethod
    def model():
        rows = list(product(range(3), repeat=3))
        entries = [dict(program=("slot", index), output=tuple(row[index] for row in rows))
                   for index in range(3)]
        return {name: dict(maps=entries) for name in ("old", "generated", "rebuilt")}

    def test_no_pay_before_freeze_and_no_crossed_command(self):
        agent = Predictor(self.model())
        with self.assertRaises(ValueError):
            agent.pay((2,), b"y")
        sealed = agent.ask([b"a", b"b", b"c"], (1,))
        self.assertIsNone(sealed["old"])
        with self.assertRaises(ValueError):
            agent.pay((2,), b"c")
        with self.assertRaises(ValueError):
            agent.ask([b"a", b"b", b"c"], (1,))
        agent.pay((1,), b"c")
        self.assertIsNone(sealed["old"])
        self.assertEqual(agent.ask([b"a", b"b", b"c"], (1,))["old"], 2)
        agent.pay((1,), None)
        self.assertFalse(agent.loss)

    def test_tampered_model_rejected(self):
        model = self.model()
        model["generated"]["maps"][0]["output"] = (99,) * 27
        with self.assertRaises(ValueError):
            Predictor(model)

    def test_partial_incompatibility_can_coexist_with_absence(self):
        agent = Predictor(self.model())
        agent.ask([b"abc", b"xyz", b"def"], (1,))
        result = agent.pay((1,), b"ayw")
        self.assertEqual(result["outside"], 1)
        self.assertTrue(result["conflict"])

    def test_minimal_relaxations(self):
        recent, older = Locations(), Locations()
        older.add(4, 3)
        recent.add(4, 2)
        recent.add(5, 3)
        self.assertEqual(relative_sources((recent,), older, 4, 3), ("column", "row", "window"))
        self.assertFalse(relative_sources((Locations(),), Locations(), 4, 3))
