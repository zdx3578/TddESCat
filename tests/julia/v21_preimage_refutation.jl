using Test, TddESCat
@testset "后继被反驳后直接目标反求与规划共享同一排除范围" begin
    T=TddESCat
    records=Dict{String,Any}()
    function observed(x,id,previous=nothing;menu=[1,2],level=0)
        local ref,event,observation
        i=length(records)+1
        frame=zeros(UInt8,6,9)
        frame[3:4,x:x+1].=7
        cmd=T.command_id(i)
        ref="step-"*cmd
        action=Dict("id"=>id)
        event=Dict{String,Any}("event_id"=>ref,"before_ref"=>isnothing(previous) ? nothing : previous.event["event_id"],
            "command_ref"=>cmd,"sequence"=>i,"completion"=>"confirmed","response_blob"=>T.frame_key(frame),"action"=>action)
        observation=T.PublicObservation("unit-goal","same-public-session",[frame],"NOT_FINISHED",level,2,action,menu,false)
        response=(;observation.game_id,observation.guid,observation.state,observation.levels_completed,
            observation.win_levels,observation.available_actions,observation.full_reset,action_input=action,
            frame=[[collect(row) for row in eachrow(frame)]])
        records[ref]=(;event,response)
        return (;event,observation)
    end
    first_sample=observed(2,0)
    next_sample=observed(3,1,first_sample)
    advancement=observed(3,2,next_sample;level=1)
    samples=[first_sample,next_sample,advancement]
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
        local obs
        obs=entry.observation
        return T.ranked_public_actions(knowledge,obs,[obs.action["id"]],Dict{T.ConcreteAction,Int}(),0;
            guard_source=entry.event["event_id"],composing=false,review_successors=true)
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
        if g.condition.kind==:observed_context && g.condition.context==T.relation_context(next_sample.observation))
    @test learned.outcome_action==Dict("id"=>2)
    original=observed(2,0,advancement)
    left=T.ProjectedState(start,[1,2],[0])
    right=T.ProjectedState(start,[1,2,3],[0])
    first_result=T.ProjectedState(last(next_sample.observation.frames),[1,2],[1])
    second_result=T.ProjectedState(first_result.frame,[1,2,3],[1])
    key(a)=(a,-1,-1)
    states=[left,right,first_result,second_result]
    enabled=Dict(i=>Set(key.(s.actions)) for (i,s) in enumerate(states))
    versions=Dict(source.event_id=>source.event_id,rule.id=>T.active_id(only(knowledge.active)))
    scopes=Dict((1,key(1))=>T.SuccessorScope(Set([3]),T.proven,true,Set(keys(versions))),
        (2,key(1))=>T.SuccessorScope(Set([4]),T.proven,true,Set{String}()))
    labels=Dict(i=>Set([T.semantic_hash(T.observable_successor(s.frame,s.actions))]) for (i,s) in enumerate(states))
    model=T.PlanningModel(Set(eachindex(states)),enabled,scopes,labels,versions)
    gap=(state=1,action=key(1),reason="abstract_intervention_disagreement",other=2)
    graph=T.GoalProjection(model,states,Dict(),Set([1]),[gap],0,0)
    proposal=T.abstraction_experiment(graph,rank(original),learned;observable_successors=true)
    actual=observed(3,1,original;menu=[1,2,3])
    ref=actual.event["event_id"]
    settled=T.observe_abstraction_trial!(knowledge.projections,proposal.note,proposal.item.action,ref,
        original.observation,actual.observation,[0])
    @test settled["verdicts"]==["counterexample","compatible"]
    function direct(entry,d,goal=learned)
        T.public_goal_offers([goal],agenda,knowledge,entry.observation,[0],d,0,(),2;
            before_ref=entry.event["event_id"],observable_successors=true,plan_command=T.command_id(length(records)+1))
    end
    function choose(offers)
        baseline=(action=Dict("id"=>2),reason="uncovered")
        return T.task_arbitration(baseline,nothing,nothing,nothing,nothing;program=false,conditional=false,
            continuing_contact=false,object_probes=false,goal_offers=offers,qualify_control_uses=true,
            control_index=knowledge.dependencies)
    end
    again=observed(2,0,actual)
    obs=again.observation
    d=rank(again)
    it=first(d.ranked)
    @test isnothing(it.successor_review.selected) && !isnothing(it.chosen)
    @test only(it.successor_review.outcomes).event==ref
    ev=T.projected_alternatives(knowledge,it,obs,[0])
    @test !ev.complete && only(ev.census.refuted).event==ref
    @test isempty(direct(again,d))
    @test choose(direct(again,d)).choice.source==:base
    @test isnothing(T.projected_preparation(learned,it,[0];observation=obs,memory=knowledge.projections))
    old=only(it.effect_sources)
    # An independently witnessed successor with the same local displacement
    # has a different public menu. Bind it from a separate comparable receipt.
    positive=observed(3,1,again;menu=[1,2,3])
    revisit=observed(2,0,positive)
    other=T.JointMechanism("independent-step",1,[effect],String[],positive.event["event_id"],
        [anchor],[(0,0)],sort!(collect(colors)),nothing,rule.patch)
    independent=T.ActiveMechanism(other,T.GuardSearch(T.MotionPredicate[],[other.training_event],String[],String[],
        true,true,1),String[],String[])
    observation=(sources=[(before=again.event["event_id"],event=positive.event["event_id"])],
        history=[0],cutoff=revisit.event["sequence"],context=T.relation_context(obs),
        frame=last(positive.observation.frames),actions=positive.observation.available_actions)
    alternate_knowledge=T.OnlineKnowledge()
    push!(alternate_knowledge.active,independent)
    bound=T.ranked_public_actions(alternate_knowledge,revisit.observation,[0],Dict{T.ConcreteAction,Int}(),0;
        guard_source=revisit.event["event_id"],composing=false,review_successors=true)
    other_choice=only(first(bound.ranked).effect_sources)
    p=T.qualified_receipt_projection(knowledge.projections,other_choice,obs,it.action,[0],observation,other.training_event)
    alternative=merge(other_choice,(receipt_projection=p,))
    function with_alternative(sources;chosen=alternative)
        return merge(it,(;effect_sources=sources,chosen,projection_contract=p))
    end
    joint=with_alternative([old,alternative])
    goal=T.PublicPreparation("new-goal",0,[1,2],Dict("id"=>2),
        (kind=:observed_context,context=T.relation_context(positive.observation)),[other.training_event],nothing)
    answer(item,g=goal)=T.projected_preparation(g,item,[0];observation=obs,memory=knowledge.projections)
    @test isnothing(answer(joint,learned))
    @test isnothing(answer(with_alternative([old,alternative];chosen=old)))
    w=answer(joint)
    @test w.control && w.preimage.readings==[T.proven]
    @test only(w.preimage.contracts).rule==other.id
    @test getproperty.(w.preimage.successor_review.outcomes,:event)==[ref,nothing]
    @test Set([ref,other.training_event,source.event_id]) <= Set(w.reads)
    @test w.preimage.answer.reads==Set(w.reads)
    reviewed=direct(revisit,(ranked=[joint],),goal)
    @test only(reviewed).note["preparation_query"]==w && ref in only(reviewed).note["event_reads"]
    unknown=merge(old,(receipt_projection=nothing,))
    uncertain=answer(with_alternative([unknown,alternative]))
    @test !uncertain.control && uncertain.preimage.readings==[T.unknown_truth,T.proven]
    typed=T.PublicPreparation("output",0,[1,2],Dict("id"=>2),(kind=:joint_effect_values,rows=[]),String[],nothing)
    @test isnothing(answer(joint,typed))
    knowledge.projections=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(knowledge.projections))))
    @test isempty(direct(again,rank(again)))
    @test answer(joint)==w
    if haskey(ENV,"TD_TEST_PREIMAGE_REVIEW")
        candidate=(;action=joint.action,projected_sources=[(;rule=c.model.rule.id,mechanism=T.active_id(c.model),
            c.expected,bindings=T.program_input.(c.fragments)) for c in joint.effect_sources])
        probe=(;goal=T.goal_query_record(goal),preimage=w,operation="regress_public_goal")
        event=observed(3,1,revisit;menu=[1,2,3]).event
        fact=T.projection_refutation(knowledge.projections,knowledge.projections.abstraction_trials[ref])
        T.atomic_json(ENV["TD_TEST_PREIMAGE_REVIEW"],(;candidate,records,probe,ref,event,fact))
    end
end
