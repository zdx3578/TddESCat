"""Finite scheduling problems. No environment, recorded actions or trial outcomes."""

import unittest

from tests.bench.check_real_public import (
    checked_experiment_deadlines, experiment_deadline_report, experiment_dispatch_cost,
    experiment_rotation, frozen_offer_ranking,
)


def initial(question, action):
    return dict(question=question, action=action, ready=True, control=False, contrast=True, unvisited=False,
                source="public_goal", reason="prepare_observed_effect", unit="controlled_contrast",
                comparison_scope="contrast", planning_service=dict(linked=False, binding=False),
                capability=dict(previous=None, goal=dict(condition=dict(producer=action))))


def coverage(action):
    return dict(question="coverage", action=action, ready=True, control=False, unvisited=True,
                unit="public_coverage", source="base", comparison_scope="coverage")


class ExperimentDeadlineTest(unittest.TestCase):
    def setUp(self):
        self.start = initial("start", dict(id=1))
        self.open = coverage(dict(id=2))
        self.offers = [self.open, self.start]
        self.ready = {"coverage", "start"}
        self.arb = dict(experiment_deadline_version=1, action_comparison_version=3, coverage_service_version=1,
                        comparison_before=None, coverage_start=True, remaining_actions=2,
                        history_continuations=[], branch_continuations=[])

    def rank(self, index):
        return frozen_offer_ranking(self.offers, self.ready, index, compatible=True, arbitration=self.arb)[0]

    def test_coverage_shares_only_the_last_start_and_never_a_whole_contrast_domain(self):
        # Other questions in the same nominal unit have no dispatch deadline.
        unrelated = dict(source="repeat_confirmation", question="other", action=dict(id=3), ready=True,
                         control=False, unit="controlled_contrast", unvisited=False, comparison_scope="contrast")
        self.offers.extend([unrelated] * 7)
        self.ready.add("other")
        self.assertEqual([self.rank(i)["question"] for i in range(4)], ["coverage", "start"] * 2)
        self.arb["remaining_actions"] = 3
        self.assertIs(self.rank(1), self.open)
        self.arb["remaining_actions"] = 2**63-1
        self.assertIs(self.rank(1), self.open)
        self.arb["remaining_actions"] = 2
        self.arb.pop("experiment_deadline_version")
        self.assertIs(self.rank(1), self.open)

    def test_control_and_unranked_questions_do_not_gain_a_turn(self):
        self.ready.remove("start")
        self.assertIs(self.rank(1), self.open)
        self.ready.add("start")
        self.arb.update(coverage_start=False, branch_continuations=["coverage"])
        self.assertIs(self.rank(1), self.open)
        self.start["control"] = True
        with self.assertRaises(ValueError):
            self.rank(1)

    def test_cost_uses_shared_chain_dispatches_and_worst_branch_including_the_consumer(self):
        self.assertEqual(experiment_dispatch_cost(self.start), ("pair", 2))
        goal = self.start["capability"]["goal"]
        goal.update(chain=[(1, 2), (2, 3)], confirmed=[], stage=0)
        self.assertEqual(experiment_dispatch_cost(self.start), ("chain", 3))
        with self.assertRaises(ValueError):
            self.rank(1)
        from tests.python import test_v18_effect_routes as routes
        relation = routes.ExperimentalRouteTest()
        relation.setUp()
        steps = relation.plan()[1]
        route = dict(steps=steps, confirmed=[])
        p = dict(self.start, reason="route_observed_effect",
                 capability=dict(goal={}, previous=None, route=route, live=relation.views[1]))
        self.assertEqual(experiment_dispatch_cost(p), ("route", 3))
        self.assertIsNone(experiment_dispatch_cost(dict(p, capability=dict(previous=1))))
        steps[0]["rank"] = None
        with self.assertRaises(ValueError):
            experiment_dispatch_cost(p)

    def test_complete_coordinate_commands_then_distinct_questions(self):
        x, y = (6, 2, 3), (6, 2, 4)
        rows = [dict(action=a, question=q, required=2, admitted=True)
                for a, q in ((x, "b"), (y, "c"), (x, "a"), (x, "a"))]
        allocation = [experiment_rotation(rows, [(1, -1, -1)], 2, i)[3] for i in range(8)]
        self.assertEqual(allocation, [None, (x, "a"), None, (y, "c"), None, (x, "b"), None, (y, "c")])
        self.assertIsNone(experiment_rotation(rows, [], 2, 3)[3])

    def test_service_is_bound_to_the_actual_planning_ticket(self):
        self.open["action"] = self.start["action"]
        self.offers.append(initial("other", self.start["action"]))
        self.ready.add("other")
        for index, expected in [(0, ["accompanying", "not_served"]), (1, ["not_served", "leader"])]:
            schedule = checked_experiment_deadlines(self.offers, self.ready, self.ready, index, self.arb,
                                                    protected=False, cover=True)
            report = experiment_deadline_report(schedule, self.offers, self.rank(index), self.ready)
            self.assertEqual([r["service"] for r in report["rows"]], expected)
            self.assertEqual(report["due"], [[1, -1, -1]])
            self.assertEqual(report["turn"], "experiment" if index else "coverage")
