"""The compiled query answers existence only. It never supplies a predicted pixel."""
from collections import Counter
from itertools import product
import json
from random import Random
import unittest

from scripts.v22_meta_projection import AddressProofs, ProjectionLearner, Section, Teacher
from scripts.v22_meta_sources import Repair, reduce_proof, select
from scripts.v22_relational_learner import Descent
from scripts.v22_view_construction import Binding
from tests.bench.v22_method_codegen import verify_reference
from tests.python.test_v22_meta_history import runner, step
from tests.python.test_v22_meta_kernel import factor


class TransferTests(unittest.TestCase):
    def test_compares_programs_on_wire_without_discarding_different_roots_or_work(self):
        item = dict(bundle="freeze", examples={"parents": ((1, "a", 3, 6),), "command": (5, -1, -1)},
                    native=dict(versions=["a"], verifier="b"), digest="trace", counts={"trained": 1},
                    local={"checked": 8}, transfer=dict(checked=15, planner_checks=10, reductions=2))
        initial = json.loads(json.dumps(item))
        item["transfer"].update(checked=10, planner_checks=5, proof_reuse=1)
        verify_reference(item, initial)
        item["transfer"]["checked"] -= 1
        with self.assertRaisesRegex(ValueError, "unbalanced"):
            verify_reference(item, initial)
        item["transfer"]["checked"] += 1
        item["examples"]["parents"] = ((2, "a", 3, 6),)
        with self.assertRaisesRegex(ValueError, "examples"):
            verify_reference(item, initial)

    def test_reusable_proofs_do_not_share_the_obligation_or_the_witnesses(self):
        cache = AddressProofs(factor)
        teachers = (Teacher(1, "a", 1, 2, ((0,),)), Teacher(2, "b", 1, 2, ((1,),)))
        for index in range(2):
            learner = ProjectionLearner(Binding((2, 2)), factor, address_proofs=cache)
            self.assertIsNone(learner.plan())
            learner.suggest(teachers)
            self.assertEqual(learner.plan().fields, (0, 1))
            self.assertEqual(learner.meter["proof_reuse"], index)
            self.assertEqual(learner.meter["checked_rows"], 4 * (1-index))
            learner.suggest()
            self.assertIsNone(learner.plan())
        with self.assertRaises(ValueError):
            cache.injective(Descent(lambda *args: None), Binding((2, 2)), (0, 1), Counter())
        one = Binding((2, 2))
        one.keys = tuple(reversed(one.keys))
        meter = Counter()
        self.assertTrue(cache.injective(Descent(factor), one, (0, 1), meter))
        self.assertEqual(meter["checked_rows"], 4)
        self.assertFalse(cache.injective(Descent(factor), one, (0,), meter))
        self.assertFalse(cache.injective(Descent(factor), one, (0,), meter))
        self.assertEqual(meter["proof_reuse"], 1)

    def test_new_domain_requires_a_new_proof_and_two_parents(self):
        left = Teacher(1, "a", 2, 3, ((0,),))
        flat = Teacher(2, "b", 1, 2, ((0,),))
        right = Teacher(3, "c", 1, 2, ((1,),))
        planner = ProjectionLearner(Binding((2, 2)), factor)
        for pair in ((left,), (left, left), (left, Teacher(2, "a", 1, 2, ((1,),))),
                     (left, Teacher(2, "b", 2, 2, ((1,),)))):
            with self.assertRaises(ValueError):
                planner.suggest(pair)
        planner.suggest((left, flat))
        self.assertIsNone(planner.plan())
        self.assertEqual(planner.meter["noninjective"], 1)
        planner.suggest((left, right))
        columns = {("before",): bytes(4), (1,): bytes([1, 1, 1, 1])}
        self.assertEqual(planner.apply(1, columns, columns[(1,)]), columns)
        self.assertEqual(planner.last["teachers"], (left.identity(), right.identity()))
        self.assertEqual(planner.last["roots"], ())
        planner.suggest()
        self.assertIsNone(planner.plan())
        with self.assertRaises(ValueError):
            planner.apply(2, columns, columns[(1,)])


class ProjectionTests(unittest.TestCase):
    def setUp(self):
        self.native = Descent(factor)
        self.grid = Binding((1, 2))
        self.program = Section((1,), ())

    def test_exhaustive_existence_and_irredundancy_with_undefined_columns(self):
        variants = tuple(product((None, 0, 1), repeat=2))
        for first, second, third in product(variants, repeat=3):
            columns = {("before",): bytes((0, 0)), (1,): first, (2,): second, (3,): third}
            for after in (bytes((0, 1)), bytes((1, 0)), bytes((1, 1))):
                rules = select(self.grid, tuple(columns.values()), after, self.native, Counter())
                retained, cuts = self.program.reduce(columns, after, Counter())
                self.assertEqual(retained is not None, bool(rules))
                if rules:
                    reference = reduce_proof(self.grid, columns, after, rules, self.native, Counter())
                    recomputed = select(self.grid, tuple(retained.values()), after, self.native, Counter())
                    self.assertEqual(Repair(tuple(retained), recomputed), reference)
                    for column, site in cuts:
                        providers = [k for k, v in retained.items() if v[site] == after[site]]
                        self.assertEqual(providers, [(column+1,)])
                else:
                    self.assertTrue(all(v[cuts[0][1]] != after[cuts[0][1]] for v in columns.values()))

    def test_requires_disjoint_traces_exact_address_and_real_demand(self):
        planner = ProjectionLearner(self.grid, factor)
        rules = select(self.grid, (bytes(2), bytes([1, 1])), bytes([1, 1]), self.native, Counter())
        example = Repair((("before",), (1,)), rules)
        planner.observe(2, {1, 2}, example, 100)
        planner.observe(3, {1, 3}, example, 100)
        self.assertIsNone(planner.section)
        planner.observe(4, {3, 4}, example, 100)
        self.assertEqual(planner.section.fields, (1,))
        self.assertGreater(planner.meter["obstructions"], 0)
        columns = {("before",): bytes(2), (1,): bytes([1, 1])}
        with self.assertRaises(ValueError):
            planner.apply(4, columns, bytes([1, 1]))
        self.assertEqual(planner.apply(5, columns, bytes([1, 1])), columns)
        self.assertEqual(planner.last["roots"], (1, 2, 3, 4))
        planner.withdraw(1)
        self.assertIsNone(planner.section)
        self.assertIsNone(planner.last)

    def test_same_issued_and_paid_methods_on_a_long_stream(self):
        eager, compiled = runner(compile_reads=False), runner(compile_reads=True)
        rng = Random(13)
        for _ in range(120):
            item = (rng.randrange(1, 5), [rng.randrange(3), rng.randrange(3)])
            sealed, receipt = step(eager, item)
            other, paid = step(compiled, item)
            self.assertEqual(sealed.seal(), other.seal())
            for value in (receipt, paid):
                value["sources"].pop("proofs", None)
                value["sources"].pop("projection", None)
            self.assertEqual(receipt, paid)
        self.assertEqual(eager.reader.rejected, compiled.reader.rejected)
        self.assertEqual(eager.reader.active, compiled.reader.active)
        self.assertEqual(eager.reader.revisions.meter, compiled.reader.revisions.meter)
        self.assertGreater(compiled.reader.planner.meter["calls"], 0)
        self.assertLess(compiled.reader.meter["checked_rows"], eager.reader.meter["checked_rows"])
