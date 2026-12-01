# Original training and held-out SDK receipts are immutable. The history
# declaration and the response comparison are supplied as regression inputs.
include("v14_recorded_click_programs.jl")

function record_history_sample!(agenda,before,after)
    prev,next=before.observation,after.observation
    effects=T.PublicEffects(after.event["event_id"],before.event["event_id"],next.action,length(prev.frames)-1,
        length(next.frames)-1,T.LocalEffect[],T.Pixel[],String[],Dict{String,Any}(),false,0,T.MeterBinding[],String[])
    context,successor=T.relation_context(prev),T.relation_context(next)
    depth=agenda.previous==0 ? 1 : agenda.samples[agenda.previous].history_depth+1
    advanced=next.levels_completed>prev.levels_completed
    @assert T.receipt_query_boundary(prev,next).reason==:continuous && !advanced
    row=T.RelationSample(effects,prev.levels_completed,agenda.attempt,context,successor,
        T.relation_receipt(next,successor),agenda.previous,depth,next.state,advanced,
        all(==(last(prev.frames)),next.frames),prev.available_actions,nothing,nothing,nothing,NamedTuple[])
    push!(agenda.samples,row)
    agenda.previous=length(agenda.samples)
    push!(get!(Vector{Int},agenda.visits,(context,T.action_key(effects.action))),agenda.previous)
    return row
end

function audit_shared_history(training,heldout)
    catalog=T.read_json(normpath(joinpath(@__DIR__,"../../config/official-public25-sources.json")))
    game,source=confirmed_prefix(training,3,catalog)
    other,live=confirmed_prefix(heldout,3,catalog)
    @assert game==other && first(source).observation.guid!=first(live).observation.guid
    @assert getindex.(getproperty.(live,:event),"sequence")==[2,3,4,5]
    original,revisit,response=live[2:4]
    @assert last(original.observation.frames)==last(revisit.observation.frames)
    @assert original.observation.available_actions==revisit.observation.available_actions
    @assert original.observation.action!=revisit.observation.action
    current=T.relation_context(revisit.observation)
    next=T.relation_context(response.observation)
    @assert current!=next && T.relation_context(last(source).observation)==next

    agenda=T.RelationAgenda()
    scope=T.RelationHistoryScope(2,true)
    agenda.history_scopes[current]=scope
    agenda.history_scopes[next]=scope
    for (before,after) in zip(source,Iterators.drop(source,1))
        record_history_sample!(agenda,before,after)
    end
    evidence=T.relation_ref(last(agenda.samples))
    agenda.previous=0
    record_history_sample!(agenda,live[1],original)
    left=T.confirmed_history_read(agenda,original.observation,original.event["event_id"])
    record_history_sample!(agenda,original,revisit)
    right=T.confirmed_history_read(agenda,revisit.observation,revisit.event["event_id"])
    declared=T.public_history_cell(agenda,current,agenda.previous)
    @assert left.definition==right.definition==declared.definition
    @assert left.value!=right.value==declared.value
    @assert T.history_read_binding(left)!=T.history_read_binding(right)
    @assert isnothing(T.history_read_binding(declared))
    stale=T.confirmed_history_read(agenda,revisit.observation,response.event["event_id"])
    @assert stale.qualification==:unknown_update && isnothing(T.history_read_binding(stale))

    action=response.observation.action
    frame=last(revisit.observation.frames)
    q=Dict("kind"=>"history_cell","definition"=>right.definition,
        "value"=>T.content_hash(T.JSON.json(right.value)))
    condition=(kind=:interface_query,query=q,present=true)
    goal=T.PublicPreparation("history-audit",revisit.observation.levels_completed,
        revisit.observation.available_actions,action,condition,right.reads,nothing)
    assessments=map((left,right,declared,stale)) do state_history
        decision=(public_observation=revisit.observation,)
        item=(;state_history)
        facts=T.program_decision_snapshot(decision,item)
        program=T.program_condition_value(condition,facts)
        planning=only(T.projected_goal_relations(goal,(;frame,history=[1,6],revisit.observation.available_actions,state_history)))
        @assert program==planning
        program
    end
    @assert assessments==(T.disproven,T.proven,T.unknown_truth,T.unknown_truth)
    @assert T.planning_history_version(left)!=T.planning_history_version(right)
    note=Dict{String,Any}("operation"=>"regress_public_goal","goal"=>T.goal_query_record(goal))
    T.settle_public_goal!(note,revisit.observation.action,original.observation,revisit.observation,right.at;state_history=right)
    @assert note["public_goal_feedback"].query_status==:preparation_observed
    T.settle_public_goal!(note,revisit.observation.action,original.observation,revisit.observation,right.at;state_history=declared)
    @assert note["public_goal_feedback"].query_status==:preparation_unknown

    # The frame and action-domain fixture comes from the earlier original
    # response. Only that earlier episode can license the future history read.
    trained=last(source).observation
    coverage=(frame_complete=true,action_complete=true,next_actions=trained.available_actions,
        reads=[source[3].event["event_id"],evidence])
    contract=(status="witnessed_base",frame=last(trained.frames),coverage)
    forecast(state_history,proof=contract) = T.projected_program_state(proof,revisit.observation,[6,2];
        action,state_history,history_agenda=agenda)
    witness=forecast(right)
    @assert T.qualified_history_read(witness.state_history).qualification==:witnessed_successor
    @assert evidence in witness.state_history.reads && response.event["event_id"] ∉ witness.state_history.reads
    @assert forecast(left).state_history.qualification==:unknown_update
    @assert forecast(declared).state_history.qualification==:unknown_update
    removed=merge(contract,(coverage=merge(coverage,(reads=right.reads,)),))
    @assert forecast(right,removed).state_history.qualification==:unknown_update

    comparison=T.EffectComparisons()
    scope_key=T.conditional_scope(T.action_key(action),frame,revisit.observation.available_actions,right)
    expected,_=T.confirmation_response(source[3].observation,trained)
    comparison.conditionals[scope_key]=[(;pair=evidence,branch=:original,
        condition=(kind=:history_scope_regression,),expected,distinct=false,reads=[evidence])]
    selected=T.controlled_response(comparison,revisit.observation,action;state_history=right)
    @assert selected.history==T.history_read_binding(right) && issubset(right.reads,selected.reads)
    @assert isnothing(T.controlled_response(comparison,original.observation,action;state_history=left))
    @assert isnothing(T.controlled_response(comparison,revisit.observation,action;state_history=declared))

    record_history_sample!(agenda,revisit,response)
    confirmed=T.confirmed_history_read(agenda,response.observation,response.event["event_id"])
    @assert T.history_read_binding(witness.state_history)==T.history_read_binding(confirmed)
    return (;game,training,heldout,frame=T.frame_key(frame),before=left.at,after=right.at,
        history=(;left,right),assessments=string.(assessments),source_receipt=evidence,
        forecast=witness.state_history,actual=confirmed,blob=response.event["response_blob"],
        scope="common_history_consumer_regression_on_original_separate_episodes")
end

length(ARGS)==2 || error("Usage: v14_recorded_shared_history.jl TRAIN_PUBLIC HELDOUT_PUBLIC")
println(T.JSON.json(audit_shared_history(abspath.(ARGS)...)))
