using Test,TddESCat

@testset "可逆条表与逐像素位移共同授权，重遇只给首个未消费的原用途" begin
    T=TddESCat
    action(i)=Dict("id"=>i)
    model=T.SpatialLearning()
    role=model.role=T.ColorCell[(0,0,0x01),(0,1,0x02)]
    model.role_reads=["r1","r2"]
    visual=T.VisualControl()
    meter=T.MeterBinding(T.MeterFace(T.Window(1,5,12,1),0x03,0x00,"r1"),0x04,true,"r2")
    slot=visual.meters[T.meter_identity(meter)]=T.VisualMeterUse(meter)
    function scene(x,id,value;menu=[1,2],session="s",level=0)
        frame=zeros(UInt8,8,16)
        frame[2:3,x+1]=[0x01,0x02]
        frame[6,2:13].=0x03
        @test T.render_meter!(frame,meter,value)
        T.PublicObservation("g",session,[frame],"NOT_FINISHED",level,2,action(id),menu,false)
    end
    positions=[0,0,2,4,2,4,2,4]
    inputs=[0,1,2,2,1,2,1,2]
    samples=Dict("r$i"=>scene(x,inputs[i],13-i) for (i,x) in enumerate(positions))
    rows=Dict("r$i"=>Dict{String,Any}("event_id"=>"r$i","before_ref"=>"r$(i-1)","sequence"=>i,
        "action"=>action(inputs[i]),"completion"=>"confirmed","response_blob"=>"blob$i") for i in eachindex(inputs))
    for i in 3:4
        move=T.ObservedMove((positions[i],1),(positions[i],1),"r$i",1,1,true)
        model.trials[((positions[i-1],1),2)]=[move]
        push!(slot.dynamics.local_rows,T.MeterTransition(2,(0x00,0x00),false,true,14-i,13-i,"r$i"))
    end
    function prefix(use,n=5;data=samples)
        frozen=merge(use,(before_ref="r$n",cutoff=n,replication_basis=["r$i" for i in 1:n]))
        T.replicated_spatial_transition(frozen,r->rows[r],r->data[r["event_id"]])
    end
    index=T.DependencyIndex()
    proposal=(id=2,role=(2,1),destination=(4,1),reads=["r3","r4"],expected=nothing)
    ordinary=T.spatial_control_use(index,model,proposal,nothing,samples["r5"])
    qualify(p=prefix)=T.metered_spatial_use(index,model,visual,samples["r5"],ordinary,p)
    use=qualify()
    @test use.scope!=ordinary.scope && use.metered_proof.witnesses==["r3","r4"]
    @test qualify(u->nothing)==ordinary
    @test isnothing(T.spatial_recheck_key(use.definition))
    @test T.control_input_context(use.definition,samples["r7"])==use.definition.context
    @test T.control_use_context(samples["r7"])!=ordinary.definition.context
    for other in (scene(2,1,1),scene(2,1,0),scene(2,1,4;menu=[1]),scene(2,2,4),
            scene(2,1,5;level=1),scene(2,1,6;session="t"),scene(3,1,4))
        @test T.control_input_context(use.definition,other)!=use.definition.context
    end
    for (i,j,k,ink) in ((3,1,14,0x06),(4,6,4,0x03),(1,6,2,0x04),(2,6,2,0x03))
        other=deepcopy(samples)
        last(other["r$i"].frames)[j,k]=ink
        @test isnothing(prefix(use;data=other))
    end
    broken=deepcopy(samples); push!(broken["r3"].frames,copy(last(broken["r3"].frames)))
    @test isnothing(prefix(use;data=broken))
    push!(slot.dynamics.local_rows,T.MeterTransition(2,(0x00,0x00),false,true,7,5,"bad"))
    @test qualify()==ordinary
    pop!(slot.dynamics.local_rows)
    groups=Dict("r$i"=>"g$i" for i in 2:8)
    function ticket(u,n,q)
        merge(Base.structdiff(u,(metered_proof=nothing,)),(;before_ref="r$n",question=q,
            cutoff=n,ports=NamedTuple[],participation=:dispatch,replication_basis=["r$i" for i in 1:n],replication=prefix(u,n)))
    end
    function pay(idx,frozen,after;g=groups)
        n=frozen.cutoff
        T.settle_control_uses!(idx,[frozen],samples["r$n"],after,rows["r$(n+1)"],n,g)[frozen.question]
    end
    initial=ticket(use,5,"first")
    @test isnothing(pay(deepcopy(index),initial,samples["r6"];g=merge(groups,Dict("r6"=>"g3"))).admitted)
    @test isnothing(pay(deepcopy(index),merge(initial,(replication=nothing,)),samples["r6"]).admitted)
    accepted=pay(index,initial,samples["r6"])
    grant=accepted.admitted
    @test !isnothing(grant) && only(accepted.proof_paths).mode==:replication
    @test pay(index,initial,samples["r6"])==accepted
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(index))))
    function reoffer(idx=restored,obs=samples["r7"];read=u->prefix(u,7))
        T.spatial_control_services(idx,model,visual,obs,7,(id=1,),(args...)->nothing;prefix=read)
    end
    replay=only(reoffer())
    @test replay.use.grant==grant && replay.use.scope==use.scope
    @test isempty(reoffer(;read=u->nothing))
    excluded=NamedTuple[]
    gate(sequence)=u->T.eligible_metered_prefix!(excluded,u,sequence,prefix(u,7),restored)
    @test only(reoffer(;read=gate(5)))==replay && isempty(excluded)
    @test isempty(reoffer(;read=gate(6))) && only(excluded).grant==grant
    @test isempty(reoffer(;read=gate(6))) && length(excluded)==1
    @test only(reoffer())==replay && T.active_control_grant(restored,use.scope)==grant
    other=deepcopy(samples["r7"]);last(other.frames)[8,12]=0x06
    @test isempty(reoffer(restored,other))
    state=(;goal_pending=nothing,contact_pending=nothing,continuation=nothing,program_cursor=nothing,
        pending_policy=nothing,relation_policy_cursor=nothing,confirmations=(pending=nothing,),exploration_frontier=nothing,
        relations=(preparing=nothing,restart=nothing,transitions=(dependencies=T.DependencyIndex(),)),
        visual=nothing,service=T.ServiceRound(),knowledge=(dependencies=restored,projections=(abstraction_trials=Dict(),)))
    @test T.interleaving_blocked(state,"r7",samples["r7"],1)
    @test !T.interleaving_blocked(state,"r7",other,1)
    revoked=deepcopy(restored)
    T.revalidate_consumers!(revoked;withdrawn=["r3"])
    @test isempty(reoffer(revoked))
    service=T.ServiceRound()
    pending=(previous=(event="r7",),next=(prepares=true,action=action(1),before=(2,1),landing=(0,1)))
    explore=(;id=1,reason="experiment_on_unknown_visual_effect",role=(2,1),destination=(0,1),
        frontier=(0,1),visual_continuation=pending)
    function compare(extra)
        T.task_arbitration((action=action(1),reason="coverage"),explore,nothing,nothing,nothing;
            program=false,continuing_contact=false,conditional=false,object_probes=false,service,
            control_index=restored,control_routing=true,spatial_services=extra,qualify_control_uses=true,
            control_collection=true,protect_opportunities=true,joint_service=true,compatible_service_votes=true,
            action_comparison=true,science_scope=(before_ref="r7",cutoff=7,context="c"))
    end
    without=compare([])
    push!(service.remaining,without.choice.question)
    round=compare([replay])
    @test without.choice.action==action(1)
    @test round.choice.action==action(2) && round.choice.control && round.choice.control_use.mode==:adopt
    @test round.choice.question in round.branch_continuations
    @test round.choice.metered_offer.proof==replay.use.metered_proof
    @test !hasproperty(round.control_use,:metered_proof)
    @test Set(round.control_rank_reads)==Set(["r$i" for i in 1:7])
    paid=ticket(replay.use,7,round.choice.question)
    accurate=pay(deepcopy(restored),paid,samples["r8"])
    @test accurate.status==:supported && accurate.source_outside && accurate.grant==grant
    @test accurate.result.meter_motion==(input=6,expected=5,observed=5,complete=true)
    records=NamedTuple[]
    q=round.choice.question
    part=(;question=q,paid.scope,accurate.event,accurate.group,participation=:dispatch,binding=:supported,
        joint=:not_required,request=nothing)
    service_read=Dict(q=>(roles=[(purpose="control",outcome=:immediate_target_supported)],))
    T.scoped_control_services!(records,[(question=q,control_use=paid)],Dict(q=>accurate),[part],
        service_read,rows["r8"],"root",nothing)
    @test only(records).fact.outcome==:supported
    @test only(T.publish_scoped_facts!((dependencies=restored,),records)).judgment.status==:supported
    @test compare([replay]).choice.action==without.choice.action
    transient=deepcopy(samples["r8"]);pushfirst!(transient.frames,last(samples["r7"].frames))
    @test pay(deepcopy(restored),paid,transient).status==:unread
    for changed in (scene(4,2,4),scene(4,2,6),scene(4,2,5;menu=[2]),deepcopy(other))
        graph=deepcopy(restored)
        T.track_reads!(graph,"dependent",[use.scope])
        if changed.action["id"]==1
            changed=deepcopy(samples["r8"])
            last(changed.frames)[8,12]=0x06
        end
        result=pay(graph,paid,changed)
        @test result.status==:refuted && !isnothing(result.withdrawal)
        @test isnothing(T.active_control_grant(graph,use.scope)) && "dependent" in graph.invalid
        @test isempty(reoffer(graph))
    end
    if haskey(ENV,"TDDE_METERED_MOTION")
        raw=Dict(ref=>Dict("frame"=>[[collect(row) for row in eachrow(f)] for f in obs.frames],
            "state"=>obs.state,"levels_completed"=>obs.levels_completed,"available_actions"=>obs.available_actions,
            "game_id"=>obs.game_id,"guid"=>obs.guid,"action_input"=>obs.action,"full_reset"=>false)
            for (ref,obs) in samples)
        write(ENV["TDDE_METERED_MOTION"],T.JSON.json((;rows,raw,paid,accurate,choice=round.choice,excluded)))
    end
end
