using Test, TddESCat
const T = TddESCat

function entry(rows,ref,frames;action=Dict("id"=>0),level=0)
    previous=isempty(rows) ? nothing : last(rows).event["event_id"]
    observation=T.PublicObservation("click","one-session",frames,"NOT_FINISHED",level,2,action,[2,6,7],false)
    event=Dict{String,Any}("event_id"=>ref,"before_ref"=>previous,"sequence"=>length(rows)+1,"action"=>action,
        "frame_count"=>length(frames),
        "completion"=>"confirmed","response_blob"=>T.content_hash(ref))
    return (;event,observation)
end

function save!(rows,entry;decision=(;),check=(;),prediction=(;))
    obs=entry.observation
    response=(;obs.game_id,obs.guid,obs.state,obs.levels_completed,obs.available_actions,obs.full_reset,
        frame=[[collect(row) for row in eachrow(frame)] for frame in obs.frames])
    push!(rows,(;entry.event,response,decision,check,prediction))
end

function click_transition(before,after;previous=nothing)
    obs=before.observation
    before_regions=T.receipt_regions(before)
    sites=T.click_binding_view(last(before_regions.frames))
    domain=T.frozen_click_domain(obs,sites,before.event["event_id"],after.observation.action,previous)
    after_regions=T.receipt_regions(after;previous=before,previous_regions=before_regions)
    boundary=T.receipt_query_boundary(obs,after.observation)
    trace=after.observation.action["id"]==6 ?
        T.settle_click_binding(domain,before,after,boundary;before_regions,after_regions) : nothing
    return (;domain,trace,sites,before_regions,after_regions)
end

partition_rows=NamedTuple[]
role_rows=NamedTuple[]

@testset "Legal click coordinates carry an exact, phase-aware visible binding" begin
    frame=zeros(UInt8,15,19)
    frame[3:4,3:5].=0x08
    frame[4:5,1:2].=0x04
    frame[6:12,8:14].=0x07
    frame[7:11,9:13].=0x00
    frame[9,11]=0x09
    reduced=copy(frame)
    reduced[4,5]=0x00
    before=entry(partition_rows,"before-object",[frame])
    save!(partition_rows,before)
    coordinate=T.click_action((2,2))
    after=entry(partition_rows,"object",[frame,reduced];action=coordinate)
    observed=click_transition(before,after)
    @test observed.domain.extent==(15,19)
    @test sum(observed.domain.counts)==4096 && observed.domain.counts.unread==4096-length(frame)
    @test observed.domain.selected.kind==:object && observed.domain.selected.component.cells==6
    @test observed.trace.phases==[
        (phase=0,reason=:observed,pigment=0x08,pixel=:held,component=:held),
        (phase=1,reason=:observed,pigment=0x08,pixel=:held,component=:changed)]
    @test T.click_binding_site(observed.sites,(0,0)).kind==:background
    @test T.click_binding_site(observed.sites,(0,3)).kind==:ambiguous
    @test T.click_binding_site(observed.sites,(10,8)).kind==:ambiguous
    parent_points=[(7,5),(8,6)]
    parent_roots=sort!([T.click_binding_site(observed.sites,p).component.root for p in parent_points])
    @test T.click_binding_site(observed.sites,(10,8)).alternatives==parent_roots
    @test T.click_binding_site(observed.sites,(63,63)).kind==:unread
    previous=[(key=(6,2,2),),(key=(6,2,2),),(key=(6,0,0),),(key=(6,10,8),),(key=(6,63,63),),(key=(7,-1,-1),)]
    @test T.frozen_click_domain(before.observation,observed.sites,"before-object",coordinate,previous).visited ==
        (object=1,background=1,ambiguous=1,unread=1)
    agenda=T.RelationAgenda()
    function record_case(before,after,observed)
        decision=Dict("command_id"=>after.event["event_id"],"before_ref"=>before.event["event_id"],
            "action"=>after.event["action"],"click_binding_domain"=>observed.domain)
        choice=(action=after.event["action"],source=:base,question="test",control=false)
        ticket=T.receipt_dispatch_inputs(decision,T.content_hash(after.event["event_id"]),
            before.event["event_id"],nothing,choice)
        saved=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(ticket))))
        @test saved.decision_record["click_binding_domain"]==observed.domain
        effects=T.observed_effects(before,after;observed.before_regions,observed.after_regions)
        relation=T.observe_relations!(agenda,before,after,effects,nothing,NamedTuple[],nothing;
            after_groups=last(observed.after_regions.frames).groups,click_trace=observed.trace)
        save!(partition_rows,after;decision,check=(click_binding=observed.trace,public_relation_feedback=relation))
        return relation
    end
    @test !record_case(before,after,observed).binding.stationary_pointer
    before=after
    for (ref,action,frames,level,kind,reason) in (
            ("background",T.click_action((0,0)),[reduced],0,:background,:observed),
            ("enclosed",T.click_action((10,8)),[reduced],0,:ambiguous,:observed),
            ("outside",T.click_action((63,63)),[reduced],0,:unread,:missing_public_input),
            ("resized",T.click_action((2,2)),[reduced[1:14,1:18]],0,:object,:changed_global_extent),
            ("level-boundary",T.click_action((2,2)),[reduced[1:14,1:18]],1,:object,:unknown_scene_at_phase),
            ("action-seven",Dict("id"=>7),[reduced[1:14,1:18]],1,nothing,nothing))
        after=entry(partition_rows,ref,frames;action,level)
        observed=click_transition(before,after)
        checked=record_case(before,after,observed)
        if action["id"]==6
            @test observed.domain.selected.kind==kind
            @test only(observed.trace.phases).reason==reason
            if reason!=:observed
                @test only(observed.trace.phases).component==:unread
                @test isnothing(checked.binding) || !checked.binding.stationary_pointer
            end
        else
            @test isnothing(observed.domain.selected) && isnothing(observed.trace)
        end
        before=after
    end
