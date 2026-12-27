module V22PositionRecovery
using TddESCat, Test
const T=TddESCat
const A=T.AdjacentEffects
include(joinpath(@__DIR__,"../bench/v22_response_fixture.jl"))

@testset "位置提案只读未撤回的连续前缀，重启不继承控制权" begin
    function add!(events,records,x,y,visible)
        id=string(length(events)+1)
        f=zeros(UInt8,8,10)
        visible && (f[4,5]=4)
        local prior=isempty(events) ? nothing : last(events)
        obs=observation(id,isnothing(prior) ? nothing : prior.event["event_id"],f,Dict("id"=>6,"x"=>x,"y"=>y),
                        length(events)+1;menu=[1,6])
        if !isnothing(prior)
            frame=last(prior.observation.frames)
            change=first(A.transition(id,prior.event["event_id"],(6,x,y),frame,[A.edits(frame,f)]))
            push!(records,(;change,prior=frame,menu=prior.observation.available_actions))
        end
        push!(events,obs)
        obs
    end
    function admission(entry,rows;locked=false,bound=false)
        obs=entry.observation
        stamp=(;before=entry.event["event_id"],frame=T.frame_key(last(obs.frames)),menu=obs.available_actions,locked)
        allowed=bound ? [(row=(command=(6,0,0),),)] : NamedTuple[]
        (;allowed,report=(;stamp,events=[r.change.event for r in rows]))
    end
    events,records=NamedTuple[],NamedTuple[]
    add!(events,records,1,1,true)
    cache=Ref{Any}(nothing)
    opened=String[]
    load(id)=(push!(opened,id);events[parse(Int,id)])
    for ((x,y),changed) in [((-4,-2),false),((-4,3),false),((-3,1),false),((1,0),true),
                            ((2,4),true),((3,-1),true),((4,1),true)]
        add!(events,records,4+x,3+y,!changed)
        changed && add!(events,records,1,1,true)
    end
    prior=last(events)
    for gate in (admission(prior,records;locked=true),admission(prior,records;bound=true),nothing)
        @test isnothing(T.position_backoff!(load,cache,prior,gate,records))
    end
    @test isempty(opened)
    bank=T.position_backoff!(load,cache,prior,admission(prior,records),records)
    @test all(isnothing(r.action) for r in T.position_reviews(bank,prior.observation,bank.before;method=:direct))
    empty!(opened)
    current=add!(events,records,3,4,true)
    binding=admission(current,records)
    @test T.position_backoff!(load,cache,current,binding,records)===bank
    @test opened==[prior.event["event_id"]]
    obs=current.observation
    function assess(obs,bank,binding)
        trace=NamedTuple[]
        decision=T.ranked_public_actions(T.OnlineKnowledge(),obs,[6],Dict{T.PublicActionKey,Int}(),24)
        offers=T.relation_experiments(T.RelationAgenda(),obs,decision,nothing,T.relation_context(obs);
            position_bank=bank,before_ref=bank.before,position_method=:direct,position_trace=trace)
        choice=T.task_arbitration(first(decision.ranked),nothing,nothing,offers,nothing;
            program=false,continuing_contact=false,conditional=false,object_probes=true)
        questions=filter(c->c.reason=="test_position_disagreement",choice.candidates)
        arb=(;candidates=[(;q.question,q.subject,q.source,q.action,q.control,q.reason) for q in questions],
             choice=(;choice.choice.reason,choice.choice.question))
        record=(;position_recovery=T.position_readout(bank,trace),task_arbitration=arb,
            operational_domain=(;binding.report.stamp,binding.report.events,offers=()))
        return record,choice.choice.action
    end
    decision_record,issued=assess(obs,bank,binding)
    report=decision_record.position_recovery
    questions=decision_record.task_arbitration.candidates
    @test any(r->r.action==Dict("id"=>6,"x"=>9,"y"=>0),report.reviews)
    @test !isempty(questions) && all(!c.control for c in questions)
    @test issued==only(questions).action
    history,edges=copy(events),copy(records)
    reply=add!(history,edges,issued["x"],issued["y"],true)
    bound=admission(reply,edges)
    later=T.position_backoff!(load,Ref{Any}(nothing),reply,bound,edges)
    revision,action=assess(reply.observation,later,bound)
    follow=only(revision.position_recovery.reviews)
    @test later.prefix in follow.training.known && reply.event["event_id"] in follow.reads
    @test later.prefix ∉ only(report.reviews).training.known
    if !isempty(ARGS)
        function wire(entry)
            o=entry.observation
            (;o.game_id,o.state,o.available_actions,o.levels_completed,frame=[collect.(eachrow(f)) for f in o.frames])
        end
        sources=Dict(events[i].event["event_id"]=>(;before=events[i-1].event["event_id"],
            prior=wire(events[i-1]),previous=events[i-1].observation.action["id"],
            action=events[i].observation.action,after=last(wire(events[i]).frame)) for i in 2:length(events))
        T.atomic_json(first(ARGS),(;decision=decision_record,before=bank.before,prior=wire(current),
            previous=obs.action["id"],sources))
        length(ARGS)>1 && T.atomic_json(ARGS[2],(;decision=revision,before=later.before,action,prior=wire(reply)))
    end
    fresh=T.position_backoff!(load,Ref{Any}(nothing),current,binding,records)
    @test report==T.position_readout(fresh,T.position_reviews(fresh,obs,fresh.before;method=:direct))
    empty!(opened)
    @test T.position_backoff!(load,cache,current,binding,records)===bank
    @test isempty(opened)
    # A real intermediate phase can return to the original endpoint.
    phased=deepcopy(current)
    frames=phased.observation.frames
    insert!(frames,1,copy(last(frames)))
    frames[1][1,1]=5
    paired=copy(records)
    edge=last(paired)
    c=edge.change
    paired[end]=merge(edge,(;change=A.concrete(c.event,c.before,c.command,edge.prior,frames)))
    cursor=Ref{Any}(nothing)
    phased_bank=T.position_backoff!(load,cursor,phased,binding,paired)
    @test phased_bank.prefix==bank.prefix
    frames[1][1,1]=6
    @test_throws ErrorException T.position_backoff!(load,cursor,phased,binding,paired)
    @test isnothing(cursor[])
    @test_throws ErrorException T.position_backoff!(load,Ref{Any}(nothing),phased,binding,paired)
    # Event IDs alone cannot authorize reuse after an in-place correction.
    for fault in (:command,:menu,:prior,:extent,:window,:net,:unconfirmed,:predecessor)
        revised=deepcopy(records)
        tip=deepcopy(current)
        warm=Ref{Any}(nothing)
        T.position_backoff!(load,warm,tip,binding,revised)
        r=first(revised)
        c=r.change
        if fault in (:command,:extent)
            change=A.Change(c.event,c.before,fault==:command ? (6,9,7) : c.command,
                fault==:extent ? (7,10) : c.extent,c.windows,c.endpoint)
            revised[1]=merge(r,(;change))
        elseif fault==:menu
            reverse!(r.menu)
        elseif fault==:prior
            r.prior[1,1]=8
        elseif fault==:window
            push!(first(c.windows),(0,0,0,8))
        elseif fault==:net
            push!(c.endpoint,(0,0,0,8))
        elseif fault==:unconfirmed
            tip.event["completion"]="unresolved"
        else
            tip.event["before_ref"]="wrong"
        end
        for cursor in (warm,Ref{Any}(nothing))
            @test_throws ErrorException T.position_backoff!(load,cursor,tip,binding,revised)
            @test isnothing(cursor[])
        end
    end
    @test_throws ErrorException T.position_backoff!(load,cache,prior,binding,records)
    @test isnothing(cache[])
    @test_throws ErrorException T.position_backoff!(load,cache,current,binding,records[2:end])
    # Remove a middle edge from the effective response index. Keep
    # only the continuous suffix, not earlier positive or negative votes.
    rest=records[[1:4;6:end]]
    after=T.position_backoff!(load,cache,current,admission(current,rest),rest)
    @test after!==bank && all(parse(Int,x)>=6 for pair in values(after.witnesses) for x in pair)
    @test after.prefix!=bank.prefix
    @test isnothing(T.position_backoff!(load,cache,current,admission(current,records[1:end-1]),records[1:end-1]))
    @test isnothing(cache[])
    events[2].event["completion"]="unresolved"
    @test_throws ErrorException T.position_backoff!(load,cache,current,binding,records)
    @test isnothing(cache[])
end
end
