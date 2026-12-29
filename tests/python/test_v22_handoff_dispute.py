"""A rejected continuation can generate an independently committed question only."""
from copy import deepcopy
import json
from unittest import TestCase

from tests.bench.v22_handoff_dispute import contradiction, settle, revisions
from tests.bench.v22_handoff_arms import sample


class Dispute(TestCase):
    def setUp(self):
        self.antecedent = dict(id="request", members=[[0, 0], [1, 0]], phase=0, prior=9, value=2,
                               sources=["paid"], guards=[[0, 0, 9], [1, 0, 9], [2, 0, 3]])
        self.current = dict(self.antecedent, id="new", value=5, rivals=[2], sources=["other", "paid"],
                            evidence=[dict(value=2, sources=["paid"]), dict(value=5, sources=["other"])])
        self.frames = [[[9, 9, 3, 8]]]
        self.goal = dict(command=[6, 0, 1], old=self.antecedent, current=self.current, holds=[[2, 0, 3]])
        self.revoked = dict(status="rejected", missing=[], failures=[[4, 1, 1, 2], [4, 2, 1, 2]])

    def test_exact_rejection_only_and_source_isolation(self):
        self.assertEqual(contradiction(self.goal, self.revoked, self.frames), [2, 5])
        for key, value in (("members", [[0, 0]]), ("prior", 1), ("phase", 3), ("rivals", []),
                           ("sources", ["paid", "other"]),
                           ("evidence", [dict(value=2, sources=["borrowed"]), dict(value=5, sources=["other"])])):
            with self.assertRaises(ValueError):
                contradiction(dict(self.goal, current=dict(self.current, **{key:value})), self.revoked, self.frames)
        for refusal in (dict(self.revoked, status="natural"), dict(self.revoked, failures=self.revoked["failures"][:1])):
            with self.assertRaises(ValueError):
                contradiction(self.goal, refusal, self.frames)
        with self.assertRaises(ValueError):
            contradiction(self.goal, self.revoked, [[[9, 9, 7, 8]], *self.frames])

    def test_measurement_can_refute_both_and_never_settles_the_rejected_order(self):
        plan = deepcopy(self.goal)
        for new, expected in (([2, 2, 2, 8], 2), ([5, 5, 5, 8], 5), ([5, 2, 5, 8], None), ([8, 8, 5, 8], None)):
            answer = settle(plan, self.frames[-1], [[new]], [2, 5])
            self.assertEqual(answer["supported"], expected)
            self.assertEqual(answer["members"], 2)
            self.assertFalse(answer["legacy_payment"])
            self.assertFalse(answer["control"])
            self.assertEqual(answer["outside"], 1)
        self.assertEqual(plan, self.goal)

    def test_postmortem_requires_a_new_real_counterexample_for_a_changed_guard(self):
        def view(m, a, b):
            return dict(frame=[[[m, m, a, b]]])

        method = deepcopy(self.goal)
        method["old"]["evidence"] = [dict(value=2, sources=["paid"])]
        samples = [sample(view(9, a, b), view(m, a, b), method["command"], e, "earlier")
                   for m, a, b, e in ((2, 3, 1, "paid"), (5, 4, 8, "other"))]
        observed = revisions(dict(goal=method, answers=[2, 5]), samples, view(9, 3, 8), view(2, 3, 8),
                             "new", "prepared")
        self.assertEqual(observed["supported"], 2)
        self.assertEqual(observed, json.loads(json.dumps(observed)))
        old, rival = observed["repairs"]
        self.assertFalse(old["contradicted"])
        self.assertTrue(rival["contradicted"])
        self.assertEqual(old["now"][2], ["new", "paid"])
        self.assertIsNone(rival["now"])
        self.assertEqual(rival["refutation"], "new")
        self.assertIsNone(old["refutation"])
        self.assertEqual(rival["original"][0]["differs"], [[2, 0, 4, 3]])
