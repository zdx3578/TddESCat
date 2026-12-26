"""A sequential, query-scoped confirmation group of real public receipts."""
mutable struct EffectConfirmationGroup
    origin::String
    before_ref::String
    action::Dict{String,Int}
    game_id::String
    guid::String
    level::Int
    frame_shape::Tuple{Int,Int}
    last_event::String
    receipts::Vector{String}
    observations::Vector{NamedTuple}
    status::Symbol
    reason::Union{Nothing,String}
    blocked_command::Union{Nothing,String}
    revisit::Union{Nothing,Symbol}
    followups::Vector{NamedTuple}
    history_test::Union{Nothing,NamedTuple}
end

mutable struct EffectConfirmationState
    pending::Union{Nothing,String}
    groups::Dict{String,EffectConfirmationGroup}
    seen::Dict{String,Union{Nothing,String}}
    origin_prices::NamedTuple
end

EffectConfirmationState(pending,groups,seen)=EffectConfirmationState(pending,groups,seen,origin_price_history())
EffectConfirmationState() = EffectConfirmationState(nothing,Dict(),Dict())

confirmation_group(groups,ref) = get(groups,ref,nothing)
confirmation_group(::Nothing,ref) = nothing

const CONFIRMATION_SOURCE_VERSION=2

# Share the rule for the finite origin diagram, never its group names,
# source list or permission. The independent witness still reads each ref.
function source_verdict(known,missing,overlap)
    if !native_confirmation_active()
        return overlap ? :overlap : missing || !known ? :unknown : :separate
    end
    key=(known,missing,overlap)
    w=NativeActionCategory.CHANNEL[]
    lock(w.kernel.guard) do
        process_running(w.kernel.process) || error("Missing native origin worker")
        get!(w.ledger.origins,key) do
            answer=authority_request(24,(Int.(key),)).reply
            length(answer)==2 && first(answer)==24 && answer[2] in 0:2 || error("Unknown origin verdict")
            (:unknown,:separate,:overlap)[answer[2]+1]
        end
    end
end

"""Missing origins cannot establish independence. A known overlap takes precedence.
An empty training set supplies no intervention. Pure, untrained computations
can be evaluated separately but cannot sign a confirmation proof.
"""
function assess_source_independence(groups,event,sources)
    group=confirmation_group(groups,event)
    known=Set{String}()
    missing=String[]
    isnothing(group) && push!(missing,event)
    overlap=String[]
    for ref in sources
        origin=confirmation_group(groups,ref)
        isnothing(origin) ? push!(missing,ref) : push!(known,origin)
        (ref==event || (!isnothing(group) && origin==group)) && push!(overlap,ref)
    end
    status=source_verdict(!isempty(known),!isempty(missing),!isempty(overlap))
    return (;status,group,source_groups=sort!(collect(known)),missing=sort!(unique!(missing)),overlap=sort!(unique!(overlap)))
end

# A permission query only needs the first missing or overlapping
# origin. The detailed assessment above preserves the full witness.
function outside_confirmation_sources(groups,event,sources)
    group=confirmation_group(groups,event)
    isnothing(group) && return source_verdict(false,true,false)==:separate
    observed=false
    for ref in sources
        source=confirmation_group(groups,ref)
        isnothing(source) && return source_verdict(observed,true,false)==:separate
        source==group && return source_verdict(true,false,true)==:separate
        observed=true
    end
    return source_verdict(observed,false,false)==:separate
end

function native_confirmation_active()
    !isnothing(NativeActionCategory.CHANNEL[]) && return true
    isnothing(LIVE_AUTHORITY[]) || error("Confirmation lost the active native worker")
    false
end

