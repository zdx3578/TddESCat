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

mutable struct TransitionMemory
    candidates::Dict{String,TransitionCandidate}
    triggers::Dict{Tuple{Int,Int,String},Vector{String}}
    actions::Dict{Int,Set{PublicActionKey}}
    readings::Dict{Tuple,Dict{String,NamedTuple}}
    frontiers::Dict{Tuple,ScalarFrontier}
    cursor::Int
    support_queue::Vector{SupportFrontier}
    support_observations::Dict{Tuple,Dict{String,NamedTuple}}
    support_turn::Bool
    source_parts::Dict{Tuple,Vector{String}}
    joint_frontier::Vector{NamedTuple}
    joint_turn::Bool
end
TransitionMemory() = TransitionMemory(Dict(),Dict(),Dict(),Dict(),Dict(),0,SupportFrontier[],Dict(),true,Dict(),NamedTuple[],false)

function remember_endpoint!(memory,rule,trigger,phase,input,output,context,refs,observation)
    (isnothing(input) || isnothing(output) || !(rule isa EdgeTransform)) && return nothing
    scope = (trigger,phase,rule.color,rule.edge,rule.fixed)
    rows = get!(Dict{String,NamedTuple},memory.readings,scope)
    rows[last(refs)] = (;input,output,context,refs,observation)
    frontier = get!(ScalarFrontier,memory.frontiers,scope)
    observe_scalar!(frontier,last(refs),input[rule.edge],output[rule.edge])
    return rows
end

function replay_endpoint!(candidate,rows,current)
    isnothing(rows) && return
    for (event,row) in rows
        current == event && continue
        signature = semantic_hash(row.input)
        fits = !isnothing(refine_endpoint(candidate.rule,row.input,row.output))
        if fits
            get!(candidate.observed,signature,event)
            get!(candidate.confirmed_contexts,(signature,row.context),event)
        else
            restrict_transition!(candidate,event,signature,row.context)
        end
        observe_condition!(candidate.condition,row.observation,fits,row.context,row.refs)
    end
end

function expand_scalar_transitions!(memory,work)
    isempty(memory.frontiers) && return nothing
    scopes = sort!(collect(keys(memory.frontiers));by=repr)
    memory.cursor = mod(memory.cursor,length(scopes))+1
    scope = scopes[memory.cursor]
    trigger,phase,color,edge,fixed = scope
    rows = memory.readings[scope]
    frontier = memory.frontiers[scope]
    added = String[]
    for expr in advance_scalar!(frontier,work)
        key = semantic_hash([trigger,phase,color,edge,fixed,"integer-program",string(expr.code)])
        haskey(memory.candidates,key) && continue
        rule = EdgeExpression(color,edge,fixed,expr)
        reads = unique([ref for row in values(rows) for ref in row.refs])
        candidate = TransitionCandidate(rule,TransitionCondition(),phase,key,reads,Dict(),Dict(),Dict(),Set(),false,Set(),false)
        replay_endpoint!(candidate,rows,nothing)
        push!(get!(Vector{String},memory.triggers,trigger),key)
        memory.candidates[key] = candidate
        push!(added,key)
    end
    return (;scope,added,frontier=scalar_checkpoint(frontier))
end

function queue_supports!(memory,before,after,trigger,phase,origin,event,previous,context)
    archive = get!(Dict{String,NamedTuple},memory.support_observations,(trigger,phase))
    haskey(archive,event) && return
    archive[event] = (;previous,context,origin,before=before.frame,after=after.frame)
    batch = support_frontiers(before,after,trigger,phase,origin,event,previous,context)
    append!(memory.support_queue,batch)
    if trigger[2]==6
        general = (trigger[1],trigger[2],"public-role-intervention")
        rows = get!(Dict{String,NamedTuple},memory.support_observations,(general,phase))
        rows[event] = archive[event]
        for f in batch
            push!(memory.support_queue,SupportFrontier(f.event,f.previous,f.context,general,f.phase,f.origin,
                f.before,f.after,f.source_color,f.target_color,f.atoms,f.seeds,f.operations,0,0))
        end
    end
end

function offer_joint_subsets!(memory,scope,key)
    parts = get!(Vector{String},memory.source_parts,scope)
    key in parts && return
    rule = memory.candidates[key].rule
    others = [k for k in parts if let r=memory.candidates[k].rule
        (r.input_color,r.query_color)!=(rule.input_color,rule.query_color)
    end]
    push!(parts,key)
    isempty(others) || push!(memory.joint_frontier,(;scope,key,others,subset=big(1)))
end

function next_joint_support!(memory)
    cursor = popfirst!(memory.joint_frontier)
    selected = [k for (i,k) in pairs(cursor.others) if !iszero(cursor.subset & (big(1)<<(i-1)))]
    if cursor.subset+1 < big(1)<<length(cursor.others)
        push!(memory.joint_frontier,merge(cursor,(subset=cursor.subset+1,)))
    end
    keys = sort!([selected;cursor.key])
    parts = [memory.candidates[k].rule for k in keys]
    allunique((r.input_color,r.query_color) for r in parts) || return nothing
    return (;rule=JointSupportTransform(parts),scope=cursor.scope)
