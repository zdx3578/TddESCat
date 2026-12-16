import copy
import hashlib
import json
import os
from pathlib import Path
import unittest

from scripts.v14_public_validation import (
    checked_terminal_visual_offers, checked_visual_continuation_answer, checked_visual_continuations,
    checked_visual_preparation,
)
from tests.bench.check_real_public import frozen_history_priority, frozen_offer_ranking


class VisualPreparationTest(unittest.TestCase):
    def test_retry_only_defers_first_repetition_after_changed_rejected_contact(self):
        from scripts.v14_public_validation import checked_spatial_starts, contact_retry_witness

        point=[5,6]
        reason="experiment_on_contact_relation"
        rejection=dict(event="blocked",point=point,admitted=False,signature=2,proofs=[["blocked","prior"]])
        conditions=dict(judgment="unknown",signature=3,occurrences=[rejection],sample_events=["blocked"],reads=["blocked"])
        model=dict(reason=reason,id=3,role=[1,6],destination=[2,6],frontier=point,reads=["blocked","changed"],
                   contact=dict(point=point,selected_at="changed",conditions=conditions))
        known={"prior","blocked","changed"}
        retry=contact_retry_witness(model,"changed",known)
        self.assertEqual(retry,dict(before="changed",source="blocked",point=point,prior=2,current=3))
        offer=dict(source="spatial",control=False,action=dict(id=3),reason=reason,question="probe",
                   ready=True,subject=[reason,point],contact_retry=retry)
        repeat=dict(source="repeat_confirmation",action=dict(id=1),question="confirm",
                    subject=["changed","reproduce_response","sequential"])
        arb=dict(spatial_start_version=2,spatial_starts=["probe"],candidates=[offer,repeat],ready=["probe","confirm"])
        decision=dict(before_ref="changed",task_arbitration=arb,spatial_baseline=model)
        prior=dict(available_actions=[1,3])
        checked_spatial_starts(decision,prior,known,2)
        self.assertEqual(frozen_history_priority(arb),{"probe"})
        for subject in (["other","reproduce_response","sequential"],["changed","reproduce_response","revisit"],
                        ["changed","distinguish_history_response","sequential"]):
            with self.assertRaises(ValueError):
                frozen_history_priority(dict(arb,candidates=[offer,dict(repeat,subject=subject)]))
        with self.assertRaises(ValueError):
            checked_spatial_starts(decision,prior,known-{"prior"},2)
        for changed in (dict(rejection,signature=3),dict(rejection,admitted=True),dict(rejection,point=[5,7])):
            conditions["occurrences"]=[changed]
            with self.assertRaises(ValueError):
                checked_spatial_starts(decision,prior,known,2)

    def test_start_experiments_require_a_prior_role_and_yield_to_commitments(self):
        from scripts.v14_public_validation import checked_spatial_starts

        reason="test_unbound_spatial_action"
        view=dict(id=3,reason=reason,role=[3,4],frontier=[3,4],destination=None,
                  reads=["reset","moved"],probe_scope="bound")
        offer=dict(action=dict(id=3),source="spatial",control=False,reason=reason,ready=True,
                   subject=[reason,[3,4],"bound"],question="bind")
        arb=dict(spatial_start_version=1,spatial_starts=["bind"],candidates=[offer],ready=["bind"])
        decision=dict(task_arbitration=arb,spatial_experiment=view)
        prior=dict(available_actions=[2,3])
        known={"reset","moved"}
        self.assertEqual(frozen_history_priority(arb),{"bind"})
        checked_spatial_starts(decision,prior,known,1)
        with self.assertRaises(ValueError):
            checked_spatial_starts(decision,prior,{"reset"},1)
        with self.assertRaises(ValueError):
            checked_spatial_starts(decision,prior,known,0)
        for changed in (dict(spatial_starts=[]),dict(branch_continuations=["paid"]),
                        dict(candidates=[dict(offer,subject=[reason,[3,4]])]),dict(ready=[])):
            with self.assertRaises(ValueError):
                frozen_history_priority(dict(arb,**changed))
        conflict=dict(source="repeat_confirmation",action=dict(id=2),question="recheck")
        pending=dict(arb,spatial_starts=[],candidates=[offer,conflict],ready=["bind","recheck"])
        self.assertEqual(frozen_history_priority(pending),set())
        self.assertEqual(frozen_history_priority(dict(arb,spatial_starts=[],branch_continuations=["paid"])),set())

    def packet(self, index, x):
        frame = [[0 for _ in range(8)] for _ in range(8)]
        frame[6][6] = 5
        frame[1][x:x+2] = [7, 8]
        return (dict(event_id=f"event-{index}", before_ref=f"event-{index-1}", sequence=index,
                     action={"id": 1}, response_blob=f"response-{index}"),
                dict(game_id="constructed", guid="constructed", frame=[frame], state="NOT_FINISHED",
                     levels_completed=0, available_actions=[1,2,3,4], full_reset=False))

    def test_contact_stationary_pending_legacy_and_frozen_refutation(self):
        from scripts.v14_public_validation import checked_question_outcomes, semantic_digest
        from tests.bench.v14_computation_process import action_key, frame_identity

        packets = {"event-1": self.packet(1, 0), "event-2": self.packet(2, 1)}
        event, response = self.packet(3, 1)
        prior = packets["event-2"][1]
        reason = "experiment_on_contact_relation"
        role, point, start = [[0, 0, 7], [1, 0, 8]], [2, 1], [1, 1]
        action, reads = event["action"], list(packets)
        field = dict(box=dict(x=6, y=6, width=1, height=1), background=0, scale=1)
        value = dict(width=1, height=1, mask=1, pigment=5)
        contact = dict(point=point, context=value, field=field, site=dict(field=field, value=value))
        model = dict(reason=reason, id=1, role=start, destination=point, frontier=point, reads=reads,
                     executes_contact=True, contact=dict(contact, selected_at="event-2"))
        feedback = dict(contact, role=role, event="event-3", before="event-2", level=0, public_state="NOT_FINISHED",
                        outcome="blocked", motion_event="event-2", action=1, origin=start)
        subject = [reason, point]
        context = semantic_digest([0, *frame_identity(prior["frame"][-1]), prior["available_actions"], action_key(action)])
        scope = semantic_digest([context, role, []])
        binding = dict(point=start, orientation=1)
        forecast = dict(destination=point, frontier=point, orientation=None, role_reads=reads)
        probe = dict(before_ref="event-2", action=action, reads=reads, binding=binding, role=role, orientations=[],
                     scope=scope, forecast=forecast)
        observed = dict(boundary="continuous", phases=[dict(phase=0, status="observed", binding=binding)],
                        first_landing=start, final=binding, forecast_agreement="refuted")

        def review(version, *, frozen, status="pending", result="needs_observation"):
            site = subject + [scope] if frozen else subject
            identity = site + [action_key(action)] if frozen else site
            q = semantic_digest(["spatial", identity])
            base = dict(source="spatial", question=q, before_ref="event-2", action=action, queries=[])
            contract = dict(base, subject=site, model=None, reason=reason)
            row = dict(base, event="event-3", status=status, reason=result, attempted=True)
            experiment = model
            if frozen:
                experiment = dict(model, probe_scope=scope)
                row.update(spatial_probe=probe, observed=observed)
                contract["spatial_probe"] = probe
            pred = dict(event_reads=reads, spatial_experiment=experiment, predicted_values={"question-" + q: contract})
            arb = dict(spatial_start_version=version, spatial_starts=[q], served=[q])
            decision = dict(spatial_experiment=experiment, question_contracts=[contract], task_arbitration=arb)
            check = dict(contact_feedback=feedback, question_settlement=dict(questions=[row]))
            return checked_question_outcomes(decision, check, event, prior, response, [], [],
                                             prediction=pred, receipt=packets.__getitem__).get(q)

        self.assertEqual(review(2, frozen=False), ("pending", "needs_observation"))
        self.assertIsNone(review(3, frozen=False))
        with self.assertRaises(ValueError):
            review(2, frozen=False, status="resolved")
        self.assertEqual(review(3, frozen=True, status="resolved", result="spatial_destination_refuted"),
                         ("resolved", "spatial_destination_refuted"))
        with self.assertRaises(ValueError):
            review(3, frozen=True, status="resolved", result="spatial_destination_supported")
        with self.assertRaises(ValueError):
            review(2, frozen=True)
        feedback["point"] = [3, 1]
        with self.assertRaises(ValueError):
            review(2, frozen=False)
        observed["first_landing"] = point
        with self.assertRaises(ValueError):
            review(3, frozen=True, status="resolved", result="spatial_destination_refuted")

    def test_ordinary_preparation_is_scoped_to_confirmed_role_and_field(self):
        packets={f"event-{i}":self.packet(i,i-1) for i in range(1,5)}
        first,second = packets["event-2"],packets["event-3"]
        signal=dict(width=1,height=1,mask="1",pigment=5)
        field=dict(box=dict(x=6,y=6,width=1,height=1),background=0,scale=1)
        role=[[0,0,7],[1,0,8]]
        next_step=dict(action={"id":1},before=[2,1],landing=[3,1],signal_before=signal,signal_after=signal,prepares=True)
        view=dict(id=1,reason="explore",role=[1,1],destination=[2,1],frontier=[4,1],expected=signal,executes_contact=False)
        plan=dict(before_ref="event-2", action={"id":1}, start=dict(point=[1,1],orientation=1),landing=[2,1],
                  after=signal,field=field,role=role,orientations=[],role_reads=["event-1","event-2"],
                  frontier=[4,1],next=next_step)
        proof=dict(event="event-3",before_ref="event-2",action={"id":1},response="response-3",phase=0,
                   landing=[2,1],signal=signal,frontier=[4,1],next=next_step,field=field,role=role,orientations=[])
        decision=dict(spatial_experiment=view,visual_preparation=plan)
        prediction=dict(visual_preparation=plan,event_reads=["event-1","event-2"])
        check=dict(spatial_feedback={"after":[2,1]},visual_feedback={"actual":signal,"verdict":"supported"},
                   visual_preparation_confirmation=proof)
        self.assertEqual(checked_visual_preparation(decision,check,prediction,second[0],first[1],second[1],packets.__getitem__),proof)
        changed=copy.deepcopy(second[1])
        changed["frame"][0][6][6]=6
        with self.assertRaisesRegex(ValueError,"actual landing and visual reading"):
            checked_visual_preparation(decision,check,prediction,second[0],first[1],changed,packets.__getitem__)

        continued=dict(previous=proof,next=next_step)
        question="space-question"
        model=dict(view,role=[2,1],destination=[3,1],visual_continuation=continued)
        options=[dict(source="spatial",action={"id":1},reason="explore",subject=["explore",[4,1]],ready=True,
                      question=question,visual_continuation=continued)]
        next_decision=dict(spatial_experiment=model,task_arbitration=dict(candidates=options,
                           visual_continuations=[question],branch_continuations=[question]))
        new_event,new_response=packets["event-4"]
        self.assertEqual(checked_visual_continuations(next_decision,new_event,second[0],second[1],proof,required=True),
                         [question])
        missing=copy.deepcopy(next_decision)
        missing["task_arbitration"]["visual_continuations"]=[]
        with self.assertRaisesRegex(ValueError,"ordinary arbitration opportunity"):
            checked_visual_continuations(missing,new_event,second[0],second[1],proof,required=True)
        with self.assertRaisesRegex(ValueError,"previous supported preparation"):
            checked_visual_continuations(next_decision,new_event,second[0],second[1],None,required=True)
        outcome=dict(event="event-4",previous="event-3",response="response-4",landing=[3,1],signal=signal,status="supported")
        self.assertEqual(checked_visual_continuation_answer(dict(visual_continuation=continued),
                         dict(visual_continuation=continued,visual_answer=outcome),new_event,second[1],new_response),
                         ("resolved","visual_continuation_supported"))
        with self.assertRaisesRegex(ValueError,"someone else's public command"):
            checked_visual_continuation_answer(dict(visual_continuation=continued),
                dict(visual_continuation=continued,visual_answer=outcome),dict(new_event,action={"id":4}),second[1],new_response)

    def test_terminal_contact_remains_an_explicit_pending_experiment(self):
        previous, prior = self.packet(3,2)
        event,_ = self.packet(4,2)
        field=dict(box=dict(x=6,y=6,width=1,height=1),background=0,scale=1)
        signal=dict(width=1,height=1,mask="1",pigment=5)
        step=dict(action={"id":1},before=[2,1],landing=[3,1],signal_before=signal,signal_after=None,prepares=False)
        proof=dict(event=previous["event_id"],role=[[0,0,7],[1,0,8]],orientations=[],field=field,next=step,frontier=[3,1])
        terminal=dict(previous=proof,next=step)
        model=dict(id=1,role=[2,1],destination=[3,1],frontier=[3,1],executes_contact=True,
                   contact=dict(point=[3,1],site=dict(field=field,value=signal),conditions=dict(judgment="unknown")),
                   visual_terminal_continuation=terminal)
        p=dict(question="contact",source="spatial",action={"id":1},ready=True,control=False,
               visual_terminal_continuation=terminal)
        arb=dict(candidates=[p],choice={"question":"other"},branch_continuations=[])
        decision=dict(spatial_baseline=model,task_arbitration=arb)
        other=checked_terminal_visual_offers(decision,dict(event,action={"id":4}),prior,proof)
        self.assertFalse(other[0]["same_command"] or other[0]["dispatched"])
        verified=checked_terminal_visual_offers(decision,event,prior,proof)
        self.assertEqual([row["judgment"] for row in verified],["unknown"])
        self.assertTrue(verified[0]["same_command"])
        self.assertFalse(verified[0]["dispatched"])
        arb["branch_continuations"]=["contact"]
        with self.assertRaisesRegex(ValueError,"acquired service or control"):
            checked_terminal_visual_offers(decision,event,prior,proof)

    def test_unknown_frontier_retains_the_landing_forecast_and_reads_each_public_outcome(self):
        packets={f"event-{i}":self.packet(i,i-1) for i in range(1,5)}
        first,second=packets["event-2"],packets["event-3"]
        signal=dict(width=1,height=1,mask="1",pigment=5)
        field=dict(box=dict(x=6,y=6,width=1,height=1),background=0,scale=1)
        role=[[0,0,7],[1,0,8]]
        reason="experiment_on_unknown_visual_effect"
        action={"id":1}
        step=dict(action=action,before=[2,1],landing=[3,1],signal_before=signal,signal_after=None,
                  prepares=True,observe_frontier=True)
        view=dict(id=1,reason=reason,role=[1,1],destination=[2,1],frontier=[3,1],expected=signal,executes_contact=False)
        plan=dict(before_ref="event-2",action=action,start=dict(point=[1,1],orientation=1),landing=[2,1],
                  after=signal,field=field,role=role,orientations=[],role_reads=["event-1","event-2"],frontier=[3,1],next=step)
        proof=dict(event="event-3",before_ref="event-2",action=action,response="response-3",phase=0,landing=[2,1],
                   signal=signal,frontier=[3,1],next=step,field=field,role=role,orientations=[])
        decision=dict(spatial_experiment=view,visual_preparation=plan)
        prediction=dict(visual_preparation=plan,event_reads=["event-1","event-2"])
        check=dict(spatial_feedback={"after":[2,1]},visual_feedback={"actual":signal,"verdict":"supported"},
                   visual_preparation_confirmation=proof)
        args=(decision,check,prediction,second[0],first[1],second[1],packets.__getitem__)
        with self.assertRaisesRegex(ValueError,"frozen next step"):
            checked_visual_preparation(*args)
        self.assertEqual(checked_visual_preparation(*args,frontier_experiments=True),proof)

        continuation=dict(previous=proof,next=step)
        model=dict(view,role=[2,1],destination=[3,1],expected=None,visual_continuation=continuation)
        offer=dict(source="spatial",action=action,reason=reason,subject=[reason,[3,1]],ready=True,control=False,
                   contrast=True,question="frontier",visual_continuation=continuation)
        contract=dict(question="frontier",action=action,visual_continuation=continuation)
        active=dict(spatial_experiment=model,task_arbitration=dict(candidates=[offer],visual_continuations=["frontier"],
                                                                   branch_continuations=["frontier"]),question_contracts=[contract])
        event,actual=packets["event-4"]
        self.assertEqual(checked_visual_continuations(active,event,second[0],second[1],proof,required=True,
                                                     frontier_experiments=True),["frontier"])
        for fake in (dict(contract,visual_continuation=None),dict(contract,action={"id":2})):
            with self.assertRaisesRegex(ValueError,"verified original proof"):
                checked_visual_continuations(dict(active,question_contracts=[fake]),event,second[0],second[1],proof,
                                             required=True,frontier_experiments=True)
        with self.assertRaisesRegex(ValueError,"acquired control evidence"):
            checked_visual_continuations(dict(active,question_contracts=[dict(contract,control_use={})]),
                                         event,second[0],second[1],proof,required=True,frontier_experiments=True)
        with self.assertRaisesRegex(ValueError,"verified original proof"):
            checked_visual_continuations(dict(task_arbitration={},question_contracts=[contract]),
                                         event,second[0],second[1],proof,required=False)
        offer["control"]=True
        with self.assertRaisesRegex(ValueError,"prospective reader"):
            checked_visual_continuations(active,event,second[0],second[1],proof,required=True,frontier_experiments=True)
        offer["control"]=False
        step["signal_after"]=signal
        with self.assertRaisesRegex(ValueError,"frozen next step"):
            checked_visual_preparation(*args,frontier_experiments=True)
        step["signal_after"]=None
        with self.assertRaisesRegex(ValueError,"prospective reader"):
            checked_visual_continuations(active,event,second[0],dict(second[1],available_actions=[2,3,4]),proof,
                                         required=True,frontier_experiments=True)

        actual["frame"][0][6][6]=6
        progress=dict(levels_before=0,levels_after=0,advanced=False,state="NOT_FINISHED",terminal=False)
        answer=dict(event="event-4",previous="event-3",response="response-4",landing=[3,1],signal=dict(signal,pigment=6),
                    landing_status="supported",signal_change="changed",public_outcome=progress,status="observed")

        def verify(response, measured):
            return checked_visual_continuation_answer(contract,dict(contract,visual_answer=measured),event,second[1],response)

        self.assertEqual(verify(actual,answer),("resolved","visual_frontier_observed"))
        with self.assertRaisesRegex(ValueError,"actual|original response"):
            verify(second[1],answer)
        self.assertEqual(verify(second[1],dict(answer,landing=[2,1],signal=signal,landing_status="refuted",
                                               signal_change="unchanged",status="refuted")),
                         ("resolved","visual_frontier_refuted"))
        finished=dict(actual,levels_completed=1,state="WIN")
        terminal=dict(progress,levels_after=1,advanced=True,state="WIN",terminal=True)
        self.assertEqual(verify(finished,dict(answer,landing=None,signal=None,landing_status="unread",
                                             signal_change="unread",public_outcome=terminal,status="boundary_observed")),
                         ("resolved","visual_frontier_boundary_observed"))

    @unittest.skipUnless(os.environ.get("TDDE_SCAT_VISUAL_ROUTE_PUBLIC"),"Original public prefix was not configured")
    def test_frozen_ls20_prefix_reuses_same_command_without_a_competing_commitment(self):
        root=Path(os.environ["TDDE_SCAT_VISUAL_ROUTE_PUBLIC"])
        public=root/"public" if (root/"public").is_dir() else root
        before=json.loads((public/"checks/c000000014.json").read_bytes())
        dec=json.loads((public/"decisions/c000000015.json").read_bytes())
        event=json.loads(next((public/"events").glob("*-c000000015.json")).read_bytes())
        digest=event["response_blob"]
        self.assertEqual(hashlib.sha256((public/"blobs"/digest).read_bytes()).hexdigest(),
                         "a73a6a768f363544d381601c578cfcd5b1ba8fc4bbc180b5c0ce2896f7a915df")
        self.assertEqual(before["visual_feedback"]["verdict"],"supported")
        self.assertEqual(before["spatial_feedback"]["after"],dec["spatial_baseline"]["role"])
        arb=dec["task_arbitration"]
        candidates=[p for p in arb["candidates"] if p["ready"]]
        ranked=set(arb.get("ranking_ready",arb["ready"]))
        spatial=next(p for p in candidates if p["source"]=="spatial" and p["action"]=={"id":1})
        self.assertIn(spatial["question"],ranked)
        self.assertEqual(frozen_offer_ranking(candidates,ranked,arb["service_index"],
                         priority=frozen_history_priority(arb),compatible=True,arbitration=arb)[0]["action"],{"id":4})
        existing={(p["source"],p["action"]["id"]) for p in candidates if p["question"] in ranked and
                  (p.get("control",False) or p["source"]=="repeat_confirmation")}
        self.assertEqual(existing,{("base",4),("repeat_confirmation",1)})
        self.assertFalse(arb.get("history_continuations") or arb.get("history_starts"))
        revised=dict(arb,visual_continuations=[spatial["question"]],
                     branch_continuations=[spatial["question"]])
        self.assertEqual(frozen_history_priority(revised),{spatial["question"]})
        self.assertEqual(frozen_offer_ranking(candidates,ranked,arb["service_index"],
                         priority=frozen_history_priority(revised),compatible=True,arbitration=revised)[0]["action"],{"id":1})
        same_repeat=next(p for p in candidates if p["source"]=="repeat_confirmation")
        self.assertIn(same_repeat["question"],ranked)
        conflicting=copy.deepcopy(revised)
        next(p for p in conflicting["candidates"] if p["source"]=="repeat_confirmation")["action"]={"id":4}
        self.assertEqual(frozen_history_priority(conflicting),set())
        held=copy.deepcopy(revised)
        next(p for p in held["candidates"] if p["source"]=="base")["conditional_control"]=True
        self.assertEqual(frozen_history_priority(held),set())
        self.assertEqual(event["action"],{"id":4})


if __name__=="__main__":
    unittest.main()
