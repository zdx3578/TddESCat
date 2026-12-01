# Check waiting-step settlement against original public frames. The cursor's
# first assessment is deliberately withheld here; this is a recovery regression,
# not a claim that the archived solver dispatched these program or policy calls.
include("v14_recorded_click_programs.jl")

function waiting_part(effect,value)
    return (;family=effect.family,basis=effect.before,value=T.anchor(effect.before),expected=value)
end

function waiting_ticket(public,before,after)
    command=after.event["command_ref"]
    path=joinpath(public,"decisions",command*".json")
    raw=read(path)
    decision=T.parse_json(String(copy(raw)))
    @assert decision["before_ref"]==before.event["event_id"] && decision["action"]==after.event["action"]
    return (before=before.event["event_id"],decision_record=decision,decision_sha256=T.content_hash(raw))
end

function program_wait(effect,part,dispatch,observed;known=nothing)
    effects=isnothing(known) ? [effect] : [effect,known.effect]
    parts=isnothing(known) ? [part] : [part,known.part]
    step=Dict{String,Any}("action"=>observed.action,"effects"=>T.sequence_effect_record.(effects))
    program=T.LearnedProgram("recorded-test","step-recovery",1,[observed.event_id],[step,step],[Tuple{Int,Int}[]],nothing)
    cursor=T.ProgramCursor(program,1,Any[])
    models=[T.EffectModel(:translation,T.shape_template(e.before),nothing,collect(Int,e.values),T.ColorCell[],false) for e in effects]
    outputs=Dict("written-role"=>[1])
    isnothing(known) || (outputs["known-role"]=[2])
    application=(stage=1,inputs=Dict{String,NamedTuple}(),outputs=Dict{String,NamedTuple}(),
        output_roles=outputs,interface=T.semantic_hash([part.basis,part.expected]))
    item=(action=observed.action,chosen=(model=(rule=(effects=models,),),fragments=parts),
        program_ports=collect(eachindex(parts)),program_application=application)
    channel=T.scope_key(part)
    incomplete=(actual=Dict{String,Any}(),assessments=Dict(channel=>"unknown"))
    if !isnothing(known)
        key=T.scope_key(known.part)
        incomplete.actual[key]=known.part.expected
        incomplete.assessments[key]="supported"
    end
    initial=T.program_receipt!(cursor,item,incomplete,observed;dispatch)
    @assert initial.response=="effect_query_unknown" && cursor.next_step==1 && isempty(cursor.substitution)
    @assert isnothing(known) || initial.verified_outputs[2]==known.effect.after
    pending=Dict{String,T.ProgramCursor}()
    T.remember_program_prefix!(pending,cursor)
    return (;pending,cursor,item,incomplete)
end

