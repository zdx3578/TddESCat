import json
from pathlib import Path
from unittest import TestCase

from tddesc_tools import semantic_demand as sd


class TestDemandLearning(TestCase):
    def test_missing_predicate_has_a_concrete_witness(self):
        records = json.loads(Path(sd.__file__).with_name("comparison_rule.json").read_text())
        plan = sd.load_rules(records)
        self.assertEqual(sd.verify(plan), 6)
        self.assertEqual(len(records["candidate"]["rejected"]), 3)
        records["witnesses"][0]["share"] = not records["witnesses"][0]["share"]
        with self.assertRaises(ValueError):
            sd.load_rules(records)

    def test_incomplete_experience_must_not_publish(self):
        samples = [(("proven", True), True), (("unknown_truth", True), False)]
        unsafe = sd.refine(samples)["conditions"]
        self.assertTrue(sd.apply(unsafe, ("proven", False)))
        with self.assertRaises(ValueError):
            sd.ComparisonReader(unsafe)
        revised = sd.refine([*samples, (("proven", False), False)])["conditions"]
        self.assertEqual(sd.verify(revised), 6)
        self.assertFalse(sd.apply(revised, ("proven", False)))
        with self.assertRaises(ValueError):
            sd.refine(samples + [(("proven", True), False)])

    def test_veto_survives_and_reader_preserves_identity(self):
        reader = sd.current_comparison()
        for g,r in sd.DOMAIN:
            for sem in ("sufficient", "total"):
                q = dict(value=[3,2] if r else None, guard=g, semantics=sem, query_ref=sem,
                         holds=sd.proposition((g,r),sem), reads=["original"])
                reader.observe(q)
        self.assertEqual(reader.counts, dict(pairs=6, same=1, evaluations=11, assertion=1, unresolved_total=4))
        reader.observe(dict(q, semantics="sufficient", query_ref="first",reads=["different"]))
        reader.observe(q)
        self.assertEqual(reader.counts["pairs"],6)
        reader.observe(dict(q, semantics="sufficient", query_ref="first"))
        with self.assertRaises(ValueError):
            reader.observe(dict(q, holds=True))
        self.assertIsNone(reader.program)
