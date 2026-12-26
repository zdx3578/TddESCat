module NativePolicyTests
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory
const Node=T.PolicyNode{Int,Int,Int}

function producer_paths()
    frame=zeros(UInt8,4,5)
    frame[2,2]=3
    role=only(filter(g->length(g)==1,T.public_components(frame)))
    paint=T.EffectModel(:pigment,T.shape_template(role),(1,1),[3,4],T.ColorCell[],false)
    function source(code,id,fixed)
        patch=T.FramePatch(size(frame),[],fixed)
        rule=T.JointMechanism(id,code,[paint],String[],id*"training",[],[],[],nothing,patch)
        guard=T.GuardSearch(T.MotionPredicate[T.HistorySuffix([1,2])],[id*"training"],String[],String[],true,true,1)
        T.ActiveMechanism(rule,guard,String[],String[])
    end
    k=T.OnlineKnowledge()
    left=source(1,"left",[(1,1,3,4)])
    right=source(2,"right",[(1,1,3,4)])
    k.active=[left,right]
    target(x)=T.PublicPreparation("target",0,[1,2],Dict("id"=>2),
        (kind=:solid_rectangle,box=(1,1,x,1),color=4),["other"],nothing)
    before=(;frame,available_actions=[1,2])
    function domain(x)
        pending=[(;goal=target(x))]
        T.goal_producer_domain(k,T.producer_access!(k),pending,before,(),true)
    end
    @test Set(keys(domain(1)))==Set((1,2))
    k.active=[right]
    @test only(domain(1)[2]).model.rule.id=="right" && !haskey(domain(1),1)
    k.active=[left,source(2,"separate",[(2,1,0,4)])]
    @test isempty(domain(2))
    k.active=[source(2,"whole",[(1,1,3,4),(2,1,0,4)])]
    @test only(domain(2)[2]).model.rule.id=="whole"
end

function verify_producer_screen()
    # Different target positions and pigment names can share the same
    # capacity diagram, but each refusal has its own original witness.
    pending=[(;goal=nothing) for _ in 1:3]
    frame=zeros(UInt8,1,4)
    targets=[T.ColorCell[(i,0,i%2+1) for i in order] for order in ((0,1,2,3),(1,3,0),(0,2))]
    for a in 0:2, b in 0:2, fixed in (T.ColorCell[],T.ColorCell[(0,0,1)])
        capacity=(;fixed=Set(fixed),strips=(),movable=Dict((0x00,0x01)=>a,(0x00,0x02)=>b))
        actual=T.native_goal_producers(pending,falses(3),targets,:available,capacity,frame;retain=true)
        reference=[T.goal_rejection(nothing,t,:available,capacity,frame) for t in targets]
        @test actual.accepted==findall(isnothing,reference)
        @test actual.refusals==[(;index=i,r...) for (i,r) in pairs(reference) if !isnothing(r)]
    end
end

function fixture()
    states=Set(0:3)
    allowed=Dict(0=>Set([9]),1=>Set([8]),2=>Set([8]),3=>Set{Int}())
    scope(ends)=T.SuccessorScope(Set(ends),T.proven,true,Set{String}())
    effects=Dict((0,9)=>scope([1,2]),(1,8)=>scope([3]),(2,8)=>scope([3]))
    menu=Dict(0=>Set([0]),1=>Set([10,11]),2=>Set([10,11]),3=>Set([12]))
    model=T.PlanningModel(states,allowed,effects,menu,Dict("suffix"=>"v1"))
    goal=Node(Set([3]),nothing,Dict{Int,Node}(),Dict{String,String}())
    shared=Node(Set([1,2]),8,Dict(12=>goal),Dict("suffix"=>"v1"))
    root=Node(Set([0]),9,Dict(10=>shared,11=>shared),Dict{String,String}())
    test()=T.finite_policy_certificate(model,root,root.belief,goal.belief)
    @test T.revalidate_policy(model,goal,goal.belief)=="achieved"
    @test T.revalidate_policy(model,root,Set{Int}())=="belief_needs_revision"
    @test T.revalidate_policy(model,root,Set([1]))=="belief_changed"
    @test test()
    @test !T.finite_policy_certificate(model,root,root.belief,Set([2]))
    delete!(allowed[2],8)
    @test T.revalidate_policy(model,root,root.belief)=="ready"
    @test T.revalidate_policy(model,shared,shared.belief)=="action_unavailable"
    @test !test()
    push!(allowed[2],8)
    delete!(effects,(2,8))
    @test T.revalidate_policy(model,shared,shared.belief)=="unknown_successor_scope"
    @test !test()
    effects[(2,8)]=scope([3])
    empty!(menu[3])
    @test T.revalidate_policy(model,shared,shared.belief)=="unknown_observation"
    @test !test()
    push!(menu[3],13)
    @test T.revalidate_policy(model,shared,shared.belief)=="successors_changed"
    @test !test()
    menu[3]=Set([12])
    model.versions["suffix"]="v2"
    @test T.continue_policy(model,root,10,shared.belief).status=="dependency_changed"
    @test !test()
    model.versions["suffix"]="v1"
    @test test()
    if !isnothing(N.CHANNEL[])
        push!(allowed[3],7)
        effects[(3,7)]=scope([3])
        cycle=Node(Set([3]),7,Dict{Int,Node}(),Dict{String,String}())
        cycle.branches[12]=cycle
        @test !T.finite_policy_certificate(model,cycle,cycle.belief,goal.belief)
    end
end

@testset "逐后继检查策略证书和下一菜单" begin
    fixture()
    producer_paths()
    N.with_backend(N.contract()) do
        producer_paths()
        verify_producer_screen()
        fixture()
        w=N.CHANNEL[]
        n=w.kernel.sequence
        fixture()
        @test w.kernel.sequence==n
        @test !isempty(w.ledger.policies)
        N.begin_dispatch!()
        @test isempty(w.ledger.policies)
        for file in ("v18_common_policy.jl","v21_planning_partitions.jl","v21_permutation_plans.jl","v21_goal_write_support.jl")
            Base.include(Module(),joinpath(@__DIR__,file))
        end
        @test !isempty(w.ledger.entries) && !isempty(w.ledger.producers)
        N.begin_dispatch!()
        @test isempty(w.ledger.entries) && isempty(w.ledger.producers)
    end
end
end
