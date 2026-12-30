module GeneratedRouteFixtures
# Produce a replayable JSON fixture through the same M2 reader, M3
# arbitration, question contract and settlement paths as the driver.
using TddESCat
const T=TddESCat
const G=T.GeneratedRoutes
const D=T.GeneratedReads
const N=T.NativeActionCategory
const A=T.AdjacentEffects
const one=(1,-1,-1)
const two=(2,-1,-1)
const three=(3,-1,-1)
const menu=[one,two,three]
draw(n)=UInt8[n n 3;4 4 5]
obs(frame,c)=T.PublicObservation("anonymous","epoch",[frame],"NOT_FINISHED",0,1,G.action(c),[1,2,3],false)
original_view(o)=(;o.game_id,o.guid,frame=[[[Int(f[y,x]) for x in axes(f,2)] for y in axes(f,1)] for f in o.frames],
    o.state,o.levels_completed,o.available_actions,o.full_reset)
function walkthrough(disruption;protected=false,valued=false)
    d=D.History()
    book=G.Memory()
    now=obs(draw(1),(0,-1,-1))
    D.begin!(d,"e0",last(now.frames))
    rows=NamedTuple[]
    for k in 1:9
        N.begin_dispatch!()
        before="e$(k-1)"
        commands=k<3 ? [k==1 ? one : two] : menu
        predicted=T.discovery_forecasts(d,now,before,commands)
        requirements=T.discovery_requirements(d,now,before)
        route=G.prepare(book,now,before,commands,predicted,requirements,3;observations=d.samples,assess_returns=!valued,assess_value=valued)
        # A fixed reference cannot choose an artificial opposite after seeing
        # the offer. Step four returns both the successful and disrupted worlds
        # to the same visible input and leaves any hidden difference unresolved.
        standard=k<3 ? only(commands) : k==4 ? two : three
        base=(;action=G.action(standard),reason="coverage")
        bound=protected && k==5
        confirmation=bound ? (;origin="e3",action=G.action(route.offer.command)) : nothing
        service=T.ServiceRound()
        function arbitrate()
            options=bound ? (;action_comparison=true,action_tradeoffs=true,
                coverage_service=true,protect_opportunities=true,experiment_deadline_version=1,remaining_actions=3,
                science_scope=(;before_ref=before),scope_rotation_version=1,spatial_start_version=1) : (;)
            T.task_arbitration(base,nothing,nothing,nothing,nothing;program=false,
                conditional=false,continuing_contact=false,object_probes=false,service,confirmation,
                generated_offers=route.offers,compatible_service_votes=true,source_routes=true,options...)
        end
        if bound
            route.offer.kind=="experiment" || error("missing simultaneous experiment")
            push!(service.remaining,only(p.question for p in arbitrate().candidates if p.source==:repeat_confirmation))
            service.number=2
        end
        ar=arbitrate()
        issue=G.freeze(route,ar)
        item=(;ar.choice.action)
        paid=T.freeze_question_contracts(ar,item,before,(),nothing)
        # An unknown change on one repeat forces a counterexample.
        result=issue.selected==one ? (k==disruption ? 5 : 2) : issue.selected==two ? 1 : 3
        next=obs(draw(result),issue.selected)
        event=Dict("event_id"=>"e$k","before_ref"=>before,"command_ref"=>"c$k",
            "action"=>item.action,"completion"=>"confirmed","dispatch"=>Dict("decision_sha256"=>"d$k"))
        entered=(;event=Dict("event_id"=>before),observation=now)
        arrived=(;event,observation=next)
        answer=G.settle!(book,issue,entered,arrived)
        arb=(;ar.choice,ar.candidates,ar.source_replay,ar.served,ar.ranking_ready,ar.ready,
             service_vote_version=1,contracts=paid)
        if bound
            arb=merge(arb,(;ar.round,ar.blocked,ar.service_index,ar.history_starts,ar.history_continuations,
                ar.branch_continuations,ar.spatial_starts,ar.visual_continuations,ar.coverage_start,
                spatial_start_version=1,comparison=ar.action_comparison_report,comparison_before=before,
                remaining_actions=3,experiment_deadline_version=1,revision_service_version=4,
                coverage_service_version=1,action_comparison_version=3,scope_rotation_version=1))
        end
        decision=(;action=item.action,before_ref=before,generated_route=issue,
            candidates=[(;action=G.action(c)) for c in commands],
            task_arbitration=arb,generated_reads=(;reads=T.discovery_reads(d)))
        valued && (decision=merge(decision,(;step_review_version=1)))
        check=(;generated_route=answer,read_events=issue.reads)
        if bound
            decision=merge(decision,(;source_route_version=1,question_contracts=paid))
            check=merge(check,(;question_settlement=(;event=event["event_id"],questions=[])))
        end
        push!(rows,(;decision,event,check,prior=original_view(now),data=original_view(next)))
        delta=A.action_frame_diff(event["event_id"],before,issue.selected,last(now.frames),next.frames)
        D.advance!(d,delta)
        now=next
    end
    rows
end
N.with_backend(N.contract()) do
    valued=length(ARGS)==2 && ARGS[2]=="value"
    T.atomic_json(ARGS[1],[walkthrough(5;valued),walkthrough(3;valued),walkthrough(3;protected=true,valued)])
end
end
