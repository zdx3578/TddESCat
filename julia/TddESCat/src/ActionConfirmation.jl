"""One changed action and exactly two subsequent, identical public actions.

The three receipts remain separate observations of a sequential intervention.
Completing this obligation does not establish independent replication or causality.
"""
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
end

mutable struct EffectConfirmationState
    pending::Union{Nothing,String}
    groups::Dict{String,EffectConfirmationGroup}
    seen::Dict{String,Union{Nothing,String}}
end

EffectConfirmationState() = EffectConfirmationState(nothing,Dict(),Dict())

function effect_confirmation_record(group::EffectConfirmationGroup)
    confirmed = length(group.receipts)
    return (;schema_version=1,group=group.origin,group.origin,group.before_ref,
        trigger=first(group.observations).changed ? "public_change" : "controlled_absence",
        action=copy(group.action),required_repeats=2,confirmed_repeats=confirmed,
        remaining=2-confirmed,status=string(group.status),group.reason,group.last_event,
        group.blocked_command,receipts=copy(group.receipts),observations=copy(group.observations),
        evidence_unit="one_sequential_confirmation_group",effect_stability="not_inferred")
end

function confirmation_delta(before,after)
    frame = last(before.frames)
    changed_frames = Int[]
    changed_pixels = Union{Nothing,Int}[]
    for (index,response) in enumerate(after.frames)
        same_shape = size(frame) == size(response)
        count = same_shape ? sum(frame .!= response) : nothing
        push!(changed_pixels,count)
        (!same_shape || count > 0) && push!(changed_frames,index-1)
    end
    conditions = String[]
    before.state == after.state || push!(conditions,"state")
    before.levels_completed == after.levels_completed || push!(conditions,"levels_completed")
    before.win_levels == after.win_levels || push!(conditions,"win_levels")
    Set(before.available_actions) == Set(after.available_actions) || push!(conditions,"available_actions")
    return (;changed=!isempty(changed_frames) || !isempty(conditions),changed_frames,changed_pixels,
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
    state.pending = nothing
    return effect_confirmation_record(group)
end

"""Peek only. Neither choosing a candidate nor sending a request consumes a receipt."""
function repeat_confirmation_candidate!(state,obs,before_ref)
    isnothing(state.pending) && return nothing
    group = state.groups[state.pending]
    reason = confirmation_boundary(group,obs)
    isnothing(reason) && before_ref != group.last_event && (reason = "intervening_public_event")
    if !isnothing(reason)
        interrupt_effect_confirmation!(state,reason)
        return nothing
    end
    return (;group=group.origin,origin=group.origin,ordinal=length(group.receipts)+1,
        action=copy(group.action),before_ref,required_repeats=2)
end

function observe_effect_confirmation!(state,before,after,action;selected=nothing,controlled_contrast=false)
    event = after.event["event_id"]
    if haskey(state.seen,event)
        origin = state.seen[event]
        return isnothing(origin) ? nothing : effect_confirmation_record(state.groups[origin])
    end
    prior = before.event["event_id"]
    after.event["before_ref"] == prior || error("Confirmation lacks its actual public predecessor")
    after.observation.action == action || error("Confirmation action differs from its public receipt")
    delta = confirmation_delta(before.observation,after.observation)
    observation = (;event,before_ref=prior,action=copy(action),delta...,
        before_state=before.observation.state,after_state=after.observation.state,
        before_level=before.observation.levels_completed,after_level=after.observation.levels_completed,
        before_available=copy(before.observation.available_actions),
        after_available=copy(after.observation.available_actions))
    if !isnothing(selected)
        state.pending == selected.group || error("Confirmation does not belong to the pending group")
        group = state.groups[selected.group]
        selected.action == action == group.action || error("Confirmation changed the fixed public action")
        selected.before_ref == prior == group.last_event || error("Confirmation skipped a public event")
        selected.ordinal == length(group.receipts)+1 <= 2 || error("Confirmation ordinal is not the next repeat")
        push!(group.receipts,event)
        push!(group.observations,observation)
        group.last_event = event
        state.seen[event] = group.origin
        if length(group.receipts) == 2
            group.status = :completed
            state.pending = nothing
        else
            reason = confirmation_boundary(group,after.observation)
            isnothing(reason) || interrupt_effect_confirmation!(state,reason)
        end
        # A confirmation receipt never starts another confirmation group.
        return effect_confirmation_record(group)
    end
    isnothing(state.pending) || error("Unrelated action interleaved with effect confirmation")
    if action["id"] == 0 || !(delta.changed || controlled_contrast)
        state.seen[event] = nothing
        return nothing
    end
    prev = before.observation
    group = EffectConfirmationGroup(event,prior,copy(action),prev.game_id,prev.guid,
        prev.levels_completed,size(last(prev.frames)),event,String[],[observation],:pending,nothing,nothing)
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
        (;schema_version=1,required_repeats=2,action_parameters="identical",
            trigger="any_public_frame_or_condition_change",confirm_controlled_absence=true,repeat_confidence_version=1,independent_replication=false))
    return EffectConfirmationState()
