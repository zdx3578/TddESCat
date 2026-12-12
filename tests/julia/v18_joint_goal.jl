using Test, TddESCat

@testset "联合目标的各项必须来自同一输入与同一解释" begin
    # A finite relation. Integers name rows, operations and rule versions.
    T=TddESCat
    target=[(;interface=i,operand=i+2,value=i+4) for i in 1:2]
    binding=(;rule=3,mechanism=4,bindings=[3,4],expected=Dict(1=>5,2=>6))
    origin(i)=(;definition_version=4,channel=i,before_ref=7,action=8)
    port(i)=merge(target[i],(;model=3,port=i,query=string(i),status=:supported,goal_source=origin(i)))
    a,b=port(1),port(2)
    read_rows(rows)=T.joint_goal_source_queries(target,rows,binding,7,8)
    @test read_rows((b,a))==["1","2"]
    @test isempty(read_rows((a,))) && isempty(read_rows((b,)))
    @test isempty(read_rows((a,Base.structdiff(b,(;goal_source=nothing)))))
    @test isempty(read_rows((a,b,merge(b,(;value=9)))))
    @test isempty(read_rows((a,b,merge(b,(;port=1)))))
    for change in ((;model=4),(;status=:refuted),(;query="1"),(;value=7),(;port=3),
                   (;interface=1),(;operand=1))
        @test isempty(read_rows((a,merge(b,change))))
    end
    for change in ((;definition_version=5),(;channel=1),(;before_ref=8),(;action=7))
        @test isempty(read_rows((a,merge(b,(;goal_source=merge(origin(2),change))))))
    end
end

@testset "同一公开分支共同停步，普通状态不继承入边资格" begin
    T=TddESCat
    stop=T.joint_goal_terminals
    labels=[1,1,2]
    eligible=[true,false,true]
    terminal=stop(labels,eligible,true)
    @test terminal==[false,false,true]
    @test all(stop(labels,trues(3),true))
    @test !any(stop(labels,trues(3),false))
    @test_throws DimensionMismatch stop(labels,[true],true)

    # Two transitions lead to the same visible state. Only the last
    # transition can certify the goal. No hidden tag enters its label.
    state(i)=T.ProjectedState(fill(UInt8(i),1,1),[1,2,3],Int[])
    states=state.([0,1,2,1])
    a,b=(1,-1,-1),(2,-1,-1)
    enabled=Dict(1=>Set([a]),2=>Set([b]),3=>Set{T.ConcreteAction}(),4=>Set{T.ConcreteAction}())
    relation(ids)=T.SuccessorScope(Set(ids),T.proven,true,Set{String}())
    effects=Dict((1,a)=>relation([2,3]),(2,b)=>relation([4]))
    edge(i)=T.ProjectedEdge(i,"r$i",Dict{String,Any}())
    edges=Dict((1,a)=>[edge(2),edge(2),edge(3)],(2,b)=>[edge(4)])
    metadata(rows)=(;receipts=(),joint_goal=(;definition="g"),joint_edges=rows)
    census=Dict{Tuple{Int,T.ConcreteAction},NamedTuple}(
        (1,a)=>metadata([(;eligible=eligible[i],terminal=terminal[i]) for i in eachindex(terminal)]),
        (2,b)=>metadata([(;eligible=true,terminal=true)]))
    versions=Dict{String,String}()
    roots=T.projected_roots!(states,enabled,effects,edges,census,versions)
    visible=Dict(i=>Set([T.semantic_hash(T.observable_successor(s.frame,s.actions))]) for (i,s) in pairs(states))
    @test visible[2]==visible[4]
    model=T.PlanningModel(Set(eachindex(states)),enabled,effects,visible,versions)
    goals=Set([3,4])
    policy=T.solve_policy(model,roots,goals;abstract=false).policy
    @test T.finite_policy_certificate(model,policy,roots,goals)
    p=T.GoalProjection(model,states,edges,roots,census,goals,NamedTuple[],0,0)
    wire=T.projection_inputs(p)
    @test wire.joint_goal.definition=="g"
    heads=[only(r.edges).joint_goal for r in wire.bindings if r.state in roots]
    @test heads==census[(1,a)].joint_edges
    cursor=T.GoalCursor(p,policy,"root",minimum(roots),T.index_observed_policy(p,policy,"root"),String[])
    trace=T.projected_trace(cursor;goal_action=Dict("id"=>3))
    @test [s["joint_goal"].terminal for s in trace]==[false,false,true,true]
    @test all(s->s["successor"].prepares==s["joint_goal"].terminal,trace)
    @test all(s->s["next_command"]==b,trace[1:2])

    initial=(;sources=[1])
    latest=(;frame=1,actions=[2],sources=[1,3])
    @test T.receipt_partition_current(initial,latest,latest)
    @test !T.receipt_partition_current(initial,latest,latest;exact_sources=true)
end

@testset "普通准备在构图前按完整命令绑定续步和目标" begin
    # A finite command menu only. Two distinct points share one action id.
    T=TddESCat
    point(x,y)=Dict("id"=>6,"x"=>x,"y"=>y)
    goal(id,a)=(;definition=id,outcome_action=a)
    a,b,c=point(0,0),point(18,23),point(18,24)
    ordinary=Dict("id"=>2)
    calls=T.ConcreteAction[]
    function evaluate_command(action)
        push!(calls,T.action_key(action))
        return (;action,rank=(1,0))
    end
    decision=(;ranked=NamedTuple[(;action=a,rank=(2,0)),(;action=ordinary,rank=(1,0))],evaluate_action=evaluate_command)
    goals=[goal("z",b),goal("a",b),goal("a",b),goal("k",ordinary),
        goal("outside",point(64,0)),goal("excluded",Dict("id"=>1)),goal("missing",Dict("id"=>6))]
    rows=T.bind_public_goal_menu!(decision,goals,[2,6],c,3)
    @test rows==[(;action=ordinary,goals=["k"],continuation=nothing),
        (;action=b,goals=["a","z"],continuation=nothing),(;action=c,goals=String[],continuation=3)]
    @test calls==[(6,18,23),(6,18,24)]
    @test [r.action for r in decision.ranked]==[ordinary,b,c,a]
    @test all(r->!hasproperty(r,:control_use),decision.ranked)
    common=T.bind_public_goal_menu!(decision,goals,[2,6],b,3)
    @test length(common)==2 && common[2]==(;action=b,goals=["a","z"],continuation=3)
    @test T.bind_public_goal_commands!(decision,goals,nothing,[2,6],nothing)==rows[1:2]
    @test isempty(T.bind_public_goal_menu!(decision,(),[2],c,3))
    @test length(calls)==2
end
