"""Signed historical requests are reconstructed before the current frame may be paid."""
from copy import deepcopy
import unittest

from scripts.v22_operational import digest
from tests.bench.v22_phase_holdout import Projection, enrollment
from tests.bench.v22_phase_projection import commitments
from tests.python.test_v22_phase_projection import request


class PhaseHoldout(unittest.TestCase):
    def setUp(self):
        p = request()
        self.source = list(p.samples)
        self.issue = dict(before="t", command=p.command, reads=["s", "t"], phases=commitments(p))
        self.prior = dict(frame=[[[1, 1]]])
        self.event = dict(before_ref="t", event_id="u")
        self.after = dict(frame=[[[2, 2]]])

    def present(self, **changed):
        issue = dict(self.issue, **changed)
        issue["seal"] = digest(issue)
        test = Projection()
        test.samples = list(self.source)
        plan = test.prepare(self.prior, "t", issue, self.issue["command"])
        return test, plan

    def test_resealed_wrong_input_or_incomplete_output_is_not_a_holdout(self):
        altered = deepcopy(self.issue["phases"])
        altered[0]["members"].pop()
        for change in (dict(reads=["s"]), dict(before="s"), dict(command=[5, -1, -1]), dict(phases=altered),
                       dict(phases=[]), dict(reads=["s", "s", "t"])):
            self.assertRaises(ValueError, self.present, **change)

    def test_withdrawal_is_verified_on_all_declared_sites(self):
        study, plan = self.present()
        study.settle(plan, self.event, self.prior, self.after, continuous=True)
        stats = study.result("probe")
        self.assertEqual(stats["summary"]["counts"]["announced"], 4)
        self.assertEqual(stats["summary"]["counts"]["unavailable"], 2)
        self.assertEqual(stats["withdrawn"], 4)
        self.assertEqual(stats["with_deletion"], 1)
        self.assertRaises(ValueError, study.settle, plan, self.event, self.prior, self.after, continuous=True)

    def test_fixed_enrollment_and_separate_roles(self):
        cases = enrollment()["cases"]
        self.assertEqual(sum(s["case"] == "legacy" and not s["development_game"] for s in cases), 24)
        self.assertEqual(sum(s["case"] == "new" for s in cases), 3)


if __name__ == "__main__":
    unittest.main()
