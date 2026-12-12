using Test, TddESCat

@testset "联合预测保留否定声明与弃权的区别" begin
    covered=TddESCat.projected_claims_covered
    bindings=[(;expected=Dict("x"=>0,"y"=>1)),(;expected=Dict("x"=>1,"y"=>0))]
    absent=(guard="disproven",channel="x",value=0,holds=false)
    abstains=merge(absent,(;holds=nothing))
    positive=(guard="proven",channel="y",value=1,holds=true)
    @test covered((),(abstains,))
    @test !covered(bindings[1:1],(absent,))
    @test covered(bindings,(absent,))
    @test !covered(bindings,(positive,absent))
    @test covered(bindings,(positive,abstains))
end

@testset "共同续策依赖可见分支和所有后继" begin
    # A finite relation on integers. No recorder, game, response or receipt.
    T=TddESCat
    enabled=Dict(1=>Set([1]),2=>Set([1]),3=>Set([2]),4=>Set([3]),5=>Set{Int}())
    scope(dest;closed=true)=T.SuccessorScope(Set([dest]),T.proven,closed,Set{String}())
    edges=Dict((1,1)=>scope(3),(2,1)=>scope(4),(3,2)=>scope(5),(4,3)=>scope(5))
    labels=Dict(i=>Set([i in (1,2) ? 0 : i]) for i in 1:5)
    model=T.PlanningModel(Set(1:5),enabled,edges,labels,Dict{String,String}())
    starts,goals=Set([1,2]),Set([5])
    solve()=T.solve_policy(model,starts,goals;abstract=false)
    result=solve()
    @test result.status=="policy" && result.rank==2
    @test result.policy.action==1 && result.policy.branches[3].action==2 && result.policy.branches[4].action==3
    @test T.finite_policy_certificate(model,result.policy,starts,goals)
    @test T.continue_policy(model,result.policy,3,Set([4])).status=="belief_changed"
    @test T.continue_policy(model,result.policy,4,Set([4])).policy.action==3
    labels[4]=Set([3])
    @test solve().status=="no_policy_in_scope"
    @test !T.finite_policy_certificate(model,result.policy,starts,goals)
    witness=T.common_policy_conflict(model,starts,goals,[Dict(1=>false,2=>false),Dict(1=>true,2=>false)])
    @test witness.status==:conflict && witness.core==[1,2]
    @test all(w->w.rank==2 && w.action==1,witness.deletion)
    @test witness.cover.selected==[2]
    @test T.common_policy_conflict(model,starts,goals,()).cover.status==:unseparated
    @test T.common_policy_conflict(model,starts,goals,();max_work=1).status==:work_limit
    edges[(1,1)]=scope(3;closed=false)
    @test T.common_policy_conflict(model,starts,goals,()).status==:incomplete
    edges[(1,1)]=scope(3)
    empty!(enabled[3])
    single=T.common_policy_conflict(model,starts,goals,())
    @test single.status==:needs_operation && single.core==[1]
end

@testset "同一策略图保留各项作用和后续依赖" begin
    T=TddESCat
    a,b,c=((k,-1,-1) for k in 1:3)
    enabled=Dict(1=>Set([a]),2=>Set([b]),3=>Set([c]),4=>Set{T.ConcreteAction}())
    effect(targets)=T.SuccessorScope(Set(targets),T.proven,true,Set{String}())
    transitions=Dict((1,a)=>effect([2,3]),(2,b)=>effect([4]),(3,c)=>effect([4]))
    edge(target,rule)=T.ProjectedEdge(target,rule,Dict{String,Any}())
    rows=Dict((1,a)=>[edge(2,"r1"),edge(3,"r2")],(2,b)=>[edge(4,"r3")],(3,c)=>[edge(4,"r4")])
    ids=collect(1:4)
    census=Dict{Tuple{Int,T.ConcreteAction},NamedTuple}(k=>(;receipts=()) for k in keys(rows))
    roots=T.projected_roots!(ids,enabled,transitions,rows,census,Dict{String,String}())
    @test length(roots)==2
    labels=Dict(i=>Set([i in roots ? "root" : string(i)]) for i in eachindex(ids))
    model=T.PlanningModel(Set(eachindex(ids)),enabled,transitions,labels,Dict{String,String}())
    goals=Set([4])
    policy=T.solve_policy(model,roots,goals;abstract=false).policy
    @test T.finite_policy_certificate(model,policy,roots,goals)
    projection=T.GoalProjection(model,T.ProjectedState[],rows,roots,census,goals,NamedTuple[],0,0)
    index=T.index_observed_policy(projection,policy,"root")
    cursor=T.GoalCursor(projection,policy,"root",minimum(roots),index,String[])
    steps=T.projected_trace(cursor)
    @test length(steps)==4 && T.projected_rank(policy)==2
    @test [s["rule"] for s in steps]==["r1","r2","r3","r4"]
    @test [s["rank"] for s in steps]==[2,2,1,1]
    @test all(s->s["belief"]==sort(collect(roots)),steps[1:2])
    cancelled=T.goal_invalidation!(cursor,"condition")
    @test all(i->T.plan_ref("pending_action","root",i) in cancelled["invalidated"],union(roots,[2,3]))
end
