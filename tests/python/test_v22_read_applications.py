"""Read generation accounting must bind every round to the preceding grant."""
from copy import deepcopy
import unittest

from scripts.v21_read_generation import compare_read_route, read_cases, unedited


class ReadApplications(unittest.TestCase):
    def setUp(self):
        self.ports = [dict(cost=1, inputs=[]) for _ in range(4)]
        self.route = dict(work=14, selected=[1], conflict=[dict(selected=[], cut=[1, 2, 3])])
        self.traces = []
        self.counts, self.samples = read_cases(unedited(), dict(root="a"), 3, [self.route] * 2,
                                               ports=self.ports, traces=self.traces)

    def test_repeated_calls_have_two_bills_and_one_training_example(self):
        self.assertEqual(len(self.traces), 2)
        self.assertEqual(len(self.samples), 1)
        comparison = compare_read_route(unedited(), self.route, self.traces[0])
        self.assertEqual(len(comparison["rounds"]), 2)
        self.assertEqual(comparison["status"], "equal")
        self.assertEqual(comparison["child_work"], self.route["work"])
        self.assertEqual(comparison["parent_work"], self.route["work"])
        self.assertEqual(comparison["parent"], comparison["child"])
        self.assertEqual(comparison["parent"]["states"] * 2, self.counts["states"])
        self.assertEqual(comparison["rounds"][1]["parent_limit"], 99990)

    def test_search_factors_preserve_independent_charges_and_one_training_vote(self):
        actual = {}
        counts, seeds = read_cases(unedited(), dict(root="a"), 3, [self.route]*2,
                                   ports=self.ports, execution=actual)
        self.assertEqual((counts, seeds), (self.counts, self.samples))
        self.assertEqual(actual["rounds"], 4)
        self.assertEqual(actual["reused"], [[3,1], [4,2]])
        self.assertEqual({k: 2*v for k,v in actual["executed"].items()}, counts)
        other = deepcopy(self.route)
        other["conflict"][0]["cut"] = [1, 2, 4]
        fresh = {}
        read_cases(unedited(), dict(root="b"), 3, [self.route, other], ports=self.ports, execution=fresh)
        self.assertEqual(fresh["reused"], [[3,1]])
        self.assertGreater(fresh["executed"]["states"], actual["executed"]["states"])

    def test_incomplete_parent_cannot_claim_savings(self):
        comparison = compare_read_route(unedited(), self.route, self.traces[0], parent_budget=11)
        self.assertEqual(comparison["status"], "incomplete")
        self.assertIsNone(comparison["savings"])
        self.assertIsNone(comparison["parent_work"])
        self.assertEqual(comparison["rounds"][-1]["status"], "work_limit")
        blocked = compare_read_route(unedited(), self.route, self.traces[0], parent_budget=9)
        self.assertEqual(blocked["status"], "incomplete")
        self.assertEqual(blocked["rounds"][-1]["status"], "exhausted")

    def test_changed_parent_answer_or_detached_trace_is_rejected(self):
        trace = deepcopy(self.traces[0])
        trace[-1][2]["selected"] = [3]
        with self.assertRaises(ValueError):
            compare_read_route(unedited(), self.route, trace)
        with self.assertRaises(ValueError):
            compare_read_route(unedited(), self.route, self.traces[0][:-1])
        wrong = deepcopy(self.route)
        wrong["conflict"][0]["cut"] = [1, 2]
        with self.assertRaises(ValueError):
            compare_read_route(unedited(), wrong, self.traces[0])
