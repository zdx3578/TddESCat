"""Finite frozen offer sets only. No public events or simulated rollouts."""

from copy import deepcopy
import json
import unittest

from scripts.v18_public_pair import deadline_ablation, preparation_tickets
from tests.bench.check_real_public import (
    checked_experiment_deadlines, experiment_deadline_report, frozen_offer_ranking,
)
from tests.python.test_v18_experiment_deadlines import coverage, initial


def offers(*, index=3, remaining=2, same_click=False, protected=False):
    producer = initial("start", dict(id=6, x=2, y=1))
    producer["capability"]["goal"]["definition"] = "experiment"
    exploration = coverage(dict(id=6, x=2, y=1 if same_click else 0))
    proposals = [producer, exploration]
    ready = {"coverage", "start"}
    arb = dict(candidates=proposals, ready=sorted(ready), ranking_ready=sorted(ready), service_index=index,
               experiment_deadline_version=1, action_comparison_version=3, coverage_service_version=1,
               service_vote_version=1, comparison_before=None, coverage_start=True, remaining_actions=remaining,
               history_continuations=[], branch_continuations=["coverage"] if protected else [])
    winner, scope, _ = frozen_offer_ranking(proposals, ready, index, compatible=True, arbitration=arb)
    schedule = checked_experiment_deadlines(proposals, ready, ready, index, arb, protected=protected, cover=not protected)
    group = [p for p in proposals if p["action"] == winner["action"]]
    report = experiment_deadline_report(schedule, group, winner, ready)
    arb.update(choice=winner, comparison=dict(scope=scope, deadline=report))
    return arb


class DecisionBoundaryTest(unittest.TestCase):
    def test_last_start_compares_coordinates_without_changing_frozen_offers(self):
        arb = offers()
        original = deepcopy(arb)
        result = deadline_ablation(arb)
        self.assertEqual(arb, original)
        self.assertTrue(result["action_changed"])
        self.assertTrue(result["leader_changed"])
        self.assertTrue(result["comparison_scope_changed"])
        self.assertEqual(result["scope"], "frozen_offers_only")
        self.assertEqual(result["counterfactual_outcomes"], "unobserved")
        alternate = result["without_deadline"]
        self.assertEqual(arb["choice"]["action"], dict(id=6, x=2, y=1))
        self.assertEqual(alternate["action"], dict(id=6, x=2, y=0))
        self.assertEqual(alternate["votes"], [dict(action=[6, 2, 0], votes=1)])
        self.assertEqual(alternate["eligible_planning_tickets"], [])
        self.assertEqual(json.loads(json.dumps(result)), result)

    def test_same_click_can_change_leader_without_changing_command(self):
        arb = offers(same_click=True)
        result = deadline_ablation(arb)
        self.assertFalse(result["action_changed"])
        self.assertTrue(result["leader_changed"])
        self.assertEqual(result["without_deadline"]["eligible_planning_tickets"], ["start"])
        self.assertNotIn("served", result["without_deadline"])

    def test_deadline_cannot_override_coverage_turn_slack_or_protected_duty(self):
        for options in (dict(index=2), dict(remaining=3), dict(protected=True)):
            with self.subTest(options=options):
                arb = offers(**options)
                self.assertEqual(arb["choice"]["question"], "coverage")
                result = deadline_ablation(arb)
                self.assertFalse(result["action_changed"])
                self.assertFalse(result["leader_changed"])

    def test_new_ticket_is_distinct_from_merely_having_the_same_command(self):
        arb = offers(same_click=True, index=2)
        p = arb["candidates"][0]
        arb["served"] = ["coverage", "start"]
        q = dict(action=p["action"], question="start", capability=p["capability"])
        result = preparation_tickets(arb, {"start": q}, 2)
        self.assertEqual(result["preparations"][0]["served_as"], "accompanying")
        with self.assertRaises(ValueError):
            preparation_tickets(arb, {}, 2)
        with self.assertRaises(ValueError):
            preparation_tickets(arb, {"start": dict(q, capability=None)}, 2)
        with self.assertRaises(ValueError):
            preparation_tickets(arb, {"start": q}, 3)
        arb["comparison"]["deadline"]["rows"][0]["service"] = "leader"
        with self.assertRaises(ValueError):
            preparation_tickets(arb, {"start": q}, 2)

    def test_old_version_and_no_start_do_not_gain_an_ablation(self):
        arb = offers(index=2)
        arb["served"] = ["coverage"]
        arb["comparison"].pop("deadline")
        self.assertIsNone(deadline_ablation(arb))
        arb.pop("experiment_deadline_version")
        result = preparation_tickets(arb, {}, 2)
        self.assertEqual(result["preparations"][0]["served_as"], "not_served")
        self.assertEqual(result["deadline_version"], 0)
        self.assertIsNone(result["deadline"])
        self.assertIsNone(result["deadline_ablation"])
