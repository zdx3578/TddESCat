using Test, TddESCat

@testset "接触准备只在真实命令边界读维持条件和结清凭据" begin
    T=TddESCat
    spatial=T.SpatialLearning()
    spatial.role=[(0,0,0x0c),(1,1,0x0c)]
    spatial.role_reads=["pose","move"]
    spatial.offsets[2]=Dict((6,0)=>["move"])
    spatial.offsets[4]=Dict((0,3)=>["vertical"])
    spatial.floors[0x00]=1
    visual=T.VisualControl()
    frame=zeros(UInt8,12,18)
    frame[3,3]=frame[4,4]=0x0c
    for (x,y) in ((8,2),(9,2),(8,3),(13,7),(14,7),(13,8))
        frame[y+1,x+1]=0x02
    end
    frame[1,7:12].=0x06; frame[6,7:12].=0x06
    frame[1:6,7].=0x06; frame[1:6,12].=0x06
    T.bind_visual_fields!(visual,spatial,frame,(2,2),"read")
    @test only(keys(visual.targets))==(8,2)
    field=visual.field
    site=visual.targets[(8,2)]
    value=T.visual_value(frame,field)
    facts=T.contact_facts(visual,5)
    for (action,outcome) in ((2,:progress),(3,:entered))
        push!(visual.contact_samples,T.ContactSample(0,(8,2),value,site,field,(2,2),action,outcome,
            "prior$action","observed$action",copy(spatial.role),"move",facts,"NOT_FINISHED"))
        push!(visual.goal_samples,T.GoalSample(last(visual.contact_samples),true,outcome==:progress,false,1))
    end
    obs=(frames=[frame],action=Dict("id"=>5),available_actions=[2,3],levels_completed=0)
    domain=T.contact_goal_domain(visual,spatial,obs)
    @test !isnothing(domain.progress.model)
    learned=T.learned_advancement(visual,5,"source")
    @test domain.progress.model==learned.model
    goal=only(T.public_preparations(T.RelationAgenda(),obs,learned,domain))
    scope=T.contact_boundary_scope(goal)
    @test scope.phase=="command_boundary" && scope.motion.delta==(6,0)
    row(f=frame,a=[2,3],h=[5])=T.contact_boundary_row(goal,scope,T.ProjectedState(f,a,h),"source")
    result=row()
    @test result.maintain===true && result.settled===true
    @test "move" in result.reads && result.plan.progress.judgment==:progress
    @test row(frame,[3]).settled===false
    @test isnothing(row(frame,[2,3],Int[]).settled)
    changed=copy(frame); changed[4,10]=0x02
    @test row(changed).maintain===false && row(changed).settled===false
    obscured=copy(frame); obscured[3:4,9:10].=0x00
    @test isnothing(row(obscured).maintain)
    hidden=copy(frame); hidden[8:9,14:15].=0x00
    @test row(hidden).maintain===true && isnothing(row(hidden).settled)
    ambiguous=copy(frame); ambiguous[6,2]=ambiguous[7,3]=0x0c
    @test isnothing(row(ambiguous).maintain)
    two=merge(scope,(role=[(0,0,0x0c),(1,0,0x0d)],orientations=[[(0,0,0x0d),(1,0,0x0c)]]))
    base=copy(frame); base[4,4]=0x00; base[3,4]=0x0d
    @test isnothing(T.contact_boundary_maintain(two,base))
    two=merge(two,(role_reads=["pose","move","turn"],))
    @test T.contact_boundary_maintain(two,base)===true
    duplicate=copy(base); duplicate[8,2]=0x0d; duplicate[8,3]=0x0c
    @test isnothing(T.contact_boundary_maintain(two,duplicate))
    turned=copy(base); turned[3,3]=0x0d; turned[3,4]=0x0c
    @test T.contact_boundary_maintain(two,turned)===true
    @test isnothing(T.contact_boundary_row(goal,two,T.ProjectedState(turned,[2,3],[5]),"source").settled)
    lost=merge(scope,(motion=merge(scope.motion,(orientation=nothing,)),))
    @test isnothing(T.contact_boundary_row(goal,lost,T.ProjectedState(frame,[2,3],[5]),"source").settled)
    early=copy(frame); early[3,3]=early[4,4]=0x00; early[3,9]=early[4,10]=0x0c
    @test row(early).maintain===false
    shifted=copy(frame); shifted[3,3]=shifted[4,4]=0x00; shifted[3,2]=shifted[4,3]=0x0c
    @test row(shifted).maintain===true && row(shifted).settled===false
    decision=(recursive_discovery_version=6,contact_boundary_version=1,family_before="source",ranked=NamedTuple[])
    project(f;version=6)=T.project_goal_model(T.OnlineKnowledge(),merge(obs,(frames=[f],)),[5],goal,1,0;
        require_goal_action=true,root_decision=merge(decision,(recursive_discovery_version=version,)),prefix_depth=0)
    p=project(frame)
    @test p.goals==Set([1]) && isempty(T.projection_frontier(p))
    @test p.obligations.rows==[result]
    @test T.projection_frontier(project(obscured))==[1]
    @test T.projection_frontier(project(hidden))==[1]
    @test T.projection_frontier(project(changed))==[1]
    @test isnothing(project(frame;version=3).obligations)
    pending=(;preparation=goal,cursor=nothing,contact_boundary=T.semantic_hash(T.parse_json(T.JSON.json(scope))))
    @test T.current_contact_boundary(pending,[goal],obs,[5],"source")===goal
    @test isnothing(T.current_contact_boundary(pending,[goal],merge(obs,(frames=[shifted],)),[5],"source"))
    @test isnothing(T.current_contact_boundary(pending,[goal],merge(obs,(frames=[changed],)),[5],"source"))
    @test isnothing(T.current_contact_boundary(pending,[],obs,[5],"source"))
    @test isnothing(T.current_contact_boundary(merge(pending,(contact_boundary="obsolete",)),[goal],obs,[5],"source"))
    inputs=T.contact_boundary_inputs(p)
    @test length(inputs["pixels"])==1 && inputs["scope"]["phase"]=="command_boundary"
    audit=merge(decision,(family_searches=String[],family_proofs=Dict{String,NamedTuple}(),discovery_obligations=NamedTuple[]))
    found=T.search_observed_goal(T.OnlineKnowledge(),obs,[5],goal,1,0,"consumer";
        require_goal_action=true,root_decision=audit,prefix_depth=1)
    @test found.status=="achieved" && found.family.rank==0
    @test only(audit.family_searches)==found.family_task
    record=only(audit.discovery_obligations)
    proof=audit.family_proofs[record.projection]
    @test record.family.contact_boundary==pending.contact_boundary
    @test proof.projected_inputs.contact_boundary==inputs
    wire=T.parse_json(T.JSON.json(T.pack_cognition(p)))
    @test T.contact_boundary_inputs(T.unpack_cognition(wire))==inputs
    legacy=T.parse_json(T.JSON.json(T.pack_cognition(project(frame;version=3))))
    fields=legacy["nodes"][legacy["root"][2]][3]
    pop!(fields)
    @test isnothing(T.unpack_cognition(legacy).obligations)
    pop!(fields)
    @test_throws ErrorException T.unpack_cognition(legacy)
