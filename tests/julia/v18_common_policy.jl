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

@testset "区别一组冲突后重算所有信息分组" begin
    T=TddESCat
    scope(dest)=T.SuccessorScope(Set([dest]),T.proven,true,Set{String}())
    enabled=Dict(i=>Set([i]) for i in 1:4)
    enabled[5]=Set{Int}()
    edges=Dict((i,i)=>scope(5) for i in 1:4)
    labels=Dict(i=>Set([i==5 ? 1 : 0]) for i in 1:5)
    model=T.PlanningModel(Set(1:5),enabled,edges,labels,Dict{String,String}())
    queries=[Dict(i=>i>2 for i in 1:4),Dict(i=>iseven(i) for i in 1:4),Dict(3=>false,4=>true)]
    split=T.policy_read_refinement(model,Set(1:4),Set([5]),queries)
    @test split.status==:separated && split.readable==[1,2]
    @test [r.selected for r in split.rounds]==[Int[],[2],[1,2]]
    @test length(split.groups)==4 && length(split.cover.deletion)==2
    @test all(g->g.result.action==only(g.members) && g.result.rank==1,split.groups)
    @test isempty(T.policy_conflict_probes(model,split))
    still=T.policy_read_refinement(model,Set(1:4),Set([5]),queries[2:3])
    @test still.status==:unseparated && isempty(T.policy_conflict_probes(model,still))
end

@testset "主动区别必须在整个信念上具有完整可见后继" begin
    T=TddESCat
    enabled=Dict(1=>Set([1,2]),2=>Set([1,2]),3=>Set{Int}(),4=>Set{Int}())
    scope(dest;closed=true)=T.SuccessorScope(Set([dest]),T.proven,closed,Set{String}())
    edges=Dict((i,j)=>scope(i==j ? 3 : 4) for i in 1:2 for j in 1:2)
    labels=Dict(i=>Set([i<=2 ? 0 : i]) for i in 1:4)
    model=T.PlanningModel(Set(1:4),enabled,edges,labels,Dict{String,String}())
    refine(;kwargs...)=T.policy_read_refinement(model,Set([1,2]),Set([3]),();kwargs...)
    split=refine()
    @test split.status==:unseparated
    @test T.policy_conflict_probes(model,split)==[(;state=i,other=3-i,action=j,guaranteed=1,disjoint=true)
        for j in 1:2 for i in 1:2]
    edges[(2,1)]=T.SuccessorScope(Set([3,4]),T.proven,true,Set{String}())
    probes=T.policy_conflict_probes(model,refine())
    @test first(probes).action==2 && first(probes).guaranteed==1
    @test last(probes).action==1 && last(probes).guaranteed==0 && !last(probes).disjoint
    edges[(2,1)]=scope(4)
    @test refine(;max_work=1).status==:work_limit
    labels[4]=Set([3])
    @test isempty(T.policy_conflict_probes(model,refine()))
    labels[4]=Set([4])
    edges[(2,1)]=scope(4;closed=false)
    @test refine().status==:incomplete
    @test isempty(T.policy_conflict_probes(model,refine()))
end

@testset "同答的共同准备必须把每个分支送到同一可区别输入" begin
    T=TddESCat
    # Pure relation. One public answer reaches the pair immediately, the
    # other first needs another command. Neither branch reveals a member.
    scope(xs...;closed=true)=T.SuccessorScope(Set(xs),T.proven,closed,Set{String}())
    enabled=Dict(i=>Set(i<=2 ? [1] : i<=4 ? [2,3] : i<=6 ? Int[] : [4]) for i in 1:8)
    effects=Dict((1,1)=>scope(3,7),(2,1)=>scope(4,8),(7,4)=>scope(3),(8,4)=>scope(4),
        (3,2)=>scope(5),(4,2)=>scope(6),(3,3)=>scope(6),(4,3)=>scope(5))
    labels=Dict(i=>Set([o]) for (i,o) in enumerate("aabbcdee"))
    model=T.PlanningModel(Set(1:8),enabled,effects,labels,Dict{String,String}())
    roots,goal=Set([1,2]),Set([5])
    initial=T.policy_read_refinement(model,roots,goal,())
    @test initial.status==:unseparated && isempty(T.policy_conflict_probes(model,initial))
    future()=T.prepared_policy_probes(model,roots,goal)
    @test future()==[(;state=i,other=7-i,action=i-1,targets=(5,6),belief=[3,4],rank=0,preparation_rank=2)
        for i in 3:4]
    endpoint=Set([3,4])
    route=T.solve_policy(model,roots,endpoint;abstract=false,prepare_comparison=true)
    @test T.finite_policy_certificate(model,route.policy,roots,endpoint)
    @test route.policy.branches['b'].belief==endpoint && route.policy.branches['e'].action==4
    @test T.solve_policy(model,roots,endpoint;depth=1,prepare_comparison=true).status=="depth_limit"
    effects[(7,4)]=scope(3;closed=false)
    @test isempty(future())
    effects[(7,4)]=scope(3)
    effects[(8,4)]=scope(3)
    @test isempty(future())  # A subset of the intended comparison is insufficient.
    effects[(8,4)]=scope(4)
    effects[(2,1)]=scope(4)
    @test isempty(future())  # Different possible answers during the preparation.
    effects[(2,1)]=scope(4,8)
    labels[6]=labels[5]
    @test isempty(future())
end