function audit_waiting_steps(public,limit)
    catalog=T.read_json(normpath(joinpath(@__DIR__,"../../config/official-public25-sources.json")))
    game,entries=confirmed_prefix(public,limit,catalog)
    selected=nothing
    for i in 2:length(entries)-1
        source,original,following=entries[i-1:i+1]
        original.observation.action["id"] in 1:5 && T.continuous_scene(source.observation,original.observation) &&
            T.continuous_scene(original.observation,following.observation) || continue
        reported=T.observed_effects(source,original)
        next=T.observed_effects(original,following)
        roles=T.public_components(last(following.observation.frames))
        for e in reported.effects, n in next.effects
            e.family==n.family==:translation && e.after==n.before && e.before!=n.before || continue
            T.local_output_observed(reported,e) && T.local_output_observed(next,n) || continue
            isfile(joinpath(public,"decisions",original.event["command_ref"]*".json")) || continue
            selected=(;source,original,following,reported,next,e,n,roles)
            break
        end
        isnothing(selected) || break
    end
    isnothing(selected) && error("No original pair contains independently readable successive translations")
    (;source,original,following,reported,next,e,n,roles)=selected
    store=T.RunStore(public)
    ticket=waiting_ticket(public,source,original)
    dispatch=T.frozen_step_confirmation(source,original,ticket)
    history=T.read_waiting_step(store,dispatch,original,following)
    @assert history.reason==:original_response && history.phase==length(original.observation.frames)-1
    @assert original.event["response_blob"]==dispatch.response && source.event["response_blob"]==dispatch.before_response
    # Verify the historical and newly transported components directly from
    # both immutable frames, outside the waiting-cursor implementation.
    @assert e.before in T.color_components(last(source.observation.frames)).groups
    @assert e.after in T.color_components(last(original.observation.frames)).groups
    @assert n.after in T.color_components(last(following.observation.frames)).groups
    @assert T.anchor(e.after) .- T.anchor(e.before)==Tuple(e.values)
    part=waiting_part(e,Tuple(e.values))
    wait=program_wait(e,part,dispatch,reported)
    pending=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(wait.pending))))
    cursor=only(values(pending))
    confirmation=only(T.recover_program_steps!(pending,nothing,store,original,following,next,roles))
    @assert confirmation.status==:settled && cursor.next_step==2 && cursor.outputs==[n.after]
    @assert cursor.binding_gap===nothing && length(cursor.receipts)==1
    settled=cursor.receipts[reported.event_id]
    @assert settled.recovered_at==next.event_id && settled.outputs==[e.after]
    @assert cursor.substitution["written-role"].value==e.after
    @assert T.program_receipt!(cursor,wait.item,wait.incomplete,reported)==settled
    @assert isempty(T.recover_program_steps!(pending,nothing,store,original,following,next,roles))

    future=program_wait(n,waiting_part(n,Tuple(n.values)),dispatch,reported;known=(;effect=e,part))
    refused=only(T.recover_program_steps!(future.pending,nothing,store,original,following,next,roles))
    @assert refused.reason==:original_queries_unobservable && future.cursor.next_step==1
    @assert future.cursor.binding_gap.unresolved==[T.scope_key(waiting_part(n,Tuple(n.values)))]
    @assert isempty(future.cursor.substitution) && length(future.cursor.receipts)==1
    missing=program_wait(e,part,merge(dispatch,(phase=dispatch.phase+1,)),reported)
    phase=only(T.recover_program_steps!(missing.pending,nothing,store,original,following,next,roles))
    @assert phase.reason==:original_phase_unavailable && missing.cursor.next_step==1
    damaged=program_wait(e,part,merge(dispatch,(decision_sha256=repeat("0",64),)),reported)
    digest=only(T.recover_program_steps!(damaged.pending,nothing,store,original,following,next,roles))
    @assert digest.reason==:frozen_dispatch_unavailable && damaged.cursor.next_step==1

    agenda=T.RelationAgenda()
    prev,after=source.observation,original.observation
    context=T.relation_context(after)
    sample=T.RelationSample(reported,prev.levels_completed,agenda.attempt,T.relation_context(prev),context,
        T.relation_receipt(after,context),0,1,after.state,after.levels_completed>prev.levels_completed,
        all(==(last(prev.frames)),after.frames),prev.available_actions,nothing,nothing,nothing,NamedTuple[])
    push!(agenda.samples,sample)
    task=T.policy_expr("RelationTask";layout=Dict("id"=>following.observation.action["id"]))
    policy=T.LearnedPolicy("recorded-test","policy-recovery",1,"policy",
        Dict{String,Any}("tree"=>task,"scope"=>"policy-recovery","structure"=>"sequence","preparation_lookback"=>1),
        String[],source.event["event_id"])
    pc=T.RelationPolicyCursor(policy)
    proposal=(;action=reported.action,tests=[(key="test-translation",fragments=[part])],obligation=(wait=false,))
    judgments=(;producer="test-translation",status=:unresolved,judgments=Dict(T.scope_key(part)=>"unknown"))
    hold=T.confirm_relation_policy!((;cursor=pc,proposal),agenda,
        (feedback=(;result=:unresolved,tests=[judgments]),),original;dispatch)
    @assert hold.result==:confirmed_waiting_observation
    policy_confirmation=only(T.recover_relation_policy_steps!(agenda,store,original,following))
    @assert policy_confirmation.status==:settled && hold.cursor.blocked===nothing
    @assert hold.cursor.observed==[reported.event_id] && hold.cursor.outputs==[e.after]
    @assert hold.cursor.output_history==[[e.after]]
    @assert T.peek_relation_instruction(hold.cursor,following.observation).status==:task
    @assert isempty(T.recover_relation_policy_steps!(agenda,store,original,following))
    return (;game,public,dispatch,following=following.event["event_id"],next_response=following.event["response_blob"],
        program=confirmation,policy=policy_confirmation,rejected=[refused,phase,digest],
        scope="delayed_assessment_regression_on_unchanged_original_receipts")
end

length(ARGS)==2 || error("Usage: v14_recorded_waiting_steps.jl ORIGINAL_PUBLIC LIMIT")
println(T.JSON.json(audit_waiting_steps(abspath(ARGS[1]),parse(Int,ARGS[2]))))
