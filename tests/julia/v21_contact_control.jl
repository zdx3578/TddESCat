using Test,TddESCat

@testset "接触目标从观察、生效到资格接续与撤证" begin
    T=TddESCat
    records=Dict{String,Any}()
    sequence=Ref(0)
    previous_entry=Ref{Any}(nothing)
    confirmations=T.EffectConfirmationState()
    spatial=T.SpatialLearning()
    visual=T.VisualControl()
    frame=zeros(UInt8,12,18)
    for (x,y) in ((8,2),(9,2),(8,3),(13,7),(14,7),(13,8))
        frame[y+1,x+1]=0x02
    end
    frame[1,7:12].=0x06; frame[6,7:12].=0x06
    frame[1:6,7].=0x06; frame[1:6,12].=0x06
    function observed(x,id,previous=nothing;menu=[1,2,3],level=0,y=2)
        isnothing(previous) && (previous=previous_entry[])
        sequence[]+=1
        pixels=copy(frame)
        pixels[y+1:y+2,x+1:x+2].=0x0c
        cmd=T.command_id(sequence[])
        ref="step-"*cmd
        action=Dict("id"=>id)
        event=Dict{String,Any}("event_id"=>ref,"before_ref"=>isnothing(previous) ? nothing : previous.event["event_id"],
            "command_ref"=>cmd,"sequence"=>sequence[],"completion"=>"confirmed","response_blob"=>T.frame_key(pixels),"action"=>action)
        obs=T.PublicObservation("contact-test","test-session",[pixels],"NOT_FINISHED",level,2,action,menu,false)
        response=(;obs.game_id,obs.guid,obs.state,obs.levels_completed,obs.win_levels,obs.available_actions,
            obs.full_reset,action_input=action,frame=[[collect(row) for row in eachrow(pixels)]])
        records[ref]=(;event,response)
        entry=(;event,observation=obs)
        if !isnothing(previous)
            isnothing(confirmations.pending) || T.interrupt_effect_confirmation!(confirmations,"intervening_public_event")
            T.observe_effect_confirmation!(confirmations,previous,entry,action)
        end
        previous_entry[]=entry
        return entry
    end
    observed(1,0;y=7)
    origin=observed(0,1;y=7)
    motion=observed(6,2,origin;y=7)
    spatial.role=[(0,0,0x0c),(1,0,0x0c),(0,1,0x0c),(1,1,0x0c)]
    spatial.role_reads=[origin.event["event_id"],motion.event["event_id"]]
    spatial.offsets[2]=Dict((6,0)=>[motion.event["event_id"]])
    other=observed(0,1,motion;y=7)
    spatial.offsets[3]=Dict((6,0)=>[observed(6,3,other;y=7).event["event_id"]])
    spatial.offsets[4]=Dict((0,3)=>["vertical"])
    spatial.floors[0x00]=1
    survey=observed(2,1)
    T.bind_visual_fields!(visual,spatial,last(survey.observation.frames),(2,2),survey.event["event_id"])
    @test only(keys(visual.targets))==(8,2)
    for id in (2,3)
        observed(1,0)
        from=observed(2,1)
        to=observed(8,id,from;level=Int(id==2))
        sample=T.observe_visual_contact!(visual,spatial,from,to)
        @test sample.outcome==(id==2 ? :progress : :entered)
    end
    knowledge=T.OnlineKnowledge()
    agenda=T.RelationAgenda()
    first_sample=observed(0,1)
    next_sample=observed(1,1,first_sample)
    final_sample=observed(2,1,next_sample)
    samples=[first_sample,next_sample,final_sample]
    source=T.observed_effects(first_sample,next_sample)
    translation=only(source.effects)
    @test translation.family==:translation
    start=last(first_sample.observation.frames)
    anchor=T.anchor(translation.before)
    effect=T.EffectModel(:translation,T.MotionShape(collect(T.shape_template(translation.before))),
        nothing,translation.values,T.MotionShape(),false)
    colors=T.destination_entry(start,T.MotionBinding(translation.before,anchor),Tuple(translation.values))
    rule=T.JointMechanism("verified-step",1,[effect],String[],source.event_id,[anchor],[(0,0)],
        sort!(collect(colors)),nothing,T.frame_patch(source,start,last(next_sample.observation.frames),[anchor]))
    guard=T.GuardSearch(T.MotionPredicate[],[source.event_id],String[],String[],true,true,1)
    push!(knowledge.active,T.ActiveMechanism(rule,guard,String[],String[]))
    function rank(entry)
        obs=entry.observation
        base=T.ranked_public_actions(knowledge,obs,[obs.action["id"]],Dict{T.ConcreteAction,Int}(),0;
            guard_source=entry.event["event_id"],composing=false)
        return merge(base,(recursive_discovery_version=6,contact_boundary_version=1,family_before=entry.event["event_id"],projected_prefix_version=1))
    end
    for (before,after) in zip(samples,Iterators.drop(samples,1))
        effects=T.observed_effects(before,after)
        T.observe_relations!(agenda,before,after,effects,nothing,NamedTuple[],nothing)
        after.observation.levels_completed==before.observation.levels_completed || continue
        item=first(rank(before).ranked)
        a,b=last(before.observation.frames),last(after.observation.frames)
        projection=T.projected_contract(knowledge.projections,item.chosen,a,[before.observation.action["id"]];
            action=item.action,public_input=before.observation)
        assessment=T.measure_joint((model=item.chosen.model.rule,fragments=item.chosen.fragments),b)
        result=T.check_projection!(knowledge.projections,projection,a,b,effects,assessment,[1];frozen=false,
            previous=before.observation,next=after.observation)
        @test result.local_supported
    end
    function goals(before)
        obs=before.observation
        domain=T.contact_goal_domain(visual,spatial,obs)
        learned=T.learned_advancement(visual,obs.action["id"],before.event["event_id"])
        return T.public_preparations(agenda,obs,learned,domain)
    end
    start=observed(0,1)
    goal=only(g for g in goals(start) if g.outcome_action["id"]==2)
    decision=rank(start)
    ready=T.contact_input(goal,final_sample.observation,final_sample.event["event_id"])
    @test ready.row.settled===true
    offers=T.public_goal_offers((goal,),agenda,knowledge,start.observation,[1],decision,0,(),5;
        before_ref=start.event["event_id"],observable_successors=true,plan_command=T.command_id(sequence[]+1))
    offer=only(o for o in offers if haskey(o.note,"goal_plan"))
    @test !isnothing(T.goal_control_use(knowledge.dependencies,offer,start.observation))
    scope_index=knowledge.dependencies
    service=T.ServiceRound()
    packets=NamedTuple[]
    function dispatch(before,x;pending=nothing,menu=[1,2,3],level=0)
        current=before.observation
        decision=rank(before)
        ref=before.event["event_id"]
        learned=only(g for g in goals(before) if g.outcome_action["id"]==2)
        remaining=6
        next_command=T.command_id(sequence[]+1)
        resumed=T.resume_public_goal(pending,agenda,knowledge,current,[current.action["id"]],decision,0,(),remaining;
            before_ref=ref,observable_successors=true,current_goals=goals(before),explain=true)
        offers=T.public_goal_offers((learned,),agenda,knowledge,current,[current.action["id"]],decision,0,(),remaining;
            before_ref=ref,observable_successors=true,plan_command=next_command)
        offer=isnothing(resumed.offer) ? only(o for o in offers if o.note["operation"] in
            ("regress_public_goal","apply_public_goal_producer")) : resumed.offer
        goal_use=T.goal_control_use(scope_index,offer,current)
        @test !isnothing(goal_use) && goal_use.contact_binding.before==ref
        @test goal_use.contact_binding.row.settled===isnothing(offer.cursor)
        @test !isempty(goal_use.contact_binding.reads) && issubset(goal_use.contact_binding.reads,goal_use.training)
        @test isnothing(T.goal_control_use(scope_index,(;item=offer.item,note=offer.note),current))
        baseline=(action=Dict("id"=>2),reason="uncovered")
        if isnothing(pending) || pending.link.status!=:supported
            # Give this experiment the next service slot.
            offered=T.task_arbitration(baseline,nothing,nothing,nothing,nothing;program=false,conditional=false,
                continuing_contact=false,object_probes=false,service,goal_offers=[merge(offer,(control_use=goal_use,))],
                qualify_control_uses=true,control_collection=true,control_index=scope_index)
            q=only(p.question for p in offered.candidates if p.source==:public_goal)
            empty!(service.remaining); push!(service.remaining,q)
        elseif pending.cursor!==nothing || haskey(offer.note,"prepared_goal")
            q=T.service_question_key(:base,(baseline.reason,T.action_key(baseline.action)))
            empty!(service.remaining); push!(service.remaining,q)
        end
        function choose(base)
            return T.task_arbitration(base,nothing,nothing,nothing,nothing;program=false,conditional=false,
                continuing_contact=false,object_probes=false,service,goal_offers=[merge(offer,(control_use=goal_use,))],
                qualify_control_uses=true,control_collection=true,control_index=scope_index)
        end
        arbitration=choose(baseline)
        if !isnothing(pending) && pending.link.status==:supported
            held=only(p for p in arbitration.candidates if p.source==:public_goal)
            @test held.question in arbitration.branch_continuations
            empty!(service.remaining); push!(service.remaining,held.question)
            arbitration=choose(baseline)
        end
        choice=arbitration.choice
        @test choice.source==:public_goal
        live=arbitration.goal_offer
        action=live.item.action
        note=live.note
        projection=get(live.item,:projection_contract,nothing)
        claim=isnothing(projection) ? nothing : T.projection_record(projection,last(current.frames))
        if haskey(note,"goal_plan")
            note["projected_state"]=live.cursor.state
            note["projected_steps_sha256"]=T.semantic_hash(note["steps"])
        end
        frozen=T.freeze_control_uses(arbitration.control_offers,live.item,ref,before.event["sequence"],nothing)
        use=only(values(frozen.uses))
        @test use.participation==:dispatch && isempty(frozen.gaps)
        @test isnothing(T.freeze_control_use(goal_use,choice,live.item,"wrong",before.event["sequence"],nothing;strict=false))
        adopted=T.adopted_control_proofs(choice,live.item,ref,note,nothing)
        contracts=T.freeze_question_contracts(arbitration,live.item,ref,adopted,nothing;control_uses_by_question=frozen.uses)
        after=observed(x,action["id"],before;menu,level)
        effects=T.observed_effects(before,after)
        last_frame=last(after.observation.frames)
        boundary=T.receipt_query_boundary(current,after.observation)
        queries=T.settle_effect_queries!(knowledge,live.item.forecasts,last_frame,effects,T.public_components(last_frame);
            boundary,learn=false)
        result=T.settle_control_use!(scope_index,use,current,after.observation,after.event,before.event["sequence"],confirmations.seen;
            effects=queries)
        matched=T.confirmed_control_outputs(Dict("control_qualification"=>result),adopted,choice,())
        frozen_note=copy(note)
        T.settle_public_goal!(note,action,current,after.observation,after.event["event_id"];contact_binding=use.contact_binding)
        continuation=isnothing(live.cursor) ? nothing :
            T.settle_public_goal_plan!(live.cursor,note,live.preparation,use,result,after.observation)
        outcome=T.settle_service!(service,merge(arbitration,(;contracts)),after.event;
            observations=(;control_answer=result))
        recheck=T.public_goal_recheck(pending,resumed.reason,choice,ref;review=resumed)
        fields=(;arbitration.choice,arbitration.baseline,arbitration.candidates,arbitration.ready,arbitration.served,
            arbitration.branch_continuations,arbitration.retired_controls,arbitration.ranking_ready,arbitration.goal_ticket_question)
        decision=(;policy=frozen_note,question_contracts=contracts,adopted_proofs=adopted,projection=claim,
            effect_declarations=[q for f in live.item.forecasts for q in f.claims],task_arbitration=fields,
            public_goal_recheck=recheck,unified_cognition_version=1,control_object_proof_version=1)
        check=(;policy=note,control_qualifications=[result],question_settlement=outcome,effect_query_checks=queries,
            action_object_unit=(stability=(rows=NamedTuple[],),))
        prediction=(;event_reads=sort!(union([ref],use.training,arbitration.control_rank_reads,
                isnothing(use.grant) ? String[] : [use.grant.event])),
            predicted_values=Dict("question-"*c.question=>c for c in contracts))
        push!(packets,(;event=after.event,decision,check,prediction,matched))
        return (;after,result,choice,note,continuation,matched,use)
    end
    first_step=dispatch(start,1)
    @test first_step.result.status==:supported && !isnothing(first_step.result.admitted)
    @test first_step.note["feedback"]=="supported" && !first_step.choice.control
    @test first_step.note["public_goal_feedback"].query_status==:preparation_absent
    @test first_step.result.source_outside && length(first_step.result.proof_paths)==1
    missing=copy(confirmations.seen)
    missing[origin.event["event_id"]]=nothing
    unconfirmed=T.settle_control_use!(T.OnlineKnowledge().dependencies,first_step.use,start.observation,
        first_step.after.observation,first_step.after.event,start.event["sequence"],missing;
        effects=first(packets).check.effect_query_checks)
    @test unconfirmed.status==:supported && !unconfirmed.source_outside && isnothing(unconfirmed.admitted)
    portable=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(first_step.continuation))))
    second=dispatch(first_step.after,2;pending=portable)
    @test second.result.status==:supported && second.result.result.preparation==T.proven
    @test second.note["feedback"]=="achieved"
    unbound=T.resume_public_goal(second.continuation,agenda,knowledge,second.after.observation,[1],rank(second.after),
        0,(),4;before_ref=second.after.event["event_id"],observable_successors=true,current_goals=(),explain=true)
    @test isnothing(unbound.offer) && unbound.reason=="goal_action_unavailable" && isnothing(unbound.change.current)
    @test second.note["public_goal_feedback"].query_status==:preparation_observed
    final=dispatch(second.after,8;pending=second.continuation,level=1)
    @test final.result.status==:supported && final.result.result.advanced
    @test final.choice.action==goal.outcome_action && !final.choice.control
    @test final.note["public_goal_feedback"].query_status==:public_goal_observed
    repeated=dispatch(observed(0,1),1)
    @test repeated.result.grant==first_step.result.admitted && repeated.choice.control
    contrary=dispatch(observed(0,1),1;menu=[1,2,3,4])
    @test contrary.result.status==:refuted && !isnothing(contrary.result.withdrawal)
    @test all(p->p.status==:supported,contrary.result.ports) && isempty(contrary.matched)
    @test contrary.note["feedback"]=="withdrawn_public_goal_step" && isnothing(contrary.continuation.cursor)
    @test isnothing(T.active_control_grant(scope_index,first_step.use.scope))
    @test T.active_control_grant(scope_index,final.use.scope)==final.result.admitted
    no_progress=dispatch(observed(2,1),8)
    @test no_progress.choice.control && no_progress.result.status==:refuted
    @test !isnothing(no_progress.result.withdrawal) && isnothing(T.active_control_grant(scope_index,final.use.scope))
    @test T.active_control_grant(scope_index,second.use.scope)==second.result.admitted
    if haskey(ENV,"TD_TEST_CONTACT_CONTROL")
        T.atomic_json(ENV["TD_TEST_CONTACT_CONTROL"],(;records,packets,groups=confirmations.seen,samples=visual.contact_samples,survey=survey.event["event_id"]))
    end
    @testset "已结算的场景区分查询进入接触准备与具体策略" begin
        # The rival state is a previously observed input. Only the executed
        # arm is settled on this receipt. This nominates a query, never a grant.
        action=(1,-1,-1)
        competitor=observed(0,1;y=3)
        other=observed(1,1,competitor;y=3)
        origin=observed(3,1;y=3)
        heldout=observed(4,1,origin;y=3)
        views=[T.ProjectedState(last(e.observation.frames),[1,2,3],[1]) for e in (origin,competitor,heldout,other)]
        labels=Dict(i=>Set([string(i)]) for i in eachindex(views))
        enabled=Dict(i=>Set(i<=2 ? [action] : T.ConcreteAction[]) for i in eachindex(views))
        edge(target)=T.SuccessorScope(Set([target]),T.proven,true,Set([source.event_id]))
        effects=Dict((1,action)=>edge(3),(2,action)=>edge(4))
        model=T.PlanningModel(Set(eachindex(views)),enabled,effects,labels,Dict(source.event_id=>source.event_id))
        gap=(;state=1,other=2,action,reason="abstract_intervention_disagreement")
        projection=T.GoalProjection(model,views,Dict(),Set([3,4]),NamedTuple[gap],1,0)
        contrast=T.abstraction_experiment(projection,rank(origin),goal;knowledge,obs=origin.observation,observable_successors=true)
        @test !isnothing(contrast)
        witness=heldout.event["event_id"]
        source_row=T.observe_abstraction_trial!(knowledge.projections,contrast.note,contrast.item.action,witness,
            origin.observation,heldout.observation,[1])
        @test source_row["status"]=="resolved"
        now=observed(0,1)
        ref=now.event["event_id"]
        sequences=Dict(k=>r.event["sequence"] for (k,r) in records)
        function preview(seqs;excluded=())
            obligations=NamedTuple[]
            current=merge(rank(now),(projected_effect_evidence=(sequence_by_event=seqs,),excluded_scene_dimensions=excluded,
                scene_queries=obligations))
            offers=T.public_goal_offers((goal,),agenda,knowledge,now.observation,[1],current,0,(),5;
                before_ref=ref,observable_successors=true,plan_command=T.command_id(sequence[]+1),
                query_obligations=obligations)
            return (;offers,obligations)
        end
        latest=preview(sequences)
        columns=filter(r->hasproperty(r.gap.query,:scene_dimension),latest.obligations)
        @test !isempty(columns)
        if !isempty(columns)
            proof=only(columns).gap.query.scene_dimension
            @test proof.event==witness && proof.command==action && proof.witness.kind==:preimage
            @test proof.positive==[3] && proof.negative==[1,2]
            @test any(o->haskey(o.note,"scene_distinction") && witness in o.note["event_reads"],latest.offers)
            cursor=only(o for o in latest.offers if haskey(o.note,"goal_plan")).cursor
            p=cursor.projection
            @test T.finite_policy_certificate(p.model,cursor.node,p.roots,p.goals)
            @test cursor.node.action==action && p.model.versions[witness]==T.semantic_hash(source_row)
            without=preview(sequences;excluded=(T.semantic_hash(proof.definition),))
            previous=only(o for o in without.offers if haskey(o.note,"goal_plan"))
            @test previous.cursor.projection.model.versions[witness]==p.model.versions[witness]
            @test previous.cursor.node.action==cursor.node.action
            @test all(o->!haskey(o.note,"scene_distinction"),without.offers)
            @test all(r->!hasproperty(r.gap.query,:scene_dimension),without.obligations)
            proposals(result)=[(;operation=o.note["operation"],action=o.item.action,
                question=get(o.note,"question",nothing)) for o in result.offers]
            stale=preview(merge(sequences,Dict(witness=>sequences[ref]+1)))
            @test all(r->!hasproperty(r.gap.query,:scene_dimension),stale.obligations)
            @test all(o->!haskey(o.note,"scene_distinction"),stale.offers)
            experiment=only(o for o in latest.offers if haskey(o.note,"scene_distinction"))
            measured=observed(1,1,now)
            feedback=T.observe_abstraction_trial!(knowledge.projections,experiment.note,experiment.item.action,
                measured.event["event_id"],now.observation,measured.observation,[1])
            @test feedback["scene_query"].source==witness && feedback["scene_query"].status=="supported"
            if haskey(ENV,"TD_TEST_SCENE_DIMENSION")
                T.atomic_json(ENV["TD_TEST_SCENE_DIMENSION"],(;source_row,columns,ref,records,feedback,
                    note=experiment.note,with_query=proposals(latest),without_query=proposals(without)))
            end
        end
    end
end
