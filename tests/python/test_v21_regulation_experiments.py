"""Rebuild later regulation effects from pre-action contrasts and held-out receipts."""

from copy import deepcopy
import json
import os
from pathlib import Path
import unittest

from scripts.v21_regulation_experiments import RegulationAudit, check_exclusion, paid_test, research, verify_answer
from scripts.v21_source_routes import check_source_routes
from tests.bench.v14_program_process import Fairness


OBS = dict(available_actions=[2,6], frame=[[[0,0,0],[0,0,0]]])
SESSION = dict(regulation_experiment_version=1, source_route_version=1, unclaimed_version=3, frozen=False)


class Study(unittest.TestCase):
    def test_exclusion_is_bounded_and_only_one_input(self):
        key = "withhold_regulation_sequence"
        live = dict(SESSION, **{key: 6})
        config = dict(max_ordinary_actions=8, **{key: 6})
        check_exclusion(config,live)
        for change in ({key: 0}, {key: True}, {key: 9}, {"max_ordinary_actions":False}, {"frozen_evaluation":True},
                       {"withhold_motion_grant_sequence":3}, {"withdraw_click_sequence":4}):
            with self.assertRaises(ValueError):
                check_exclusion({**config, **change}, live)
        with self.assertRaises(ValueError):
            check_exclusion(config, SESSION)

    def test_different_group_not_new_root_and_distinct_cost(self):
        probe = dict(action={"id":1}, before="first", source="first", group="first", scope="scope",
                     base=dict(observations=3,changes=0), alternative=dict(observations=4,changes=3))
        event = dict(before_ref="first", event_id="later", action={"id":1})
        for group, changed, expected in (("later",False,"reference"), ("later",True,"alternative"),
                                         ("ancestor",True,"dependent"), (None,True,"unread"),
                                         ("later",None,"unread")):
            self.assertEqual(paid_test(probe,"q",event,group,changed)["outcome"],expected)
        with self.assertRaises(ValueError):
            paid_test(probe, "q", dict(event, action={"id":2}), "later", True)
        self.assertEqual(research(None, "first", OBS, "first", [])["status"], "no_feedback")

    @unittest.skipUnless(os.getenv("TDDE_REGULATION_CASES"), "requires Julia regulation decisions")
    def test_cross_language_prior_action_offer_early_removal_and_feedback(self):
        cases = json.loads(Path(os.environ["TDDE_REGULATION_CASES"]).read_text())
        self.assertEqual(len(cases),15)
        for x in cases:
            arb, event, old = x["ar"], x["event"], x["feedback"]
            state = Fairness()
            state.remaining = dict.fromkeys(x["previous"])
            state.round_number = 2
            contrast, = check_source_routes(arb, state, set(), enabled=True)["contrasts"]
            self.assertEqual(contrast["source"],"regulation")
            self.assertEqual(contrast["changed_command"], x["mode"]=="chosen")
            decision = dict(SESSION, regulation_research=x["study"], task_arbitration=arb,
                            question_contracts=x["contracts"])
            check = dict(coverage=dict(confirmation_group=x["group"]), response_operator=x["verdict"])
            filtered = research(old, "q2", OBS, "q2", [], blocked=[old_action := x["study"]["probe"]["action"]])
            self.assertEqual(filtered["status"], "awaiting_independence")
            later = research(dict(old, event="q3", regulation=None), "q3", OBS, "q3", [], prefix=[(old,"q2")])
            self.assertEqual(later["probe"]["source"], "q2")
            self.assertEqual(later["probe"]["action"], old_action)
            result = x["r"]
            if result:
                check.update(regulation_test=result, operator_judgment=dict(changed=result["changed"]))
                c, = [item for item in x["contracts"] if "regulation_probe" in item]
                prediction = dict(predicted_values={"question-"+c["question"]:c}, event_reads=["q2"])
                status = verify_answer(c, event, check, prediction)
                self.assertEqual(status[0]=="resolved", result["outcome"] in ("reference","alternative","tie"))
                with self.assertRaises(ValueError):
                    verify_answer(c, event, check, dict(prediction,event_reads=[]))
            masked = dict(SESSION,withhold_regulation_sequence=3)
            mask = RegulationAudit()
            mask.group = "q2"
            with self.assertRaises(ValueError):
                mask.verify(masked,decision,check,dict(event,sequence=3),OBS,old,True)
            monitor = RegulationAudit()
            monitor.group = "q2"
            monitor.verify(SESSION,decision,check,event,OBS,old,True)
            self.assertEqual(monitor.counts["chosen"], int(x["mode"]=="chosen"))
            self.assertEqual(monitor.counts["companion"], int(x["mode"]=="companion"))
            after = research(dict(old, event="q3"), "q3", OBS, "q3", monitor.past)
            expected = {"alternative":"retained", "reference":"suspended"}.get((result or {}).get("outcome"),"offered")
            self.assertEqual(after["status"], expected)
            for field in ("scope","policy","group","action"):
                edited = deepcopy(decision)
                edited["regulation_research"]["probe"][field] = None
                replay = RegulationAudit()
                replay.group = "q2"
                with self.assertRaises(ValueError):
                    replay.verify(SESSION, edited, check, event, OBS, old, True)
            with self.assertRaises(ValueError):
                RegulationAudit().verify(SESSION, decision, dict(check, regulation_test={}), event, OBS, old, True)
