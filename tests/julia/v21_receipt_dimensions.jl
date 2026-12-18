using Test,TddESCat

@testset "同一命令的界面、进度和相位维度按整条回执重遇、冲突和重开" begin
    T=TddESCat
    agenda=T.RelationAgenda()
    a=zeros(UInt8,5,6)
    b=copy(a)
    b[3,4]=5
    menu=[1,2,6,7]
    function sample(i,frames,id=1;available=menu,level=0)
        action=id==6 ? Dict("id"=>6,"x"=>3,"y"=>2) : Dict("id"=>id)
        observation=T.PublicObservation("case","guid",frames,"NOT_FINISHED",level,2,action,available,false)
        event=Dict("event_id"=>"r$i","before_ref"=>i==0 ? nothing : "r$(i-1)","action"=>action,"completion"=>"confirmed","response_blob"=>T.content_hash(T.JSON.json(frames)),"sequence"=>i+1)
        return (;event,observation)
    end
    start=sample(0,[a],0)
    steps=[start,sample(1,[a,b,a]),sample(2,[a,b,a]),sample(3,[b,a]),
        sample(4,[a,b,a]),sample(5,[b],7),sample(6,[a],2),sample(7,[a,b,a]),
        sample(8,[b],6;available=[2,3]),sample(9,[a],2;level=1)]
    rows=NamedTuple[]
    for (prior,current) in zip(steps,Iterators.drop(steps,1))
        action=current.observation.action
        contract=T.freeze_receipt_dimensions(agenda,prior.event["event_id"],T.relation_context(prior.observation),action)
        out=T.observed_effects(prior,current)
        record=Dict{String,Any}("receipt_dimensions"=>contract,"query_batch"=>(;transfer=false))
        choice=(;action,source=:relation,question="receipt",control=false)
        dispatch=T.receipt_dispatch_inputs(record,"frozen",contract.before,nothing,choice)
        @test dispatch.decision_record["receipt_dimensions"]===contract
        view=T.receipt_endpoint_view(out.pattern;track_readers=true)
        result=T.settle_receipt_dimensions(dispatch.decision_record["receipt_dimensions"],out.pattern,action;endpoint_view=view)
        @test result==T.settle_receipt_dimensions(contract,out.pattern,action)
        T.observe_relations!(agenda,prior,current,out,nothing,NamedTuple[],nothing)
        push!(rows,(;contract,result,current.event))
    end
    @test rows[1].result.joint=="no_source" && rows[1].result.actual.returned
    @test rows[1].result.actual.onset==1 && rows[1].result.actual.final_changes==0
    @test rows[2].result.joint=="observed" && rows[2].result.complete==[1]
    @test only(rows[3].contract.rows).multiplicity==2
    @test rows[3].result.joint=="counterexample" && rows[3].result.checks.final_changes=="observed"
    @test rows[3].result.checks.onset=="counterexample"
    @test length(rows[4].contract.rows)==2 && rows[4].result.complete==[2]
    @test isempty(rows[5].contract.rows) && isempty(rows[7].contract.rows)
    @test rows[8].contract.command==(6,3,2)
    @test rows[8].result.actual.enabled==[3] && rows[8].result.actual.disabled==[1,6,7]
    @test rows[9].result.actual.progress==1 && isnothing(rows[9].result.actual.final_changes)
    @test isnothing(rows[9].result.actual.onset)
    @test_throws ErrorException T.settle_receipt_dimensions(rows[1].contract,T.receipt_pattern(steps[2],steps[3]),Dict("id"=>1))
    @test_throws ErrorException T.settle_receipt_dimensions(rows[1].contract,T.receipt_pattern(steps[1],steps[2]),Dict("id"=>2))
    if haskey(ENV,"TDDE_RECEIPT_CASE")
        material(o)=(;o.game_id,o.guid,frame=[[collect(r) for r in eachrow(f)] for f in o.frames],
            o.state,o.levels_completed,o.available_actions,o.full_reset)
        T.atomic_json(ENV["TDDE_RECEIPT_CASE"],(;rows,observations=material.(getproperty.(steps,:observation))))
    end
end
