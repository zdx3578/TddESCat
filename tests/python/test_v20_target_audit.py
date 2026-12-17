import copy
import unittest

from scripts.v20_target_audit import context, verify_step


class TargetAudit(unittest.TestCase):
    def setUp(self):
        self.prior = dict(frame=[[[2, 3], [5, 1]]], levels_completed=0, available_actions=[1, 6])
        action = dict(id=6, x=1, y=0)
        before = context(self.prior)
        self.event = dict(event_id="now", before_ref="last", command_ref="cmd", action=action)
        candidate = dict(kind="target_revalidation", scope="hypothesis", policy_scope="scope", context=before,
                         reads=["last"], action=action, publication="p", definition="d")
        baseline = dict(id=1)
        proposal = dict(action=action, control=False, question="q")
        row = dict(source="sha", withdrawn=[], context=before, baseline=baseline, candidate=candidate, activated=True,
                   offers=[proposal], choice=dict(**proposal, source="relation_policy"), action=action)
        policy = dict(purpose=candidate, definition="d", publication="p", training=["old"],
                      available_after="old", baseline_action=baseline, changed_action=True)
        self.decision = dict(frozen_relation_version=1, command_id="cmd", before_ref="last", action=action,
                             target_revalidation=row, relation_policy=policy,
                             public_relation_task=dict(action=action, obligation=dict(purpose=candidate)))
        claim = dict(action=action, event="now", claim="refuted")
        feedback = dict(result="withdrawn", event="now", definition="d", claim_scope=claim)
        self.check = dict(action=action, relation_policy_feedback=feedback, relation_policy_invalidations=[],
                          target_revalidation=dict(event="now", feedback=feedback, withdrawn=["scope"]))

    def verify(self, decision=None):
        return verify_step(self.prior, self.event, decision or self.decision, self.check, "sha",
                           {"old"}, {"last"}, set())

    def test_withdrawn(self):
        revoked, totals = self.verify()
        self.assertEqual(revoked, {"scope"})
        self.assertEqual(totals["refuted"], 1)
        self.assertEqual(totals["changed_primary"], 1)
        self.check["target_revalidation"]["withdrawn"] = []
        with self.assertRaises(ValueError):
            self.verify()

    def test_wrong_candidate_binding_or_grant(self):
        for key, value in (("reads", ["old"]), ("context", "earlier"), ("action", dict(id=6, x=0, y=0))):
            decision = copy.deepcopy(self.decision)
            decision["target_revalidation"]["candidate"][key] = value
            with self.assertRaises(ValueError):
                self.verify(decision)
        self.decision["target_revalidation"]["offers"][0]["control"] = True
        with self.assertRaises(ValueError):
            self.verify()

    def test_unexecuted_policy(self):
        self.decision["target_revalidation"]["activated"] = False
        with self.assertRaises(ValueError):
            self.verify()
