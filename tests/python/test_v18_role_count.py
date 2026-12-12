"""Finite role relations and guard algebra only. No commands or event receipts."""

from itertools import product
import unittest

from tests.bench.v14_construction_process import (
    count_pattern_expression, measured_role_counts, role_cardinality_target, role_count_threshold,
)
from tests.bench.v16_relation_evidence import guard_operand_rows


def evaluate(expression, tables):
    operators = {}

    def wire(term):
        if term == 0:
            return dict(kind="Param", index=0)
        descriptor, *children = term
        symbol = str(len(operators))
        operators[symbol] = dict(descriptor=descriptor)
        return dict(kind="Call", operator=symbol, args=list(map(wire, children)))

    return guard_operand_rows(wire(expression), [None], operators, {}, tables)


class RoleCountTests(unittest.TestCase):
    def test_labelled_equality_needs_both_sides_and_complete_counts(self):
        for values in product((None, 0, 1, 2), repeat=5):
            a, b, c, d, unlabelled = values
            expected = a if None not in (a, b, c, d) and a == b and a not in (c, d) else None
            self.assertEqual(role_cardinality_target(values, [0, 1], [2, 3]), expected)
        self.assertIsNone(role_cardinality_target([1, 2], [], [1]))
        self.assertIsNone(role_cardinality_target([1, 2], [0], []))

    def test_role_count_has_no_pigment_and_preserves_zero(self):
        candidate = dict(role_cardinality=True, neighbor_count=0, generators=["role_cardinality"])
        self.assertEqual(role_count_threshold(candidate), 0)
        for change in (dict(role_cardinality=1), dict(neighbor_count=False), dict(neighbor_count=-1),
                       dict(pigment=None), dict(pigments=[]), dict(count_pattern={}),
                       dict(generators=["distinct_count"]), dict(relation="other")):
            with self.assertRaises(ValueError):
                role_count_threshold(dict(candidate, **change))

    def test_multiple_colours_per_role_and_repeated_colours_across_roles(self):
        for k in (4, 8):
            tables = {f"adjacent-{k}": {(0, 1), (0, 2), (1, 0)},
                      f"color-{k}": {(0, 0), (1, 3), (1, 4), (2, 3)}}
            self.assertEqual(measured_role_counts(0, tables, k, membership=False, cardinality=True), 2)
            pigments = measured_role_counts(0, tables, k, membership=False, cardinality=False)
            self.assertEqual((pigments[3], pigments[4]), (2, 1))
            for n, expected in enumerate(({(2,)}, {(1,)}, {(0,)}, set())):
                expr = count_pattern_expression(None, k, count_subject=False, membership=False, role_count=n)
                self.assertEqual(evaluate(expr, tables), expected)
            # The existing per-pigment conjunction must still select both colours independently.
            pattern = dict(anchor=pigments, cover=dict(selected=[4, 5]))
            expr = count_pattern_expression(pattern, k, count_subject=False, membership=False)
            self.assertEqual(evaluate(expr, tables), {(0,)})
            tables[f"color-{k}"].remove((2, 3))
            with self.assertRaisesRegex(ValueError, "colour evidence"):
                measured_role_counts(0, tables, k, membership=False, cardinality=True)

    def test_count_domain_separates_external_roles_and_members(self):
        for k, membership in ((4, False), (8, False), (4, True)):
            tables = {f"count-domain-{k}": {(9,)}, f"color-{k}": {(1, 3), (2, 3), (3, 5), (3, 6)},
                      f"adjacent-{k}": {(9, 3), (1, 3), (2, 3)}, "member-4": {(9, 1), (9, 2)}}
            n = measured_role_counts(9, tables, k, membership=membership, cardinality=True)
            self.assertEqual(n, 2 if membership else 1)
            expr = count_pattern_expression(None, k, count_subject=True, membership=membership, role_count=n)
            self.assertEqual(evaluate(expr, tables), {(9,)})
            edge = expr[1][1][1][1]
            self.assertEqual(edge[0]["kind"], "Atom" if membership else "Join")
            tables["member-4" if membership else f"adjacent-{k}"] = set()
            self.assertFalse(evaluate(expr, tables))
            empty = count_pattern_expression(None, k, count_subject=True, membership=membership, role_count=0)
            self.assertEqual(evaluate(empty, tables), {(9,)})
