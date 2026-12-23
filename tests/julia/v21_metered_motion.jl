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
        "action"=>action(inputs[i]),"completion"=>"confirmed","response_blob"=>"blob$i","command_ref"=>T.command_id(i)) for i in eachindex(inputs))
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
    # The paid approach r4 -> r5 is a mechanical inverse of the motion
    # independently measured at r3 and r4. No future row is in the model.
    study=deepcopy(model)
    study.role_reads=["r2","r3"]
    study.offsets[2]=Dict((2,0)=>["r3","r4"])
    for i in 3:5
        study.motion_contexts["r$i"]=T.MotionContext("r$(i-1)",last(samples["r$(i-1)"].frames),inputs[i-1])
    end
    study.trials[((4,1),1)]=[T.ObservedMove((2,1),(2,1),"r5",1,1,true)]
    graph=T.DependencyIndex()
    function extra(n;idx=graph,budget=3,data=samples,enable=true,reader=nothing,seen=nothing)
        calls=Tuple[]
        paid_read=(ref,seed)->begin
            push!(calls,(ref,seed))
            @test rows[ref]["before_ref"]==seed && rows[ref]["sequence"]<=n
            (data[seed],data[ref])
        end
        read=isnothing(reader) ? (u->prefix(u,n;data)) : reader
        T.spatial_control_services(idx,study,visual,data["r$n"],n,seen,paid_read;prefix=read,
            before_ref=enable ? "r$n" : nothing,remaining=budget)
    end
    phase(row)=get(get(row.origin,:motion_experiment,(;)),:phase,nothing)
    initial_offer=only(extra(5))
    @test phase(initial_offer)==:validate_return && isnothing(initial_offer.use.grant)
    @test initial_offer.use.training==["r$i" for i in 1:5]
    @test phase(only(extra(5;budget=2)))===nothing
    @test phase(only(extra(5;enable=false)))===nothing
    @test phase(only(extra(5;reader=_ -> nothing)))===nothing
    stale=deepcopy(graph)
    push!(stale.invalid,"r4")
    @test all(o->isnothing(phase(o)),extra(5;idx=stale))
    altered=deepcopy(samples)
    last(altered["r4"].frames)[8,11]=0x05
    @test phase(only(extra(5;data=altered)))===nothing
    function decide(n,rows;idx=graph,priority=false,cut=nothing)
        id=n==6 ? 2 : 1
        site=(positions[n],1)
        next=site .+ (id==2 ? 2 : -2,0)
        approach=(previous=(event="r$n",),next=(prepares=true,action=action(id),before=site,landing=next))
        alternative=(;id,reason="experiment_on_unknown_visual_effect",role=site,destination=next,frontier=next,
            visual_continuation=approach)
        return T.task_arbitration((action=action(id),reason="coverage"),alternative,nothing,nothing,nothing;
            program=false,continuing_contact=false,conditional=false,object_probes=false,service=T.ServiceRound(),
            control_index=idx,control_routing=true,spatial_services=rows,qualify_control_uses=true,
            motion_priority=priority,withhold_priority=cut,
            control_collection=true,protect_opportunities=true,joint_service=true,compatible_service_votes=true,
            action_comparison=true,remaining_actions=8-n,science_scope=(before_ref="r$n",cutoff=n,context="c"))
    end
    function issue(n,round)
        f=T.freeze_control_uses(round.control_offers,(action=round.choice.action,),"r$n",n,nothing)
        @test isempty(f.gaps) && length(f.uses)==1
        use=only(values(f.uses))
        @test use.participation==:dispatch && use.question==round.choice.question
        return merge(use,(replication_basis=["r$i" for i in 1:n],replication=prefix(use,n)))
    end
    outbound=decide(5,[initial_offer])
    @test outbound.choice.action==action(2) && !outbound.choice.control
    @test T.motion_phase(outbound.choice)==:validate_return
    first_paid=issue(5,outbound)
    shadow=deepcopy(graph)
    shadowed=pay(shadow,merge(first_paid,(participation=:shared,)),samples["r6"])
    @test !isnothing(shadowed.admitted) && isempty(filter(o->!isnothing(phase(o)),extra(6;idx=shadow)))
    admitted=pay(graph,first_paid,samples["r6"])
    @test !isnothing(admitted.admitted)
    function settle_pair(idx,ticket,response,k;data=samples,observations=groups,dispatch=idx,members=nothing,alternatives=false,repaint=false,withdrawal=nothing)
        knowledge=(dependencies=idx,)
        question=ticket.question
        event=rows["r$k"]
        contract=(;question,source=:spatial,action=ticket.definition.action,before_ref=ticket.before_ref,
            control_use=ticket,queries=String[])
        uses=T.freeze_scoped_uses((),[contract],(),())
        block=Dict{String,Any}("scoped_uses"=>uses,"scoped_use_version"=>4,"motion_experiment_version"=>2,
            "adopted_proofs"=>[],"action"=>event["action"],"before_ref"=>event["before_ref"],
            "question_contracts"=>[contract],"task_arbitration"=>(choice=(;question),),"effect_declarations"=>[],
            "command_id"=>event["command_ref"])
        hasproperty(ticket,:application) && (block["motion_application_version"]=repaint ? 3 : alternatives ? 2 : 1)
        alternatives && (block["motion_priority_version"]=1)
        obs=isnothing(members) ? nothing : data[ticket.before_ref]
        if !isnothing(members)
            block["unclaimed_version"]=8
            block["member_forecast"]=members
        end
        T.check_scoped_permission(dispatch,block;obs)
        choice=(;action=event["action"],source=:spatial,question,control=!isnothing(ticket.grant))
        sealed=T.receipt_dispatch_inputs(block,"digest",event["before_ref"],nothing,choice)
        @test !haskey(sealed.decision_record,"question_contracts")
        compact=(;sealed.decision_record,arbitration=(;served=[question],contracts=[contract]))
        check(t)=T.check_dispatch_permissions(dispatch,t,event["action"],event["before_ref"];obs)
        @test isnothing(check(compact))
        original=T.parse_json(T.JSON.json(block))
        @test isnothing(T.check_motion_ticket(original,compact))
        if hasproperty(ticket,:return_receipt)
            @test_throws ErrorException T.check_scoped_permission(idx,compact.decision_record)
            @test_throws ErrorException check(merge(compact,(arbitration=(;served=[question],contracts=[]),)))
            altered=merge(ticket,(return_receipt=merge(ticket.return_receipt,(resolution="elsewhere",)),))
            for use in (altered,merge(ticket,(scope="another",)),merge(ticket,(grant=nothing,)))
                fake=merge(contract,(control_use=use,))
                wrong=merge(compact,(arbitration=(;served=[question],contracts=[fake]),))
                @test_throws ErrorException check(wrong)
                @test_throws ErrorException T.check_motion_ticket(original,wrong)
            end
        end
        questions=(event=response.event,questions=[(;question,response.event,queries=String[],status=:resolved,reason=:read)])
        part=(;question,response.event,response.scope,response.group,participation=:dispatch,binding=:located,
            joint=:not_required,request=nothing,continuation_status=:not_requested)
        result=T.settle_scoped_uses!(knowledge,block,[contract],(),(),event,observations,questions,Dict(question=>response),
            [part];withdrawal,before=data[ticket.before_ref],after=data[response.event])
        check=(;question_settlement=questions,control_components=[part],scoped_settlement=result,control_qualifications=[response])
        return (;result,decision=block,check)
    end
    @test all(o->isnothing(phase(o)),extra(6))
    waiting=settle_pair(graph,first_paid,admitted,6)
    req=waiting.result.motion_request
    @test only(waiting.result.facts).outcome==:awaiting_successor
    @test T.current_scoped_claim(graph,req.scope).status==:unresolved
    @test settle_pair(graph,first_paid,admitted,6)==waiting
    reset_event=merge(rows["r7"],Dict("event_id"=>"reset","action"=>action(0)))
    reset_graph=deepcopy(graph)
    interrupted=T.interrupt_motion!((dependencies=reset_graph,),reset_event)
    @test interrupted.fact.outcome==:interrupted
    @test T.interrupt_motion!((dependencies=reset_graph,),reset_event)==interrupted
    @test isnothing(T.motion_return_read(reset_graph,admitted.admitted))
    @test isempty(filter(o->!isnothing(phase(o)),extra(6;idx=reset_graph)))
    resumed=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(graph))))
    next_offers=extra(6;idx=resumed)
    inverse=only(o for o in next_offers if phase(o)==:restore_input)
    @test inverse.origin.id==1 && isnothing(inverse.use.grant) && inverse.witness=="r5"
    @test all(o->isnothing(phase(o)),extra(6;budget=1))
    stopped=deepcopy(resumed)
    T.revalidate_consumers!(stopped;withdrawn=[admitted.admitted.id])
    @test all(o->isnothing(phase(o)),extra(6;idx=stopped))
    altered=deepcopy(samples)
    push!(altered["r6"].frames,copy(last(samples["r6"].frames)))
    @test all(o->isnothing(phase(o)),extra(6;data=altered))
    back=decide(6,next_offers;idx=resumed)
    @test back.choice.action==action(1) && T.motion_phase(back.choice)==:restore_input
    return_paid=issue(6,back)
    returned=pay(resumed,return_paid,samples["r7"])
    @test returned.status==:supported && returned.scope!=admitted.scope
    @test !any(o->!isnothing(o.use.grant),extra(7;idx=resumed))
    changed=deepcopy(samples)
    last(changed["r7"].frames)[8,11]=0x06
    changed_graph=deepcopy(resumed)
    negative=settle_pair(changed_graph,return_paid,returned,7;data=changed)
    @test negative.result.motion_payment.outcome==:refuted
    @test isnothing(T.motion_return_read(changed_graph,admitted.admitted))
    dependent=settle_pair(deepcopy(resumed),return_paid,returned,7;observations=merge(groups,Dict("r7"=>"g6")))
    @test dependent.result.motion_payment.outcome==:dependent
    for (id,status) in ((1,:suspended),(2,:switched))
        e=merge(rows["r7"],Dict("action"=>action(id)))
        work=NamedTuple[]
        verdict=T.scoped_motion!(work,resumed,e,T.scoped_event_root(e),groups,(),Dict(),(),samples["r6"],samples["r7"])
        @test verdict.motion_payment.outcome==status
    end
    closure=settle_pair(resumed,return_paid,returned,7)
    @test closure.result.motion_payment.outcome==:supported
    @test only(closure.result.facts).resolves==req.id
    @test settle_pair(resumed,return_paid,returned,7)==closure
    @test_throws ErrorException settle_pair(resumed,return_paid,returned,7;data=changed)
    @test T.current_scoped_claim(resumed,req.scope).status==:supported
    @test T.reduce_scoped_facts([closure.result.facts;waiting.result.facts])==T.current_scoped_claim(resumed,req.scope)
    restored_offers=extra(7;idx=resumed)
    revisit=decide(7,restored_offers;idx=resumed)
    @test revisit.choice.control && revisit.choice.action==action(2)
    @test revisit.choice.control_use.grant==admitted.admitted.id
    masked=NamedTuple[]
    rejected=extra(7;idx=resumed,reader=u->T.eligible_metered_prefix!(masked,u,6,prefix(u,7),resumed))
    @test length(masked)==1 && decide(7,rejected;idx=resumed).choice.action==action(1)
    issued=issue(7,revisit)
    applying=deepcopy(resumed)
    function apply_motion(index=applying;origins=groups)
        T.freeze_motion_application(issued,index,origins,ref->rows[ref],r->samples[r["event_id"]])
    end
    application=apply_motion()
    using_pair=merge(issued,(;application))
    @test application.separate
    @test application.preferred=="same_site"
    @test first(application.rows).sources==["r5","r6"]
    @test last(application.rows).sources==["r2","r3"]
    @test !apply_motion(;origins=merge(groups,Dict("r2"=>"g5"))).separate
    @test_throws ErrorException T.check_motion_application(applying,issued,true)
    @test_throws ErrorException T.check_motion_application(applying,using_pair,false)
    @test_throws ErrorException T.check_motion_application(applying,merge(using_pair,(participation=:shared,)),true)
    @test_throws ErrorException T.check_motion_application(applying,merge(using_pair,
        (application=merge(application,(preferred="displacement",)),)),true)
    # A conditional member forecast can compute the strip without repainting
    # it. This synthetic training history uses a different domain of event ids.
    function train_motion_members(;shared=false)
        ix=deepcopy(resumed)
        s=[scene(0,1,10),scene(2,2,9),scene(4,2,8),scene(4,2,8),
            scene(0,1,8),scene(2,2,7),samples["r7"]]
        last(s[3].frames)[1,1]=0x01
        g=merge(groups,Dict("m$i"=>"a$i" for i in 1:6))
        shared && (g["m2"]="g5")
        for i in 2:7
            ref=i==7 ? "r7" : "m$i"
            before="m$(i-1)"
            cmd=s[i].action
            e=Dict{String,Any}("event_id"=>ref,"before_ref"=>before,"sequence"=>i,
                "action"=>cmd,"completion"=>"confirmed","response_blob"=>"member$i")
            f=T.member_forecast(ix,(),s[i-1],before,cmd;revise=true,reuse=true)
            result=T.settle_members!(ix,s[i-1],s[i],e,g,f;revise=true,reuse=true)
            i==6 && @test hasproperty(result,:methods)
        end
        return ix,g
    end
    member_index,m_groups=train_motion_members()
    current=samples["r7"]
    mf=T.member_forecast(member_index,(),current,"r7",action(2);revise=true,reuse=true)
    advanced=T.freeze_motion_application(issued,member_index,m_groups,
        ref->rows[ref],r->samples[r["event_id"]];members=mf)
    @test advanced.preferred=="displacement"
    @test first(advanced.rows)==first(application.rows)
    second=last(advanced.rows)
    @test second.prediction==last(application.rows).prediction
    @test second.member.changes==T.meter_pixels(meter,6,5)
    @test second.member.translated==5 && second.member.repainted==12
    @test second.scope!=last(application.rows).scope
    pair2=merge(issued,(;application=advanced))
    @test isnothing(T.check_motion_application(member_index,pair2,true;obs=current,members=mf))
    @test_throws ErrorException T.check_motion_application(member_index,pair2,true;obs=current)
    forged=deepcopy(pair2)
    empty!(last(forged.application.rows).member.changes)
    @test_throws ErrorException T.check_motion_application(member_index,forged,true;obs=current,members=mf)
    @test T.preferred_motion_method([merge(first(advanced.rows),(prior=(status=:supported,groups=1),)),second])=="same_site"
    @test T.preferred_motion_method([first(advanced.rows),merge(second,(prior=(status=:refuted,groups=1),))])=="same_site"
    before2=deepcopy(member_index)
    paid2=pay(member_index,pair2,samples["r8"];g=m_groups)
    closed2=settle_pair(member_index,pair2,paid2,8;observations=m_groups,members=mf)
    @test_throws ErrorException T.check_scoped_permission(member_index,closed2.decision;obs=current)
    @test settle_pair(member_index,pair2,paid2,8;observations=m_groups,members=mf,dispatch=before2)==closed2
    raw2=T.parse_json(T.JSON.json(closed2.decision))
    @test isnothing(T.verify_member_motion!(before2,current,mf,rows["r8"],raw2))
    for key in ("preferred","member","prediction")
        swapped=deepcopy(raw2)
        a=only(swapped["question_contracts"])["control_use"]["application"]
        if key=="preferred"
            a["preferred"]="same_site"
        elseif key=="member"
            delete!(last(a["rows"]),"member")
        else
            last(a["rows"])["prediction"]="other"
        end
        @test_throws ErrorException T.verify_member_motion!(before2,current,mf,rows["r8"],swapped)
    end
    application2=closed2.result.motion_application
    @test application2.selected==last(application2.results).id
    @test all(r->r.eligible && r.status==:supported,application2.results)
    @test second.member.method in member_index.owners[application2.selected].reads
    reloaded=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(member_index))))
    motion2=T.scoped_receipt(reloaded,"r8")
    @test isnothing(T.verify_application_evidence(reloaded,motion2,T.parse_json(T.JSON.json(closed2.decision)),
        rows["r8"],(event=rows["r7"],observation=current),(observation=samples["r8"],)))
    for source in (second.member.method,first(second.member.evidence),"m6")
        cut=deepcopy(reloaded)
        T.invalidate_dependents!(cut,[source])
        @test application2.selected in cut.invalid
        @test application2.control in cut.invalid
        @test first(application2.results).id ∉ cut.invalid
        @test advanced.grant ∉ cut.invalid
        @test_throws ErrorException T.check_motion_application(cut,pair2,true;obs=current,members=mf)
    end
    @testset "成员预测与原地样本同根时先封存无成员的整幅投影" begin
        ix,g=train_motion_members(;shared=true)
        forecast=T.member_forecast(ix,(),current,"r7",action(2);revise=true,reuse=true)
        freeze(origins,repaint)=T.freeze_motion_application(issued,ix,origins,ref->rows[ref],
            r->samples[r["event_id"]];members=forecast,repaint)
        packet=freeze(g,true)
        @test !packet.separate && packet.preferred=="displacement"
        @test Base.structdiff(packet,(repaint=nothing,))==freeze(g,false)
        @test packet.repaint==last(application.rows) && !hasproperty(packet.repaint,:member)
        @test !hasproperty(freeze(merge(g,Dict("r2"=>"g5")),true),:repaint)
        @test !hasproperty(T.freeze_motion_application(issued,before2,m_groups,ref->rows[ref],
            r->samples[r["event_id"]];members=mf,repaint=true),:repaint)
        ticket=merge(issued,(application=packet,))
        check_packet(a)=T.check_motion_application(ix,merge(ticket,(application=a,)),true;
            obs=current,members=forecast,repaint=true)
        @test isnothing(check_packet(packet))
        @test_throws ErrorException check_packet(freeze(g,false))
        @test_throws ErrorException check_packet(merge(packet,(repaint=last(packet.rows),)))
        @test_throws ErrorException T.check_motion_application(ix,ticket,true;obs=current,members=forecast)
        function collect_service(withdrawal=nothing)
            graph=deepcopy(ix)
            out=pay(graph,ticket,samples["r8"];g)
            ledger=settle_pair(graph,ticket,out,8;observations=g,members=forecast,alternatives=true,repaint=true,withdrawal)
            return graph,ledger
        end
        settled,stage3=collect_service()
        m=stage3.result.motion_application
        @test !m.separate && m.selected==last(m.results).id
        @test m.supports==[m.selected,m.repaint.id,first(m.results).id]
        @test m.disjoint==[first(m.results).id,m.repaint.id]
        @test length(unique(m.supports))==3 && T.valid_motion_supports(m)
        @test !T.valid_motion_supports(merge(m,(disjoint=[m.selected,m.repaint.id],)))
        @test !T.valid_motion_supports(merge(m,(supports=reverse(m.supports),)))
        @test settled.owners[m.control].origin.proof_paths==[[id] for id in m.supports]
        @test only(T.current_scoped_claim(settled,settled.owners[m.control].origin.fact.scope).support)=="g8"
        member=last(packet.rows).member
        @test member.method ∉ settled.owners[m.repaint.id].reads
        @test "g5" ∉ settled.owners[m.repaint.id].reads
        @test "g5" in settled.owners[m.selected].reads
        raw3=T.parse_json(T.JSON.json(stage3.decision))
        @test isnothing(T.verify_member_motion!(ix,current,forecast,rows["r8"],raw3))
        wrong=deepcopy(raw3)
        edited=only(wrong["question_contracts"])["control_use"]["application"]
        edited["repaint"]["member"]=edited["rows"][2]["member"]
        @test_throws ErrorException T.verify_member_motion!(ix,current,forecast,rows["r8"],wrong)
        a,b,c=m.supports
        for (label,removed,live) in (("motion-selected",[a],[b,c]),("motion-alternate",[b,c],[a]),
                ("motion-both",[a,b,c],String[]),(nothing,[member.method],[b,c]))
            if isnothing(label)
                graph=deepcopy(settled)
                T.invalidate_dependents!(graph,removed)
            else
                graph,ledger=collect_service("8/"*label)
                @test ledger.result.withdraw==removed && ledger.result.motion_application==m
            end
            restore=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(graph))))
            for candidate in (graph,restore)
                priority=T.motion_priority_read(candidate,issued.question,issued.scope,issued.return_receipt,nothing)
                @test priority.status==(isempty(live) ? :unresolved : :supported)
                @test !priority.first && only(priority.issued).available==live
                @test only(priority.issued).read==(isempty(live) ? nothing : first(live))
                @test (m.control in candidate.invalid)==isempty(live)
                @test isnothing(T.verify_application_evidence(candidate,T.scoped_receipt(candidate,"r8"),raw3,rows["r8"],
                    (event=rows["r7"],observation=current),(observation=samples["r8"],)))
            end
        end
    end
    cut2=deepcopy(reloaded)
    T.invalidate_dependents!(cut2,[advanced.grant])
    @test application2.control in cut2.invalid
    @test all(r->r.id ∉ cut2.invalid,application2.results)
    @test second.member.method ∉ cut2.invalid
    invalidated=deepcopy(applying)
    disturbed=deepcopy(samples)
    last(disturbed["r8"].frames)[8,12]=0x06
    contrary=pay(invalidated,using_pair,disturbed["r8"])
    @test contrary.status==:refuted && isnothing(T.active_control_grant(invalidated,issued.scope))
    rejected=settle_pair(invalidated,using_pair,contrary,8;data=disturbed,dispatch=applying)
    @test rejected.result.motion_application.control_outcome==:refuted
    veto=only(f for f in rejected.result.facts if f.purpose=="control")
    @test veto.id ∉ invalidated.invalid && application.grant in invalidated.invalid
    @test T.current_scoped_claim(invalidated,veto.scope).status==:refuted
    @test T.current_scoped_claim(invalidated,veto.scope).against==["g8"]
    negative_owner=T.scoped_receipt(invalidated,"r8")
    @test isnothing(T.verify_application_evidence(invalidated,negative_owner,T.parse_json(T.JSON.json(rejected.decision)),
        rows["r8"],(event=rows["r7"],observation=samples["r7"]),(observation=disturbed["r8"],)))
    @test all(r->r.eligible && r.status==:refuted,rejected.result.motion_application.results)
    @test all(r->T.motion_method_read(invalidated,r.scope,8).status==:refuted,application.rows)
    @test all(r->T.motion_method_read(invalidated,r.scope,7).status==:new,application.rows)
    combined=merge(groups,Dict("r8"=>"g3"))
    related=deepcopy(applying)
    shared_answer=pay(related,using_pair,samples["r8"];g=combined)
    shared=settle_pair(related,using_pair,shared_answer,8;observations=combined,dispatch=applying)
    @test !shared.result.motion_application.control_eligible
    @test map(r->r.eligible,shared.result.motion_application.results)==[true,false]
    @testset "同组和反证没有可替换的正向路径" begin
        for (data,g,eligible,outcome) in ((disturbed,groups,true,:refuted),(samples,combined,false,:dependent))
            idx=deepcopy(applying)
            receipt=pay(idx,using_pair,data["r8"];g)
            item=settle_pair(idx,using_pair,receipt,8;data,observations=g,dispatch=applying,alternatives=true)
            ar=item.result.motion_application
            @test isempty(ar.supports)
            @test_throws ErrorException T.scoped_withdrawal_ids(T.scoped_withdrawal("8/motion-selected"),
                8,"r8",item.result,(),true)
            @test ar.control_eligible==eligible && ar.control_outcome==outcome
            owner=T.scoped_receipt(idx,"r8")
            @test isnothing(T.verify_application_evidence(idx,owner,T.parse_json(T.JSON.json(item.decision)),
                rows["r8"],(event=rows["r7"],observation=data["r7"]),(observation=data["r8"],)))
        end
    end
    @testset "结清一次控制，逐路撤掉两份独立的结果证明" begin
        idx=deepcopy(applying)
        answer=pay(idx,using_pair,samples["r8"])
        stage=settle_pair(idx,using_pair,answer,8;alternatives=true)
        @test settle_pair(idx,using_pair,answer,8;alternatives=true,dispatch=applying).result==stage.result
        original=stage.result.motion_application
        a,b=original.supports
        @test original.selected==a && a!=b
        @test original.supports==[x.id for x in original.results]
        @test idx.owners[original.control].origin.proof_paths==[[a],[b]]
        @test isdisjoint(idx.owners[original.control].origin.required_reads,[a,b])
        @test issubset([original.scope,original.grant,original.request,original.resolution,"g8"],
            idx.owners[original.control].origin.required_reads)
        ctrl=idx.owners[original.control].origin.fact
        state(g)=T.current_scoped_claim(g,ctrl.scope)
        reader(g)=T.motion_priority_read(g,issued.question,issued.scope,issued.return_receipt,nothing)
        revive(g)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(g))))
        verify(g)=T.verify_application_evidence(g,T.scoped_receipt(g,"r8"),T.parse_json(T.JSON.json(stage.decision)),
            rows["r8"],(event=rows["r7"],observation=samples["r7"]),(observation=samples["r8"],))
        @test isnothing(verify(idx))
        @test state(idx).support==["g8"] && only(reader(idx).issued).read==a
        cuts=NamedTuple[]
        for (label,removed,live) in (("motion-selected",[a],[b]),("motion-alternate",[b],[a]),
                ("motion-both",[a,b],String[]))
            key="8/"*label
            graph=deepcopy(applying)
            paid_again=pay(graph,using_pair,samples["r8"])
            settled=settle_pair(graph,using_pair,paid_again,8;alternatives=true,withdrawal=key)
            @test settled.result.motion_application==original
            @test settled.result.facts==stage.result.facts
            @test settled.result.withdraw==removed
            @test settle_pair(graph,using_pair,paid_again,8;alternatives=true,withdrawal=key,dispatch=applying)==settled
            @test_throws ErrorException settle_pair(graph,using_pair,paid_again,8;alternatives=true,dispatch=applying)
            found=reader(graph)
            @test only(found.issued).available==live && !found.first
            @test only(found.issued).read==(isempty(live) ? nothing : first(live))
            @test state(graph).status==found.status==(isempty(live) ? :unresolved : :supported)
            @test T.active_control_grant(graph,issued.scope)==issued.grant
            @test T.motion_return_read(graph,issued.grant)==issued.return_receipt
            @test all(i->(i in graph.invalid)==(i in removed),[a,b])
            @test (original.control in graph.invalid)==isempty(live)
            recovered=revive(graph)
            paid_entry=T.scoped_receipt(recovered,"r8")
            selector=T.scoped_withdrawal(key)
            @test isnothing(T.check_scoped_cut(recovered,selector,paid_entry,()))
            @test_throws ErrorException T.check_scoped_cut(recovered,nothing,paid_entry,())
            @test reader(recovered)==found && isnothing(verify(recovered))
            push!(cuts,(;key,settled,priority=found))
            delete!(recovered.invalid,first(removed))
            @test_throws ErrorException T.check_scoped_cut(recovered,selector,paid_entry,())
        end
        @test_throws ErrorException T.publish_scoped_facts!((dependencies=idx,),NamedTuple[];withdraw=[a,b])
        @test_throws ErrorException T.publish_scoped_facts!((dependencies=idx,),NamedTuple[];withdraw=String[])
        for (first_id,last_id) in ((a,b),(b,a))
            sliced=deepcopy(idx)
            T.invalidate_dependents!(sliced,[first_id])
            @test state(sliced)==state(idx)
            @test original.control ∉ sliced.invalid
            @test only(reader(sliced).issued).read==last_id
            @test only(reader(sliced).issued).available==[last_id]
            restored=revive(sliced)
            @test isnothing(verify(restored))
            @test reader(restored)==reader(sliced)
            T.invalidate_dependents!(restored,[last_id])
            @test state(restored).status==:unresolved && original.control in restored.invalid
            @test !reader(restored).first && isnothing(only(reader(restored).issued).read)
            @test state(revive(restored))==state(restored)
            @test T.scoped_receipt(restored,"r8").result.motion_application==original
        end
        for root in (original.grant,original.resolution,original.request,original.scope,
                original.control,issued.definition.target.meter_motion.binding.calibrated_at,"g8")
            cut=deepcopy(idx)
            T.invalidate_dependents!(cut,[root])
            @test original.control in cut.invalid && state(cut).status==:unresolved
            @test original.control in revive(cut).invalid
        end
        bad=deepcopy(idx)
        reverse!(bad.owners[original.control].origin.proof_paths)
        @test_throws ErrorException verify(bad)
        @test_throws ErrorException reader(bad)
        broken=deepcopy(idx)
        delete!(broken.readers[a],original.control)
        @test_throws ErrorException reader(broken)
        @test original.control in revive(broken).invalid
        stale=deepcopy(idx)
        deleteat!(stale.owners[original.control].origin.required_reads,1)
        @test_throws ErrorException verify(stale)
        @test_throws ErrorException reader(stale)
        for (sep,valid,verdict) in ((false,true,:supported),(true,false,:supported),(true,true,:refuted))
            @test isempty(T.motion_supports(application.rows,original.results,a,sep,valid,verdict))
        end
        @test isempty(T.motion_supports(application.rows,shared.result.motion_application.results,a,true,true,:supported))
        wrong=[merge(first(application.rows),(prior=(status=:conflict,),)),last(application.rows)]
        @test isempty(T.motion_supports(wrong,original.results,a,true,true,:supported))
        @test state(idx)==T.current_scoped_claim(revive(idx),ctrl.scope)
        if haskey(ENV,"TDDE_MOTION_SUPPORT")
            T.atomic_json(ENV["TDDE_MOTION_SUPPORT"],(;stage,priority=reader(idx),offer=revisit.choice,cuts))
        end
    end
    applied_response=pay(applying,using_pair,samples["r8"])
    applied=settle_pair(applying,using_pair,applied_response,8)
    paid_application=applied.result.motion_application
    @test paid_application.control_outcome==:supported && paid_application.control_eligible
    @test paid_application.resolution==closure.result.motion_payment.id
    @test length(applied.result.facts)==3
    @test all(r->r.eligible && r.status==:supported,paid_application.results)
    @test paid_application.selected==first(paid_application.results).id
    @test T.scoped_verdict(applied.result,rows["r8"]).application.control==paid_application.control
    @test all(r->r.prediction==paid_application.actual,application.rows)
    @test all(r->T.motion_method_read(applying,r.scope,8).groups==1,application.rows)
    # A later result cannot change an earlier frozen recommendation.
    @test apply_motion(applying)==application
    @test isnothing(T.check_motion_application(applying,using_pair,true))
    later(idx)=[merge(r,(prior=T.motion_method_read(idx,r.scope,8),)) for r in application.rows]
    @test T.preferred_motion_method(later(applying))=="same_site"
    applied_graph=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(applying))))
    motion_owner=T.scoped_receipt(applied_graph,"r8")
    # Only the single service can change its first-use priority. The
    # reversible motion, authorization and actual payment remain identical.
    fresh=only(decide(7,restored_offers;idx=resumed,priority=true).motion_priority)
    @test fresh.first && fresh.status==:fresh && !fresh.withheld
    function priority(idx,excluded)
        T.motion_priority_read(idx,issued.question,issued.scope,issued.return_receipt,excluded)
    end
    prior=priority(applying,nothing)
    @test !prior.first && !prior.withheld && prior.status==:supported
    @test prior==priority(applying,7)==priority(applied_graph,nothing)
    @test only(prior.issued).event=="r8" && only(prior.issued).id==paid_application.control
    cut=priority(applied_graph,8)
    @test cut.first && cut.withheld && cut==merge(prior,(withheld=true,first=true))
    @test prior==priority(applied_graph,nothing)
    @test T.first_metered_encounter(applied_graph,revisit.choice,Dict((issued.question,issued.scope)=>cut))
    @test !T.first_metered_encounter(applied_graph,revisit.choice,Dict((issued.question,issued.scope)=>prior))
    @test !T.first_metered_encounter(applied_graph,revisit.choice,nothing)
    priority_record=Dict{String,Any}("motion_priority_version"=>1,"motion_priority"=>[cut])
    @test isnothing(T.check_motion_priority(applied_graph,priority_record,8))
    priority_ticket=(;decision_record=deepcopy(priority_record))
    @test isnothing(T.check_motion_ticket(priority_record,priority_ticket))
    for wrong in (Dict("motion_priority_version"=>1),Dict("motion_priority"=>[cut]),
                  merge(priority_record,Dict("motion_priority"=>[prior])))
        @test_throws ErrorException T.check_motion_ticket(wrong,priority_ticket)
    end
    following=decide(7,restored_offers;idx=applied_graph,priority=true)
    excluded=decide(7,restored_offers;idx=applied_graph,priority=true,cut=8)
    @test only(following.motion_priority)==prior && only(excluded.motion_priority)==cut
    @test following.candidates==excluded.candidates
    @test issued.question ∉ following.branch_continuations && issued.question in excluded.branch_continuations
    @test excluded.choice.action==revisit.choice.action
    @test "r8" in following.control_rank_reads && following.control_rank_reads==excluded.control_rank_reads
    @test prior==priority(applied_graph,nothing)
    @test_throws ErrorException T.check_motion_priority(applied_graph,priority_record,nothing)
    @test_throws ErrorException T.check_motion_priority(applied_graph,
        merge(priority_record,Dict("motion_priority"=>[cut,cut])),8)
    removed_prior=deepcopy(applied_graph)
    T.invalidate_dependents!(removed_prior,[only(prior.issued).id])
    left=priority(removed_prior,8)
    @test !left.first && !left.withheld && left.status==:unresolved
    @test all(r->T.motion_method_read(removed_prior,r.scope,8).groups==1,application.rows)
    @test_throws ErrorException T.check_motion_priority(removed_prior,priority_record,8)
    if haskey(ENV,"TDDE_MOTION_PRIORITY")
        write(ENV["TDDE_MOTION_PRIORITY"],T.JSON.json((;fresh,prior,cut,left,applied=applied.result,
            offer=revisit.choice,blocked=only(prior.issued).id)))
    end
    reverify()=T.verify_application_evidence(applied_graph,motion_owner,T.parse_json(T.JSON.json(applied.decision)),
        rows["r8"],(event=rows["r7"],observation=samples["r7"]),(observation=samples["r8"],))
    @test isnothing(reverify())
    for key in (application.grant,paid_application.resolution)
        cut=deepcopy(applied_graph)
        T.invalidate_dependents!(cut,[key])
        @test paid_application.control in cut.invalid
        @test all(r->r.id ∉ cut.invalid,paid_application.results)
    end
    for i in 1:2
        without=deepcopy(applied_graph)
        T.invalidate_dependents!(without,[paid_application.results[i].id])
        @test (paid_application.control in without.invalid)==(i==1)
        @test paid_application.results[3-i].id ∉ without.invalid
    end
    first_source=first(application.rows[1].sources)
    cut=deepcopy(applied_graph)
    T.invalidate_dependents!(cut,[first_source])
    @test paid_application.results[1].id in cut.invalid
    @test paid_application.results[2].id ∉ cut.invalid
    @test T.motion_method_read(cut,application.rows[1].scope,8).groups==0
    @test T.motion_method_read(cut,application.rows[2].scope,8).groups==1
    @test T.preferred_motion_method(later(cut))=="displacement"
    T.invalidate_dependents!(applied_graph,[issued.definition.target.meter_motion.binding.calibrated_at])
    @test all(r->r.id in applied_graph.invalid,paid_application.results)
    effect=pay(resumed,issued,samples["r8"])
    @test effect.status==:supported && effect.grant==admitted.admitted
    consumed=settle_pair(resumed,issued,effect,8)
    @test issued.return_receipt==T.motion_return_read(resumed,admitted.admitted)
    @test only(consumed.result.facts).outcome==:supported
    stored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(resumed))))
    wire(v)=T.parse_json(T.JSON.json(v))
    registered=Set{String}()
    for (i,stage) in enumerate((waiting,closure,consumed))
        key="r$(i+5)"
        entry=T.scoped_receipt(stored,key)
        T.verify_motion_evidence(stored,entry,wire(stage.decision),wire(stage.check),rows[key],registered)
        if i==2
            @test_throws ErrorException T.verify_motion_evidence(stored,entry,wire(stage.decision),wire(stage.check),rows[key],registered)
        end
    end
    @test only(registered)==T.motion_return_key(admitted.admitted.id)
    @test T.motion_return_read(stored,admitted.admitted)==issued.return_receipt
    mktempdir() do path
        T.with_run(joinpath(path,"motion")) do store
            verify_reset()=T.verify_motion_boundary(store,reset_graph,reset_event,Set{String}(),Dict{String,Int}())
            @test_throws ErrorException verify_reset()
            file=T.store_path(store,"attempts",reset_event["command_ref"]*".json")
            T.atomic_json(file,(motion_interruption=interrupted,))
            verify_reset()
            T.atomic_json(file,(motion_interruption=merge(interrupted,(updates=[],)),))
            @test_throws ErrorException verify_reset()
        end
    end
    suspended=deepcopy(resumed)
    T.revalidate_consumers!(suspended;withdrawn=[closure.result.motion_payment.id])
    @test isnothing(T.motion_return_read(suspended,admitted.admitted))
    @test_throws ErrorException T.check_scoped_permission(suspended,consumed.decision)
    if haskey(ENV,"TDDE_MOTION_EXPERIMENT")
        raw=Dict(ref=>(;obs.game_id,obs.guid,obs.levels_completed,obs.state,obs.available_actions,obs.full_reset,
            action_input=obs.action,frame=[[collect(row) for row in eachrow(f)] for f in obs.frames]) for (ref,obs) in samples)
        T.atomic_json(ENV["TDDE_MOTION_EXPERIMENT"],(;rows,raw,admitted,returned,effect,masked,groups,reset_event,interrupted,
            stages=[waiting,closure,consumed],applied,using_pair,rejected,shared,
            choices=[outbound.choice,back.choice,revisit.choice],payments=[first_paid,return_paid,issued]))
    end
end
