import unittest

from tddesc_tools.review_catalog import ReviewCatalog
from tddesc_tools.projection_learning import Problem, refine_generator
from tddesc_tools.execution_pressure import investigations


class ReviewMethodTests(unittest.TestCase):
    def test_queries_ignore_unrelated_material_and_never_merge_authority(self):
        c = ReviewCatalog()
        self.assertEqual(c.plan("paired_source", {"assessment"}), ("shared_value", "paired_source"))
        for args, problem in (({}, "Missing inputs"), ({"effect":"control"}, "authorization"),
                              ({"preserve_order":False}, "order"), ({"shared_value": True}, "inject")):
            with self.assertRaisesRegex(ValueError, problem):
                c.request("paired_source", **args)
        self.assertEqual(len(c.failures), 4)
        self.assertFalse(c.uses)
        calls = []
        def eval_key(pair):
            calls.append(pair)
            return len(calls)
        r = c.request("paired_source", assessment=eval_key, unrelated=lambda: self.fail())
        self.assertEqual(r.classify(1, ["a", "b"], 2), 1)
        self.assertEqual(r.classify(1, ["b", "a"], 2), 1)
        self.assertEqual(r.classify(1, ["b", "a"], 3), 2)
        self.assertEqual(r.classify(2, ["b", "a"], 3), 3)
        self.assertEqual(c.uses, {"paired_source":1, "shared_value":1})
        c.withdraw("shared_value", "witness")
        with self.assertRaisesRegex(ValueError, "Withdrawn"):
            c.request("paired_source", assessment=eval_key)
        with self.assertRaisesRegex(ValueError, "No valid"):
            r.classify(2, ["b", "a"], 3)
        self.assertEqual(c.report()["withdrawn"], {"shared_value":"witness"})
        self.assertEqual(c.plan("comparison"), ("comparison",))

    def test_withdrawal_is_local_and_returns_to_separate_comparisons(self):
        c = ReviewCatalog()
        standalone = c.request("shared_value")
        pair = c.request("paired_source", assessment=str)
        c.withdraw("paired_source", "local")
        self.assertTrue(standalone.active)
        self.assertFalse(pair.reader.active)
        rules = c.request("comparison")
        self.assertTrue(rules.program)
        c.withdraw("comparison", "unexpected outcome")
        self.assertIsNone(rules.program)
        self.assertTrue(standalone.active)

    def test_order_and_learning_use_original_readers(self):
        c = ReviewCatalog()
        profile = dict(exclusive_ns={"learn":5,"publish":1},work={})
        self.assertEqual(c.request("inspection_order", profile=profile, observations=[], cost=1),
                         investigations(profile, [], 1))
        rows = (("a", 0, "A"), ("a", 1, "B"), ("b", 2, "C"))
        problems = [Problem(k, frozenset([k]), rows, tuple((x.upper(), i, a) for x,i,a in rows), (0,))
                    for k in ("first","other")]
        self.assertEqual(c.request("partition_refinement", problems=problems), refine_generator(problems))
        self.assertEqual(c.uses, {"inspection_order":1,"partition_refinement":1})
        self.assertFalse(c.live)
