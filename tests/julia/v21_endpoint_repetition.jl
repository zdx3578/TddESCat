using TddESCat, Test

@testset "有限置换仅为当前的新输入争取一次补证机会" begin
    T=TddESCat
    layout=[(0,0),(1,0),(2,0),(2,1),(2,2),(1,2),(0,2),(0,1)]
    boxes=[(x,y,x,y) for (x,y) in layout]
    old=collect(1:8)
    current=circshift(old,1)
    rule=only(T.synthesize_slot_programs(boxes,old,current).rules)
    function test_case(values)
        expected=T.endpoint_expectation(rule,values,nothing,(1,2))
        (;key="rule",version="v1",slot_program=rule.program,scope=:hypothesis,supported_here=false,
            transfer=nothing,signature=T.semantic_hash(values),expected,joint_applicable=true)
    end
    candidate=(;phase=0,version="v1",restricted=false,checked=Set{String}(),
        observed=Dict(T.semantic_hash(old)=>"latest"))
    trial=test_case(current)
    probe=T.endpoint_repetition(candidate,trial,"latest")
    @test probe.input==current && probe.input[probe.target]==trial.expected.colors
    @test probe.variable==("slot",first(trial.expected.boxes),"final",-1)
    @test isnothing(T.endpoint_repetition(candidate,trial,"stale"))
    @test isnothing(T.endpoint_repetition(candidate,test_case(old),"latest"))
    @test isnothing(T.endpoint_repetition(candidate,test_case(fill(1,8)),"latest"))
    for change in ((;phase=1),(;version="old"),(;restricted=true),(;checked=Set([trial.signature])))
        @test isnothing(T.endpoint_repetition(merge(candidate,change),trial,"latest"))
    end
    for change in ((;transfer="other"),(;signature="fake"),(;supported_here=true),(;joint_applicable=false))
        @test isnothing(T.endpoint_repetition(candidate,merge(trial,change),"latest"))
    end
    action=Dict("id"=>1)
    base=(;action=Dict("id"=>2),reason="coverage")
    models=[(;definition=trial.key,version=trial.version,value=first(trial.expected.colors))]
    obligation=(;endpoint_variable=probe.variable,predicate=:check_prediction,models,context="context")
    proposal=(;intent=:test_endpoint_transform,action,tests=NamedTuple[],separation=0,
        transitions=[merge(trial,(contrast=false,))],obligation,endpoint_ready=true,endpoint_repetition=probe)
    service=T.ServiceRound()
    choose(task;kw...)=T.task_arbitration(base,nothing,nothing,nothing,nothing;endpoint=task,program=false,
        continuing_contact=false,conditional=false,object_probes=false,service,compatible_service_votes=true,kw...)
    push!(service.remaining,choose(nothing).choice.question)
    r=choose(proposal)
    @test r.choice.source==:endpoint && !r.choice.control && r.choice.action==action
    @test r.choice.question in r.ranking_ready && r.choice.question in r.served
    @test choose(merge(proposal,(endpoint_ready=false,))).choice.source==:base
    @test choose(Base.structdiff(proposal,(endpoint_repetition=probe,))).choice.source==:base
end