end

function expand_support_transitions!(memory,work)
    added = String[]
    views = IdDict{Matrix{UInt8},EndpointView}()
    ground(frame) = get!(() -> EndpointView(frame,public_components(frame)),views,frame)
    for _ in 1:work
        isempty(memory.support_queue) && isempty(memory.joint_frontier) && break
        if !isempty(memory.joint_frontier) && (isempty(memory.support_queue) || memory.joint_turn)
            memory.joint_turn=false
            next=next_joint_support!(memory)
            isnothing(next) && continue
            rule=next.rule
            trigger,phase,source=next.scope
        else
            memory.joint_turn=true
            f = popfirst!(memory.support_queue)
            rule = next_support_rule!(f)
            isnothing(rule) && continue
            push!(memory.support_queue,f)
            trigger,phase,source=f.trigger,f.phase,f.event
        end
        bank = memory.support_observations[(trigger,phase)]
        observation = bank[source]
        key = semantic_hash([trigger,phase,"support-expression",support_syntax(rule)])
        if haskey(memory.candidates,key)
            rule isa SupportTransform && offer_joint_subsets!(memory,(trigger,phase,source),key)
            continue
        end
        before,after = ground(observation.before),ground(observation.after)
        input = endpoint_input(rule,before,observation.origin)
        isnothing(input) && continue
        expected = endpoint_expectation(rule,input,before,observation.origin)
        isnothing(expected) && continue
        replay = endpoint_agreement(rule,expected,before,after)
        replay.status==:established && replay.actual.changed || continue
        candidate = TransitionCandidate(rule,TransitionCondition(),phase,key,[observation.previous,source],
            Dict(),Dict(),Dict(),Set(),false,Set(),false)
        for (event,row) in bank
            b,a = ground(row.before),ground(row.after)
            x = endpoint_input(rule,b,row.origin)
            isnothing(x) && continue
            claim = endpoint_expectation(rule,x,b,row.origin)
            isnothing(claim) && continue
            v = endpoint_agreement(rule,claim,b,a).status
            signature = semantic_hash(x)
            if v==:refuted
                restrict_transition!(candidate,event,signature,row.context)
            elseif v==:established
                get!(candidate.observed,signature,event)
                get!(candidate.confirmed_contexts,(signature,row.context),event)
            end
        end
        memory.candidates[key] = candidate
        push!(get!(Vector{String},memory.triggers,trigger),key)
        rule isa SupportTransform && offer_joint_subsets!(memory,(trigger,phase,source),key)
        push!(added,key)
    end
    return added
end

function expand_transition_frontier!(memory,work)
    positive_integer(work) || throw(ArgumentError("Invalid synthesis work"))
    support_work = isempty(memory.support_queue) && isempty(memory.joint_frontier) ? 0 : isempty(memory.frontiers) ? work :
        div(work,2)+Int(isodd(work) && memory.support_turn)
    memory.support_turn = !memory.support_turn
    scalar = work>support_work ? expand_scalar_transitions!(memory,work-support_work) : nothing
    support = expand_support_transitions!(memory,support_work)
    isnothing(scalar) && isempty(support) && return nothing
    isnothing(scalar) && return (;scope="support",frontier=nothing,added=support)
    return merge(scalar,(added=[scalar.added;support],))
end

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
    transferable = (obs.levels_completed,action["id"],"public-role-intervention")
    keys = unique([get(memory.triggers,trigger,String[]);get(memory.triggers,transferable,String[])])
    for key in keys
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
        push!(trials,(;key,version,signature,expected,contrast,scope,reads,clauses,edge=rule isa EdgeTransform ? rule.edge : 0))
    end
    return trials
end

function transition_separation(trials)
    groups = Dict{Tuple,Vector{Any}}()
    for trial in trials
        claim = trial.expected
        if get(claim,:kind,nothing) in (:support_transform,:joint_support)
            parts = hasproperty(claim,:claims) ? claim.claims : (claim,)
            for part in parts,(x,y,positive,value) in part.cells
                query = (:support,x,y,part.query_color,get(claim,:frame_index,-1))
                answer = positive==1 && value==part.query_color
                push!(get!(Vector{Any},groups,query),answer)
            end
            continue
        end
        hasproperty(claim,:box) || continue
        query = (trial.signature,claim.source,claim.color,get(claim,:frame_index,-1),get(trial,:edge,0))
        push!(get!(Vector{Any},groups,query),claim.box)
    end
    return maximum((length(outputs)-maximum(count(==(v),outputs) for v in unique(outputs))
        for outputs in values(groups));init=0)
end

