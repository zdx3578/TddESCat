"""Regression checks for the independent action opportunity and withdrawal ledger."""

import unittest

from scripts.v19_action_coverage import (
    action_domains, checked_boundary_answers, check_domain, click_evidence,
    control_opportunities, isolated_evidence, legal_key, reader_contrasts, withdrawal_trail,
)


class ActionCoverageTests(unittest.TestCase):
    def test_menu_opportunities_are_scoped_and_unobserved_is_not_zero(self):
        self.assertTrue(all(x["selected_fraction"] is None for x in action_domains([]).values()))
        click = dict(id=6, x=2, y=1)
        row = dict(menu=[1,6,7], action=click, key=[6,2,1], binding="click_ambiguous",
                   ready=[6,7], offered=[6,7], group=None)
        result = action_domains([row, row])
        self.assertEqual(set(result), set(map(str,range(1,8))))
        self.assertEqual(result["1"]["unselected"], dict(not_offered=2))
        self.assertEqual(result["7"]["unselected"], dict(another_choice=2))
        self.assertEqual(result["7"]["selected_fraction"], 0)
        self.assertIsNone(result["5"]["selected_fraction"])
        self.assertIsNone(result["6"]["control_adoptions"])
        self.assertEqual(result["6"]["group_unknown"], 2)
        self.assertEqual(result["6"]["distinct_commands"], 1)
        self.assertEqual(result["6"]["parameter_opportunities"], 8192)
        self.assertEqual(result["6"]["untried_parameter_opportunities"], 8190)

    def test_complete_menu_and_legal_seventh_predecessor(self):
        key = legal_key({"id":7}, [1,7])
        paid = dict(confirmed_key=list(key), actions=[dict(id=1, legal=1, confirmed=0, unvisited=1),
                                                        dict(id=7, legal=1, confirmed=1, unvisited=0)])
        domain = dict(available=[1,7], parameter_count=2, confirmed_actions=paid)
        check = dict(coverage=dict(domain=domain))
        check_domain(dict(action_domain_coverage_version=1), check, [1,7], key)
        paid["actions"].pop(0)
        with self.assertRaises(ValueError):
            check_domain(dict(action_domain_coverage_version=1), check, [1,7], key)
        for action, menu in (({"id":7}, [1]), ({"id":7,"x":2}, [7]), ({"id":1}, [1,1]),
                             ({"id":6,"x":True,"y":1}, [6]), ({"id":6,"x":0,"y":64}, [6])):
            with self.assertRaises(ValueError):
                legal_key(action,menu)

    def test_public_binding_does_not_certify_hidden_grid_or_causation(self):
        event = dict(action=dict(id=6,x=4,y=3), dispatch=dict(before_frame_sha256="raw"))
        component = dict(origin=[3,2],relative=[1,1])
        trace = dict(selected=dict(point=[4,3], component=component,kind="ambiguous"),partition="p",phases=[])
        click = click_evidence(trace,event)
        self.assertTrue(click["component_to_screen_checked"])
        self.assertIsNone(click["private_grid_mapping"])
        component["relative"] = [0,0]
        with self.assertRaises(ValueError):
            click_evidence(trace,event)

    def test_isolated_action_keeps_real_response_and_rejects_pending_seed(self):
        state = dict(status="isolated",target="e")
        result = dict(status="pending",stage="seed",event="e",seed="e")
        check = dict(action_category=state,effect_comparison=result)
        self.assertEqual(isolated_evidence({},check,"e")["status"], "violated")
        check["effect_comparison"] = dict(status="isolated_observation",event="e")
        self.assertEqual(isolated_evidence({},check,"e")["status"], "verified")
        self.assertEqual(isolated_evidence(dict(repeat_confirmation={"origin":"x"}),check,"e")["status"],
                         "violated")
        with self.assertRaises(ValueError):
            isolated_evidence({},check,"elsewhere")

    def test_unreadable_cross_level_is_not_confirmed_support(self):
        template = dict(observation_reason="level_boundary",event="e",observable=False,status="unknown",agreement="unknown")
        rows = dict(templates=[template],count=3,slots=[1,1,1])
        check = dict(effect_query_checks=rows)
        self.assertEqual(checked_boundary_answers(check,"e","level_boundary"),3)
        template["status"] = "supported"
        with self.assertRaises(ValueError):
            checked_boundary_answers(check,"e","level_boundary")
        rows["slots"] = [0,0,0]
        with self.assertRaises(ValueError):
            checked_boundary_answers(check,"e","level_boundary")

    def test_grant_revisit_has_to_precede_use(self):
        grants = dict(g=dict(scope="q",step=1,group="r"))
        offer = dict(step=2,scope="q",grant="g",ready=True,selected=False)
        result = control_opportunities([offer],grants,dict(receipts=[],independently_supported=0,withdrawals=[]))
        self.assertEqual((result["revisits"],result["ready_grants"],result["paid"]), (1,1,0))
        self.assertIsNone(control_opportunities([offer],grants,None)["independent_support"])
        for invalid in (dict(offer,step=1), dict(offer,scope="x"), dict(offer,grant="revoked")):
            with self.assertRaises(ValueError):
                control_opportunities([invalid],grants,None)

    def test_interpretation_support_is_not_independent_when_source_is_unknown(self):
        scope = dict(identity="reader",action=dict(id=1),unknown_groups=["u"],ungrouped=["missing"],
                     required=dict(outcomes=dict(u="supported",o="refuted",k="mixed")),
                     outside=dict(outcomes=dict(o="refuted")))
        stability = dict(probes=5,scopes=[scope])
        result = reader_contrasts(stability,verified_sources=True)
        self.assertEqual(result["source_counts"], dict(outside=1,unknown=1,overlap=1))
        self.assertEqual(result["outside_verdicts"],dict(refuted=1))
        self.assertEqual(result["ungrouped"],1)
        self.assertFalse(reader_contrasts(stability,verified_sources=False)["outside_verdicts"])

    def test_retirement_does_not_remove_an_alternative_proof(self):
        produced = dict(version="version",source="a",issued_at="a",unit="u")
        first = dict(source=dict(event="a"), revisions=[produced])
        use = dict(event="b",consumer="consumer",source="a",unit="u",version="version",model="rejected")
        withdrawal = dict(consumer="consumer",version="version",superseded_by="new",withdrawn_at="b")
        second = dict(source=dict(event="b"),interpretation_uses=[use],
                      revisions=[dict(produced,issued_at="b",version="new",withdrawals=[withdrawal])])
        third = dict(source=dict(event="c"), interpretation_uses=[dict(use,event="c",consumer="c",model="other")],
                     revisions=[])
        self.assertIsNone(withdrawal_trail([first,second])["later_reuse_of_retired_interpretation"])
        self.assertEqual(withdrawal_trail([first,second,third])["later_reuse_of_retired_interpretation"],0)
        third["interpretation_uses"][0]["model"] = "rejected"
        with self.assertRaises(ValueError):
            withdrawal_trail([first,second,third])
