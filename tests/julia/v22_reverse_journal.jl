module TestReverseJournal
using Test, TddESCat
const T=TddESCat
const R=T.ReverseExperiments
const G=T.GeneratedRoutes
const D=T.GeneratedReads
const N=T.NativeActionCategory
const commands=[(1,-1,-1),(2,-1,-1)]
const spec=Dict{String,Any}("numerical"=>true,"goal"=>true,"structural"=>true,"work"=>256,"readers"=>8)
const config=Dict{String,Any}("reverse_experiment"=>spec,"search_experiment_mode"=>"full",
    "search_experiment_version"=>1,"source_route_version"=>1,"step_review_version"=>1)
restore(x)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(x))))
obs(frame,c)=T.PublicObservation("public","domain",[frame],"NOT_FINISHED",0,1,G.action(c),[1,2,7],false)

function cycle()
    frame=zeros(UInt8,1,3)
    history=D.History()
    D.begin!(history,"initial",frame)
    service=T.ServiceRound()
    state=R.fields(config,nothing)
    prior=obs(frame,first(commands))
    samples=NamedTuple[]
    seen=String[]
    changed=measured=0
    for (i,v) in enumerate((1,1,0,1,0,0,0,1))
        journal=state.reverse_journal
        prefix=history.before
        before=(;event=Dict("event_id"=>prefix),observation=prior)
        baseline=commands[mod1(i,2)]
        preview=R.preview(journal,history,commands,prior,"sample",9-i,Set{String}())
        ballot=R.ballot(preview.plan)
        questions=isnothing(ballot) ? () : (ballot,)
        ar=T.task_arbitration((;action=G.action(baseline),reason="coverage"),nothing,nothing,nothing,nothing;
            program=false,conditional=false,continuing_contact=false,object_probes=false,
            open_questions=questions,compatible_service_votes=true,source_routes=true,service)
        cmd=T.action_key(ar.choice.action)
        contracts=T.freeze_question_contracts(ar,(;action=ar.choice.action),prefix,(),nothing)
        arb=(;ar.choice,ar.round,ar.ready,ar.ranking_ready,ar.served,ar.blocked,ar.endpoint_blocked,
            ar.control_blocked,ar.repair_blocked,ar.repair_bindings,ar.program_binding_offers,ar.retired_controls,contracts)
        recorded=R.issue!(journal,preview,history,ar,contracts)
        @test journal.current.pending===nothing && length(journal.current.paid)==i-1
        record=Dict{String,Any}("reverse_experiment"=>recorded,"search_experiment"=>(;))
        @test_throws ErrorException R.check_owner(state,Dict("search_experiment"=>(;)),prefix,cmd,arb)
        @test_throws ErrorException R.check_owner(state,record,"elsewhere",cmd,arb)
        if i==2
            stale=deepcopy(state)
            stale.reverse_journal.pending.active.model.version+=1
            @test_throws ArgumentError R.check_owner(stale,record,prefix,cmd,arb)
            altered=deepcopy(state)
            pop!(altered.reverse_journal.pending.issued.plan.payload.ticket.data.records)
            @test_throws ArgumentError R.check_owner(altered,record,prefix,cmd,arb)
        end
        recovered=restore((;state,record,arb))
        @test R.fields(config,recovered).reverse_journal===recovered.state.reverse_journal
        @test_throws ErrorException R.fields(merge(config,
            Dict("reverse_experiment"=>merge(spec,Dict("goal"=>false)))),recovered)
        state=recovered.state
        journal=state.reverse_journal
        R.check_owner(state,recovered.record,prefix,cmd,recovered.arb)
        event="receipt-"*string(i)
        next=obs(UInt8[v (i%4) (i%3)],cmd)
        after=(;event=Dict("event_id"=>event,"before_ref"=>prefix,"completion"=>"confirmed",
            "action"=>G.action(cmd)),observation=next)
        answer=R.receipt!(journal,recovered.record["reverse_experiment"],before,after,recovered.arb)
        pixels(obs)=[[collect(row) for row in eachrow(frame)] for frame in obs.frames]
        previous=(;frame=pixels(prior),state=prior.state,guid=prior.guid,game_id=prior.game_id,
            full_reset=prior.full_reset,levels_completed=prior.levels_completed,available_actions=prior.available_actions)
        response=(;previous...,frame=pixels(next),action_input=next.action)
        decision=(;reverse_experiment=recorded,step_review=(;directed=recorded.seal),task_arbitration=ar)
        push!(samples,(;event=after.event,decision,check=(;reverse_experiment=answer),previous,response,contracts))
        @test_throws ErrorException R.receipt!(journal,recorded,before,after,arb)
        result=T.settle_service!(service,arb,after.event;observations=(;reverse_experiment=answer))
        @test result.event==event
        @test journal.current.pending===nothing && isnothing(journal.pending)
        changed+=answer.changed
        measured+=!isnothing(answer.measured)
        append!(seen,[x.trial for x in answer.retry])
        delta=T.AdjacentEffects.action_frame_diff(event,prefix,cmd,history.frame,next.frames)
        D.advance!(history,delta)
        prior=next
    end
    haskey(ENV,"TDDE_DIRECTED_CASES") && T.atomic_json(ENV["TDDE_DIRECTED_CASES"],samples)
    @test !isempty(seen) && measured==7 && changed>0
end

@testset "会话配置和实发前后恢复相同的未结与已结证据" begin
    @test R.fields(Dict(),nothing)==(;)
    @test_throws ArgumentError R.protocol(Dict("reverse_experiment"=>spec))
    @test_throws ArgumentError R.configuration(merge(spec,Dict("work"=>false)))
    @test_throws ArgumentError R.configuration(merge(spec,Dict("answer"=>true)))
    N.with_backend(N.contract()) do
        cycle()
    end
end
end
