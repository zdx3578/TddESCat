"""Public prefix, simultaneous alternatives and reversible support."""
from collections import Counter
from dataclasses import replace
from itertools import product
from unittest import TestCase

from scripts.v22_meta_kernel import Kernel
from scripts.v22_meta_preconditions import Claim, Example, READS, separate
from scripts.v22_meta_sources import Positions, SourceLearning, discover
from scripts.v22_relational_learner import Descent
from scripts.v22_view_construction import Binding, project, subsets
from tests.python.test_v22_meta_kernel import COMMAND, factor
from tests.python.test_v22_meta_sources import ticket


def sample(n, truth, *facts):
    return Example(n, facts + (None,) * (len(READS) - len(facts)), truth)


class SplitTests(TestCase):
    def setUp(self):
        self.native = Descent(factor)
        self.meter = Counter()

    def test_all_minimal_discriminators_including_competing_aliases(self):
        facts = list(product((0, 1), repeat=3))
        for values in product((False, True), repeat=len(facts)):
            if len(set(values)) == 1:
                continue
            rows = [sample(i+1, value, *row, row[0])
                    for i, (row, value) in enumerate(zip(facts, values, strict=True))]
            guards, missing = separate(rows, self.native, self.meter)
            self.assertFalse(missing)
            actual = {g.fields for g in guards}
            expected = []
            for fields in subsets(4):
                keys = [project(row.facts, fields) for row in rows]
                if factor(keys, values) and not any(set(k) <= set(fields) for k in expected):
                    expected.append(fields)
            self.assertEqual(actual, set(expected))
            for guard in guards:
                self.assertEqual([guard.holds(r.facts) for r in rows], list(values))
                self.assertEqual(len(guard.deletion), len(guard.fields))
                for name, i, j in guard.deletion:
                    self.assertNotEqual(values[i-1], values[j-1])
                    self.assertEqual([READS[k] for k in guard.fields
                                      if rows[i-1].facts[k] != rows[j-1].facts[k]], [name])

    def test_split_then_necessity_counterexample_and_sufficiency_counterexample(self):
        model = Claim()
        for n, outcome, x in ((1, True, 1), (2, True, 1), (3, False, 0)):
            model.observe(sample(n, outcome, x), True, self.native, self.meter, fitting=n == 1)
        yes = sample(4, True, 1)
        self.assertIsNone(model.permission(yes.facts, 4))
        model.observe(yes, True, self.native, self.meter)
        self.assertEqual(model.permission(yes.facts, 5), ((0,), 4))
        model.observe(sample(5, False, 0), True, self.native, self.meter)
        self.assertEqual(self.meter["untested"], 1)
        model.observe(sample(6, True, 0), True, self.native, self.meter)
        self.assertEqual(model.conditions[0].unnecessary, 6)
        self.assertEqual(model.permission(yes.facts, 7), ((0,), 4))
        model.observe(sample(7, False, 1), False, self.native, self.meter)
        self.assertIsNone(model.permission(yes.facts, 8))
        self.assertTrue(model.unresolved)
        self.assertEqual(model.refuted, 3)
        self.assertIsNone(model.without(3, self.native).permission(yes.facts, 8))
        with self.assertRaises(ValueError):
            model.observe(sample(7, True, 1), True, self.native, self.meter)

    def test_support_withdrawal_and_inseparable_pair(self):
        model = Claim()
        for n in (1, 2, 3):
            row = sample(n, True, 1)
            model.observe(row, True, self.native, self.meter)
        alternative = model.without(1, self.native)
        self.assertEqual(alternative.permission(row.facts, 4), ((), 2))
        result = model.observe(sample(4, False, 1), False, self.native, self.meter)
        self.assertEqual(result["conflict"], (1, 4))
        self.assertIsNone(model.permission(row.facts, 5))

    def test_refine_even_if_base_correct_and_requires_a_new_confirmation(self):
        reader = SourceLearning(Binding((2, 2)), factor, refine=True)
        checks = []
        for i, hit in enumerate((True, True, False, True, True), 1):
            before = bytes([2*i]*2 + [2*i+1]*2)
            lead = (1 if hit else 3, -1, -1)
            cue = reader.issue(ticket(i*2-1, before, cmd=lead))
            reader.settle(cue, before, True)
            q = reader.issue(ticket(i*2, before))
            frozen = reader.revisions.pending
            right = before[::-1] if hit else before
            outcome = reader.settle(q, right, True)
            checks.append((q, frozen, outcome))
        wrong, validation, used = checks[2:]
        self.assertTrue(wrong[0].use and wrong[2]["without"])
        self.assertTrue(wrong[2]["revision"]["splits"])
        self.assertNotEqual(wrong[1].refined, wrong[0].ticket.before)
        self.assertEqual(validation[1].refined, validation[0].ticket.before)
        self.assertNotEqual(used[1].refined, used[0].ticket.before)
        self.assertTrue(used[2]["revision"]["refined"])
        self.assertFalse(used[2]["revision"]["withdrawn"])
        self.assertIn((COMMAND, wrong[0].rule), reader.rejected)
        reader.withdraw(2)
        self.assertEqual(set(reader.revisions.by_command[COMMAND][wrong[0].rule].proofs), {4})
        reader.withdraw(4)
        self.assertFalse(reader.revisions.by_command[COMMAND])

    def test_actual_obstruction_drives_new_source_and_reconstruction(self):
        before, after = bytes(range(4)), bytes((3, 1, 2, 3))
        k = Kernel((2, 2), before, factor)
        issued = k.ask(COMMAND)
        index = Positions(k.grid)
        index.open(issued)
        k.pay(issued, after)
        task = k.problem
        self.assertEqual(task.requirements, ((0, 0, 3),))
        self.assertTrue(task.excluded)
        repair, evidence = discover(issued, after, index, self.native, self.meter, problem=task)
        self.assertTrue(evidence["queries"])
        self.assertEqual(repair.emit(issued, index), after)
        self.assertEqual(self.meter["consumed_problems"], 1)
        self.assertTrue(self.meter["deletion_checks"])
        with self.assertRaises(ValueError):
            discover(issued, after, index, self.native, self.meter, problem=replace(task, event=2))
        with self.assertRaises(ValueError):
            discover(issued, after, index, self.native, self.meter,
                     problem=replace(task, requirements=((0, 0, 2),)))
        next_issue = k.ask(COMMAND)
        k.pay(next_issue, None)
        self.assertIsNone(k.problem)
