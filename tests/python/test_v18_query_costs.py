"""Arithmetic of elapsed time and measurement schedules, without an operation recorder."""
from collections import Counter
from itertools import combinations_with_replacement, product
from unittest import TestCase

from tests.bench.v18_query_costs import duration_union, paired, phases, summarize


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