function confirmation_obligation(observations)
    isempty(observations) && throw(ArgumentError("A confirmation needs a source event"))
    source,latest=first(observations),last(observations)
    window=get(source,:response_window,:ordered)
    if !native_confirmation_active()
        question=offline_repeat_question(observations)
        isnothing(question) || return (;question,conflict=false)
        value=confirmation_projection(latest,window)
        conflict=!isnothing(value) && any(r->r.before_digest==latest.before_digest &&
            !isnothing(confirmation_projection(r,window)) && confirmation_projection(r,window)!=value,
            @view(observations[1:end-1]))
        return (;question,conflict)
    end
    labels=Dict{Any,Int}()
    rows=NTuple{3,Int}[]
    for o in observations
        value=confirmation_projection(o,window)
        label=isnothing(value) ? 0 : get!(labels,value,length(labels)+1)
        push!(rows,(Int(o.event==source.event),Int(o.before_digest==latest.before_digest),label))
    end
    w=NativeActionCategory.CHANNEL[]
    lock(w.kernel.guard) do
        process_running(w.kernel.process) || error("Missing native confirmation worker")
        get!(w.ledger.confirmations,rows) do
            answer=authority_request(17,rows).reply
            questions=(nothing,:reproduce_response,:observe_readable_response,
                :test_response_transfer,:distinguish_history_response)
            length(answer)==3 && answer[1]==17 && answer[2] in 0:4 && answer[3] in (0,1) ||
                error("Invalid native repeat obligation")
            (;question=questions[answer[2]+1],conflict=Bool(answer[3]))
        end
    end
end

repeat_question(observations)=confirmation_obligation(observations).question

function offline_repeat_question(observations)
    isempty(observations) && throw(ArgumentError("A confirmation needs a source event"))
    source,latest = first(observations),last(observations)
    length(observations)==1 && return :reproduce_response
    window=get(source,:response_window,:ordered)
    response(o)=confirmation_projection(o,window)
    latest_value=response(latest)
    isnothing(latest_value) && return :observe_readable_response
    prior=filter(o->!isnothing(response(o)),@view observations[1:end-1])
    any(o->o.before_digest==latest.before_digest,prior) && return nothing
    source_value=response(source)
    isnothing(source_value) && return :observe_readable_response
    latest_value==source_value && return any(o->o.event!=source.event && response(o)==source_value,prior) ?
        nothing : :test_response_transfer
    return any(o->response(o)==latest_value,prior) ? nothing : :distinguish_history_response
end

function effect_confirmation_record(group::EffectConfirmationGroup)
    confirmed = length(group.receipts)
    question = repeat_question(group.observations)
    return (;schema_version=2,group=group.origin,group.origin,group.before_ref,
        trigger=first(group.observations).changed ? "public_change" : "controlled_absence",
        action=copy(group.action),question,confirmed_repeats=confirmed,
        remaining=Int(!isnothing(question)),status=string(group.status),group.reason,group.last_event,
        group.blocked_command,group.revisit,receipts=copy(group.receipts),observations=copy(group.observations),
        followups=copy(group.followups),history_test=group.history_test,
        evidence_unit="one_sequential_confirmation_group",effect_stability="not_inferred")
end

function confirmation_delta(before,after)
    frame = last(before.frames)
    changed_frames = Int[]
    changed_pixels = Union{Nothing,Int}[]
    boundary=receipt_query_boundary(before,after)
    for (index,response) in enumerate(after.frames)
        access=query_window(boundary,:indexed,index-1;global_extent=true)
        count = access.readable ? sum(frame .!= response) : nothing
        push!(changed_pixels,count)
        !isnothing(count) && count>0 && push!(changed_frames,index-1)
    end
    conditions = String[]
    before.state == after.state || push!(conditions,"state")
    before.levels_completed == after.levels_completed || push!(conditions,"levels_completed")
    before.win_levels == after.win_levels || push!(conditions,"win_levels")
    Set(before.available_actions) == Set(after.available_actions) || push!(conditions,"available_actions")
    # A change of public domain is observable even when cross-domain pixels
    # are unreadable. Record the interruption, never a fabricated pixel change.
    domain_changed=boundary.reason!=:continuous || any(!=(boundary.before_size),boundary.sizes)
    return (;changed=domain_changed || !isempty(changed_frames) || !isempty(conditions),changed_frames,changed_pixels,
        object_continuity=boundary.reason,
        changed_public_conditions=conditions)
end

function confirmation_boundary(group,obs)
    obs.game_id == group.game_id || return "game_changed"
    obs.guid == group.guid || return "session_changed"
    obs.full_reset === true && return "public_full_reset"
    obs.levels_completed == group.level || return "level_changed"
    all(frame->size(frame) == group.frame_shape,obs.frames) || return "observation_domain_changed"
    obs.state == "NOT_FINISHED" || return "public_" * lowercase(obs.state)
    group.action["id"] in obs.available_actions || return "action_unavailable"
    return nothing
end

function interrupt_effect_confirmation!(state,reason;command=nothing,status=:interrupted)
    isnothing(state.pending) && return nothing
    group = state.groups[state.pending]
    group.status = status
    group.reason = reason
    group.blocked_command = command
    group.revisit = repeat_question(group.observations)
    state.pending = nothing
    return effect_confirmation_record(group)
