module OriginalPlanTests
using Test, TddESCat
const T=TddESCat
@testset "从原始作用域逐步验证确定片段" begin
    states=Set(1:5)
    enabled=Dict(i=>Set([i+1]) for i in 1:4)
    scope(i,targets;complete=true)=T.SuccessorScope(Set(targets),T.proven,complete,Set(["proof-$i"]))
    effects=Dict((i,i+1)=>scope(i,[i+1]) for i in 1:4)
    observations=Dict(i=>Set([Symbol("s$i")]) for i in states)
    model=T.PlanningModel(states,enabled,effects,observations,Dict("proof-$i"=>"v1" for i in 1:4))
    path=T.deterministic_pddl_plan(model,Set([1]),Set([5])).path
    @test length(path)==4
    valid(m,p=path)=T.replay_deterministic_path(m,Set([1]),Set([5]),p)
    @test valid(model)
    @test !valid(model,path[1:3])
    @test !valid(model,path[[1,3,4]])
    @test !valid(model,reverse(path))
    @test !T.replay_deterministic_path(model,Set([1,2]),Set([5]),path)
    @test T.replay_deterministic_path(model,Set([5]),Set([5]),NamedTuple[])
    for i in 1:4
        m=deepcopy(model)
        empty!(m.enabled[i])
        @test !valid(m)
        m=deepcopy(model)
        m.effects[(i,i+1)]=scope(i,[i+1];complete=false)
        @test !valid(m)
        m.effects[(i,i+1)]=scope(i,[i,i+1])
        @test !valid(m)
        m=deepcopy(model)
        push!(m.observations[i+1],:different)
        @test !valid(m)
        m=deepcopy(model)
        delete!(m.versions,"proof-$i")
        @test !valid(m)
        for patch in ((;source=i+1),(;action=0),(;target=1),(;label=:wrong),(;reads=Set{String}()))
            bad=copy(path)
            bad[i]=merge(path[i],patch)
            @test !valid(model,bad)
        end
    end
    empty!(model.effects[(2,3)].dependencies)
    @test !valid(model)
    @test path[2].reads==Set(["proof-2"])
end
end
