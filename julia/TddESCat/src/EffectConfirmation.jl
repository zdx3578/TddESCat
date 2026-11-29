"""A seed intervention and its two consecutive, identical public actions."""
mutable struct EffectSeries
    action::PublicActionKey
    frame::Matrix{UInt8}
    available::Vector{Int}
    response::NamedTuple
    footprint::BitMatrix
    reads::Vector{String}
    ancestors::Vector{String}
    judgments::Vector{Symbol}
    stage::Symbol
    transfer_ready::Bool
    local_candidates::Set{String}
    transfer_candidates::Set{String}
end

mutable struct EffectComparisons
    pending::Union{Nothing,EffectSeries}
    completed::Vector{EffectSeries}
    indexed::Set{Tuple}
    tested::Set{Tuple}
end
EffectComparisons() = EffectComparisons(nothing,EffectSeries[],Set{Tuple}(),Set{Tuple}())

# The signature retains signed pigment changes and their order across frames.
# A single origin for the whole trace preserves relative motion between phases.
function confirmation_response(before,after)
    initial = last(before.frames)
    footprint = falses(size(initial))
    gained = sort(setdiff(after.available_actions,before.available_actions))
    lost = sort(setdiff(before.available_actions,after.available_actions))
    if any(f->size(f)!=size(initial),after.frames)
        return (;changed=true,pattern=nothing,origin=nothing,gained,lost),footprint
    end
    prior = initial
    phases = Vector{Vector{NTuple{4,Int}}}()
    for frame in after.frames
        cells = NTuple{4,Int}[]
        for i in CartesianIndices(frame)
            old,new = prior[i],frame[i]
            old == new && continue
            footprint[i] = true
            push!(cells,(i[2]-1,i[1]-1,Int(old),Int(new)))
        end
        isempty(cells) || push!(phases,cells)
        prior = frame
    end
    changed = !isempty(phases) || !isempty(gained) || !isempty(lost)
    origin = isempty(phases) ? (0,0) : first(first(phases))[1:2]
    # Coordinates fit -63:63. Zero marks a new phase at a cell boundary.
    bytes = UInt8[]
    for cells in phases
        push!(bytes,0)
        for (x,y,old,new) in cells
            append!(bytes,(x-origin[1]+64,y-origin[2]+64,old,new))
        end
    end
    return (;changed,pattern=content_hash(bytes),origin,gained,lost),footprint
end

function compare_response(expected,actual)
    !actual.changed && return :no_change
    (isnothing(expected.pattern) || isnothing(actual.pattern)) && return :unresolved
    if expected.pattern != actual.pattern || expected.gained != actual.gained || expected.lost != actual.lost
        return :different
    end
    return actual.origin == expected.origin ? :same_at_origin : :same_displaced
end

# Match one changed cell first, then a recoloring of one intact connected region.
# Exclude the seed's response footprint to keep a consequence of that action
# from being called an independent external condition.
function single_visible_condition(series,frame,groups)
    size(series.frame) == size(frame) || return nothing
    point = nothing
    pigments = (0,0)
    count = 0
    for i in CartesianIndices(frame)
        old,new = series.frame[i],frame[i]
        old == new && continue
        series.footprint[i] && return nothing
        if count == 0
            point = (i[2]-1,i[1]-1)
            pigments = (Int(old),Int(new))
        elseif pigments != (old,new)
            return nothing
        end
        count += 1
    end
    count == 0 && return nothing
    if count > 1
        component = point_component(groups,point)
        (isnothing(component) || length(component) != count ||
            !all(cell->series.frame[cell[2]+1,cell[1]+1]==pigments[1],component)) && return nothing
        prior = point_component(public_components(series.frame),point)
        length(prior) == count || return nothing
    end
    return (;point,pigments,pixels=count)
end

function comparison_proposal(series,stage,key;condition=nothing)
    ordinal = stage == :repeat ? length(series.judgments)+1 : 0
    return (;series,action=concrete_action(key),stage,ordinal,condition)
end

function next_effect_comparison(memory,obs,groups;context,confirmation)
    series = memory.pending
    if !isnothing(series)
        # The lifecycle owner alone authorizes another public repeat. This
        # component retains response judgments and proposes later contrasts.
        isnothing(confirmation) && return nothing
        confirmation.origin == series.reads[2] &&
            action_key(confirmation.action) == series.action &&
            confirmation.ordinal == length(series.judgments)+1 ||
            error("Response comparison does not match its authorized confirmation")
        return comparison_proposal(series,:repeat,series.action)
    end
    isnothing(confirmation) || return nothing
    best = nothing
    frame = last(obs.frames)
    for study in memory.completed
        id,x,y = study.action
        id in obs.available_actions && issetequal(obs.available_actions,study.available) || continue
        size(frame) == size(study.frame) || continue
        if study.transfer_ready && frame == study.frame && id == 6
            source = point_component(groups,(x,y))
            isnothing(source) && continue
            template = shape_template(source)
            offset = (x,y) .- anchor(source)
            for group in groups
                group === source && continue
                length(group) == length(source) && shape_template(group) == template || continue
                target = (6,(anchor(group) .+ offset)...)
                (study.reads[2],:other_binding,target,context) in memory.tested && continue
                isnothing(best) && (best=comparison_proposal(study,:other_binding,target))
                break
            end
        elseif study.stage == :seed
            (study.reads[2],:one_condition,study.action,context) in memory.tested && continue
            condition = single_visible_condition(study,frame,groups)
            isnothing(condition) && continue
            if id == 6
                old = point_component(public_components(study.frame),(x,y))
                now = point_component(groups,(x,y))
                (isnothing(old) || isnothing(now) || old != now) && continue
            end
            if isnothing(best) || best.stage != :one_condition || condition.pixels < best.condition.pixels
                best = comparison_proposal(study,:one_condition,study.action;condition)
                condition.pixels == 1 && break
            end
        end
    end
    return best
