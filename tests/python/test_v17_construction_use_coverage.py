import unittest

from scripts.v14_public_diagnosis_audit import construction_projection_comparison
from scripts.v14_public_validation import checked_construction_consumers, construction_use_coverage


class ConstructionUseCoverageTests(unittest.TestCase):
    def setUp(self):
        self.event = dict(event_id="new", before_ref="before", action={"id": 1}, sequence=6)
        self.lineage = dict(problem="problem", definition="definition", query="output",
                            question="source-question", proof="training-proof")
        declaration = dict(query_ref="output", action=self.event["action"], before_ref="before",
                           output_reads=[{"definition": "definition"}], reads=["before"],
                           qualification_origin={"question": "source-question", "evidence": "training-proof"})
        self.decision = dict(construction_use_lineage=[self.lineage], effect_declarations=[declaration],
                             adopted_proofs=[], question_contracts=[])
        self.check = dict(effect_query_checks=[dict(query_ref="output", status="supported")], public_relation_feedback={})
        self.prediction = dict(query_scope=["claim-output"], event_reads=["before"])

    def frozen_proofs(self, definition, evidence, question):
        self.assertEqual((definition, evidence, question), ("definition", "training-proof", "source-question"))
        return {"samples": [{"cutoff": 2}, {"cutoff": 4}]}

    def test_an_entire_missing_column_is_detected_by_the_existing_auditor(self):
        coverage = {}
        cards = checked_construction_consumers(
            self.decision, self.check, self.prediction, self.event, {"output": "supported"},
            None, None, None, None, frozen_proofs=self.frozen_proofs, coverage=coverage)
        self.assertEqual(cards, [])
        self.assertEqual(coverage["missing"], [("problem", "output", "definition")])
        self.assertEqual(coverage["expected"][0]["verified_outcome"], "supported")
        self.assertEqual(coverage["expected"][0]["purpose"], "prediction")
        action = dict(event="new", audit=dict(construction_use_coverage=coverage))
        self.assertEqual(construction_projection_comparison({}, [action], {"new"})["missing_construction_uses"],
                         [("new", "problem", "output", "definition")])
        self.assertEqual(construction_projection_comparison({}, [action], set())["missing_construction_uses"], [])

    def test_available_without_a_frozen_read_does_not_create_an_expected_use(self):
        self.prediction["query_scope"].clear()
        self.check["public_relation_feedback"]["construction_uses"] = [self.lineage]
        coverage = construction_use_coverage(self.decision, self.check, self.prediction, self.event, {}, self.frozen_proofs)
        self.assertEqual(coverage["pending"][0]["state"], "available_without_frozen_read")
        self.assertEqual(coverage["expected"], [])
        self.assertEqual(coverage["unexpected"], [("problem", "output", "definition")])

    def test_unavailable_publication_does_not_create_an_expected_use(self):
        coverage = construction_use_coverage(self.decision, self.check, self.prediction, self.event, {}, None)
        self.assertEqual(coverage["pending"][0]["state"], "publication_unavailable_at_dispatch")
        self.assertEqual(coverage["missing"], [])


if __name__ == "__main__":
    unittest.main()
