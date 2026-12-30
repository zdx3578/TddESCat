"""An omitted preparation is a contrast, not a proof of its cause."""
from copy import deepcopy
from unittest import TestCase

from scripts.v14_public_validation import checked_question_outcomes, semantic_digest
from scripts.v18_rebound_index import ReboundIndex, Step
from tests.bench.v14_computation_process import response_context


class OmittedPreparation(TestCase):
    def setUp(self):
        self.action = dict(id=2)

        def view(row):
            return dict(game_id="public", guid="trial", state="NOT_FINISHED", available_actions=[1, 2],
                        levels_completed=0, frame=[[row]])

        def event(before, event_id, action):
            return dict(event_id=event_id, before_ref=before, action=dict(id=action), completion="confirmed")

        self.prior, self.after = view([1, 0]), view([1, 3])
        prepared, consumed = view([2, 1]), view([3, 1])
        self.receipts = dict(start=(event(None, "start", 0), self.prior),
                             w=(event("start", "w", 1), prepared),
                             c=(event("w", "c", 2), consumed),
                             new=(event("c", "new", 0), self.prior))
        self.event = event("new", "now", 2)
        index = self.index = ReboundIndex(all_levels=True)
        context = response_context(self.prior)
        writer = Step("start", "w", 0, (1,-1,-1), context, (1,2), False, False)
        baseline = Step("w", "c", 1, (2,-1,-1), response_context(prepared), (1,2), False, False)
        current = Step("new", "now", 0, (2,-1,-1), context, (1,2), False, False)
        fact = dict(writer=1, output_port=1, producer="a"*64, relation="translation-"+"b"*64)
        index.rows.extend([writer, baseline])
        index.roles["test"] = (fact, [(0,0,1,2)], {})
        self.assertEqual(len(index._open(baseline, prepared, {}, self.receipts.__getitem__)), 1)
        index.rows.append(current)
        index._close(current, {}, self.receipts.__getitem__)
        outside = dict(observed_before="start", prepared_before="w", pixel_spans=[[0,1,1,0,1]],
                       available_added=[], available_removed=[])
        trial = self.trial = dict(fact, consumer=2, comparison_context=context, candidates=[fact],
                                  uncontrolled=outside, isolated=False)
        intent = "test_preparation_omission"
        subject = [intent, [2,-1,-1], [], [], trial]
        fields = [[k, fact[k]] for k in ("producer", "relation")]
        self.key = key = semantic_digest(["relation", [*subject[:4], fields, None, None]])
        offer = dict(action=self.action, question=key, subject=subject, source="relation", reason=intent)
        candidate = dict(offer, ready=True, control=False)
        contract = dict(offer, model=None, queries=["q"], before_ref="new")
        self.prediction = dict(event_reads=["start", "w", "c"], predicted_values={"question-"+key:contract})
        port = dict(window="final", phase=-1, context=context)
        self.windows = [dict(port, query="q", key="T", version="t1")]
        self.edge = dict(fact, writer_event="w", kind="role_support", input_port=0, action=None, comparison=0,
                         tested_producer=None, usage="omission_test", scope="historical_contrast", baseline="c",
                         since=1, through=1, reads=["start", "w", "c"])
        task = dict(action=self.action, intent=intent, obligation=trial, contracts=[], fact_reads=[self.edge],
                    reads=["start","w","c"], transitions=[dict(key="T",version="t1",
                    query_refs=[dict(port,query_ref="q",before_ref="new")])])
        self.decision = dict(question_contracts=[contract], coverage_predecessor_version=1, adopted_proofs=[],
                             public_relation_task=task, context_coverage=dict(context=context),
                             task_arbitration=dict(candidates=[candidate,deepcopy(candidate)], served=[key]))
        self.row = dict(action=self.action, question=key, source="relation", event="now", before_ref="new",
                        queries=["q"], attempted=True, status="pending", reason="requires_further_evidence")
        self.omission = dict(status="different_response", writer=1, consumer="c", baseline_effects=1,
                             candidates=[fact], uncontrolled=deepcopy(outside), isolated=False, scope="observed_context")
        evidence = dict(action=self.action, event_ref="c", before_ref="w",
                        effects=[dict(family="pigment", before=[[0,0,2]], after=[[0,0,3]], values=[2,3])])
        self.baseline = dict(evidence=evidence)
        confirmed = dict(intent=intent, result="observed", state="NOT_FINISHED", advanced=False, tests=[])
        feedback = dict(intent=intent, result="observed", tests=[], omission=self.omission)
        self.check = dict(question_settlement=dict(questions=[self.row]),
                          evidence=dict(evidence, event_ref="now", before_ref="new", effects=[]),
                          public_relation_feedback=dict(event="now", before="new", context=context, feedback=feedback,
                                                        fact_flow=dict(confirmed_task=confirmed)))

    def verify(self):
        return checked_question_outcomes(self.decision, self.check, self.event, self.prior, self.after,
                                         self.windows, [], prediction=self.prediction,
                                         check_at={"c":self.baseline}.__getitem__,
                                         receipt=self.receipts.__getitem__, omission_history=self.index)

    def test_pending_cannot_be_promoted_or_paid_twice(self):
        self.assertEqual(self.verify(), {self.key: ("pending", "requires_further_evidence")})
        self.decision["task_arbitration"]["candidates"].pop()
        self.assertEqual(self.verify(), {self.key: ("pending", "requires_further_evidence")})
        self.row["status"] = "resolved"
        self.assertRaises(ValueError, self.verify)
        self.setUp()
        self.index = None
        self.assertEqual(self.verify(), {})

    def test_counterfactual_reuses_its_own_writer_and_only_its_own_measurements(self):
        for i in range(12):
            with self.subTest(mutation=i):
                self.setUp()
                obj, key, value = [
                    (self.trial, "isolated", True),
                    (self.trial["uncontrolled"], "pixel_spans", []),
                    (self.omission, "status", "same_response"),
                    (self.omission, "isolated", True),
                    (self.windows[0], "version", "other"),
                    (self.edge, "writer_event", "c"),
                    (self.prediction, "event_reads", ["w","c"]),
                    (self.edge, "reads", ["w","c"]),
                    (self.decision["task_arbitration"]["candidates"][1], "control", True),
                    (self.baseline["evidence"], "event_ref", "now"),
                    (self.decision["public_relation_task"], "fact_reads", []),
                    (self.decision["public_relation_task"], "reads", ["start","w"]),
                ][i]
                obj[key] = value
                self.assertRaises(ValueError, self.verify)
