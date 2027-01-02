"""Execution, negative controls and finite witnesses for the active-family bound."""
from collections import defaultdict
import unittest
from unittest.mock import patch

from scripts.v22_meta_contract import RowBranch, RowMap, contract, diagnose
from scripts.v22_meta_factor import Law, plus
from scripts.v22_meta_kernel import Program, Source, signature, surface, transition
from scripts.v22_view_construction import Binding


class ContractTest(unittest.TestCase):
    def setUp(self):
        self.grid = Binding((1, 32))
        self.before = bytes(32)
        self.table = transition(self.before, bytes([3, 3, 1]) + bytes(29), self.grid)
        self.law = Law((), (((), (0, 1)),))

    def test_recursive_generation_and_projection(self):
        self.assertEqual(contract()["preserved"], (0,))
        # Generated mappings can change even though the carried projection cannot.
        for depth in (1, 2, 9, 25):
            program = Program((self.law,) * depth, tuple(range(depth + 1)))
            generated = program.generate()
            predicted = generated.apply(self.table)
            result = surface(self.grid, self.before, predicted)
            self.assertEqual(result, bytes(depth) + bytes([3, 3, 1]) + bytes(29 - depth))
            self.assertEqual(signature(transition(self.before, result, self.grid)),
                             signature(self.table))
        switch = RowMap(((1, 0),), plus)
        self.assertEqual(contract(switch)["preserved"], ())
        self.assertEqual(contract(switch, switch)["preserved"], (0, 1))
        self.assertEqual(contract(Law.apply, switch, switch)["preserved"], (0,))

    def test_actual_copy_drop_and_opaque_execution_cannot_rule_out(self):
        single = transition(self.before, bytes([1]) + bytes(31), self.grid)
        for operation, size in ((RowMap((), plus), 0), (RowMap(((0, 1), (0, 2)), plus), 2),
                                (lambda law, rows: rows, 1)):
            with patch.object(Law, "apply", operation):
                predicted = self.law.apply(single)
                result = surface(self.grid, self.before, predicted)
                self.assertEqual(len(transition(self.before, result, self.grid)), size)
                self.assertEqual(contract()["preserved"], ())
                proof = diagnose(self.table, ((),), {}, {})
                self.assertFalse(proof["excluded"])
                self.assertEqual(proof["kind"], "unknown")

    def test_guard_is_total_rejection(self):
        unbound = Law((0,), (((0,), (0, 0)),))
        self.assertIsNone(unbound.apply((((0,), (0, 0)), ((1,), (0, 1)))))
        self.assertIsNone(surface(self.grid, self.before, self.table + self.table))
        self.assertIsNone(surface(self.grid, bytes([7]) * 32, self.table))
        self.assertIsNone(surface(self.grid, self.before, (((0, 1, 0), (0, 32)),)))

    def test_branch_requires_a_proof_for_the_unobserved_side_too(self):
        identity = RowMap(((0, 1),), plus)
        mixed = RowBranch(lambda role, point: point[-1] == 0, identity, Law.apply)
        self.assertEqual(contract(identity, mixed)["preserved"], (0,))
        result = mixed(self.law, self.table)
        self.assertEqual(signature(result), signature(self.table))
        self.assertNotEqual(result, self.table)
        for other in (RowMap((), plus), RowMap(((0, 1), (0, 2)), plus),
                      RowMap(((1, 0),), plus), lambda law, rows: rows):
            hidden = RowBranch(lambda *_: True, identity, other)
            self.assertEqual(hidden(self.law, self.table), self.table)
            self.assertFalse(contract(mixed, hidden)["preserved"])

    def test_settlement_uses_only_eligible_pre_learning_sources(self):
        active, hidden = ((), ()), ((0,), (1,))
        source = Source(3, self.table, ())
        trained = Source(5, self.table, (Program((self.law,), (3, 5)),))
        live = {hidden: trained}
        past = defaultdict(dict, {hidden: {signature(self.table): trained}})

        def inspect(scopes):
            return diagnose(self.table, scopes, live, past)

        self.assertEqual(inspect((active,))["kind"], "new_hist")
        self.assertNotIn(active, past)
        past[active][signature(self.table)] = source
        witness = inspect((active,))
        self.assertEqual(witness["kind"], "past_inactive")
        self.assertEqual(witness["prior"], (3,))
        self.assertTrue(witness["excluded"])
        live[active] = source
        self.assertEqual(inspect((active,))["kind"], "only_one_active_support")
        proof = inspect((active, hidden))
        self.assertEqual(proof["kind"], "repeat_active")
        self.assertEqual(proof["matching"], (3, 5))
        self.assertFalse(proof["excluded"])
        self.assertFalse(diagnose((), (active,), live, past)["excluded"])


if __name__ == "__main__":
    unittest.main()
