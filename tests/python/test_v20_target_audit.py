import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from scripts.v20_target_audit import context, source_policies, verify_step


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

    def verify(self, decision=None, **kwargs):
        return verify_step(self.prior, self.event, decision or self.decision, self.check, "sha",
                           {"old"}, {"last"}, set(), **kwargs)

    def test_source_chain_and_rebinding(self):
        with tempfile.TemporaryDirectory() as folder:
            learning = Path(folder)
            job = learning / "job-000001"
            (job / "input").mkdir(parents=True)

            def write(path, data):
                path.write_text(json.dumps(data))
                return hashlib.sha256(path.read_bytes()).hexdigest()

            row = dict(origin="reset", available_after="old", actions=2, result="published",
                       job=job.name, episodes=2, publication="p")
            write(learning / "source-policies.json", [row])
            manifest = job / "input/manifest.json"
            digest = write(manifest, dict(job_id=job.name, evidence_snapshot_id="policy-key"))
            write(job / "assessment.json", dict(result="published", kind="policy", key="key", publication="p",
                                                status=dict(code=0, frozen_search=dict(manifest=digest))))
            policy = dict(publication="p", definition="d", model="m", training=["old"], available_after="old",
                          body=dict(definitions=["d"], scope="scope"))
            write(job / "policy-publication.json", dict(available_after="old", input_sha256=digest,
                                                       publication="p", snapshot="policy-key", policies=[policy]))
            write(job / "policy-corpus.json", dict(model="m", episodes=[{}, {}], events=["old"]))

            def check():
                return source_policies(learning, {"reset", "old"}, dict(publication="p"),
                                       only_policies=True, initial="p")

            published = check()
            self.assertEqual(self.verify(published=published)[0], {"scope"})
            invalidation = dict(scope="scope", expected_from="old", event="now", publication="p", definition="d")
            self.check["relation_policy_invalidations"] = [invalidation]
            self.assertEqual(self.verify(published=published)[0], {"scope"})
            invalidation["publication"] = "unrelated"
            with self.assertRaises(ValueError):
                self.verify(published=published)
            self.check["relation_policy_invalidations"] = []
            for bad in ({}, {"scope": dict(policy, publication="other")},
                        {"scope": dict(policy, training=["unrelated"])}, {"scope": dict(policy, definition="other")}):
                with self.assertRaises(ValueError):
                    self.verify(published=bad)
            unrelated = learning / "job-000002"
            unrelated.mkdir()
            with self.assertRaises(ValueError):
                check()
            unrelated.rmdir()
            manifest.write_text("{}")
            with self.assertRaises(ValueError):
                check()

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
