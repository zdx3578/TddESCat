using Test,TddESCat

@testset "共同策略保留慢选项与无重置原标签" begin
    T=TddESCat
    function task(i;prepare=false,missing=false)
        states=Set(1:4)
        enabled=Dict(1=>Set([:first,:second]),2=>Set([:read]),3=>Set([:loop]),4=>Set([:loop]))
        prepare && push!(enabled[1],:prepare)
        effect(t,complete=true)=T.SuccessorScope(Set([t]),T.proven,complete,Set{String}())
        effects=Dict((1,:first)=>effect(i==1 ? 4 : 3),(1,:second)=>effect(i==2 ? 4 : 3),
                     (2,:read)=>effect(4,!missing),(3,:loop)=>effect(3),(4,:loop)=>effect(4))
        prepare && (effects[(1,:prepare)]=effect(2))
        # Moves to final state 4 carry the initial label. A negative answer
        # moves to a shared absorbing state 3, losing the remaining distinction.
        obs=Dict(1=>Set(["start"]),2=>Set(["ready"]),3=>Set(["no"]),4=>Set([string(i)]))
        model=T.PlanningModel(states,enabled,effects,obs,Dict{String,String}())
        return (;model,label=i,roots=Set([1]),goal=Set([4]))
    end
    tasks=task.(1:3)
    solve(ts;kwargs...)=T.solve_public_family(ts;purpose=:identify,kwargs...)
    @test all(solve(tasks[[i,j]]).rank==1 for i in 1:3 for j in i+1:3)
    @test solve(tasks).status==:no_policy_in_scope
    @test T.solve_public_family(tasks;purpose=:locate).rank==0
    @test solve([]).status==:empty_domain
    @test solve(tasks;max_work=1).status==:work_limit
    @test solve([task(1;prepare=true),task(2;prepare=true),task(3;prepare=true,missing=true)]).status==:incomplete
    prepared=[task(i;prepare=true) for i in 1:3]
    plan=solve(prepared;mask=_ -> 0)
    @test plan.rank==2 && plan.policy[1].action==:prepare
    @test only(e for e in plan.front if e.action==:prepare).gain==0
    @test solve(prepared;suffix=[:first,:loop]).status==:no_policy_in_scope
    @test T.solve_public_family(prepared[1:2]).rank==2
    @test all(T.solve_policy(t.model,t.roots,t.goal;abstract=false).rank==1 for t in prepared[1:2])
    pooled=[merge(t,(;observe=(_->"same"))) for t in prepared]
    @test solve(pooled).status==:no_policy_in_scope
    @test T.solve_public_family(pooled).status==:solved
    available=[merge(t,(;roots=Set([2]))) for t in prepared]
    @test only(solve(available;mask=_ -> 0).front).gain==1
    # A shared public command can be transported to different action alphabets.
    mapped=[merge(prepared[i],(;commands=Dict(:go=>(:first,:second)[i]))) for i in 1:2]
    @test T.solve_public_family(mapped).rank==1
end
