"""Counterexamples to identifying policy discovery with a real purchase."""
from copy import deepcopy
import unittest

from scripts.v19_discovery import checked_family_control
from scripts.v19_family_audit import family_ledger, link_reuse
from tests.bench.v14_computation_process import canonical


class FamilyAudit(unittest.TestCase):
    def setUp(self):
        a = [2, -1, -1]
        w = dict(states=[1, 2], goal=[2], belief=[1], max_work=None, versions={"e": "v"},
                 enabled=[dict(state=1, actions=[a]), dict(state=2, actions=[])],
                 observations=[dict(state=i, labels=[str(i)]) for i in [1, 2]],
                 transitions=[dict(state=1, action=a, successors=[2], domain="proven", complete=True,
                                   failed=False, reads=["e"])])
        tree = [dict(belief=[2], action=None, branches=[], dependencies={}),
                dict(belief=[1], action=a, branches=[dict(label="2", child=1)], dependencies={"e": "v"})]
        self.result = dict(scope="declared_model", status="solved", chosen=True, reason="unweighted_tie",
                           rank=1, prior_rank=1, feasible=True, certified=True, elapsed_ns=1, work=1, limit=10000,
                           weighted=False, command=a, complete=True, prior_valid=True, prior=deepcopy(tree),
                           certified_tree=tree, front=[dict(action=a, visible=1, hidden=1, gain=0)])
        self.row = dict(before="r", goal="g", projection=canonical(w), index=1)
        self.task = canonical(self.row)
        self.row.update(task=self.task, family=self.result,
                        service=dict(questions=["q"], direct=False, stage="not_selected"))
        self.candidate = dict(source="public_goal", question="q", action=dict(id=2), family_task=self.task)
        self.arb = dict(candidates=[self.candidate], goal_ticket_question=None)
        self.d = dict(family_audit_version=1, family_searches=[self.task], family_proofs={canonical(w): w},
                      task_arbitration=self.arb)
        self.event = dict(action=dict(id=2), before_ref="r", completion="confirmed")

    def test_reconstruct_tie_and_withdraw_old_proof(self):
        checked_family_control(self.row, self.arb, self.d)
        for change in (dict(prior_rank=0), dict(prior_valid=False), dict(confirmed=True, chosen=False),
                       dict(certified_tree=self.result["prior"][:1]), dict(reason="retained_weighted_tie")):
            with self.assertRaises(ValueError):
                checked_family_control(dict(self.row, family=dict(self.result, **change)), self.arb, self.d)
        self.result["prior"][-1]["dependencies"]["e"] = "old"
        with self.assertRaises(ValueError):
            checked_family_control(self.row, self.arb, self.d)
        self.result.update(prior_valid=False, reason="invalid_incumbent")
        checked_family_control(self.row, self.arb, self.d)

    def test_retained_weighted_tie(self):
        w, = self.d["family_proofs"].values()
        w["transitions"][0]["weights"] = [1]
        self.row.update(projection=canonical(w))
        self.d["family_proofs"] = {canonical(w): w}
        self.result.update(weighted=True, reason="retained_weighted_tie", chosen=False)
        checked_family_control(self.row, self.arb, self.d)

    def test_same_action_can_lose_and_a_paid_action_can_fail_to_resume(self):
        self.assertFalse(family_ledger(self.d, {}, self.event, [self.row])[0]["paid"])
        with self.assertRaises(ValueError):
            family_ledger(self.d, {}, self.event, [])
        self.arb["goal_ticket_question"] = "q"
        with self.assertRaises(ValueError):
            family_ledger(self.d, {}, self.event, [self.row])
        self.row["service"]["stage"] = "selected"
        service = family_ledger(self.d, {}, self.event, [self.row])
        self.assertTrue(service[0]["paid"])
        steps = [dict(event="first", family_service=service)]
        command = {"id": 3}
        follow = dict(event_id="second", before_ref="first", action=command, completion="confirmed")
        link = dict(event="first", next_action=command)
        d = dict(public_goal_recheck=dict(link=link, reason="offer_next_step"))
        link_reuse(steps, d, follow)
        self.assertFalse(service[0]["followup"]["reused"])
        d.update(policy=dict(goal_plan=dict(previous="first")))
        link_reuse(steps, d, follow)
        self.assertTrue(service[0]["followup"]["reused"])
        with self.assertRaises(ValueError):
            family_ledger(self.d, {}, dict(self.event, action=command), [self.row])
