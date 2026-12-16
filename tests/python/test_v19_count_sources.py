"""The formula evidence must match the prior dispatch, including overlapping consumers."""
import unittest
from scripts.v18_numeric_dispatch import check_count_sources
from tests.bench.v14_numeric_process import digest


class CountSources(unittest.TestCase):
    def test_check_basis_and_sibling(self):
        formula = dict(ports=[], code="2", guard=[])
        images = {digest(formula): {"sample"}}
        portfolio = {"sample", "initial"}
        bases = [dict(predicate="guard", reads=["training", "method", "history"])]
        claim = dict(predicate="guard", expression=formula, relation_reads=[dict(method_reads=["method"])],
                     reads=["training", "method", "sample", "history"])

        def check(rows=bases, item=claim):
            return check_count_sources("training", rows, [item], portfolio, images)

        self.assertEqual(check(), 1)
        for refs in (claim["reads"][:-1], claim["reads"] + ["initial"], claim["reads"] + ["sample"]):
            with self.assertRaises(ValueError):
                check(item=dict(claim, reads=refs))
        for bad in ([], [dict(predicate="guard", reads=["training", "history"])],
                    [dict(predicate="guard", reads=["method", "history"])],
                    bases + [dict(predicate="guard", reads=["training", "method"])]):
            with self.assertRaises(ValueError):
                check(bad)
        # A real outer dependency cannot be removed because it also occurs in a sibling.
        shared = [dict(predicate="guard", reads=bases[0]["reads"] + ["initial"])]
        with self.assertRaises(ValueError):
            check(shared)
        self.assertEqual(check(shared, dict(claim, reads=claim["reads"] + ["initial"])), 0)