@testset "同一未来输入的竞争绑定保留各自实际后继" begin
    T=TddESCat
    enabled=Dict(1=>Set([1]),2=>Set([2]),3=>Set{Int}(),4=>Set{Int}())
    scope(xs...)=T.SuccessorScope(Set(xs),T.proven,true,Set{String}())
    effects=Dict((1,1)=>scope(2),(2,2)=>scope(3,4))
    labels=Dict(i=>Set([i]) for i in 1:4)
    model=T.PlanningModel(Set(1:4),enabled,effects,labels,Dict{String,String}())
    @test T.prepared_policy_probes(model,Set([1]),Set([3]))==[
        (;state=2,other=2,action=2,targets=(3,4),belief=[2],rank=0,preparation_rank=1)]
    @test isempty(T.prepared_policy_probes(model,Set([1]),Set([3,4])))
    @test isempty(T.prepared_policy_probes(model,Set([1]),Set{Int}()))
end

@testset "共同准备冻结全部绑定且没有真实回执核对时不准派发" begin
    # A finite labelled relation, without an observation, recorder or receipt.
    T=TddESCat
    a,b=(1,-1,-1),(6,2,3)
    commands=Dict(1=>Set([a]),2=>Set([b]),3=>Set{T.ConcreteAction}(),4=>Set{T.ConcreteAction}())
    states=[T.ProjectedState(fill(UInt8(i),1,1),[x[1] for x in commands[i]],Int[]) for i in 1:4]
    labels=Dict(i=>Set([T.semantic_hash(T.observable_successor(s.frame,s.actions))]) for (i,s) in pairs(states))
    edge(t)=T.ProjectedEdge(t,"r$t",Dict{String,Any}("q"=>t))
    edges=Dict((1,a)=>[edge(2)],(2,b)=>[edge(3),edge(4)])
    census=Dict{Tuple{Int,T.ConcreteAction},NamedTuple}(k=>(;receipts=(),candidates=[(;e.rule,e.expected) for e in es])
        for (k,es) in edges)
    effects=Dict(k=>T.SuccessorScope(Set(e.target for e in es),T.proven,true,Set(e.rule for e in es))
        for (k,es) in edges)
    model=T.PlanningModel(Set(1:4),commands,effects,labels,Dict("r$i"=>"v$i" for i in 2:4))
    p=T.GoalProjection(model,states,edges,Set([1]),census,Set([3]),NamedTuple[],0,0)
    pair=only(T.prepared_policy_probes(model,p.roots,p.goals))
    policy=T.solve_policy(model,p.roots,Set(pair.belief);prepare_comparison=true).policy
    proof=T.freeze_prepared_comparison!(T.experiment_policy_record(p,policy,pair.state),p,pair)
    @test proof["comparison"]["action"]==[6,2,3]
    @test proof["comparison"]["versions"]==Dict("r3"=>"v3","r4"=>"v4")
    @test [e["rule"] for e in proof["nodes"][2]["bindings"]]==["r3","r4"]
    @test [e["versions"] for e in proof["nodes"][2]["bindings"]]==[Dict("r3"=>"v3"),Dict("r4"=>"v4")]
    @test T.experiment_reachability(p,pair.state;comparison=pair).status=="incomplete"
end

@testset "未闭合规划只允许完整命令上的可见区别" begin
    T=TddESCat
    commands=Dict(1=>Set([1,6]),2=>Set([1,6]),3=>Set([2]),4=>Set([3]),5=>Set{Int}())
    scope(ids...;complete=true)=T.SuccessorScope(Set(ids),T.proven,complete,Set{String}())
    transitions=Dict((1,1)=>scope(3),(2,1)=>scope(4),(3,2)=>scope(5))
    labels=Dict(i=>Set([i<=2 ? 0 : i]) for i in 1:5)
    model=T.PlanningModel(Set(1:5),commands,transitions,labels,Dict{String,String}())
    starts,goal=Set([1,2]),Set([5])
    scan()=T.pending_policy_contrasts(model,starts,goal)
    @test T.solve_policy(model,starts,goal;abstract=false).status=="incomplete"
    @test T.common_policy_conflict(model,starts,goal,()).status==:incomplete
    @test only(scan().probes)==(;state=1,other=2,action=1,rank=1,pending=true)
    labels[4]=Set([3])
    @test isempty(scan().probes)
    labels[4]=Set([4])
    transitions[2,1]=scope(4;complete=false)
    @test isempty(scan().probes)
    transitions[2,1]=scope(4)
    transitions[4,3]=scope(5)
    @test isempty(scan().probes)
    @test T.solve_policy(model,starts,goal;abstract=false).rank==2
    delete!(transitions,(4,3))
    for s in (1,2)
        delete!(commands[s],6)
    end
    empty!(commands[4])
    @test isempty(scan().probes)
    @test only(T.pending_policy_contrasts(model,starts,goal;frontier=true).probes).pending

    # The first answer is uniform. Both rivals must reach the future test.
    push!(commands[1],6)
    push!(commands[2],6)
    push!(commands[4],2)
    labels[4]=Set([3])
    commands[6]=Set{Int}()
    labels[6]=Set([6])
    push!(model.states,6)
    transitions[4,2]=scope(6)
    @test isempty(scan().probes)
    @test isempty(T.prepared_policy_probes(model,starts,goal))
    @test only(scan().prepared)==(;state=3,other=4,action=2,targets=(5,6),belief=[3,4],
        rank=0,preparation_rank=1,pending=true)
    transitions[4,2]=scope(6;complete=false)
    @test isempty(scan().prepared)
end
