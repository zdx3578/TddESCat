module NativePolicyTests
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory
const Node=T.PolicyNode{Int,Int,Int}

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
    N.with_backend(N.contract()) do
        fixture()
        w=N.CHANNEL[]
        n=w.kernel.sequence
        fixture()
        @test w.kernel.sequence==n
        @test !isempty(w.ledger.policies)
        N.begin_dispatch!()
        @test isempty(w.ledger.policies)
        for file in ("v18_common_policy.jl","v21_planning_partitions.jl","v21_permutation_plans.jl")
            Base.include(Module(),joinpath(@__DIR__,file))
        end
    end
end
end
