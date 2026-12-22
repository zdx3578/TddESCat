import copy
import json
import os
import unittest
from pathlib import Path

from scripts.v21_control_components import checked_control_components


class ComponentAudit(unittest.TestCase):
    @unittest.skipUnless(os.getenv("TDDE_CONTROL_COMPONENTS"), "Julia component receipt")
    def test_unchanged_sibling_and_unknown_future(self):
        data = json.loads(Path(os.environ["TDDE_CONTROL_COMPONENTS"]).read_bytes())

        def audit(check):
            checked_control_components(data["decision"], check, data["event"], data["before"], data["after"])

        audit(data["check"])
        for key, value in (("progress", "advanced"), ("continuation_status", "supported"),
                           ("authorization", True), ("binding", "unread"), ("joint", "supported")):
            bad = copy.deepcopy(data["check"])
            bad["control_components"][0][key] = value
            with self.assertRaises(ValueError):
                audit(bad)
        bad = copy.deepcopy(data["check"])
        bad["control_components"][0]["ports"][0]["status"] = "refuted"
        with self.assertRaises(ValueError):
            audit(bad)

    @unittest.skipUnless(os.getenv("TDDE_CONTROL_SUCCESSOR"), "Julia single-path receipt")
    def test_single_request_comes_from_frozen_use(self):
        data = json.loads(Path(os.environ["TDDE_CONTROL_SUCCESSOR"]).read_bytes())
        args = data["event"], data["before"], data["after"]
        checked_control_components(data["decision"], data["check"], *args)
        self.assertNotIn("next_action", data["check"]["control_qualifications"][0]["result"])
        for key, value in (("request", None), ("continuation", None), ("continuation_status", "not_requested")):
            bad = copy.deepcopy(data["check"])
            bad["control_components"][0][key] = value
            with self.assertRaises(ValueError):
                checked_control_components(data["decision"], bad, *args)

    def test_requested_and_usable_have_distinct_proofs(self):
        from scripts.v21_control_components import successor_request

        after = dict(state="NOT_FINISHED", available_actions=[6])
        a, b = [dict(id=6, x=x, y=0) for x in (0, 1)]
        answer = dict(participation="dispatch", status="supported", result={})

        def use(successor):
            return dict(definition=dict(owner="public_goal", target=dict(successor=successor)))

        branches = use(dict(branches=[dict(indices=[1], successor=dict(next_action=a)),
                                     dict(indices=[2], successor=dict(next_action=b))]))
        match = dict(answer, result=dict(indices=[2], next_action=b))
        self.assertEqual(successor_request(branches, match, after)["continuation"], b)
        self.assertEqual(successor_request(use(dict(next_action=a)), answer, after)["continuation"], a)
        for other in (a, None):
            with self.assertRaises(ValueError):
                successor_request(branches, dict(answer, result=dict(indices=[2], next_action=other)), after)
        unread = dict(answer, status="unread", result=dict(indices=[], next_action=None))
        self.assertEqual(successor_request(branches, unread, after)["continuation_status"], "suspended")
        self.assertIsNone(successor_request(branches, unread, after)["continuation"])
        self.assertEqual(successor_request(branches, dict(match, status="refuted"), after)["continuation_status"],
                         "withdrawn")
        self.assertEqual(successor_request(branches, dict(match, participation="follow"), after)["continuation_status"],
                         "not_selected")

    def test_same_coordinate_other_ticket_is_not_a_paid_continuation(self):
        from scripts.v21_control_components import checked_followup

        prior = dict(game_id="g", guid="round", levels_completed=0, state="NOT_FINISHED")
        response = dict(prior, levels_completed=1)
        point = dict(id=6, x=9, y=11)
        link = dict(event="e1", root_command="c1", scope="goal", next_action=point, status="supported")
        selected = dict(question="goal", action=point, ready=True, source="public_goal",
                        goal_continuation=dict(previous="e1", root_command="c1"))
        original = dict(control_components=[dict(event="e1", scope="goal", continuation=point,
                                                 participation="dispatch", request=dict(kind="single"))])
        event = dict(event_id="e2", action=point, before_ref="e1")
        recheck = dict(link=link, reason="offer_next_step")
        offer = dict(question="goal", action=point, ready=True, voting=True)
        paid = dict(version=1, root_command="c1", previous="e1", scope="goal", next_action=point,
                    reason=recheck["reason"], offer=offer, disposition="issued", event="e2",
                    question="goal", action=point, progress="advanced")

        def audit(choice, reported, previous=original):
            d = dict(control_components_version=2, task_arbitration=dict(
                choice=choice, candidates=[selected, dict(action=point, question="other")],
                ranking_ready=["goal", "other"]))
            checked_followup(d, dict(control_followup=reported), event, prior, response, recheck, previous)

        audit(selected, paid)
        other = dict(action=point, question="other", source="base")
        audit(other, dict(paid, question="other", progress="unread", disposition="switched"))
        for k, v in (("event", "e1"), ("root_command", "c0"), ("previous", "e0"),
                     ("action", dict(point, x=10)), ("progress", "unread")):
            with self.assertRaises(ValueError):
                audit(selected, dict(paid, **{k: v}))
        with self.assertRaises(ValueError):
            audit(other, dict(paid, question="other"))
        with self.assertRaises(ValueError):
            audit(selected, paid, {})

    def test_plan_census_links_one_real_successor_and_leaves_open_tails(self):
        from scripts.v21_native_report import continuation_ledger

        point = dict(id=6, x=7, y=8)
        request = dict(root_command="c", scope="g", continuation=point, participation="dispatch",
                       kind="single", status="pending")
        paid = dict(root_command="c", previous="e1", event="e2", action=point, next_action=point,
                    disposition="issued", scope="g")
        a = dict(before="a", event="e1", goal_requests=[request])
        b = dict(before="e1", event="e2", control_followup=paid, action=point,
                 goal_requests=[dict(request, kind="branch")])
        totals = continuation_ledger([a, b])
        self.assertEqual(totals["single"], dict(plans=1, outcomes=dict(issued=1)))
        self.assertEqual(totals["branch"], dict(plans=1, outcomes=dict(pending=1)))
        for item in (None, dict(paid, previous="e0"), dict(paid, root_command="other"),
                     dict(paid, next_action=dict(point, x=6))):
            with self.assertRaises(ValueError):
                continuation_ledger([a, dict(b, control_followup=item)])
