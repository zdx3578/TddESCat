using Test, TddESCat

const T = TddESCat

@testset "Program goal and successor action domain" begin
    before = (;frames=[zeros(UInt8,4,4)],available_actions=[1],levels_completed=0,game_id="unit")
    frame = zeros(UInt8,4,4)
    frame[2:3,2:3] .= 4
    contract = (;frame,status="witnessed_base",version="scope",training="predecessor",reads=["scope"],
        coverage=(;frame_complete=true,action_complete=true,next_actions=[3],reads=["receipt"]))
    after = T.projected_program_state(contract,before,[1])
    @test after.frames == [frame]
    @test after.history == [1]
    @test after.available_actions == [3]
    @test after.coverage.reads == ["receipt"]

    goal(condition) = T.PublicPreparation("goal",0,before.available_actions,Dict("id"=>3),
        condition,String[],nothing)
    context = goal((kind=:observed_context,context=T.relation_context(after)))
    @test only(T.projected_goal_relations(context,after)) == T.proven
    @test only(T.projected_goal_relations(context,merge(after,(available_actions=[1],)))) == T.disproven
    projection = T.project_goal_model(T.OnlineKnowledge(),after,after.history,context,1,0)
    @test projection.goals == Set([1])
    @test projection.work == 0

    incomplete = merge(contract,(coverage=merge(contract.coverage,(action_complete=false,)),))
    unknown = T.projected_program_state(incomplete,before,[1])
    @test isnothing(unknown.available_actions)
    @test only(T.projected_goal_relations(context,unknown)) == T.unknown_truth
    item = (;action=Dict("id"=>1),projection_contract=incomplete)
    @test isnothing(T.projected_preparation(context,item,Int[]))
    rectangle = goal((kind=:solid_rectangle,box=(1,1,2,2),color=4))
    @test only(T.projected_goal_relations(rectangle,unknown)) == T.proven
    @test !isnothing(T.projected_preparation(rectangle,item,Int[]))
end

@testset "A retained goal checks a qualified effect before reaching its later step" begin
    first_action,second_action=(1,-1,-1),(2,-1,-1)
    empty_branches=Dict{String,T.PolicyNode{Int,T.ConcreteAction,String}}()
    goal=T.PolicyNode(Set([3]),nothing,empty_branches,Dict{String,String}())
    later=T.PolicyNode(Set([2]),second_action,Dict("goal"=>goal),Dict{String,String}())
    now=T.PolicyNode(Set([1]),first_action,Dict("later"=>later),Dict{String,String}())
    confirmation=(event="held-out",query="held-query",sequence=2,group="held-out")
    dep=(definition="output",scope="later-binding")
    proof=(definition="forecast",qualification="qualified-use",output_reads=[dep],control_validation=confirmation)
    edges=Dict((1,first_action)=>T.ProjectedEdge(2,"first",Dict{String,Any}()),
               (2,second_action)=>T.ProjectedEdge(3,"second",Dict{String,Any}(),NamedTuple[proof]))
    empty_effects=Dict{Tuple{Int,T.ConcreteAction},T.SuccessorScope{Int}}()
    model=T.PlanningModel(Set(1:3),Dict(1=>Set([first_action]),2=>Set([second_action])),empty_effects,
        Dict(1=>Set(["start"]),2=>Set(["later"]),3=>Set(["goal"])),Dict{String,String}())
    projection=T.GoalProjection(model,T.ProjectedState[],edges,Set([3]),NamedTuple[],0,0)
    cursor=T.GoalCursor(projection,now,"c000000003",1,T.DependencyIndex(),String[])
    feedback=Dict{Tuple{String,String},NamedTuple}(
        (proof.definition,proof.qualification)=>(status=:supported,event=confirmation.event,control_validation=confirmation),
        (dep.definition,"another-binding")=>(status=:refuted,event="unrelated",sequence=3,query="different"))
    @test isnothing(T.projected_qualification_change(cursor,feedback,nothing))
    feedback[(dep.definition,dep.scope)]=(status=:refuted,event="later-refutation",sequence=4,query="later-query")
    result=T.projected_qualification_change(cursor,feedback,nothing)
    @test result.state==2 && result.action==second_action
    @test only(result.refutations)==(;dep...,event="later-refutation",query="later-query")
    save=T.parse_json(T.JSON.json(T.pack_cognition(edges[(1,first_action)])))
    record=only(r for r in save["nodes"] if r[1]=="struct")
    pop!(record[3])
    @test isempty(T.unpack_cognition(save).control_proofs)
end

