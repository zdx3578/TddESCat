from copy import deepcopy
import unittest

from scripts.v14_public_validation import (
    CONSTRUCTION_METHOD_APPLICATION,
    checked_construction_consumers,
    construction_use_coverage,
    output_observation_proofs,
    semantic_digest,
)


class ConstructionMethodUses(unittest.TestCase):
    def test_method_use_is_recovered_when_both_reported_columns_are_missing(self):
        method = "method-example"
        action = dict(id=2)
        event = dict(event_id="later", before_ref="later-before", sequence=5, action=action, response_blob="later-bytes")
        samples = [
            dict(event=f"sample-{i}", before=f"before-{i}", cutoff=i, group=f"sample-{i}", response=f"bytes-{i}")
            for i in (1, 2)
        ]
        publication = dict(question="original", evidence_ref="observations", samples=samples,
                           method_applications=[dict(root=1, term=dict(kind="ApplyMethod", method=method, operators=[]))])
        lookup = output_observation_proofs(None, evidence=[dict(stable_id="expression", typed_evidence=publication)],
                                           methods=[dict(id=method, reads=["prior-method-read"])])
        reads = [row[k] for row in samples for k in ("event", "before")] + ["prior-method-read"]
        query = dict(query_ref="output", before_ref=event["before_ref"], action=action, definition_version="version",
                     output_reads=[dict(definition="expression")], qualification_origin=dict(question="original",
                     evidence="observations"), reads=reads, holds=True, guard="proven")
        decision = dict(effect_declarations=[query], adopted_proofs=[], question_contracts=[])
        check = dict(effect_query_checks=[dict(query_ref="output", status="supported")])
        prediction = dict(query_scope=["claim-output"], event_reads=reads)
        verified = dict(output="supported")
        problem = CONSTRUCTION_METHOD_APPLICATION + semantic_digest(["original", "expression", "observations", [method]])
        identity = problem, "output", "expression"
        self.assertEqual(construction_use_coverage(decision, check, prediction, event, verified, lookup)["missing"], [identity])

        row = dict(problem=problem, query="output", definition="expression", question="original", proof="observations",
                   methods=[method])
        decision["construction_use_lineage"] = [row]
        self.assertEqual(construction_use_coverage(decision, check, prediction, event, verified, lookup)["missing"], [identity])
        use = dict(row, before=event["before_ref"], event=event["event_id"], response=event["response_blob"],
                   cutoff=event["sequence"], action=action, definition_version="version",
                   status="supported", training=samples, independent=True,
                   group=event["event_id"], purpose="prediction")
        check["public_relation_feedback"] = dict(construction_uses=[use])
        self.assertEqual(construction_use_coverage(decision, check, prediction, event, verified, lookup)["missing"], [])

        def receipt(ref):
            source = next(s for s in samples if s["event"] == ref)
            return dict(before_ref=source["before"], response_blob=source["response"], sequence=source["cutoff"]), None

        def audit(material):
            return checked_construction_consumers(decision, material, prediction, event, verified, receipt, lookup,
                                                  {}, dict, frozen_proofs=lookup)

        self.assertTrue(audit(check)[0]["source_outside_support"])
        forged = deepcopy(check)
        forged["public_relation_feedback"]["construction_uses"][0]["methods"] = ["substituted"]
        with self.assertRaisesRegex(ValueError, "changed its published construction methods"):
            audit(forged)

    def test_archived_use_without_a_method_stays_readable(self):
        action = dict(id=1)
        event = dict(before_ref="ordinary-before", action=action, sequence=5)
        proof = dict(evidence_ref="original-proof", question="original", samples=[dict(cutoff=1)])
        lookup = output_observation_proofs(None, evidence=[dict(stable_id="entry", typed_evidence=proof)])
        row = dict(problem="legacy", query="output", definition="entry", question="original", proof="original-proof")
        query = dict(query_ref="output", before_ref=event["before_ref"], action=action, reads=["source"],
                     output_reads=[dict(definition="entry")],
                     qualification_origin=dict(question="original", evidence="original-proof"))
        decision = dict(effect_declarations=[query], construction_use_lineage=[row], adopted_proofs=[], question_contracts=[])
        check = dict(effect_query_checks=[dict(query_ref="output", status="supported")],
                     public_relation_feedback=dict(construction_uses=[row]))
        prediction = dict(query_scope=["claim-output"], event_reads=["source"])
        result = construction_use_coverage(decision, check, prediction, event, dict(output="supported"), lookup)
        self.assertEqual(result["missing"], [])
        self.assertEqual(result["unexpected"], [])


if __name__ == "__main__":
    unittest.main()
