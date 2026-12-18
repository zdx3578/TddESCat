"""Recompute common-policy blockers on finite graphs without action receipts."""
from copy import deepcopy
import unittest

from scripts.v19_discovery import checked_family_control
from tests.bench.v14_computation_process import canonical


class CommonPolicyProof(unittest.TestCase):
    def setUp(self):
        a, b, c = [[i, -1, -1] for i in (1, 2, 3)]
        self.proof = dict(states=[1, 2, 3, 4, 5], goal=[5], belief=[1, 2], versions={},
                          enabled=[dict(state=i, actions=m) for i, m in
                                   enumerate(([a], [a], [b], [c], []), 1)],
                          observations=[dict(state=i, labels=[str(i)]) for i in range(1, 6)],
                          transitions=[dict(state=i, action=k, successors=[j], domain="proven", complete=True,
                                            failed=False, reads=[]) for i, k, j in
                                       ((1, a, 3), (2, a, 4), (3, b, 5), (4, c, 5))],
                          projected_inputs=dict(frontier=[], prefix=dict(depth=1)))
        branches = [dict(label=str(i), survivors=[i-2], states=[i], rank=1) for i in (3, 4)]
        self.experiment = dict(action=a, branches=branches, worst=1)
        self.diagnosis = dict(deadline=1, frontier=[], rejected=[], experiments=[self.experiment])
        self.result = dict(scope="declared_model", status="depth_limit", chosen=False, reason="no_certified_policy",
                           prior_rank=None, feasible=False, certified=False, elapsed_ns=1, work=10, limit=10000,
                           weighted=False, prior_valid=False, prior=[], diagnosis=self.diagnosis)

    def check(self):
        key = canonical(self.proof)
        decision = dict(family_audit_version=1, family_diagnosis_version=1, family_proofs={key: self.proof})
        checked_family_control(dict(projection=key, family=self.result), {}, decision)

    def test_bound_and_original_explanations(self):
        self.check()
        for field, value in (("deadline", 2), ("experiments", []), ("rejected", [[1, -1, -1]])):
            self.result["diagnosis"] = dict(self.diagnosis, **{field: value})
            with self.assertRaises(ValueError):
                self.check()
        del self.result["diagnosis"]
        with self.assertRaises(ValueError):
            self.check()
        self.result["diagnosis"] = deepcopy(self.diagnosis)
        self.result["diagnosis"]["experiments"][0]["branches"][0]["survivors"] = [2]
        with self.assertRaises(ValueError):
            self.check()
        self.result["diagnosis"] = self.diagnosis
        self.proof["projected_inputs"]["prefix"]["depth"] = self.diagnosis["deadline"] = 2
        with self.assertRaises(ValueError):
            self.check()

    def test_closed_conflict_and_missing_coverage(self):
        self.proof["observations"][3]["labels"] = ["3"]
        self.experiment.update(branches=[dict(label="3", survivors=[1, 2], states=[3, 4], rank=None)], worst=2)
        self.result["status"] = "no_policy_in_scope"
        self.check()
        self.proof["projected_inputs"]["frontier"] = self.diagnosis["frontier"] = [4]
        with self.assertRaises(ValueError):
            self.check()
        self.result["status"] = "incomplete"
        self.check()
        self.proof["transitions"][1]["complete"] = False
        with self.assertRaises(ValueError):
            self.check()
        self.diagnosis.update(experiments=[], rejected=[[1, -1, -1]])
        self.check()

    def test_terminal_policy_has_no_post_goal_obligation(self):
        self.proof["goal"] = [1, 2]
        self.proof["transitions"][0]["complete"] = False
        self.diagnosis.update(experiments=[])
        tree = [dict(belief=[1, 2], action=None, branches=[], dependencies={})]
        self.result.update(status="solved", certified=True, feasible=True, chosen=True, reason="first_solution",
                           complete=True, rank=0, certified_tree=tree, front=[], command=None, work=0)
        self.check()
