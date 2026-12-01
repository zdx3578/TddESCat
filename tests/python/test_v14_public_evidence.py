import unittest
from copy import deepcopy

from scripts.v14_public_validation import checked_question_outcomes, semantic_digest
from tests.bench.v14_computation_process import refuted_library_reads


class FrozenLibraryReads(unittest.TestCase):
    def test_counterexample_links_the_frozen_call_to_the_scoped_revision(self):
        event = dict(event_id="after", before_ref="before", action={"id": 2}, command_ref="cmd", sequence=2)
        old, new = {"effect": "original"}, {"effect": "revised"}
        library_ref = "lib_" + semantic_digest(["definition", 1])
        q = dict(definition="query-definition", definition_version="version-1",
                 semantic_digest=semantic_digest(old), channel="translation-port", port=1,
                 operand=[[0, 0, 1]], value=[0, 0], holds=True, guard="proven", window="final", phase=-1,
                 before_ref="before", action=event["action"], context="context", reads=["before"],
                 definition_reads=[library_ref])
        ref = semantic_digest(dict(definition_version=q["definition_version"],
            obligation=dict(definition=q["definition"], port=q["port"]), binding=q["operand"],
            before_ref=q["before_ref"], action=q["action"], context=q["context"], window=q["window"], phase=q["phase"]))
        q["query_ref"] = ref
        decision = dict(adopted_proofs=[], effect_declarations=[q])
        prediction = dict(predicted_values={"claim-" + ref: deepcopy(q)}, action=event["action"],
                          created_before_command={"command_id": "cmd", "sequence": 2})
        checked = dict(query_ref=ref, definition_version=q["definition_version"], semantic_digest=q["semantic_digest"],
                       raw_value=[1, 0], status="refuted", observable=True)
        revision = dict(event_ref="after", domain_continuous=True, withdrawn=q["definition_version"],
                        replacement="version-2", parent_meaning=old, parent_semantics=semantic_digest(old),
                        replacement_meaning=new, replacement_semantics=semantic_digest(new), refuted_queries=[ref])
        report = dict(event_ref="after", effect_query_checks=[checked], revisions=[revision])
        prior, response = {"frame": [[[1, 0, 0], [0, 0, 0]]]}, {"frame": [[[0, 1, 0], [0, 0, 0]]]}

        def audit(library):
            return refuted_library_reads(decision, report, prediction, event, prior, response, {"before"}, 1, library)

        self.assertEqual(audit({library_ref}), [dict(query=ref, definitions=[library_ref],
                                                   withdrawn="version-1", replacement="version-2")])
        self.assertEqual(audit({q["definition"]}), [])
        revision["refuted_queries"] = []
        self.assertEqual(audit({library_ref}), [])
        revision["refuted_queries"] = [ref]
        prediction["predicted_values"]["claim-" + ref]["definition_reads"] = []
        with self.assertRaisesRegex(ValueError, "not read by the frozen query"):
            audit({library_ref})


class PublicRelationOutcomes(unittest.TestCase):
    def test_shared_dispatch_checks_each_public_predicate(self):
        action = {"id": 2}
        event = dict(event_id="after", before_ref="before", action=action)
        contract = dict(question="availability", source="relation", reason="prepare_public_outcome",
                        subject=["prepare_public_outcome", [2, -1, -1], [], [], {"action": 5}],
                        before_ref="before", action=action, queries=[],
                        public_query={"kind": "action_available", "action": 5, "window": "final", "expected": True})
        outcome = dict(question="availability", source="relation", event="after", before_ref="before",
                       action=action, attempted=True, queries=[], public_query=contract["public_query"],
                       status="resolved", reason="public_result_observed", observed=True)
        prior = {"available_actions": [2], "levels_completed": 0}
        response = {"available_actions": [5], "levels_completed": 0, "state": "NOT_FINISHED"}
        decision = {"question_contracts": [contract]}
        report = {"question_settlement": {"questions": [outcome]}}
        self.assertEqual(checked_question_outcomes(decision, report, event, prior, response, (), ()),
                         {"availability": ("resolved", "public_result_observed")})
        outcome["observed"] = False
        with self.assertRaisesRegex(ValueError, "contradicts the original public receipt"):
            checked_question_outcomes(decision, report, event, prior, response, (), ())
