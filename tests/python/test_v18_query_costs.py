"""Arithmetic of elapsed time and measurement schedules, without an operation recorder."""
from collections import Counter
from itertools import combinations_with_replacement, product
from unittest import TestCase
from unittest.mock import patch

from tests.bench.v18_query_costs import duration_union, paired, phases, summarize
from tests.bench.v14_program_process import bool_formula, exact_literal_counts, explicit_literal_rows, small_boolean_rows


class LiteralCountMath(TestCase):
    def test_required_points_bound_only_conjunctions_and_keep_other_clauses(self):
        order = list(reversed(range(16)))
        zero = dict(op="cube", literals=[(i, False) for i in order])
        one = dict(op="cube", literals=[(i, True) for i in order])
        both = dict(op="or", args=[one, zero, one, dict(op="cube", literals=[(5, True), (5, False)])])
        guard = dict(op="not", arg=dict(op="cube", literals=[(3, False)]))
        with patch("tests.bench.v14_program_process.product", side_effect=AssertionError):
            self.assertEqual(small_boolean_rows(order, dict(op="and", args=[guard, both])), {(True,) * 16})
            self.assertEqual(small_boolean_rows(order, dict(op="and", args=[zero, one])), set())
            self.assertEqual(small_boolean_rows([], dict(op="cube", literals=[])), {()})
        malformed = dict(op="or", args=[one, dict(op="cube", literals=[(42, True)])])
        with self.assertRaises(KeyError):
            small_boolean_rows(order, dict(op="and", args=[malformed, one]))

    def test_sparse_and_dense_readers_agree_on_all_small_boolean_relations(self):
        order = [2, 0, 1]
        domain = list(product((False, True), repeat=len(order)))
        cubes = [dict(op="cube", literals=list(zip(order, point))) for point in domain]
        partial = dict(op="cube", literals=[(0, True)])
        for mask in range(1 << len(domain)):
            relation = dict(op="or", args=[c for j, c in enumerate(cubes) if mask & (1 << j)])
            for formula in (relation, dict(op="and", args=[partial, relation]),
                            dict(op="or", args=[relation, partial]), dict(op="not", arg=relation)):
                expected = {p for p in domain if bool_formula(formula, dict(zip(order, p)))}
                self.assertEqual(small_boolean_rows(order, formula), expected)
        self.assertEqual(small_boolean_rows([3, 3], dict(op="cube", literals=[(3, True)])),
                         {(False, True), (True, True)})

    def test_signed_cancellation_unused_variable_and_zero_weight(self):
        order = [2, 0, 1]
        points = set(product((False, True), repeat=3))
        target = {row for row in points if row[0]}
        weights = [[0, [["0", "1"], ["2", "3"]]], [1, [["1", "7"], ["1", "7"]]],
                   [2, [["-1", "1"], ["1", "1"]]]]
        result = exact_literal_counts(order, points, target, [0, 2], "rational_sum_product", weights)
        self.assertEqual(result["unconditional"], dict(total=["0","1"], joint=["4","21"], conditional=None))
        zero, signed = result["literals"]
        self.assertEqual([zero["bit"], signed["bit"]], [0, 2])
        self.assertIsNone(zero["negative"]["conditional"])
        self.assertEqual(signed["negative"], dict(total=["-4","21"], joint=["0","1"], conditional=["0","1"]))
        self.assertEqual(signed["positive"], dict(total=["4","21"], joint=["4","21"], conditional=["1","1"]))

    def test_explicit_points_are_boolean_and_not_multiplicities(self):
        order = list(reversed(range(80)))
        def cube(*literals):
            return dict(op="cube", literals=literals)
        low = cube(*[(i, False) for i in order])
        high = cube(*[(i, True) for i in order])
        formula = dict(op="or", args=[low, low, high, cube((2, False), (2, True))])
        points = explicit_literal_rows(order, formula)
        self.assertEqual(len(points), 2)
        target = {row for row in points if row[0]}
        counts = exact_literal_counts(order, points, target, [79, 0], "natural_count", [])
        self.assertEqual(counts["unconditional"], dict(total=["2","1"], joint=["1","1"], conditional=["1","2"]))
        self.assertIsNone(explicit_literal_rows(order, cube((3, True))))
        self.assertEqual(exact_literal_counts([], {()}, {()}, [], "natural_count", [])["unconditional"]["total"], ["1","1"])

    def test_reject_ambiguous_weight_or_variable_domains(self):
        unit = [["1","1"], ["1","1"]]
        for bits, weights in (([1], [[0, unit]]), ([0, 0], [[0, unit]]), ([0], []),
                              ([0], [[0, unit], [0, unit]]), ([0], [[0, [["2","2"], ["1","1"]]]])):
            with self.assertRaises(ValueError):
                exact_literal_counts([0], {(True,)}, set(), bits, "rational_sum_product", weights)
        with self.assertRaises(ValueError):
            exact_literal_counts([0], set(), set(), [0], "natural_count", [[0, unit]])


class QueryCostMath(TestCase):
    def test_duration_is_union(self):
        intervals = list(combinations_with_replacement(range(5), 2))
        for args in product(intervals, repeat=3):
            expected = set().union(*(range(a,b) for a,b in args))
            self.assertEqual(duration_union(args), len(expected))
        for pair in [(-1,0), (3,2), (True,2), (0,1.5)]:
            with self.assertRaises(ValueError):
                duration_union([pair])

    def test_power_schedule(self):
        self.assertEqual([n for n in range(67) if paired(n)], [1,2,4,8,16,32,64])
        self.assertFalse(any(paired(x) for x in (True, None, 4.0)))

    def test_disjoint_phase_sums(self):
        def interval(start):
            return dict(start_ns=start, stop_ns=start+6, wall_ns=6, allocated=12, process_peak_bytes=24,
                        phases=[dict(name=name, ns=i, allocated=2*i) for i,name in enumerate("abc",1)])
        sample = interval(0)
        self.assertEqual(phases(sample, list("abc")), dict(a=1,b=2,c=3))
        for name in ("allocated","wall_ns","start_ns","stop_ns"):
            with self.assertRaises(ValueError):
                phases(dict(sample, **{name:1}), list("abc"))
        with self.assertRaises(ValueError):
            phases(sample, list("bac"))
        one = (sample, Counter(), (11, 12), None)
        other = (interval(6), Counter(), None, "unpaired")
        total = summarize([one, other])
        self.assertEqual(total["paired_difference_ns"], -1)
        self.assertEqual(total["process_peak_bytes"], 24)
        self.assertIsNone(summarize([other])["paired_difference_ns"])
        overlapped = summarize([one, (interval(3),Counter(),(11,10),None)])
        self.assertEqual(overlapped["active_ns"], 9)
        self.assertEqual(overlapped["overlapping_ns"], 3)
        self.assertIsNone(overlapped["paired_difference_ns"])