end

@testset "共同策略的旧树及替代分支均须维持、结清" begin
    T=TddESCat
    a,b=[(i,-1,-1) for i in 1:2]
    edge(target)=T.SuccessorScope(Set([target]),T.proven,true,Set(["r"]))
    enabled=Dict(1=>Set([a,b]),2=>Set([a]),3=>Set([b]),4=>Set([a]))
    effects=Dict((1,a)=>edge(2),(2,a)=>edge(5),(1,b)=>edge(3),(3,b)=>edge(4),(4,a)=>edge(5))
    labels=Dict(i=>Set([string(i)]) for i in 1:5)
    model=T.PlanningModel(Set(1:5),enabled,effects,labels,Dict("r"=>"v"))
    roots,goal=Set([1]),Set([5])
    old=T.solve_policy(model,roots,goal;abstract=false)
    @test old.policy.action==a
    obligations=(;scope=(phase="command_boundary",),
        rows=NamedTuple[(;maintain=s!=2,settled=s==5) for s in 1:5])
    solve(n)=T.joint_goal_policy(model,roots,goal,old;deadline=n,obligations)
    selected=solve(3)
    @test !selected.family.prior_valid && selected.family.reason==:invalid_incumbent
    @test selected.policy.action==b && selected.rank==3
    @test isnothing(solve(2).policy)
    obligations.rows[5]=(;maintain=true,settled=false)
    @test isnothing(solve(3).policy) && solve(3).family.status==:no_policy_in_scope
    obligations.rows[5]=(;maintain=true,settled=nothing)
    @test isnothing(solve(3).policy) && solve(3).family.status==:incomplete
    obligations.rows[5]=(;maintain=true,settled=true)
    obligations.rows[3]=(;maintain=nothing,settled=nothing)
    @test isnothing(solve(3).policy) && solve(3).family.status==:incomplete
end
