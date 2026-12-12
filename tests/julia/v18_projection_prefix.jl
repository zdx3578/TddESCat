using Test, TddESCat

@testset "剩余动作保留一次消费，边界先验目标再决定是否展开" begin
    T=TddESCat
    contract=(;projected_prefix_version=1)
    @test isnothing(T.preparation_depth((;),3))
    @test isnothing(T.preparation_depth(contract,typemax(Int)))
    @test T.preparation_depth(contract,2)==1
    @test_throws ArgumentError T.preparation_depth(contract,1)
    @test_throws ErrorException T.preparation_depth((;projected_prefix_version=true),3)

    # At the boundary, even a single point must be tested against the
    # predicate. There is no outgoing evidence to read and no policy trial.
    point=(;frames=[zeros(UInt8,1,1)],available_actions=[1],levels_completed=0)
    knowledge=T.OnlineKnowledge()
    function at_boundary(value)
        target=T.PublicPreparation("target",0,[1],Dict("id"=>1),
            (;kind=:observed_context,context=value),String[],nothing)
        return T.project_goal_model(knowledge,point,Int[],target,1,0;
            prefix_depth=0,require_goal_action=true)
    end
    reached=at_boundary(T.relation_context(point))
    @test reached.goals==Set([1]) && reached.work==0 && isempty(reached.gaps)
    open_point=at_boundary(T.relation_context(merge(point,(;frames=[ones(UInt8,1,1)]))))
    @test isempty(open_point.goals) && open_point.work==0
    @test only(open_point.gaps)==(;state=1,action=nothing,reason="unexpanded_task_frontier",prefix_depth=0)
end

@testset "预算前缀保留最后一层全部后继，不用未读分支否定可证行动" begin
    T=TddESCat
    # Two root commands. The first can land in 2 or 3, and from 3 on
    # either 2 or 4. Only 2 is terminal. The second always reaches 2.
    a,b=(1,-1,-1),(2,-1,-1)
    states=[T.ProjectedState(fill(UInt8(i),1,1),[1,2],Int[]) for i in 1:4]
    enabled=Dict(1=>Set([a,b]),2=>Set{T.ConcreteAction}(),3=>Set([a]),4=>Set{T.ConcreteAction}())
    targets=Dict((1,a)=>[2,3],(1,b)=>[2],(3,a)=>[2,4])
    effects=Dict(k=>T.SuccessorScope(Set(v),T.proven,true,Set{String}()) for (k,v) in targets)
    edges=Dict(k=>[T.ProjectedEdge(i,"r$i",Dict{String,Any}()) for i in v] for (k,v) in targets)
    census=Dict{Tuple{Int,T.ConcreteAction},NamedTuple}(k=>(;receipts=()) for k in keys(edges))
    versions=Dict{String,String}()
    roots=T.projected_roots!(states,enabled,effects,edges,census,versions)
    labels=Dict(i=>Set([T.semantic_hash(T.observable_successor(s.frame,s.actions))]) for (i,s) in pairs(states))
    model=T.PlanningModel(Set(eachindex(states)),enabled,effects,labels,versions)
    goals=Set([2])
    depth=T.preparation_depth((;projected_prefix_version=1),3)
    gaps=NamedTuple[(;state=4,action=nothing,reason="unexpanded_task_frontier",prefix_depth=depth)]
    p=T.GoalProjection(model,states,edges,roots,census,goals,gaps,length(targets),0)
    @test !hasproperty(T.projection_inputs(p),:prefix)
    inputs=T.projection_inputs(p;prefix_depth=depth)
    @test inputs.frontier==[4]
    @test inputs.prefix==(;version=1,remaining=3,reserved=1,depth=2,boundary=[4],terminal=[2])
    @test length(roots)==2
    comparison=T.root_action_consequences(model,roots,goals,[a,b];before_ref="x",goal_ref="g",
        max_work=p.work+3,projected_inputs=inputs)
    open_choice=comparison.results[a]
    @test open_choice.status==:incomplete && isnothing(open_choice.guaranteed)
    @test Set(only(branch.belief) for branch in open_choice.branches)==Set([2,3])
    @test T.effect_route_denial(open_choice,goals,3;prefix_depth=depth)=="incomplete_route"
    @test !haskey(comparison.policies,a)
    direct=comparison.results[b]
    @test direct.status==:guaranteed_bound && direct.guaranteed==1
    @test T.finite_policy_certificate(model,comparison.policies[b],roots,goals)
end