end

confirmation_input(obs) = content_hash(JSON.json([size(last(obs.frames)),frame_key(last(obs.frames)),
    obs.state,obs.levels_completed,sort(obs.available_actions)]))

function close_confirmation_boundary!(state,obs,before_ref)
    isnothing(state.pending) && return nothing
    group = state.groups[state.pending]
    reason = confirmation_boundary(group,obs)
    isnothing(reason) && before_ref != group.last_event && (reason = "intervening_public_event")
    return isnothing(reason) ? nothing : interrupt_effect_confirmation!(state,reason)
end

function repeat_confirmation_candidate!(state,obs,before_ref;history_cell=nothing)
    if !isnothing(state.pending)
        group = state.groups[state.pending]
        if isnothing(confirmation_boundary(group,obs)) && before_ref == group.last_event
            return (;group=group.origin,origin=group.origin,ordinal=length(group.receipts)+1,
                action=copy(group.action),before_ref,question=repeat_question(group.observations),mode=:sequential)
        end
    end
    open = filter(g->!isnothing(g.revisit) && g.last_event!=before_ref &&
        isnothing(confirmation_boundary(g,obs)),collect(values(state.groups)))
    isempty(open) && return nothing
    digest = confirmation_input(obs)
    matching = filter(g->first(g.observations).before_digest==digest,open)
    isempty(matching) && return nothing
    for group in sort!(matching;by=g->(length(g.followups),g.origin))
        test = group.history_test
        forecast = if !isnothing(test)
            isnothing(history_cell) && continue
            test.definition == history_cell.definition || continue
            cell = content_hash(JSON.json(history_cell.value))
            haskey(test.outcomes,cell) && !haskey(test.heldout,cell) || continue
            (;definition=test.definition,window=get(test,:window,:ordered),cell,expected=test.outcomes[cell],reads=history_cell.reads)
        end
        return (;group=group.origin,origin=group.origin,ordinal=length(group.followups)+1,
            action=copy(group.action),before_ref,question=group.revisit,mode=:revisit,forecast)
    end
    return nothing
end

function confirmation_projection(row,window)
    window in (:final,:ordered,:indexed,:public_result) || error("Unknown confirmation response projection")
    p=get(row,:response_projections,nothing)
    if isnothing(p)
        window==:ordered || return nothing
        return row.response
    end
    window==:public_result && return p.public_result
    outcome=getproperty(p,window)
    isnothing(outcome.pattern) && return nothing
    return outcome.pattern
end

function bind_confirmation_history!(state,definition,samples;window=nothing)
    changed = NamedTuple[]
    for group in values(state.groups)
        group.revisit in (:distinguish_history_response,:test_refined_history) || continue
        observations = Dict(o.event=>o for o in [group.observations;group.followups])
        all(s->haskey(observations,s.event),samples) || continue
        projection=something(window,get(first(group.observations),:response_window,:ordered))
        values_by_event=Dict(s.event=>confirmation_projection(observations[s.event],projection) for s in samples)
        any(isnothing,values(values_by_event)) && continue
        outcomes = Dict(s.cell=>content_hash(JSON.json(values_by_event[s.event])) for s in samples)
        length(outcomes)==length(samples) && length(Set(values(outcomes)))>1 || continue
        group.history_test = (;definition,window=projection,outcomes,heldout=Dict{String,String}(),sources=[s.event for s in samples])
        group.revisit = :test_refined_history
        push!(changed,(;origin=group.origin,definition,window=projection,samples))
    end
    return changed
end

