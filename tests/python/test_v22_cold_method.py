import unittest
from tests.bench.v22_cold_method import answers, compare, summarize, cold_root
from tests.bench.v22_transfer_source_rule import PARENT


class ColdStudy(unittest.TestCase):
    def test_only_the_exact_proof_teaches(self):
        root = {"a", "b"}
        record = dict(method=PARENT, teaching=root, purpose="reuse", cross_purpose=True)
        self.assertTrue(cold_root(record, root))
        self.assertFalse(cold_root(dict(record, method="same definition"), root))
        self.assertFalse(cold_root(dict(record, teaching={"a", "b", "other"}), root))

    def test_first_demand_and_pending_are_not_interchangeable(self):
        seen = {"r": dict(purpose="reuse", binding=None, rows=[(3, 0)])}
        rows = [dict(id="r", members=[3], expected=8, actual=8, status="supported"),
                dict(id="r", members=[4], expected=8, actual=None, status="unknown")]
        table = answers(seen, rows)
        other = answers(seen, [dict(rows[0], expected=0, status="refuted")])
        self.assertEqual(compare(table, other),
                         dict(common=1, same=0, differs=1, gained=1, lost=0, absent=0, added=0,
                              supported=1, refuted=0, unknown=1, baseline_supported=0,
                              baseline_refuted=1, baseline_unknown=0))
        with self.assertRaises(ValueError):
            answers(seen, rows+rows)
        with self.assertRaises(ValueError):
            compare(table, answers(seen, [dict(rows[0], actual=9, status="refuted")]))

    def test_keep_zeros_and_remove_largest_gain(self):
        games = {name: dict(counts=dict(uses=i), comparisons=dict(cold=dict(supported=i, baseline_supported=j)))
                 for name, i, j in [("z", 7, 5), ("q", 4, 2), ("n", 0, 0)]}
        result = summarize(games)
        self.assertEqual(result["omitted"], "q")
        self.assertEqual(result["total"]["games"], 3)
        self.assertEqual(result["other"]["counts"]["uses"], 7)
