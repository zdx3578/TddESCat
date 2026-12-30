"""A new intervention after a lost attempt can be checked without inferring a cause."""
from copy import deepcopy
import unittest

from scripts.v14_public_validation import checked_question_outcomes, semantic_digest
from tests.bench.v14_computation_process import response_context


class FailedTrace(unittest.TestCase):
    def setUp(self):
        self.opened = dict(guid="same", game_id="sample", state="NOT_FINISHED", full_reset=False,
                           levels_completed=0, frame=[[[4]]], available_actions=[1, 2])
        self.context = context = response_context(self.opened)
        self.receipts = {}
        for i, (name, previous, command) in enumerate([
                ("start", None, 0), ("first", "start", 1), ("lost", "first", 1), ("again", "lost", 0)], 1):
            observation = dict(self.opened, state="GAME_OVER") if name == "lost" else deepcopy(self.opened)
            e = dict(event_id=name, sequence=i, before_ref=previous, action=dict(id=command))
            self.receipts[name] = e, observation
        self.failure = dict(attribution="unresolved", history=["first", "lost"])
        self.start = dict(event="first", before="start", attempt=1, context=context)
        self.checks = dict(first=dict(public_relation_feedback=self.start),
                           lost=dict(public_relation_feedback=dict(event="lost", before="first", attempt=1,
                                                                  failure=self.failure)))
        reason = "revise_failed_trace"
        self.action = action = dict(id=2)
        self.obligation = original = dict(event="lost", first=[1, -1, -1], initial=context, role=None,
                                          attribution="unresolved", attempt=1, level=0, prefix=[],
                                          experiment_path=[], cursor=1)
        subject = [reason, [2, -1, -1], [], [], original]
        domain = [*subject[:4], [["first", original["first"]]], None, None]
        self.key = key = semantic_digest(["relation", domain])
        offer = dict(question=key, source="relation", action=action, subject=subject, reason=reason)
        self.event = dict(event_id="e", before_ref="again", sequence=5, action=action)
        contract = dict(offer, before_ref="again", queries=["port"], model=None)
        self.port = dict(query="port", key="K", version="V", window="final", phase=-1, context=context)
        frozen = dict(before_ref="again", query_ref="port", window="final", phase=-1, context=context)
        self.task = dict(action=action, obligation=original, intent=reason, reads=["lost"], contracts=[],
                         transitions=[dict(key="K", version="V", query_refs=[frozen])])
        self.decision = dict(question_contracts=[contract], coverage_predecessor_version=1, adopted_proofs=[],
                             context_coverage=dict(context=context), public_relation_task=self.task,
                             task_arbitration=dict(candidates=[dict(offer, ready=True, control=False)], served=[key]))
        self.forecast = dict(event_reads=["lost"], predicted_values={"question-"+key: contract})
        self.row = dict(event="e", action=action, attempted=True, question=key, source="relation", before_ref="again",
                        queries=["port"], status="pending", reason="requires_further_evidence")

    def verify(self):
        check = dict(question_settlement=dict(questions=[self.row]))
        return checked_question_outcomes(self.decision, check, self.event, self.opened, {}, [self.port], [],
                                         prediction=self.forecast, receipt=self.receipts.__getitem__,
                                         check_at=self.checks.__getitem__)

    def test_only_pending(self):
        self.assertEqual(self.verify(), {self.key: ("pending", "requires_further_evidence")})
        self.row["status"] = "resolved"
        with self.assertRaises(ValueError):
            self.verify()

    def test_unsupported_or_crossed_domains_never_qualify(self):
        for k in range(6):
            with self.subTest(k=k):
                self.setUp()
                target, name, value = [
                    (self.obligation, "experiment_path", [2]), (self.obligation, "cursor", True),
                    (self.receipts["again"][0], "before_ref", "first"),
                    (self.receipts["lost"][1], "guid", "other"), (self.receipts["lost"][1], "state", "WIN"),
                    (self.decision, "adopted_proofs", [dict(question=self.key)]),
                ][k]
                target[name] = value
                self.assertEqual(self.verify(), {})

    def test_cannot_replace_authority_ports_or_prior_attempt(self):
        for k in range(9):
            with self.subTest(k=k):
                self.setUp()
                target, name, value = [
                    (self.forecast, "event_reads", []), (self.port, "phase", 0), (self.start, "attempt", 2),
                    (self.failure, "attribution", "known"), (self.failure, "history", ["first", "first", "lost"]),
                    (self.obligation, "role", "other"), (self.task, "contracts", [dict(producer="other")]),
                    (self.receipts["first"][0], "action", dict(id=2)), (self.obligation, "initial", "changed"),
                ][k]
                target[name] = value
                with self.assertRaises(ValueError):
                    self.verify()

    def test_other_task_does_not_give_a_revision_its_transition_ports(self):
        def side(version):
            self.setUp()
            self.decision["public_relation_task"] = dict(self.task, intent="other", reads=["first"])
            self.forecast["event_reads"] = ["first"]
            contract, = self.decision["question_contracts"]
            contract["queries"] = self.row["queries"] = []
            self.row["reason"] = "needs_observation"
            if version:
                contract["revision_input"] = "lost"
                self.forecast["event_reads"].append("lost")
            return contract

        for version in (False, True):
            contract = side(version)
            self.assertEqual(self.verify(), {self.key: ("pending", "needs_observation")})
            offers = self.decision["task_arbitration"]["candidates"]
            offers.append(deepcopy(offers[0]))
            self.assertEqual(self.verify(), {self.key: ("pending", "needs_observation")})
            offers[-1]["control"] = True
            self.assertRaises(ValueError, self.verify)
            offers.pop()
            self.row["status"] = "resolved"
            self.assertRaises(ValueError, self.verify)
            contract = side(version)
            self.obligation["initial"] = "wrong"
            self.assertRaises(ValueError, self.verify)
            contract = side(version)
            contract["queries"] = self.row["queries"] = ["port"]
            self.assertRaises(ValueError, self.verify)
            side(version)
            self.receipts["again"][0]["before_ref"] = "first"
            self.assertEqual(self.verify(), {})
            side(version)
            self.decision["adopted_proofs"] = [dict(question=self.key)]
            self.assertEqual(self.verify(), {})
        side(True)
        self.forecast["event_reads"].remove("lost")
        self.assertRaises(ValueError, self.verify)
        side(True)
        self.forecast["event_reads"].append("lost")
        self.assertRaises(ValueError, self.verify)
        contract = side(True)
        contract["revision_input"] = "first"
        self.assertRaises(ValueError, self.verify)
        self.setUp()
        self.decision["question_contracts"][0]["revision_input"] = "lost"
        self.assertRaises(ValueError, self.verify)