function settle_revisits!(state,before,action,observation;selected=nothing,store=nothing)
    for group in values(state.groups)
        isnothing(group.revisit) && continue
        origin = first(group.observations)
        isnothing(confirmation_boundary(group,before)) && group.action==action && observation.before_digest==origin.before_digest || continue
        push!(group.followups,observation)
        same_input = filter(r->r.before_digest==origin.before_digest,[group.observations;group.followups])
        window=get(origin,:response_window,:ordered)
        known=[value for r in same_input for value in (confirmation_projection(r,window),) if !isnothing(value)]
        isnothing(confirmation_projection(observation,window)) && continue
        distinct = length(Set(known))
        test = group.history_test
        if isnothing(test)
            group.revisit = distinct == 1 ? nothing : :distinguish_history_response
        elseif !isnothing(selected) && selected.group==group.origin && !isnothing(get(selected,:forecast,nothing))
            forecast = selected.forecast
            forecast.definition==test.definition && get(test.outcomes,forecast.cell,nothing)==forecast.expected ||
                error("Stale confirmation history forecast")
            observed=confirmation_projection(observation,get(test,:window,:ordered))
            isnothing(observed) && continue
            if content_hash(JSON.json(observed))==forecast.expected
                test.heldout[forecast.cell] = observation.event
                keys(test.heldout)==keys(test.outcomes) && (group.revisit=nothing)
            else
                group.history_test = nothing
                group.revisit = :distinguish_history_response
            end
        end
        isnothing(store) || persist_effect_confirmation!(store,effect_confirmation_record(group))
    end
end

# Use frame indices only for a dispatched experiment that explicitly queries an indexed endpoint.
# Incidental endpoint forecasts attached to an unrelated action do not change response equivalence.
function confirmation_window(task)
    isnothing(task) && return :ordered
    field(r,k,default)=r isa AbstractDict ? get(r,string(k),default) : get(r,k,default)
    Symbol(field(task,:intent,:none))==:test_endpoint_transform || return :ordered
    trials=filter(t->field(t,:contrast,false),field(task,:transitions,()))
    windows=Set(Symbol(field(q,:window,:final)) for t in trials for q in field(t,:query_refs,())
        if Symbol(field(q,:window,:final))!=:recovery)
    return length(windows)==1 ? only(windows) : :ordered
end

# Check the frozen action and the exact predecessor before any observer
# can append this event to a revisit. Neither a changed coordinate nor a
# repeated history cell can supply a second held-out confirmation.
function authorize_confirmation(state,before,selected,action,digest)
    group=state.groups[selected.group]
    mode=get(selected,:mode,:sequential)
    mode in (:sequential,:revisit) || error("Unknown repeat mode")
    revisit=mode===:revisit
    prior=before.event["event_id"]
    visits=revisit ? length(group.followups) : length(group.receipts)
    same_input=first(group.observations).before_digest==digest
    open=isnothing(confirmation_boundary(group,before.observation))
    history=group.history_test
    forecast=get(selected,:forecast,nothing)
    eligible=if !revisit
        group.status==:pending && isnothing(forecast)
    elseif isnothing(history)
        isnothing(forecast)
    else
        !isnothing(forecast) && history.definition==forecast.definition &&
            get(history,:window,:ordered)==get(forecast,:window,:ordered) &&
            haskey(history.outcomes,forecast.cell) && history.outcomes[forecast.cell]==forecast.expected &&
            !haskey(history.heldout,forecast.cell)
    end
    if !native_confirmation_active()
        selected.group==selected.origin==group.origin && group.action==selected.action==action &&
            selected.before_ref==prior && selected.ordinal==visits+1 && open && eligible ||
            error("Invalid frozen repeat")
        if revisit
            isnothing(state.pending) && prior!=group.last_event && !isnothing(group.revisit) && same_input ||
                error("Revisit lacks its declared conditions")
        else
            state.pending==group.origin && prior==group.last_event || error("Confirmation skipped a public event")
        end
        return revisit
    end
    row=(revisit ? 2 : 1,authority_id(selected.group),authority_id(selected.origin),authority_id(group.origin),
        authority_id(state.pending),authority_id(selected.before_ref),authority_id(prior),authority_id(group.last_event),
        selected.ordinal,visits,authority_id(response_digest(group.action)),authority_id(response_digest(action)),
        authority_id(response_digest(selected.action)),Int(!isnothing(group.revisit)),Int(same_input),Int(open),Int(eligible))
    answer=authority_request(18,(row,)).reply
    answer==[18,first(row)] || error("Invalid native repeat approval")
    answer[2]==2
end

