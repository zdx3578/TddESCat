import copy
import unittest

from scripts.v14_control_qualification import goal_result
from scripts.v14_public_validation import checked_question_outcomes
from tests.bench.v14_computation_process import frame_identity
from tests.bench.v14_preimage_evidence import joint_result


class PreparationContracts(unittest.TestCase):
    def test_intermediate_step_requires_its_successor_not_final_preparation(self):
        action = {"id":1}
        event = dict(event_id="step", action=action)
        before = dict(frame=[[[2,0,0]]], available_actions=[1], game_id="g", guid="s",
                      levels_completed=0, win_levels=1, state="NOT_FINISHED")
        after = dict(before, frame=[[[0,2,0]]], available_actions=[1,2])
        shape, frame = frame_identity(after["frame"][-1])
        target = dict(operation="regress_public_goal", preparation=dict(kind="joint_public_rows", rows=[[2,0,2]]),
                      successor=dict(frame=frame, shape=shape, actions=[1,2], level=0,
                                     history_version=None, prepares=False, next_action={"id":2}))
        result = goal_result(target,event,before,after)
        self.assertEqual((result["status"],result["preparation"]),("supported","disproven"))
        self.assertEqual(goal_result(target,event,before,dict(after,available_actions=[1]))["status"],"refuted")
        self.assertEqual(goal_result(target,event,before,dict(after,guid="other"))["status"],"unread")
        target["successor"]["history_version"] = "requires-a-history-read"
        self.assertEqual(goal_result(target,event,before,after)["status"],"unread")
        target["successor"].update(prepares=True,history_version=None)
        self.assertEqual(goal_result(target,event,before,after)["status"],"refuted")

    def test_distinct_models_and_unread_ports(self):
        rows = [dict(interface="x",operand=0,value=1),dict(interface="y",operand=0,value=2)]
        self.assertEqual(joint_result(rows, rows[:1]), "unknown_truth")
        self.assertEqual(joint_result(rows, rows), "proven")
        self.assertEqual(joint_result(rows, [dict(rows[0],value=0)]), "disproven")

    def test_served_preparation_recomputed_from_original_receipt(self):
        action = {"id":1}
        target = {"kind":"joint_public_rows","rows":[[0,0,1]]}
        goal = dict(definition="goal",preparation=target)
        partition = dict(possible="proven",guaranteed="proven",probability="unknown_truth",
                         mass=None,threshold=None,hits=[1],misses=[],unresolved=[])
        p = dict(readings=["proven"],contracts=[],projections=["original"],answer=partition,open=[])
        w = dict(quantifier="guaranteed",control=True,query=target,preimage=p)
        operation = "regress_public_goal"
        contract = dict(question="q",source="public_goal",subject=["goal",operation,[1,-1,-1]],reason=operation,
                        action=action,before_ref="before",queries=[],preparation_probe=dict(goal=goal,preimage=w,operation=operation))
        decision = {"question_contracts":[contract]}
        event = dict(event_id="after",before_ref="before",action=action)
        answer = dict(question="q",attempted=True,event="after",source="public_goal",before_ref="before",action=action,
                      queries=[],status="resolved",reason="preparation_observed")
        raw = dict(frame=[[[1]]],game_id="g",guid="s",levels_completed=0,state="NOT_FINISHED",available_actions=[1])
        measured = dict(scope="goal",event="after",action=action,query_status="preparation_observed",observed_advance=False,
                        terminal="NOT_FINISHED",binding_window=dict(readable=True,reason="observed",index=0),window="this_receipt")
        check = dict(goal_preimage_observations={"q":measured},question_settlement={"questions":[answer]})
        def read():
            return checked_question_outcomes(decision,check,event,raw,raw,[],[])["q"]
        self.assertEqual(read(), ("resolved","preparation_observed"))
        for obj, key, bad in ((p,"open",["unresolved"]), (measured,"event","other"),(partition,"hits",[]),
                              (target,"rows",[[0,0,7]]), (measured,"query_status","preparation_absent")):
            with self.subTest(field=key):
                old = copy.deepcopy(obj[key])
                obj[key] = bad
                with self.assertRaises(ValueError):
                    read()
                obj[key] = old
        target["rows"] = [[0,0,7]]
        measured["query_status"] = answer["reason"] = "preparation_absent"
        answer["status"] = "pending"
        self.assertEqual(read(),("pending","preparation_absent"))
