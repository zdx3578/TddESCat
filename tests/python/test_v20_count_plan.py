import unittest

from scripts.v19_count_demand_audit import audit_count_history
from tddesc_tools.generation_diagnosis import decision_demand
from tddesc_tools.resource_watch import program_metrics


class PhysicalCountPlans(unittest.TestCase):
    def setUp(self):
        self.work = dict(branches=2, postponed=20, restored=0, restore_ns=0, definition_reads=10, definition_ns=8)
        self.plan = dict(reason="on_demand", lower=4, upper=24, samples=0, complete=0, expected=None,
                         expected_ns=None, direct_reads=False, planning_ns=3)
        self.demand = dict(channel="count-"+"a"*64, scope=dict(meter="e"*64, absent=True), forms=3, guards=4,
                           terms=1, hypotheses=8, representative=None, deferred=[], separated=2,
                           forecast=dict(raw=24, attempted=24, probes=3, physical=3, preparation_ns=2),
                           generation_ns=10, partition=self.work, physical=self.plan)
        candidate = dict(version="mechanism-"+"d"*64, active=24, attempted=24, withdrawn=0,
                         aliases=21, programs=2, dormant=0, protected=0, demand=self.demand)
        vote = dict(action=[1, -1, -1], attempts=[candidate], total=24, projection=dict(programs=2, aliases=21))
        self.decision = dict(action=dict(id=2), count_guard_plan_version=1, count_partition_version=1,
                             count_plan_version=1, scalar_work=dict(competition=[
                                 vote, dict(action=[2, -1, -1], attempts=[], total=0)]))

    def test_past_samples_only_and_independent_costs(self):
        history = {}
        audit_count_history(history, self.decision)
        self.plan.update(samples=1, expected=4)
        self.work.update(restored=20, restore_ns=25)
        audit_count_history(history, self.decision)
        self.plan.update(samples=2, complete=1, expected=14, expected_ns=43)
        self.work["restore_ns"] = 20
        self.assertEqual(program_metrics(self.decision)["ranking.planning.ns"], 3)
        costs = audit_count_history(history, self.decision)
        self.assertEqual((costs["identity_absolute_error"], costs["time_absolute_error_ns"]), (10, 5))
        with self.assertRaisesRegex(ValueError, "wrong prefix"):
            audit_count_history(history, self.decision)
        self.plan.update(samples=3, complete=2, expected=17, expected_ns=43)
        with self.assertRaisesRegex(ValueError, "mismatched costs"):
            audit_count_history(history, self.decision)
        self.plan.update(expected_ns=38)
        audit_count_history(history, self.decision)

    def test_direct_trial_is_censored_and_forces_next_recheck(self):
        history = {}
        self.work.update(restored=20, restore_ns=5)
        audit_count_history(history, self.decision)
        self.plan.update(samples=1, complete=1, expected=24)
        audit_count_history(history, self.decision)
        self.plan.update(samples=2, complete=2, reason="prior_full", lower=24)
        self.demand["partition"] = None
        counts = audit_count_history(history, self.decision)
        self.assertEqual(counts["physical_prior_full"], 1)
        self.assertNotIn("estimated_identity_groups", counts)
        self.assertEqual(history, {})

    def test_withdrawn_method_keeps_every_identity_and_does_not_train(self):
        history = {}
        self.plan.update(reason="withdrawn", lower=24, expected=24)
        self.demand["partition"] = None
        costs = audit_count_history(history, self.decision)
        self.assertEqual(costs["physical_withdrawn"], 1)
        self.assertEqual(history, {})
        self.demand["partition"] = self.work
        with self.assertRaises(ValueError):
            decision_demand(self.decision)

    def test_reject_missing_or_unsafe_physical_plans(self):
        for key, value in (("upper", 25), ("lower", 6), ("samples", 10), ("complete", True),
                           ("reason", "selected"), ("expected", 4), ("expected_ns", 10), ("planning_ns", -1)):
            self.demand["physical"] = dict(self.plan, **{key:value})
            with self.assertRaises(ValueError):
                decision_demand(self.decision)
        self.demand["physical"] = self.plan
        self.work["definition_reads"] = 6
        with self.assertRaisesRegex(ValueError, "partial definitions"):
            decision_demand(self.decision)
        self.work["definition_reads"] = 10
        self.demand.pop("physical")
        with self.assertRaises(ValueError):
            decision_demand(self.decision)