end

function expected_comparison(proposal)
    expected = proposal.series.response
    if proposal.stage == :other_binding && !isnothing(expected.origin)
        displacement = action_key(proposal.action)[2:3] .- proposal.series.action[2:3]
        return merge(expected,(;rebound_origin=expected.origin .+ displacement))
    end
    return expected
end

function comparison_record(proposal,obs)
    s = proposal.series
    frame = last(obs.frames)
    drift = size(frame) == size(s.frame) ? count(i->frame[i]!=s.frame[i],eachindex(frame)) : nothing
    return (;stage=proposal.stage,ordinal=proposal.ordinal,seed=s.reads[2],action=proposal.action,
        source_action=concrete_action(s.action),reads=unique([s.ancestors;s.reads]),expected=expected_comparison(proposal),
        visible_pixels_different=drift,available_actions_different=!issetequal(s.available,obs.available_actions),
        condition=proposal.condition,local_candidates=sort!(collect(s.local_candidates)))
end

# Reuse the prospective endpoint contracts and the ordinary mechanism learner's
# pixel judgments. A partial slot forecast cannot confirm the entire transform.
function comparison_local_checks(proposal,relation)
    isnothing(relation) && return (;witnessed=String[],matched=Set{String}())
    trials = isnothing(proposal) ? () : get(proposal,:transitions,())
    complete = Set(t.key for t in trials if t.expected.known == t.expected.total && t.expected.known > 0)
    feedback = relation.feedback
    checks = isnothing(feedback) ? () : get(feedback,:transition_checks,())
    matched = Set{String}(t.key for t in checks if t.status == :established && t.key in complete)
    return (;witnessed=relation.witnessed_transitions,matched)
end

function settle_effect_comparison!(memory,before,after,proposal;remaining,context,
                                   local_checks=(witnessed=String[],matched=Set{String}()))
    obs,next = before.observation,after.observation
    action = action_key(next.action)
    ref = after.event["event_id"]
    boundary = !continuous_scene(obs,next) || next.state != "NOT_FINISHED"
    if boundary
        prior = memory.pending
        empty!(memory.completed); empty!(memory.indexed); empty!(memory.tested)
        memory.pending = nothing
        return (;status=:scene_boundary,seed=isnothing(prior) ? nothing : prior.reads[2],event=ref)
    end
    actual,footprint = confirmation_response(obs,next)
    verdict = isnothing(proposal) ? :unjudged : compare_response(proposal.series.response,actual)
    stage = isnothing(proposal) ? :seed : proposal.stage
    if stage == :other_binding && verdict in (:same_at_origin,:same_displaced)
        verdict = actual.origin == expected_comparison(proposal).rebound_origin ? :matches_rebound :
            verdict == :same_at_origin ? :same_fixed_response : :other_displacement
    end
    shared = if isnothing(proposal)
        Set{String}()
    else
        candidates = stage == :other_binding ? proposal.series.transfer_candidates : proposal.series.local_candidates
        intersect(candidates,local_checks.matched)
    end
    series = memory.pending
    if stage == :repeat
        series === proposal.series && series.action == action && proposal.ordinal == length(series.judgments)+1 ||
            error("Confirmation receipt does not match its pending intervention")
        push!(series.reads,ref)
        push!(series.judgments,verdict)
        intersect!(series.local_candidates,local_checks.matched)
    else
        isnothing(series) || error("A pending confirmation was bypassed")
        if !isnothing(proposal)
            action_key(proposal.action) == action || error("Contrast action changed")
            push!(memory.tested,(proposal.series.reads[2],stage,action,context))
        end
        actual.changed || return (;status=:no_change,stage,verdict,event=ref,matched_local=sort!(collect(shared)))
        reads = [before.event["event_id"],ref]
        # A new binding is comparable only after the controlled condition and
        # both of its subsequent repeats have reproduced the response.
        ready = stage == :one_condition && verdict in (:same_at_origin,:same_displaced) &&
            all(in((:same_at_origin,:same_displaced)),proposal.series.judgments)
        series = EffectSeries(action,last(obs.frames),copy(obs.available_actions),actual,footprint,
            reads,isnothing(proposal) ? String[] : unique([proposal.series.ancestors;proposal.series.reads]),
            Symbol[],stage,ready,Set{String}(local_checks.witnessed),
            stage == :one_condition ? shared : Set{String}())
        memory.pending = series
    end
    repeats = length(series.judgments)
    status = if repeats == 2
        reproduced = all(in((:same_at_origin,:same_displaced)),series.judgments)
        intersect!(series.transfer_candidates,series.local_candidates)
        series.transfer_ready = series.transfer_ready && reproduced || !isempty(series.transfer_candidates)
        if series.stage == :seed || series.transfer_ready
            key = (series.stage,series.action,content_hash(vec(series.frame)),size(series.frame),
                Tuple(sort(series.available)),series.response,Tuple(series.judgments),Tuple(sort!(collect(series.local_candidates))),
                Tuple(sort!(collect(series.transfer_candidates))))
            if key ∉ memory.indexed
                push!(memory.indexed,key)
                push!(memory.completed,series)
            end
        end
        :completed
    elseif remaining == 0
        :budget_exhausted
    elseif action[1] ∉ next.available_actions
        :action_unavailable
    else
        :pending
    end
    status == :pending || (memory.pending = nothing)
    return (;status,stage,verdict,event=ref,seed=series.reads[2],repeats,judgments=copy(series.judgments),actual,matched_local=sort!(collect(shared)),
        twice_supported_local=repeats == 2 ? sort!(collect(series.local_candidates)) : String[])
end