function transition_experiment(agenda,obs,decision,context)
    memory = agenda.transitions
    actions = get(memory.actions,obs.levels_completed,Set{PublicActionKey}())
    # Only a still-open question can originate a dispatch. Completed hypotheses
    # remain observable when another consumer independently selects their action.
    view = EndpointView(last(obs.frames),decision.groups)
    ranked = Dict(action_key(row.action)=>row for row in decision.ranked)
    candidates = unique([sort!(collect(actions));[action_key(row.action) for row in decision.ranked]])
    best = nothing
    for key in candidates
        first(key) in obs.available_actions || continue
        observed_failure(agenda,context,key,agenda.previous) && continue
        action = concrete_action(key)
        trials = transition_trials(memory,obs,action,view,context)
        item = get(ranked,key,nothing)
        measurements = isnothing(item) ? () : get(item,:meter_predictions,())
        separation = max(transition_separation(trials),measurement_separation(measurements))
        separation > 0 || any(row->row.contrast,trials) || continue
        if isnothing(best) || separation > best.separation
            reads = unique([ref for t in (trials...,measurements...) for ref in t.reads])
            best = (;action,intent=:test_endpoint_transform,tests=NamedTuple[],separation,
                reads,obligation=nothing,transitions=trials,measurements)
        end
    end
    return best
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
    if !changed
        archive = get!(Dict{String,NamedTuple},memory.support_observations,(trigger,0))
        row = get!(archive,event,(previous=before_ref,context,origin=binding.origin,before=left,after=right))
        if trigger[2]==6
            general = (trigger[1],trigger[2],"public-role-intervention")
            get!(Dict{String,NamedTuple},memory.support_observations,(general,0))[event]=row
        end
        isempty(trials) && all(==(left),next.frames) && return (;checks,learned,witnessed)
    end
    measured = Set{String}()
    scene = Ref{Any}(nothing)
    function label!(candidate,positive)
        candidate.rule isa EdgeTransform || return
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
        result = endpoint_agreement(candidate.rule,trial.expected,before,response)
        if phase > 0
            final_input = endpoint_input(candidate.rule,after,binding.origin)
            restored = isnothing(final_input) ? nothing : final_input == trial.expected.final_input
            result = (;status=isnothing(restored) ? :unresolved : restored ? result.status : :refuted,
                actual=(;intermediate=result.actual,restored))
        end
        status = result.status
        if candidate.rule isa EdgeTransform && status != :unresolved
            isnothing(scene[]) && (scene[] = rectangle_observation(before,binding.origin))
            remember_endpoint!(memory,candidate.rule,trigger,phase,endpoint_input(candidate.rule,before,binding.origin),
                endpoint_input(candidate.rule,response,binding.origin),context,[before_ref,event],scene[])
        end
        if status == :refuted
            restrict_transition!(candidate,event,trial.signature,context)
        elseif candidate.rule isa Union{SupportTransform,JointSupportTransform} && status==:established
            get!(candidate.observed,trial.signature,event)
            get!(candidate.confirmed_contexts,(trial.signature,context),event)
        elseif status != :unresolved || candidate.rule isa SlotTransfer
            # Unchanged displays also constrain a permutation. Check even the
            # slots whose individual colors could not be forecast at dispatch.
            input = endpoint_input(candidate.rule,before,binding.origin)
            output = endpoint_input(candidate.rule,response,binding.origin)
            if isnothing(output)
                status = :unresolved
            else
                fit = register_transition!(candidate,trial.key,trigger,binding.origin,input,output,
                    context,[before_ref,event],learned)
                fit == :refuted && (status = :refuted)
            end
        end
        status == :unresolved || push!(candidate.checked,trial.signature)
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
        target = stage_view(phase)
        if phase==0 || right==left
            queue_supports!(memory,before,target,trigger,phase,binding.origin,event,before_ref,context)
            push!(get!(Set{PublicActionKey},memory.actions,prev.levels_completed),action_key(next.action))
        end
        for example in endpoint_examples(before,target,binding.origin)
            if phase > 0 && endpoint_input(example.rule,after,binding.origin) != example.input
                continue
            end
            key = phase == 0 ? semantic_hash([trigger,example.identity]) :
                semantic_hash([trigger,example.identity,"returned_at_end",phase])
            if key in measured
                memory.candidates[key].supported && push!(witnessed,key)
                continue
            end
            if example.rule isa EdgeTransform
                isnothing(scene[]) && (scene[] = rectangle_observation(before,binding.origin))
            end
            rows = remember_endpoint!(memory,example.rule,trigger,phase,example.input,example.output,
                context,[before_ref,event],scene[])
            created = !haskey(memory.candidates,key)
            candidate = get!(memory.candidates,key) do
                push!(get!(Vector{String},memory.triggers,trigger),key)
                push!(get!(Set{PublicActionKey},memory.actions,prev.levels_completed),action_key(next.action))
                TransitionCandidate(example.rule,TransitionCondition(),phase,key,[before_ref,event],Dict(),Dict(),Dict(),Set(),false,Set(),false)
            end
            created && replay_endpoint!(candidate,rows,event)
            fit = register_transition!(candidate,key,trigger,binding.origin,example.input,example.output,
                context,[before_ref,event],learned;created)
            fit == :compatible && push!(witnessed,key)
            label!(candidate,fit == :compatible)
        end
    end
    return (;checks,learned,witnessed)
end