function observe_effect_confirmation!(state,before,after,action;selected=nothing,controlled_contrast=false,response_window=:ordered,
                                      history=[before.observation.action["id"]],store=nothing)
    event = after.event["event_id"]
    if haskey(state.seen,event)
        origin = state.seen[event]
        return isnothing(origin) ? nothing : effect_confirmation_record(state.groups[origin])
    end
    prior = before.event["event_id"]
    after.event["before_ref"] == prior || error("Confirmation lacks its actual public predecessor")
    after.observation.action == action || error("Confirmation action differs from its public receipt")
    delta = confirmation_delta(before.observation,after.observation)
    response,_ = confirmation_response(before.observation,after.observation)
    if !isnothing(selected)
        response_window=get(first(state.groups[selected.group].observations),:response_window,:ordered)
    elseif response_window==:ordered && isempty(delta.changed_frames) && !isempty(delta.changed_public_conditions)
        response_window=:public_result
    end
    before_digest = confirmation_input(before.observation)
    observation = (;event,before_ref=prior,action=copy(action),before_digest,history=Tuple(history),
        response=(response.pattern,response.gained,response.lost,after.observation.state),response_window,
        response_projections=(;response.final,response.ordered,response.indexed,response.public_result),delta...,
        before_state=before.observation.state,after_state=after.observation.state,
        before_level=before.observation.levels_completed,after_level=after.observation.levels_completed,
        before_available=copy(before.observation.available_actions),
        after_available=copy(after.observation.available_actions))
    isnothing(selected) && !isnothing(state.pending) &&
        error("Unrelated action interleaved with effect confirmation")
    revisit=!isnothing(selected) && authorize_confirmation(state,before,selected,action,before_digest)
    settle_revisits!(state,before.observation,action,observation;selected,store)
    if revisit
        state.seen[event] = selected.group
        return effect_confirmation_record(state.groups[selected.group])
    end
    if !isnothing(selected)
        group = state.groups[selected.group]
        push!(group.receipts,event)
        push!(group.observations,observation)
        group.last_event = event
        state.seen[event] = group.origin
        obligation=confirmation_obligation(group.observations)
        if isnothing(obligation.question)
            group.status = :completed
            if obligation.conflict
                group.revisit = :distinguish_history_response
            end
            state.pending = nothing
        else
            reason = confirmation_boundary(group,after.observation)
            isnothing(reason) || interrupt_effect_confirmation!(state,reason)
        end
        # A confirmation receipt never starts another confirmation group.
        return effect_confirmation_record(group)
    end
    if action["id"] in (0,7) || !(delta.changed || controlled_contrast)
        state.seen[event] = nothing
        return nothing
    end
    prev = before.observation
    group = EffectConfirmationGroup(event,prior,copy(action),prev.game_id,prev.guid,
        prev.levels_completed,size(last(prev.frames)),event,String[],[observation],:pending,nothing,nothing,nothing,NamedTuple[],nothing)
    state.groups[event] = group
    state.seen[event] = event
    state.pending = event
    reason = confirmation_boundary(group,after.observation)
    isnothing(reason) || interrupt_effect_confirmation!(state,reason)
    return effect_confirmation_record(group)
end

function persist_effect_confirmation!(store,record)
    isnothing(record) && return nothing
    atomic_json(store_path(store,"effect-confirmations",record.origin * ".json"),record)
    return record
end

function start_effect_confirmations!(store)
    atomic_json(store_path(store,"effect-confirmations","policy.json"),
        (;schema_version=2,obligation="public_response_or_history_distinction",action_parameters="identical",
            trigger="any_public_frame_or_condition_change",confirm_controlled_absence=true,repeat_confidence_version=2,independent_replication=false))
    return EffectConfirmationState()
end

function persist_pending_confirmation!(store,state,origin)
    isnothing(origin) || persist_effect_confirmation!(store,effect_confirmation_record(state.groups[origin]))
end

function confirmation_recovery(group,prior,unknown)
    status=isnothing(prior) ? nothing : get(prior,"status",nothing)
    if !native_confirmation_active()
        !isnothing(unknown) && return 1
        return status in ("blocked","interrupted") && get(prior,"last_event",nothing)==group.last_event &&
            get(prior,"receipts",nothing)==group.receipts && get(prior,"action",nothing)==group.action &&
            get(prior,"reason",nothing) isa String ? 2 : 0
    end
    row=(Int(!isnothing(unknown)),status=="blocked" ? 1 : status=="interrupted" ? 2 : 0,
        Int(!isnothing(prior) && get(prior,"last_event",nothing)==group.last_event),
        Int(!isnothing(prior) && get(prior,"receipts",nothing)==group.receipts),
        Int(!isnothing(prior) && get(prior,"action",nothing)==group.action),
        Int(!isnothing(prior) && get(prior,"reason",nothing) isa String))
    answer=authority_request(19,(row,)).reply
    length(answer)==2 && first(answer)==19 && answer[2] in 0:2 || error("Invalid native repeat recovery")
    last(answer)
