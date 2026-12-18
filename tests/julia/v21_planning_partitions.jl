using Test, TddESCat

@testset "V21 父划分须经共同状态与合法命令复核" begin
    T=TddESCat
    inputs=Set([:a,:b,:c,:d])
    model=T.PlanningModel(inputs,Dict(s=>Set{Int}() for s in inputs),
        Dict{Tuple{Symbol,Int},T.SuccessorScope{Symbol}}(),Dict(s=>Set(["public"]) for s in inputs),
        Dict("version"=>"v1"))
    all_states=Dict(s=>true for s in inputs)
    first_split=Dict(s=>s in (:a,:b) for s in inputs)
    second_split=Dict(s=>s in (:a,:c) for s in inputs)
    view(q)=T.induce_control_abstraction(model,[q];query_reads=["version"])
    common,coarse,other=view(first_split),view(all_states),view(second_split)
    missing_map=merge(common,(alpha=filter(p->first(p)!=:d,common.alpha),))
    candidates=["crossing"=>other,"coarse"=>coarse,"equal"=>common,"missing"=>missing_map]
    checked=T.control_parent_paths(model,common,candidates,[all_states])
    bad,allowed,equal,missing=checked
    @test bad.partition_order.relation==:incomparable
    @test bad.result.truth==T.disproven && bad.result.witness.reason==:state_composition
    f,b=bad.partition_order.forward.witness,bad.partition_order.backward.witness
    @test f==(left=:a,right=:b) && b==(left=:a,right=:c)
    @test bad.result.witness.left==f.left && bad.result.witness.right==f.right
    @test common.alpha[f.left]==common.alpha[f.right] && other.alpha[f.left]!=other.alpha[f.right]
    @test allowed.partition_order.relation==:strictly_finer && allowed.result.truth==T.proven
    @test equal.partition_order.relation==:equivalent && equal.result.truth==T.proven
    @test isnothing(missing.partition_order) && missing.result.truth==T.unknown_truth
    @test only(T.control_parent_paths(model,common,["required"=>coarse],[first_split])).result.truth==T.disproven
    stale=T.PlanningModel(model.states,model.enabled,model.effects,model.observations,Dict("version"=>"v2"))
    old=only(T.control_parent_paths(stale,common,["old"=>common],[first_split]))
    @test old.result.truth==T.unknown_truth && isnothing(old.partition_order)
end

@testset "V21 投影读者在局部可达状态上复核父划分并保留反例" begin
    T=TddESCat
    command=(1,-1,-1)
    states=Set(1:5)
    labels=Dict(i=>Set([i<=2 ? "start" : "finish"]) for i in states)
    enabled=Dict(i=>Set{T.ConcreteAction}(i<=2 ? [command] : []) for i in states)
    effect=T.SuccessorScope(Set([3,4]),T.proven,true,Set(["edge"]))
    model=T.PlanningModel(states,enabled,Dict((i,command)=>effect for i in 1:2),labels,
        Dict("edge"=>"v1","observed"=>"v1"))
    projected=[T.ProjectedState(fill(UInt8(i),2,2),i<=2 ? [1] : Int[],[i==4 ? 2 : 1]) for i in 1:5]
    memory=T.ProjectionMemory()
    memory.abstraction_trials["observed"]=Dict("game"=>"test","level"=>0,
        "separator"=>Dict("kind"=>"history_suffix","width"=>1,"value"=>[2]))
    learned=T.abstraction_queries(memory,(game_id="test",levels_completed=0),projected)
    @test only(learned.queries)==Dict(i=>(i==4) for i in states)
    @test learned.reads==["observed"]
    belief,goals=Set([1,2]),Set([3,4])
    projection=T.GoalProjection(model,projected,Dict(),goals,NamedTuple[],0,0)
    roles=Dict(label=>(roles=Dict(),) for label in ("start","finish"))
    solved=T.solve_policy(model,belief,goals;queries=learned.queries,query_reads=learned.reads,
        on_revision=w->T.record_projection_abstraction_gap!(projection,roles,w))
    @test T.finite_policy_certificate(model,solved.policy,belief,goals)
    @test solved.policy.action==command
    view=solved.abstraction
    @test view.task_scope.outside==Set([5]) && view.partition_reads==12
    goal_parent,history_parent=view.parent_paths
    @test goal_parent.partition_order.relation==:strictly_finer
    @test goal_parent.partition_order.forward.truth==T.proven
    @test goal_parent.partition_order.backward.witness==(left=3,right=4)
    @test goal_parent.result.truth==T.disproven && goal_parent.result.witness.reason==:query_disagreement
    @test history_parent.result.truth==T.proven && view.selected_parent=="query-1"
    @test history_parent.partition_order.relation==:equivalent
    @test history_parent.partition_order.definition.uses==["plan"]
    gap=only(g for g in projection.gaps if g.reason=="parent_mapping_disagreement")
    @test Set([gap.state,gap.other])==Set([3,4]) && isnothing(gap.action)
    @test gap.query.partition_order==goal_parent.partition_order
    @test T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(gap.query))))==gap.query
end