@testset "A learned public goal settles and resumes its own preparation steps" begin
    records=Dict{String,Any}()
    sequence=Ref(0)
    confirmations=T.EffectConfirmationState()
    function observed(x,id,previous=nothing;menu=[1,2],level=0)
        sequence[]+=1
        frame=zeros(UInt8,6,9)
        frame[3:4,x:x+1].=7
        cmd=T.command_id(sequence[])
        ref="step-"*cmd
        action=Dict("id"=>id)
        event=Dict{String,Any}("event_id"=>ref,"before_ref"=>isnothing(previous) ? nothing : previous.event["event_id"],
            "command_ref"=>cmd,"sequence"=>sequence[],"completion"=>"confirmed","response_blob"=>T.frame_key(frame),"action"=>action)
        observation=T.PublicObservation("unit-goal","same-public-session",[frame],"NOT_FINISHED",level,2,action,menu,false)
        response=(;observation.game_id,observation.guid,observation.state,observation.levels_completed,
            observation.win_levels,observation.available_actions,observation.full_reset,action_input=action,
            frame=[[collect(row) for row in eachrow(frame)]])
        records[ref]=(;event,response)
        entry=(;event,observation)
        if !isnothing(previous)
            isnothing(confirmations.pending) || T.interrupt_effect_confirmation!(confirmations,"intervening_public_event")
            T.observe_effect_confirmation!(confirmations,previous,entry,action)
        end
        return entry
    end
    # A RESET has no independent effect origin. Enter the witnessed scene
    # through an ordinary movement, including at each later revisit.
    start_scene(previous=nothing)=observed(2,1,observed(1,0,previous))
    first_sample=start_scene()
    next_sample=observed(3,1,first_sample)
    final_sample=observed(4,1,next_sample)
    advancement=observed(4,2,final_sample;level=1)
    samples=[first_sample,next_sample,final_sample,advancement]
    knowledge=T.OnlineKnowledge()
    agenda=T.RelationAgenda()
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
        return T.ranked_public_actions(knowledge,obs,[obs.action["id"]],Dict{T.ConcreteAction,Int}(),0;
            guard_source=entry.event["event_id"],composing=false)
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
    learned=only(g for g in T.public_preparations(agenda,first_sample.observation,nothing,nothing)
        if g.condition.kind==:observed_context && g.condition.context==T.relation_context(final_sample.observation))
    @test learned.outcome_action==Dict("id"=>2)
    scope_index=knowledge.dependencies
    service=T.ServiceRound()
    packets=NamedTuple[]
    function dispatch(before,x;pending=nothing,menu=[1,2],level=0)
        current=before.observation
        decision=rank(before)
        ref=before.event["event_id"]
        remaining=6
        next_command=T.command_id(sequence[]+1)
        resumed=T.resume_public_goal(pending,agenda,knowledge,current,[current.action["id"]],decision,0,(),remaining;
            before_ref=ref,observable_successors=true)
        offers=T.public_goal_offers((learned,),agenda,knowledge,current,[current.action["id"]],decision,0,(),remaining;
            before_ref=ref,observable_successors=true,plan_command=next_command)
        offer=isnothing(resumed.offer) ? only(o for o in offers if haskey(o.note,"goal_plan")) : resumed.offer
        if haskey(offer.note,"goal_plan")
            offer=merge(offer,(item=merge(offer.item,(program_choice=nothing,)),))
        end
        goal_use=T.goal_control_use(scope_index,offer,current)
        @test !isnothing(goal_use)
        baseline=(action=Dict("id"=>2),reason="uncovered")
        if isnothing(pending) || pending.link.status!=:supported
            # Give this experiment the next service slot.
            offered=T.task_arbitration(baseline,nothing,nothing,nothing,nothing;program=false,conditional=false,
                continuing_contact=false,object_probes=false,service,goal_offers=[merge(offer,(control_use=goal_use,))],
                qualify_control_uses=true,control_index=scope_index)
            q=only(p.question for p in offered.candidates if p.source==:public_goal)
            empty!(service.remaining); push!(service.remaining,q)
        elseif pending.cursor!==nothing || haskey(offer.note,"prepared_goal")
            q=T.service_question_key(:base,(baseline.reason,T.action_key(baseline.action)))
            empty!(service.remaining); push!(service.remaining,q)
        end
        function choose(base)
            return T.task_arbitration(base,nothing,nothing,nothing,nothing;program=false,conditional=false,
                continuing_contact=false,object_probes=false,service,goal_offers=[merge(offer,(control_use=goal_use,))],
                qualify_control_uses=true,control_index=scope_index)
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
        note=copy(live.note)
        projection=get(live.item,:projection_contract,nothing)
        claim=isnothing(projection) ? nothing : T.projection_record(projection,last(current.frames))
        if haskey(note,"goal_plan")
            note["projected_state"]=live.cursor.state
            note["projected_steps_sha256"]=T.semantic_hash(note["steps"])
        end
        use=T.freeze_control_use(arbitration.control_use,choice,live.item,ref,before.event["sequence"],nothing)
        adopted=T.adopted_control_proofs(choice,live.item,ref,note,nothing)
        contracts=T.freeze_question_contracts(arbitration,live.item,ref,adopted,nothing;control_use=use)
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
        T.settle_public_goal!(note,action,current,after.observation,after.event["event_id"])
        continuation=isnothing(live.cursor) ? nothing :
            T.settle_public_goal_plan!(live.cursor,note,live.preparation,use,result,after.observation)
        outcome=T.settle_service!(service,merge(arbitration,(;contracts)),after.event;
            observations=(;control_answer=result))
        recheck=T.public_goal_recheck(pending,resumed.reason,choice,ref)
        fields=(;arbitration.choice,arbitration.baseline,arbitration.candidates,arbitration.ready,arbitration.served,
            arbitration.branch_continuations,arbitration.retired_controls,arbitration.ranking_ready)
        decision=(;policy=frozen_note,question_contracts=contracts,adopted_proofs=adopted,projection=claim,
            effect_declarations=[q for f in live.item.forecasts for q in f.claims],task_arbitration=fields,
            public_goal_recheck=recheck)
        check=(;policy=note,control_qualification=result,question_settlement=outcome,effect_query_checks=queries)
        prediction=(;event_reads=sort!(union([ref],use.training,arbitration.control_rank_reads,
                isnothing(use.grant) ? String[] : [use.grant.event])),
            predicted_values=Dict("question-"*c.question=>c for c in contracts))
        push!(packets,(;event=after.event,decision,check,prediction,matched))
        return (;after,result,choice,note,continuation,matched)
    end
    start=start_scene(advancement)
    first_step=dispatch(start,3)
    @test first_step.result.result.preparation==T.disproven
    @test first_step.result.status==:supported && !isnothing(first_step.result.admitted)
    @test first_step.note["feedback"]=="supported" && isempty(first_step.matched)
    portable=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(first_step.continuation))))
    @test portable.link==first_step.continuation.link
    second=dispatch(first_step.after,4;pending=portable)
    @test second.result.status==:supported && second.result.result.preparation==T.proven
    @test second.note["feedback"]=="achieved" && only(second.note["steps"])["before"]==portable.cursor.state
    final=dispatch(second.after,4;pending=second.continuation,level=1)
    @test final.result.status==:supported && final.result.result.advanced
    @test final.choice.action==learned.outcome_action
    alternative=final.result.admitted

    repeated=dispatch(start_scene(final.after),3)
    @test repeated.result.grant==first_step.result.admitted && !isempty(repeated.matched)
    contrary=dispatch(start_scene(repeated.after),3;menu=[1,2,3])
    @test contrary.result.status==:refuted && !isnothing(contrary.result.withdrawal)
    @test all(p->p.status==:supported,contrary.result.ports) && isempty(contrary.matched)
    @test contrary.note["feedback"]=="withdrawn_public_goal_step" && isnothing(contrary.continuation.cursor)
    @test T.active_control_grant(scope_index,alternative.scope)==alternative
    contrary_ref=contrary.after.event["event_id"]
    fallback=T.task_arbitration((action=Dict("id"=>3),reason="observe_new_menu"),nothing,nothing,nothing,nothing;
        program=false,conditional=false,continuing_contact=false,object_probes=false)
    no_suffix=T.resume_public_goal(contrary.continuation,agenda,knowledge,contrary.after.observation,[1],rank(contrary.after),
        0,(),5;before_ref=contrary_ref,observable_successors=true)
    @test isnothing(no_suffix.offer) && no_suffix.reason=="refuted"
    after_refutation=T.public_goal_recheck(contrary.continuation,no_suffix.reason,fallback.choice,contrary_ref)
    measured=observed(3,3,contrary.after;menu=[1,2,3])
    @test after_refutation.selected.action==measured.event["action"]==Dict("id"=>3)
    push!(packets,(;event=measured.event,decision=(;public_goal_recheck=after_refutation,
            task_arbitration=(;fallback.choice,fallback.candidates,fallback.served)),
        check=(;),prediction=(event_reads=[contrary_ref],),matched=String[]))
    if haskey(ENV,"TD_TEST_PUBLIC_GOAL_PLAN")
        T.atomic_json(ENV["TD_TEST_PUBLIC_GOAL_PLAN"],(;records,packets))
    end
end
