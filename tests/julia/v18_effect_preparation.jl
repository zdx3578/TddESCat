using Test, TddESCat

@testset "重叠的准备关系保留全部早期对照及同一共用边" begin
    # Finite relation on four integers. Edge ids are graph indices only.
    control(i)=(;origin=i,anchor=i,baseline=nothing)
    link(i)=(;condition=(;origin=i,prepared=i+1,expected=i+2,
                producer=(i,0),consumer=(i+1,0),first=i,second=i+1,baseline=nothing),
              controls=control.(1:i),reads=String[])
    a,b=link(1),link(2)
    valid(second)=TddESCat.effect_chain_consistent([a,second])
    @test valid(b)
    @test !valid(merge(b,(;controls=[control(2)])))
    @test !valid(merge(b,(;controls=reverse(b.controls))))
    for change in ((;producer=(2,1)),(;first=5),(;origin=4),(;expected=1),(;baseline=3))
        @test !valid(merge(b,(;condition=merge(b.condition,change))))
    end
    goal=TddESCat.effect_chain_goal([a,b],String[])
    @test goal.stage==0 && goal.condition==a.condition && isempty(goal.reads)
    # A future comparison needs both earlier public labels. Reading the
    # second one at the first step must fail, even with the same endpoint.
    use_history=(;required=[(;stage=0,receipt=11),(;stage=1,receipt=12)])
    later=merge(b,(;condition=merge(b.condition,(;use_history,))))
    query=Dict("chain"=>[a,later],"stage"=>0)
    @test TddESCat.effect_trace_matches(query,11) && !TddESCat.effect_trace_matches(query,12)
    query["stage"]=1
    @test TddESCat.effect_trace_matches(query,12) && !TddESCat.effect_trace_matches(query,11)
end

@testset "准备实验以公开分支续选，最坏路径仍须留出消费动作" begin
    # A finite labelled relation. Its two intermediate states share a
    # visible label and must both admit C. No environment or recorded trial.
    T=TddESCat
    a,c=(1,-1,-1),(3,-1,-1)
    scope(xs...;closed=true)=T.SuccessorScope(Set(xs),T.proven,closed,Set{String}())
    states=[T.ProjectedState(fill(UInt8(color),1,1),[1,2,3],Int[])
        for color in (1,2,3,3)]
    enabled=Dict(1=>Set([a]),2=>Set{T.ConcreteAction}(),3=>Set([c]),4=>Set([c]))
    effects=Dict((1,a)=>scope(2,3,4),(3,c)=>scope(2),(4,c)=>scope(2))
    edge(t)=T.ProjectedEdge(t,"r$t",Dict{String,Any}())
    edges=Dict((1,a)=>[edge(2),edge(3),edge(4)],(3,c)=>[edge(2)],(4,c)=>[edge(2)])
    census=Dict{Tuple{Int,T.ConcreteAction},NamedTuple}(k=>(;receipts=()) for k in keys(edges))
    versions=Dict{String,String}()
    roots=T.projected_roots!(states,enabled,effects,edges,census,versions)
    labels=Dict(i=>Set([T.semantic_hash(T.observable_successor(s.frame,s.actions))]) for (i,s) in pairs(states))
    model=T.PlanningModel(Set(eachindex(states)),enabled,effects,labels,versions)
    goals=Set([2])
    p=T.GoalProjection(model,states,edges,roots,census,goals,NamedTuple[],3,0)
    inputs=T.projection_inputs(p;effect_route=true)
    @test all(e->isempty(e.control_proofs) && isnothing(e.receipt_successor),
        (e for row in inputs.bindings for e in row.edges))
    @test all(e->!hasproperty(e,:control_proofs),
        (e for row in T.projection_inputs(p).bindings for e in row.edges))
    compare()=T.root_action_consequences(model,roots,goals,[a];before_ref="x",goal_ref="g",
        max_work=p.work+2,projected_inputs=inputs)
    choice=compare()
    root=choice.results[a]
    @test root.guaranteed==2 && length(root.branches)==2
    @test isnothing(T.effect_route_denial(root,goals,3))
    @test T.effect_route_denial(root,goals,2)=="insufficient_budget"
    @test T.effect_route_denial(root,Set{Int}(),3)=="missing_demonstration"
    policy=choice.policies[a]
    cursor=T.GoalCursor(p,policy,"a",minimum(roots),T.index_observed_policy(p,policy,"a"),String[])
    @test T.effect_route_branch(cursor,only(labels[2])).status=="achieved"
    child=T.effect_route_branch(cursor,only(labels[3]))
    @test child.status=="ready" && child.policy.action==c && child.policy.belief==Set([3,4])
    @test isnothing(T.effect_route_branch(cursor,only(labels[1])).policy)
    trace=T.projected_trace(cursor;goal_action=Dict("id"=>2))
    @test count(s->s["rank"]==2 && s["successor"].prepares,trace)==1
    @test all(s->s["successor"].next_action["id"]==(s["after"]==2 ? 2 : 3),trace)

    # Persist the graph, shared references and the unexecuted route through
    # the ordinary data codec. The graph has no historical receipt sources.
    goal=(;definition="g",condition=(;consumer=Dict("id"=>2)),reads=String[])
    alternatives=[(;choice=(;e.expected),contract=(;e.rule,states[e.target].frame,
        coverage=(;next_actions=states[e.target].actions,reads=String[]))) for e in edges[(1,a)]]
    live=T.live_projection_binding((;alternatives,census=(;refuted=())))
    offer=T.effect_route_offer(goal,(;action=T.concrete_action(a)),cursor,"a",String[],choice.domain.projection,live)
    @test_throws ErrorException T.effect_route_offer(goal,nothing,cursor,"a",String[],choice.domain.projection,nothing)
    @test length(offer.capability.live.outcomes)==3
    @test length(unique(r.frame for r in offer.capability.live.outcomes))==2
    @test offer.cursor===nothing && offer.note["status"]=="experimental"
    ticket=(;offer.effect_cursor,policy_note=offer.note,offer.capability,proof=choice.proof)
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(ticket))))
    @test restored.capability.route.proof==T.semantic_hash(restored.proof)
    @test restored.capability.live==live
    @test restored.policy_note["effect_route"].steps===restored.capability.route.steps
    @test T.effect_preparation_reads(restored.capability)==restored.policy_note["event_reads"]==String[]
    @test T.projected_trace(restored.effect_cursor;goal_action=goal.condition.consumer)==trace
    @test T.effect_route_branch(restored.effect_cursor,only(labels[3])).policy.belief==Set([3,4])

    effects[(4,c)]=scope(2;closed=false)
    @test T.effect_route_denial(compare().results[a],goals,4)=="no_common_route"
    effects[(minimum(roots),a)]=scope(2;closed=false)
    @test T.effect_route_denial(compare().results[a],goals,4)=="incomplete_root"