end

function persist_pending_confirmation!(store,state,origin)
    isnothing(origin) || persist_effect_confirmation!(store,effect_confirmation_record(state.groups[origin]))
end

"""Rebuild audit state from validated receipts; never issue or retry a public action."""
function recover_effect_confirmations!(store,entries)
    policy_path = store_path(store,"effect-confirmations","policy.json")
    isfile(policy_path) || return nothing
    confirm_absence = get(read_json(policy_path),"confirm_controlled_absence",false)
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
    for entry in entries
        action = entry.observation.action
        if action["id"] == 0
            persist_effect_confirmation!(store,interrupt_effect_confirmation!(state,"public_reset"))
        elseif !isnothing(previous)
            id = entry.event["command_ref"]
            decision = read_json(store_path(store,"decisions",id * ".json"))
            stored = get(decision,"repeat_confirmation",nothing)
            selected = isnothing(stored) ? nothing : (;
                group=stored["group"],origin=stored["origin"],ordinal=stored["ordinal"],
                before_ref=stored["before_ref"],action=Dict{String,Int}(stored["action"]),required_repeats=2)
            pending = state.pending
            repeat_confirmation_candidate!(state,previous.observation,previous.event["event_id"])
            persist_pending_confirmation!(store,state,pending)
            comparison = get(decision,"effect_comparison",nothing)
            controlled_contrast = confirm_absence && !isnothing(comparison) && comparison["stage"] == "one_condition"
            report = observe_effect_confirmation!(state,previous,entry,action;selected,controlled_contrast)
            persist_effect_confirmation!(store,report)
        end
        previous = entry
    end
    if !isnothing(state.pending)
        commands = sort!(records(store,"commands");by=command->command["sequence"])
        unknown = findlast(command->command["completion"] == "outcome_unknown",commands)
        reason = isnothing(unknown) ? "offline_recovery_only" : "outcome_unknown"
        command = isnothing(unknown) ? nothing : commands[unknown]["command_id"]
        status = :blocked
        group = state.groups[state.pending]
        prior = get(saved,group.origin,nothing)
        if isnothing(unknown) && !isnothing(prior) &&
                get(prior,"status",nothing) in ("blocked","interrupted") &&
                get(prior,"last_event",nothing) == group.last_event &&
                get(prior,"receipts",nothing) == group.receipts &&
                get(prior,"action",nothing) == group.action &&
                get(prior,"reason",nothing) isa String
            reason = prior["reason"]
            command = get(prior,"blocked_command",nothing)
            status = Symbol(prior["status"])
        end
        persist_effect_confirmation!(store,interrupt_effect_confirmation!(state,reason;command,status))
    end
    return (;groups=length(state.groups),completed=count(g->g.status == :completed,values(state.groups)),
        unfinished=count(g->g.status != :completed,values(state.groups)),online_resume=false)
end

