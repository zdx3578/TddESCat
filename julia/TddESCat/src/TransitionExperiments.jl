mutable struct TransitionCandidate
    rule::EndpointTransform
    condition::TransitionCondition
    phase::Int  # zero denotes the final observation; positive indices must return to baseline
    version::String
    witnesses::Vector{String}
    observed::Dict{String,String}
    blocked::Dict{String,String}
    confirmed_contexts::Dict{Tuple{String,String},String}
    contradicted_contexts::Set{Tuple{String,String}}
    restricted::Bool
    checked::Set{String}
    supported::Bool
end

struct TransitionMemory
    candidates::Dict{String,TransitionCandidate}
    triggers::Dict{Tuple{Int,Int,String},Vector{String}}
    actions::Dict{Int,Set{PublicActionKey}}
end
TransitionMemory() = TransitionMemory(Dict(),Dict(),Dict())

function transition_binding(action,groups)
    id,x,y = action_key(action)
    id!=6 && return (;profile=primitive_profile(id),origin=(0,0))
    group = point_component(groups,(x,y))
    isnothing(group) && return nothing
    return (;profile=click_profile(group,(x,y)),origin=(x,y))
end

function transition_trials(memory,obs,action,view,context)
    binding = transition_binding(action,view.groups)
    isnothing(binding) && return NamedTuple[]
    trigger = (obs.levels_completed,action["id"],binding.profile)
    trials = NamedTuple[]
    for key in get(memory.triggers,trigger,String[])
        candidate = memory.candidates[key]
        rule = candidate.rule
        input = endpoint_input(rule,view,binding.origin)
        isnothing(input) && continue
        signature = semantic_hash(input)
        location = (signature,context)
        location in candidate.contradicted_contexts && continue
        conflicted = haskey(candidate.blocked,signature)
        local_witness = get(candidate.confirmed_contexts,location,nothing)
        guard = candidate.restricted && isnothing(local_witness) ?
            applicable_condition(candidate.condition,view,binding.origin) : nothing
        !isnothing(guard) && !guard.holds && continue
        inferred = !isnothing(guard)
        conflicted && isnothing(local_witness) && !inferred && continue
        candidate.restricted && !haskey(candidate.observed,signature) && !inferred && continue
        expected = endpoint_expectation(rule,input,view,binding.origin)
        isnothing(expected) && continue
        if candidate.phase > 0
            expected = merge(expected,(frame_index=candidate.phase-1,final_input=input))
        end
        partial = expected.known < expected.total
        contrast = signature ∉ candidate.checked && (!candidate.supported || partial)
        reads = copy(candidate.witnesses)
        seen = conflicted ? local_witness : get(candidate.observed,signature,nothing)
        isnothing(seen) || push!(reads,seen)
        conflicted && push!(reads,candidate.blocked[signature])
        scope = inferred ? :inferred_context : conflicted ? :observed_context : candidate.restricted ? :observed_input : :hypothesis
        inferred && append!(reads,guard.reads)
        unique!(reads)
        clauses = inferred ? guard.clauses : nothing
        version = candidate.restricted ? semantic_hash([candidate.version,string(scope),signature,clauses,reads]) : candidate.version
        push!(trials,(;key,version,signature,expected,contrast,scope,reads,clauses))
    end
    return trials
end

function transition_experiment(agenda,obs,decision,context)
    memory = agenda.transitions
    actions = get(memory.actions,obs.levels_completed,nothing)
    isnothing(actions) && return nothing
    # Only a still-open question can originate a dispatch. Completed hypotheses
    # remain observable when another consumer independently selects their action.
    pending(key) = !memory.candidates[key].supported || open_correspondences(memory.candidates[key].rule)
    any(((trigger,keys),)->trigger[1] == obs.levels_completed && any(pending,keys),memory.triggers) || return nothing
    view = EndpointView(last(obs.frames),decision.groups)
    candidates = unique([sort!(collect(actions));[action_key(row.action) for row in decision.ranked]])
    for key in candidates
        first(key) in obs.available_actions || continue
        observed_failure(agenda,context,key,agenda.previous) && continue
        action = concrete_action(key)
        trials = transition_trials(memory,obs,action,view,context)
        any(row->row.contrast,trials) || continue
        return (;action,intent=:test_endpoint_transform,tests=NamedTuple[],
            reads=unique!(reduce(vcat,(t.reads for t in trials))),obligation=nothing,transitions=trials)
    end
    return nothing
end

function bind_transition_trials(agenda,proposal,obs,action,groups;context=relation_context(obs))
    if !isnothing(proposal) && (hasproperty(proposal,:transitions) || proposal.intent == :test_rebound_omission)
        return proposal
    end
    actions = get(agenda.transitions.actions,obs.levels_completed,nothing)
    (isnothing(actions) || !any(k->first(k)==action["id"],actions)) && return proposal
    trials = transition_trials(agenda.transitions,obs,action,EndpointView(last(obs.frames),groups),context)
    isempty(trials) && return proposal
    isnothing(proposal) && (proposal=(;action,intent=:apply_endpoint_transform,tests=NamedTuple[],
        reads=String[],obligation=nothing))
    reads = unique([proposal.reads;reduce(vcat,(t.reads for t in trials))])
    return merge(proposal,(;reads,transitions=trials))
end

function restrict_transition!(candidate,event,signature,context)
    (signature,context) in candidate.contradicted_contexts && return
    candidate.supported = false
    empty!(candidate.checked)
    candidate.blocked[signature] = event
    push!(candidate.contradicted_contexts,(signature,context))
    candidate.restricted || push!(candidate.witnesses,event)
    candidate.restricted = true