end

@testset "准备续步保留完整坐标并按同一排名去重" begin
    T=TddESCat
    ordered(command)=(action=command,rank=command["x"])
    a,b,c=(T.concrete_action(k) for k in ((6,8,17),(6,2,17),(6,8,18)))
    decision=(ranked=[ordered(a)],evaluate_action=ordered)
    @test T.bind_effect_command!(decision,b)==ordered(b)
    @test T.bind_effect_command!(decision,c)==ordered(c)
    @test T.bind_effect_command!(decision,copy(a))==ordered(a)
    @test [item.action for item in decision.ranked]==[b,a,c]
end

@testset "成对重绑定须逐端口读写，允许无关输出使编号变化" begin
    T=TddESCat
    # A finite composition of labelled maps, with no environment receipts.
    edge(a,b)=(;family=:translation,before=[a],after=[b],values=[b-a])
    written=[edge(1,3),edge(2,4)]
    used=[edge(4,6),edge(3,5)]
    output(i)=(;writer=1,output_port=i,producer=2,relation=i)
    inputs=[(;output(i)...,writer_event=1,kind=:role_support,usage=:observed_input,input_port=3-i) for i in 1:2]
    graph=(;writer=1,writer_event=1,candidates=output.(1:2))
    ports=T.rebound_preparation_ports(graph,written,used,inputs)
    @test ports==[(;output_port=1,input_port=2),(;output_port=2,input_port=1)]
    @test isnothing(T.rebound_preparation_ports(graph,written,used,inputs[1:1]))
    @test isnothing(T.rebound_preparation_ports(graph,written,used,[inputs...,first(inputs)]))
    @test isnothing(T.rebound_preparation_ports(graph,written,reverse(used),inputs))
    @test isnothing(T.rebound_preparation_ports(graph,written,used,
        [inputs[1],merge(inputs[2],(;usage=:task_read))]))
    @test isnothing(T.rebound_preparation_ports(graph,written,used,
        [merge(inputs[1],(;writer_event=2)),inputs[2]]))
    actual=[edge(10,11),reverse(written)...]
    remap(edges,linked=(_,_) -> true)=T.rebound_matched_ports(written,edges,[1,2],linked)
    @test remap(actual)==[3,2]
    @test remap(actual,(i,j)->i+j==4)==[3,2]
    @test remap(actual,(i,j)->i==1)==[3,0]
    @test remap([actual...,written[1]])==[0,2]
    @test remap([actual[2],edge(1,4)])==[0,1]
    @test remap([merge(written[1],(;values=[1]))])==[0,0]
    c=(;producer=Dict("id"=>1),consumer=Dict("id"=>2),ports)
    key=T.rebound_preparation_key(1,c,written,used)
    @test key==T.rebound_preparation_key(1,merge(c,(;ports=reverse(ports))),written,used)
    @test key!=T.rebound_preparation_key(1,c,written,[used[1],edge(3,6)])
    @test key!=T.rebound_preparation_key(2,c,written,used)
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition((;graph,c,inputs,key)))))
    @test restored.key==key && restored.c==c
    @test T.rebound_preparation_ports(restored.graph,written,used,restored.inputs)==ports
end
