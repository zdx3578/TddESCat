# Public trial history is the durable log. The local index is a derived view,
# never checkpointed or shared across runs. A restart rebuilds it from the exact
# predecessor chain, before any action/color/component training projection.
const COMMON_ACTION_VERSION=5

function adjacent_trial_continuous(trial)
    sample=trial.sample
    pattern=isnothing(trial.effects) ? nothing : trial.effects.pattern
    !isnothing(pattern) && pattern.event==sample.event_id && pattern.before==sample.before_id &&
        pattern.boundary==:continuous && 1<=sample.action<=6 && trial.action["id"]==sample.action &&
        !isnothing(pattern.public_before) && pattern.public_before.state=="NOT_FINISHED" &&
        pattern.public_after.state=="NOT_FINISHED" && !isempty(pattern.windows) &&
        all(window->window.alignment==:aligned && window.before_size==window.after_size==size(sample.before),
            pattern.windows)
end

function adjacent_from_receipt(pattern,command,prior,observed)
    windows=Vector{AdjacentEffects.Edit}[]
    for window in pattern.windows
        window.alignment==:aligned && length(window.edits)%4==0 || error("invalid aligned edits")
        rows=AdjacentEffects.Edit[]
        for offset in 1:4:length(window.edits)
            push!(rows,ntuple(index->Int(window.edits[offset+index-1]),4))
        end
        push!(windows,rows)
    end
    change,current=AdjacentEffects.transition(pattern.event,pattern.before,command,prior,windows)
    current==observed || error("adjacent edits do not reconstruct the actual endpoint")
    change
end

function refresh_adjacent!(memory,knowledge,before)
    invalid=knowledge.dependencies.invalid
    (isnothing(memory.previous) || !isdisjoint(memory.seen,invalid)) && AdjacentEffects.boundary!(memory)
    cursor=before
    pending=PublicTrial[]
    for trial in Iterators.reverse(knowledge.trials)
        !isnothing(memory.previous) && memory.previous.event==cursor && break
        trial.sample.event_id==cursor && adjacent_trial_continuous(trial) || break
        push!(pending,trial)
        cursor=trial.sample.before_id
    end
    if !isnothing(memory.previous) && memory.previous.event!=cursor
        AdjacentEffects.boundary!(memory)
    end
    for trial in Iterators.reverse(pending)
        sample=trial.sample
        if sample.event_id in invalid || sample.before_id in invalid
            # Omit only the withdrawn source and its incident edges. Keep
            # disjoint banks from this continuous segment. Never bridge a hole.
            memory.previous=nothing
            memory.history=AdjacentEffects.CommonHistory()
            memory.last_report=(;)
            continue
        end
        change=adjacent_from_receipt(trial.effects.pattern,action_key(trial.action),sample.before,sample.after)
        AdjacentEffects.observe!(memory,change,sample.before;menu=trial.effects.pattern.public_before.available_actions)
    end
    memory
end

function adjacent_selection(memory,knowledge,entry,ranked;locked)
    before=entry.event["event_id"]
    refresh_adjacent!(memory,knowledge,before)
    baseline=first(ranked)
    uncommitted(row)=row.rank==baseline.rank && isnothing(row.follow) && isnothing(row.experiment) &&
        isnothing(row.chosen) && 1<=row.action["id"]<=6
    choices=locked || !uncommitted(baseline) ? [baseline] : filter(uncommitted,ranked)
    decision=AdjacentEffects.choose(memory,last(entry.observation.frames),action_key.(getproperty.(choices,:action)))
    (;item=choices[decision.index],decision.route)
end

function adjacent_commitment(memory,entry,action,proposal,source;control=nothing)
    command=action_key(action)
    # Other services can supersede our proposal. Always forecast the final
    # command on its own prefix; never score the unissued action.
    frame=last(entry.observation.frames)
    base=AdjacentEffects.freeze(memory,frame,command)
    common=AdjacentEffects.common_forecast(memory.history,frame,command,entry.observation.available_actions)
    combination=AdjacentEffects.joint_prediction(base,common)
    forecast=AdjacentEffects.apply_common(base,common;decision=combination)
    route=proposal.route
    adopted=route.changed && route.proposal==command && source==:base
    reads=union(route.reads,forecast.reads)
    isnothing(control) || union!(reads,get(control,:sources,String[]))
    if !isnothing(common)
        union!(reads,common.rule.sources)
        isnothing(common.rule.condition) || union!(reads,common.rule.condition.rejected)
    end
    (;version=COMMON_ACTION_VERSION,before=entry.event["event_id"],forecast,route,adopted,
        common,combination,control,history=memory.history.last,derived_from=memory.last_report,reads=sort!(reads))
end

function adjacent_settlement(frozen,entry,resulting,pattern,boundary)
    command=action_key(resulting.observation.action)
    frozen.before==entry.event["event_id"]==pattern.before && pattern.event==resulting.event["event_id"] &&
        command==frozen.forecast.command || error("different action or predecessor for adjacent forecast")
    counts=[window.alignment==:aligned ? length(window.edits)÷4 : nothing for window in pattern.windows]
    prior=last(entry.observation.frames)
    frames=resulting.observation.frames
    concrete=AdjacentEffects.action_frame_diff(pattern.event,pattern.before,command,prior,frames;
        boundary=boundary.history,menu=entry.observation.available_actions,
        progress=(entry.observation.levels_completed,resulting.observation.levels_completed))
    AdjacentEffects.replay(concrete;visit=(k,image)->image==frames[k] || error("lost public window"))
    evidence=AdjacentEffects.pattern_counts(concrete)
    motion=AdjacentEffects.settle_motion(get(frozen,:common,nothing),prior,frames)
    control=CommonControl.settle(get(frozen,:control,nothing),concrete,frames)
    if boundary.history!=:continuous
        return (;status=String(boundary.history),counts,frozen.adopted,target_hit=nothing,evidence,motion,control)
    end
    change=adjacent_from_receipt(pattern,command,prior,last(resulting.observation.frames))
    earlier=prior
    length(change.windows)==length(resulting.observation.frames) || error("incomplete action windows")
    for (window,frame) in zip(change.windows,resulting.observation.frames)
        window==AdjacentEffects.edits(earlier,frame) || error("lost intermediate action change")
        earlier=frame
    end
    score=AdjacentEffects.settle(frozen.forecast,change)
    actual=Set(change.endpoint)
    target_hit=frozen.adopted && !isempty(frozen.route.target) &&
        all(row->Base.tail(row) in actual,frozen.route.target)
    (;status="settled",counts,score...,frozen.adopted,target_hit,evidence,motion,control)
end