end

function register_transition!(candidate,key,trigger,origin,input,output,context,refs,learned;created=false)
    signature = semantic_hash(input)
    updated = refine_endpoint(candidate.rule,input,output)
    if isnothing(updated)
        restrict_transition!(candidate,last(refs),signature,context)
        return :refuted
    end
    refined = updated !== candidate.rule
    if refined
        candidate.rule = updated
        candidate.version = endpoint_version(updated,key)
        append!(candidate.witnesses,refs)
        unique!(candidate.witnesses)
    end
    get!(candidate.observed,signature,last(refs))
    get!(candidate.confirmed_contexts,(signature,context),last(refs))
    if created || refined
        push!(learned,(;key,candidate.version,candidate.phase,trigger,origin,rule=candidate.rule,reads=copy(candidate.witnesses)))
    end
    return :compatible
end

function observe_transitions!(memory,prev,next,event,before_ref,proposal,groups,after_groups;context=relation_context(prev),after_regions=nothing)
    trials = isnothing(proposal) ? () : get(proposal,:transitions,())
    checks,learned,witnessed = NamedTuple[],NamedTuple[],String[]
    left,right = last(prev.frames),last(next.frames)
    if !continuous_scene(prev,next) || next.state != "NOT_FINISHED" ||
            any(frame->size(frame) != size(left),next.frames)
        for trial in trials
            push!(checks,(;trial.key,trial.version,status=:unresolved,actual=nothing))
        end
        return (;checks,learned,witnessed)
    end
    changed = left != right
    isempty(trials) && !changed && all(==(left),next.frames) && return (;checks,learned,witnessed)
    before = EndpointView(left,isnothing(groups) ? public_components(left) : groups)
    binding = transition_binding(next.action,before.groups)
    isnothing(binding) && return (;checks,learned,witnessed)
    after = changed ? EndpointView(right,isnothing(after_groups) ? public_components(right) : after_groups) : before
    stages = Dict{Int,EndpointView}(0=>after)
    function stage_view(i)
        return get!(stages,i) do
            frame = next.frames[i]
            frame == left && return before
            frame == right && return after
            parts = isnothing(after_regions) ? public_components(frame) : after_regions.frames[i].groups
            EndpointView(frame,parts)
        end
    end
    trigger = (prev.levels_completed,next.action["id"],binding.profile)
    measured = Set{String}()
    scene = Ref{Any}(nothing)
    function label!(candidate,positive)
        candidate.rule isa EdgeDisplacement || return
        isnothing(scene[]) && (scene[] = rectangle_observation(before,binding.origin))
        observe_condition!(candidate.condition,scene[],positive,context,(before_ref,event))
    end
    for trial in trials
        candidate = memory.candidates[trial.key]
        phase = candidate.phase
        if phase >= length(next.frames)
            push!(checks,(;trial.key,trial.version,phase,status=:unresolved,actual=nothing))
            continue
        end
        response = stage_view(phase)
        push!(candidate.checked,trial.signature)
        result = endpoint_agreement(candidate.rule,trial.expected,before,response)
        if phase > 0
            restored = endpoint_input(candidate.rule,after,binding.origin) == trial.expected.final_input
            result = (;status=restored ? result.status : :refuted,actual=(;intermediate=result.actual,restored))
        end
        status = result.status
        if status == :refuted
            restrict_transition!(candidate,event,trial.signature,context)
        else
            # Unchanged displays also constrain a permutation. Check even the
            # slots whose individual colors could not be forecast at dispatch.
            input = endpoint_input(candidate.rule,before,binding.origin)
            output = endpoint_input(candidate.rule,response,binding.origin)
            if isnothing(output)
                restrict_transition!(candidate,event,trial.signature,context)
                status = :refuted
            else
                fit = register_transition!(candidate,trial.key,trigger,binding.origin,input,output,
                    context,[before_ref,event],learned)
                fit == :refuted && (status = :refuted)
            end
        end
        status == :established && (candidate.supported = true)
        status != :unresolved && label!(candidate,status == :established)
        push!(measured,trial.key)
        push!(checks,(;trial.key,trial.version,phase,status,result.actual,query_status=result.status))
    end
    for phase in 0:length(next.frames)-1
        phase == 0 && !changed && continue
        if phase > 0
            frame = next.frames[phase]
            (frame == left || frame == right || (phase > 1 && frame == next.frames[phase-1])) && continue
        end
        for example in endpoint_examples(before,stage_view(phase),binding.origin)
            if phase > 0 && endpoint_input(example.rule,after,binding.origin) != example.input
                continue
            end
            key = phase == 0 ? semantic_hash([trigger,example.identity]) :
                semantic_hash([trigger,example.identity,"returned_at_end",phase])
            if key in measured
                memory.candidates[key].supported && push!(witnessed,key)
                continue
            end
            created = !haskey(memory.candidates,key)
            candidate = get!(memory.candidates,key) do
                push!(get!(Vector{String},memory.triggers,trigger),key)
                push!(get!(Set{PublicActionKey},memory.actions,prev.levels_completed),action_key(next.action))
                TransitionCandidate(example.rule,TransitionCondition(),phase,key,[before_ref,event],Dict(),Dict(),Dict(),Set(),false,Set(),false)
            end
            fit = register_transition!(candidate,key,trigger,binding.origin,example.input,example.output,
                context,[before_ref,event],learned;created)
            fit == :compatible && push!(witnessed,key)
            label!(candidate,fit == :compatible)
        end
    end
    return (;checks,learned,witnessed)
end

