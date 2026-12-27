"""An unselected tie, an observed trajectory and a deployed trajectory carry different credit."""
from collections import Counter
from copy import deepcopy
import unittest

from scripts.v21_process_audit import Case, query
from scripts.v22_health_catalog import live_rates
from scripts.v22_step_readings import process_result
from scripts.v22_health_review import verify_process_readings


class TestProcessHealth(unittest.TestCase):
    def setUp(self):
        self.cmd = [1, -1, -1]
        self.phases = [{(1, 0, 5, 7)}, {(1, 0, 7, 5)}]
        self.root = (-1,)*6+(0,)
        self.samples = [Case(key, segment, self.root, (bytes([3, 7]), bytes([3, 5])))
                        for segment, key in enumerate(["x", "y"], 1)]
        info, order = query(self.samples, self.root, 3, bytes([3, 5]), 2, [])
        self.ticket = dict(reads=["x", "y"], information=info, generation=dict(ordered=order))

    def score(self, ticket, phases=None):
        counts, signals, detail = Counter(), {}, {}
        process_result(ticket, self.cmd, "z", self.phases if phases is None else phases, counts, signals, detail)
        return live_rates(counts), signals, detail

    def test_ordered_truth_survives_endpoint_cancellation(self):
        scores, signals, detail = self.score(self.ticket)
        self.assertTrue(signals["process_reuse"])
        self.assertEqual(scores["process_retest"]["trials"], 1)
        self.assertEqual(detail["process"]["support"], ["x", "y"])
        for frames in ([set()], self.phases[::-1], self.phases+[set()]):
            scores, signals, detail = self.score(self.ticket, frames)
            self.assertEqual(scores["process_reuse"]["rate"], 0)
            self.assertFalse(signals["process_retest"])
            self.assertNotEqual(detail["process"]["expected"], detail["process"]["actual"])

    def test_hypothesis_and_unknown_do_not_claim_application(self):
        info, _ = query(self.samples[:1], self.root, 1, bytes([3, 5]), 2, [])
        ticket = dict(self.ticket, information=info, generation=dict(ordered=dict(status="unknown")))
        scores, signals, _ = self.score(ticket)
        self.assertIsNone(scores["process_retest"]["rate"])
        self.assertIsNone(scores["process_reuse"]["rate"])
        self.assertFalse(signals)
        info.update(mode="unseen", expected=None, support=[])
        scores, _, _ = self.score(ticket)
        self.assertEqual(scores["process_support"]["rate"], 0)
        self.assertIsNone(scores["process_reuse"]["rate"])

    def test_no_unsigned_or_cross_event_support(self):
        for change in (dict(support=["x", "x"]), dict(sources=["x", "z"]),
                       dict(expected="wrong"), dict(applied=False), dict(mode="candidate")):
            ticket = dict(self.ticket, information=dict(self.ticket["information"], **change))
            with self.assertRaises(ValueError):
                self.score(ticket)
        ticket = deepcopy(self.ticket)
        ticket["generation"]["ordered"]["windows"].reverse()
        with self.assertRaises(ValueError):
            self.score(ticket)

    def test_independent_settlement_refuses_a_different_event_or_outcome(self):
        c, info = Counter(), {}
        process_result(self.ticket, self.cmd, "z", self.phases, c, {}, info)
        verified = dict(actual=info["process"]["actual"], matched=True, outcome="unchanged")
        verify_process_readings(info, {}, dict(information=verified), c)
        for change in (dict(actual="missing"), dict(outcome="repeated"), dict(matched=False)):
            with self.assertRaises(ValueError):
                verify_process_readings(info, {}, dict(information=dict(verified, **change)), c)
        with self.assertRaises(ValueError):
            verify_process_readings(info, {}, {}, c)
        with self.assertRaises(ValueError):
            verify_process_readings(info, dict(projection=dict(alternatives=dict(coverage=dict(status="offered")))),
                                    dict(information=verified), c)

    def test_displaced_coverage_is_not_an_experiment(self):
        other = [3, -1, -1]
        proposal = dict(alternative=other, issued=False, index=2, sources=["x", "y"])
        ticket = dict(self.ticket, coverage=proposal, route=dict(commands=[self.cmd, other]))
        rates, _, detail = self.score(ticket)
        self.assertEqual(rates["coverage_dispatch"]["rate"], 0)
        self.assertFalse(detail["coverage"]["issued"])
        proposal["issued"] = True
        with self.assertRaises(ValueError):
            self.score(ticket)
