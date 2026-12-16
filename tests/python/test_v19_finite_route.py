"""Joint branch bounds are read from alternatives, never inferred from vote counts."""
from fractions import Fraction
import unittest

from tests.bench.check_real_public import comparison_scores, joint_read_bound


def query(k, readable=True):
    census = list("abcd")
    partitions = [dict(members=census[:k]), dict(members=census[k:])]
    readers = [dict(reader="spot", phase=-1, window="final", family="count", required=readable)]
    return dict(status="compared", domain=dict(census=census), readers=readers, branches=partitions,
                unread_models=[] if readable else census, conditional=4-k, guaranteed=4-k if readable else 0)


class FrozenBounds(unittest.TestCase):
    def test_worst_case_and_conditional_are_separate(self):
        report = joint_read_bound(query(2, False))
        self.assertEqual((report["worst_pairs_upper"], report["bits_log2"], report["readable"]), (6, [4, 4], 2))
        self.assertEqual(joint_read_bound(query(3))["bits_log2"], [4, 3])
        self.assertEqual(joint_read_bound(query(2)), joint_read_bound(dict(
            query(2), branches=[], survivor_graph=dict(terminals=[[1, 2], [3, 4]]))))
        self.assertEqual(joint_read_bound(dict(status="branch_limit")), dict(status="branch_limit"))
        self.assertIsNone(joint_read_bound(None))
        for overwrite in (dict(branches=[]), dict(conditional=0), dict(unread_models=[]), dict(guaranteed=1),
                          dict(domain=dict(census=list("abca")))):
            with self.assertRaises(ValueError):
                joint_read_bound(dict(query(2, False), **overwrite))

    def test_control_precedes_information(self):
        rows = [dict(goal=None, science=cert) for cert in (query(3), query(2), query(2, False))]
        def rate():
            return comparison_scores(rows, [9]*len(rows), tradeoffs=True, compact=True, finite_route=True)
        self.assertEqual(rate(), ("worst_remaining_fraction", [-Fraction(3, 4), -Fraction(1, 2), -1]))
        rows[1]["goal"] = dict(guaranteed=3, domain="reach")
        self.assertEqual(rate(), ("fair_service", [0, 0, 0]))
        rows[0]["goal"] = dict(guaranteed=1, domain="reach")
        rows[2]["goal"] = dict(guaranteed=2, domain="reach")
        self.assertEqual(rate(), ("guaranteed_actions", [-1, -3, -2]))
        rows[:] = [dict(goal=None, science=query(k, False)) for k in [2, 3]]
        self.assertEqual(rate(), ("conditional_exclusions", [2, 1]))
