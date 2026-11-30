using Test, TddESCat
const T = TddESCat

@testset "A single confirmed command can serve several ready questions" begin
    act(id) = Dict("id"=>id)
    state = T.ServiceRound()
    base = (;action=act(1),reason="coverage")
    candidate = (;action=act(2),intent=:test_endpoint_transform,reads=["previous"],
        separation=1,tests=[],transitions=[])
    confirmation = (;action=act(2),origin="previous",ordinal=1)
    choose() = T.task_arbitration(base,nothing,nothing,candidate,nothing;
        confirmation,program=false,continuing_contact=false,conditional=false,object_probes=false,service=state)
    ticket = choose()
    @test state.number == 0 && isempty(state.remaining)
    @test ticket.choice.action == act(2)
    @test Set(ticket.sources) == Set([:relation,:repeat_confirmation])
    @test_throws ErrorException T.settle_service!(state,ticket,Dict("event_id"=>"x","action"=>act(1),"completion"=>"confirmed"))
    event = Dict("event_id"=>"e","action"=>act(2),"completion"=>"confirmed")
    T.settle_service!(state,ticket,event)
    remaining = copy(state.remaining)
    @test !isempty(remaining) && choose().choice.action == act(1)
    T.settle_service!(state,ticket,event)
    @test state.remaining == remaining && state.number == 1
end

@testset "Irreducible noise and unknown predictions earn no separation" begin
    @test T.model_information([0.5,0.5],[[0.5,0.5],[0.5,0.5]]) == 0
    @test T.model_information([0.5,0.5],[[1.,0.],[0.,1.]]) ≈ log(2)
    @test_throws ArgumentError T.model_information([0.4,0.4],[[1.],[1.]])
    claim(v,h) = (;channel="effect",value=v,holds=h)
    @test T.query_disagreement([claim(1,true),claim(1,false),claim(1,nothing)]) == 1
    @test T.query_disagreement([claim(1,true),claim(1,nothing)]) == 0
end

@testset "False sufficient guard abstains, total negative is scoped and independently tested" begin
    before = zeros(UInt8,8,8)
    before[4:5,3:4] .= 3
    motion = only(s for s in T.public_components(before) if first(s)[3] == 3)
    effect = T.EffectModel(:translation,T.shape_template(motion),nothing,[1,0],T.ColorCell[],false)
    rule = T.JointMechanism("test",1,[effect],String[],"e0",[T.anchor(motion)],[(0,0)],UInt8[0],nothing,nothing)
    guards = T.GuardSearch(T.MotionPredicate[T.RecentAction(2)],["e0"],String[],String[],true,true,1)
    active = T.ActiveMechanism(rule,guards,String[],String[])
    selected = T.evaluate_joint_rule(rule,before,[motion],[],Dict("id"=>1))
    queries = T.frozen_effect_queries(active,selected,before,[3],"s",Dict();source=nothing,transients=nothing)
    @test only(q for q in queries if q.semantics == :sufficient).holds === nothing
    @test only(q for q in queries if q.semantics == :total).holds === false
    choice = (;model=rule,fragments=selected.fragments)
    effects = (;effects=T.LocalEffect[],event_id="e1")
    k = T.OnlineKnowledge()
    result = T.settle_effect_queries!(k,[(;choice,claims=queries)],before,effects,[motion])
    @test Set(row.status for row in result) == Set([:inapplicable,:supported])
end


@testset "Suspended service and out-of-order receipt replay" begin
    state = T.ServiceRound()
    act(i) = Dict("id"=>i)
    ticket(round,ready,served,blocked,i) = (;round,ready,served,blocked,choice=(action=act(i),))
    event(id,i) = Dict("event_id"=>id,"action"=>act(i),"completion"=>"confirmed")
    first = ticket(1,["a","b","c"],["a"],String[],1)
    T.settle_service!(state,first,event("1",1))
    T.settle_service!(state,ticket(1,["b"],["b"],["c"],2),event("2",2))
    @test state.blocked["c"].resume == :producer_ready
    T.settle_service!(state,first,event("1",1))
    @test isempty(state.remaining) && haskey(state.blocked,"c")
    T.settle_service!(state,ticket(2,["c"],["c"],String[],3),event("3",3))
    @test isempty(state.blocked) && length(state.receipts)==3
end

@testset "Multiple consumers cannot increase one definition's information" begin
    a = (;definition="a",channel="count",context="same",value=3,holds=true)
    b = merge(a,(;definition="b",value=7))
    @test T.query_disagreement([a,b,a,b])==1
    @test T.query_disagreement([a,b,merge(a,(;value=7))])==0
    @test T.query_disagreement([a,b,merge(a,(;definition="c")),merge(b,(;definition="d"))])==2
end
