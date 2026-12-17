from copy import deepcopy
import unittest

from tddesc_tools.generation_diagnosis import inspect_growth, pressure


class TestGenerationDiagnosis(unittest.TestCase):
    def setUp(self):
        self.change = dict(examined=12, incremental=dict(
            new_slots=6, changed_slots=4, unchanged_slots=2, proof_references=6, proof_reuses=3,
            new_leaf_slots=5, new_leaf_prior_matches=1))
        self.demand = dict(channel="count-"+"f"*64, scope=dict(meter="a"*64, absent=True),
                           terms=5, hypotheses=24, forms=3, guards=2, representative="a"*64,
                           deferred=["b"*64], separated=0)
        self.group = dict(version="mechanism-"+"c"*64, active=6, attempted=6, dormant=0,
                          protected=0, withdrawn=0, aliases=5, programs=1, demand=self.demand)
        self.vote = dict(action=[1,-1,-1], attempts=[self.group], total=6, projection=dict(aliases=5, programs=1))
        self.decision = dict(action=dict(id=1), scalar_work=dict(competition=[self.vote]))
        self.check = dict(source_independence=dict(requests=6, executions=2, runs=[[1, 1],[2, 4],[1, 1]],
                                                 proofs=[dict(status="separate"), dict(status="unknown")]))

    def read(self):
        return inspect_growth(self.decision, self.check, self.change, 6)

    def test_relevance_and_reinspection(self):
        first = self.read()
        self.assertEqual(first["counts"]["avoided_combinations"], 6)
        self.assertEqual(first["targets_per_meter"], {"a"*64:1})
        self.assertEqual(first["sources"]["separate_read_sets"], 1)
        self.assertEqual(first["sources"]["separate_requests"], 2)
        later = deepcopy(first)
        later["counts"].update(selected=7, active=7)
        self.assertEqual(pressure([dict(generation=first),dict(generation=later)])[
            "growth_without_more_separate_read_sets"], 1)
        self.assertNotIn("growth_without_more_separate_read_sets",
                         pressure([dict(generation=first), {}, dict(generation=later)]))
        self.assertEqual(pressure([]), {})

    def test_counterexample_and_source_changes_cannot_sleep(self):
        for key, value in (("separated", 1), ("representative","b"*64), ("guards",3),
                           ("deferred",["d"*64]*2), ("scope",None)):
            prior = self.demand[key]
            self.demand[key] = value
            with self.assertRaises(ValueError):
                self.read()
            self.demand[key] = prior
        self.group.update(protected=1)
        with self.assertRaises(ValueError):
            self.read()

    def test_cannot_report_a_missing_receipt_or_a_negative_delta_as_clean(self):
        self.change["examined"] = 11
        with self.assertRaises(ValueError):
            self.read()
        self.change["examined"] = 12
        self.check["source_independence"]["runs"].pop()
        with self.assertRaises(ValueError):
            self.read()

    def test_frozen_forecast_must_precede_the_observed_balance(self):
        self.decision["count_guard_plan_version"] = 1
        with self.assertRaises(ValueError):
            self.read()
        forecast = dict(raw=12, attempted=6, probes=1, physical=1, preparation_ns=0)
        self.demand.update(forecast=forecast, generation_ns=30)
        self.assertEqual(self.read()["counts"]["absolute_error"],0)
        for key, n in (("raw",10), ("attempted",10), ("physical",2), ("probes",0), ("preparation_ns",False)):
            self.demand["forecast"] = dict(forecast,**{key:n})
            with self.assertRaises(ValueError):
                self.read()
        self.demand.update(separated=None, deferred=[], representative=None,
                           forecast=dict(forecast, raw=None, attempted=None, probes=0, physical=0))
        observed = self.read()["counts"]
        self.assertEqual(observed["unpredicted"],1)
        self.assertNotIn("absolute_error",observed)

    def test_partition_respects_logical_counts_and_selected_identity_barrier(self):
        self.decision.update(count_guard_plan_version=1, count_partition_version=1)
        self.demand.update(partition=None, forecast=dict(raw=12, attempted=6, probes=1, physical=1,
                                                       preparation_ns=0), generation_ns=1)
        other = deepcopy(self.vote)
        other.update(action=[2,-1,-1], total=18, projection=dict(aliases=15, programs=2))
        candidate = other["attempts"][0]
        candidate.update(active=18, attempted=18, aliases=15, programs=2)
        work = dict(branches=1, postponed=6, restored=0, restore_ns=0)
        row = candidate["demand"]
        row.update(partition=work, separated=1, representative=None, deferred=[], guards=3,
                   forecast=dict(raw=18, attempted=18, probes=2, physical=1, preparation_ns=2))
        self.decision["scalar_work"]["competition"].append(other)
        totals = self.read()["counts"]
        self.assertEqual((totals["active"], totals["unbuilt_rows"]), (24, 6))
        self.assertEqual((totals["materialized_active"], totals["materialized_absent"]), (18,18))
        self.assertEqual(pressure([dict(generation=self.read())])["outside_selected_action"], 12)
        from tddesc_tools.resource_watch import program_metrics
        self.assertEqual(program_metrics(self.decision)["ranking.unbuilt.identities"], 6)
        row["partition"] = dict(work, definition_reads=6, definition_ns=11)
        self.assertEqual(self.read()["counts"]["definition_only"], 6)
        row["partition"] = dict(work, definition_reads=2, definition_ns=1)
        with self.assertRaisesRegex(ValueError, "partial definitions"):
            self.read()
        row["partition"] = dict(work, definition_reads=6)
        with self.assertRaises(ValueError):
            self.read()
        for k,v in (("postponed",8), ("restored",4), ("branches",2), ("restore_ns", 3)):
            row["partition"] = dict(work, **{k:v})
            with self.assertRaises(ValueError):
                self.read()
        row["partition"] = work
        self.decision["action"]["id"] = 2
        from tddesc_tools.generation_diagnosis import decision_demand
        with self.assertRaisesRegex(ValueError, "before dispatch"):
            decision_demand(self.decision)
        work.update(restored=6, restore_ns=10)
        full = decision_demand(self.decision)["counts"]
        self.assertEqual((full["selected_restored_rows"], full["unbuilt_rows"]), (6, 0))
        del row["partition"]
        with self.assertRaises(ValueError):
            decision_demand(self.decision)