end

"""Rebuild audit state from validated receipts; never issue or retry a public action."""
function recover_effect_confirmations!(store,entries)
    policy_path = store_path(store,"effect-confirmations","policy.json")
    isfile(policy_path) || return nothing
    policy = read_json(policy_path)
    policy["schema_version"] == 2 || error("Archived confirmation policy requires explicit reconstruction from raw evidence")
    confirm_absence = get(policy,"confirm_controlled_absence",false)
    saved = Dict{String,Any}()
    directory = store_path(store,"effect-confirmations")
    for name in readdir(directory)
        (name == "policy.json" || !endswith(name,".json")) && continue
        record = read_json(joinpath(directory,name))
        get(record,"origin",nothing) isa String && record["origin"] * ".json" == name ||
            error("Mismatched confirmation group identity")
        saved[record["origin"]] = record
    end
    state = EffectConfirmationState()
    previous = nothing
    history = Int[]
    for entry in entries
        action = entry.observation.action
        if action["id"] == 0
            empty!(history)
            persist_effect_confirmation!(store,interrupt_effect_confirmation!(state,"public_reset"))
        elseif !isnothing(previous)
            id = entry.event["command_ref"]
            decision = read_json(store_path(store,"decisions",id * ".json"))
            stored = get(decision,"repeat_confirmation",nothing)
            raw_forecast = isnothing(stored) ? nothing : get(stored,"forecast",nothing)
            forecast = isnothing(raw_forecast) ? nothing : (;definition=raw_forecast["definition"],
                window=Symbol(get(raw_forecast,"window","ordered")),cell=raw_forecast["cell"],expected=raw_forecast["expected"],reads=raw_forecast["reads"])
            selected = isnothing(stored) ? nothing : (;
                group=stored["group"],origin=stored["origin"],ordinal=stored["ordinal"],
                before_ref=stored["before_ref"],action=Dict{String,Int}(stored["action"]),
                mode=Symbol(get(stored,"mode","sequential")),forecast)
            pending = state.pending
            close_confirmation_boundary!(state,previous.observation,previous.event["event_id"])
            persist_pending_confirmation!(store,state,pending)
            comparison = get(decision,"effect_comparison",nothing)
            controlled_contrast = confirm_absence && !isnothing(comparison) && comparison["stage"] == "one_condition"
            if isnothing(selected) && !isnothing(state.pending)
                persist_effect_confirmation!(store,interrupt_effect_confirmation!(state,"intervening_public_event"))
            end
            response_window=confirmation_window(get(decision,"public_relation_task",nothing))
            report = observe_effect_confirmation!(state,previous,entry,action;selected,controlled_contrast,history,response_window)
            persist_effect_confirmation!(store,report)
            checks = store_path(store,"checks",id*".json")
            if isfile(checks)
                relation = get(read_json(checks),"public_relation_feedback",nothing)
                for proof in something(get(something(relation,Dict()),"confirmation_history",nothing),[])
                    samples = [(;event=s["event"],cell=s["cell"]) for s in proof["samples"]]
                    bind_confirmation_history!(state,proof["definition"],samples;window=Symbol(get(proof,"window","ordered")))
                end
            end
        end
        append_command_history!(history,previous,entry)
        previous = entry
    end
    if !isnothing(state.pending)
        commands = sort!(records(store,"commands");by=command->command["sequence"])
        unknown = findlast(command->command["completion"] == "outcome_unknown",commands)
        group = state.groups[state.pending]
        prior = get(saved,group.origin,nothing)
        disposition=confirmation_recovery(group,prior,unknown)
        reason = disposition==1 ? "outcome_unknown" : "offline_recovery_only"
        command = disposition==1 ? commands[unknown]["command_id"] : nothing
        status = :blocked
        if disposition==2
            reason = prior["reason"]
            command = get(prior,"blocked_command",nothing)
            status = Symbol(prior["status"])
        end
        persist_effect_confirmation!(store,interrupt_effect_confirmation!(state,reason;command,status))
    end
    for group in values(state.groups)
        persist_effect_confirmation!(store,effect_confirmation_record(group))
    end
    return (;groups=length(state.groups),completed=count(g->g.status == :completed,values(state.groups)),
        unfinished=count(g->g.status != :completed,values(state.groups)),online_resume=false)
end