end

@testset "A learned nonrepresentative click distinguishes and controls a separate moving role" begin
    function board(trigger,origins...;other=nothing)
        frame=zeros(UInt8,17,21)
        x,y=trigger
        frame[y+1:y+2,x+1:x+3].=0x07
        for (x,y) in origins
            frame[y+1:y+2,x+1:x+2].=0x04
        end
        if !isnothing(other)
            x,y=other
            frame[y+1:y+2,x+1:x+3].=0x07
        end
        return frame
    end
    agenda, knowledge, dependencies=T.RelationAgenda(),T.OnlineKnowledge(),T.DependencyIndex()
    groups=Dict{String,Union{Nothing,String}}()
    left,right=(3,8),(11,13)
    source_trigger,live_trigger=(2,2),(13,2)
    source_action,action=T.click_action((4,3)),T.click_action((15,3))
    other=(4,2)
    initial=board(live_trigger,left,right;other)
    matching=board(live_trigger,(5,8),right;other)
    opposite=board(live_trigger,left,(13,13);other)
    before=entry(role_rows,"train-before",[board(source_trigger,left)])
    save!(role_rows,before)
    T.begin_relation_attempt!(agenda,nothing;observation=before.observation)
    after=entry(role_rows,"train",[board(source_trigger,(5,8))];action=source_action)
    training=click_transition(before,after)
    effects=T.observed_effects(before,after;training.before_regions,training.after_regions)
    @test effects.complete && only(effects.effects).family==:translation
    training_group=T.observe_effect_confirmation!(T.EffectConfirmationState(),before,after,source_action).group
    learned=T.observe_relations!(agenda,before,after,effects,nothing,NamedTuple[],nothing;
        click_trace=training.trace,confirmation_group=training_group)
    @test learned.binding.click_target.kind==:object
    @test T.rebound_click_matches(only(agenda.samples),before.observation)
    @test !T.rebound_click_matches(only(agenda.samples),entry(role_rows,"moved",[initial]).observation)
    @test !T.rebound_click_matches(only(agenda.samples),entry(role_rows,"shift",[board((3,2),left)]).observation)
    push!(knowledge.rules,agenda.producers[learned.producer.key].rule)
    save!(role_rows,after;decision=(action=source_action,click_binding_domain=training.domain),
        check=(public_relation_feedback=learned,click_binding=training.trace))
    groups["train"]=training_group

    function dispatch(ref,reason,frame)
        before=entry(role_rows,ref*"-before",[initial])
        save!(role_rows,before)
        obs=before.observation
        T.begin_relation_attempt!(agenda,nothing;observation=obs)
        ranked=T.ranked_public_actions(knowledge,obs,[0],Dict(),16)
        @test all(p->p.action!=action,ranked.ranked)
        sites=T.click_binding_view(last(T.receipt_regions(before).frames),ranked.enclosure)
        offers=[p for p in T.relation_experiments(agenda,obs,ranked,nothing,T.relation_context(obs);
            role_control_index=dependencies,click_sites=sites) if hasproperty(p,:role_binding_probe)]
        offered=only(p for p in offers if p.action==action)
        @test any(p->p.action==T.click_action((6,3)),offers)
        @test string(offered.intent)==reason
        premise=offered.role_binding_probe.premise
        @test premise.trigger.site.point==(15,3) && premise.trigger.source_point==(4,3)
        @test [c.origin for c in premise.cases]==[left,right]
        service=T.ServiceRound()
        base=first(ranked.ranked)
        arbitrate()=T.task_arbitration(base,nothing,nothing,offers,nothing;program=false,continuing_contact=false,
            conditional=false,object_probes=false,service)
        push!(service.remaining,only(p.question for p in arbitrate().candidates if p.reason==reason && p.action==action))
        arb=arbitrate()
        @test arb.choice.action==action && arb.choice.reason==reason
        chosen=ranked.evaluate_action(arb.choice.action)
        use=T.freeze_control_use(arb.control_use,arb.choice,chosen,before.event["event_id"],before.event["sequence"],nothing)
        contracts=T.freeze_question_contracts(arb,chosen,before.event["event_id"],(),nothing;control_use=use)
        role=only(c for c in contracts if hasproperty(c,:role_binding_probe))
        after=entry(role_rows,ref,[frame];action=chosen.action)
        observed=click_transition(before,after)
        effects=T.observed_effects(before,after;observed.before_regions,observed.after_regions)
        changes=NamedTuple[]
        # Each trial starts at its own reset. Use the same paid-response
        # grouping as the production reader before settling the role proof.
        confirmation=T.observe_effect_confirmation!(T.EffectConfirmationState(),before,after,chosen.action)
        relation=T.observe_relations!(agenda,before,after,effects,nothing,NamedTuple[],nothing;
            click_trace=observed.trace,role_binding_contracts=contracts,learning_changes=changes,
            confirmation_group=confirmation.group)
        @test relation.binding.stationary_pointer
        @test relation.role_bindings[role.question].anchors!=[left,right]
        groups[ref]=confirmation.group
        control=T.settle_control_use!(dependencies,use,obs,after.observation,after.event,before.event["sequence"],groups;
            role_bindings=relation.role_bindings,learning_changes=changes)
        public_result=(;event=ref,window=:final,after.observation.available_actions,state=after.observation.state,advanced=false)
        settlement=T.settle_service!(service,merge(arb,(;contracts)),after.event;
            observations=(;role_bindings=relation.role_bindings,public=public_result,control_answer=control))
        reads=copy(offered.reads)
        !isnothing(use) && !isnothing(use.grant) && push!(reads,use.grant.event)
        prediction=(event_reads=unique!(reads),predicted_values=Dict("question-"*c.question=>c for c in contracts))
        decision=(action,click_binding_domain=observed.domain,
            task_arbitration=(;arb.choice,arb.candidates,arb.ready,arb.served,arb.service_index,arb.shared_role_controls),
            question_contracts=contracts)
        check=Dict("public_relation_feedback"=>relation,"click_binding"=>observed.trace,
            "coverage"=>(confirmation_group=confirmation.group,),"question_settlement"=>settlement,
            "effect_query_checks"=>[],"role_changes"=>changes)
        isnothing(control) || (check["control_qualification"]=control)
        output=T.confirmed_control_outputs(check,(),arb.choice,())
        check["confirmed_control_outputs"]=output
        save!(role_rows,after;decision,check,prediction)
        return (;control,output)
    end
    @test isnothing(dispatch("distinguish","distinguish_role_bindings",matching).control)
    @test isnothing(dispatch("revalidate","revalidate_role_binding",matching).control)
    validated=dispatch("validate","validate_role_control",matching)
    @test !isnothing(validated.control.admitted) && isempty(validated.output)
    adopted=dispatch("adopt","apply_role_control",matching)
    @test adopted.control.grant==validated.control.admitted && adopted.output==[validated.control.scope]
    refuted=dispatch("refute","apply_role_control",opposite)
    @test refuted.control.withdrawal.grant==validated.control.admitted.id && isempty(refuted.output)
    @test isnothing(T.active_control_grant(dependencies,validated.control.scope))
end

path=get(ENV,"TD_TEST_CLICK_BINDING",nothing)
isnothing(path) || write(path,T.JSON.json((;partition_rows,role_rows)))
