struct JointTrialAssessment
    verdict::Truth
    roles::Vector{NamedTuple}
    meter_scope::Union{Nothing,Tuple}
    ports::Vector{Truth}
end

# An intervention may have refuted only the combination. A legacy assessment
# and a joint-only answer both carry no port labels.
JointTrialAssessment(verdict,roles,scope)=JointTrialAssessment(verdict,roles,scope,Truth[])

struct PublicTrial
    sample::MotionExample
    action::Dict{String,Int}
    effects::Union{Nothing,PublicEffects}
    assessments::IdDict{JointMechanism,Union{Nothing,JointTrialAssessment}}
    role_trials::IdDict{JointMechanism,Vector{NamedTuple}}
    cache_inputs::IdDict{JointMechanism,String}
end

PublicTrial(sample,action,effects,assessments,roles)=PublicTrial(sample,action,effects,assessments,roles,IdDict())
PublicTrial(sample,action,effects) = PublicTrial(sample,action,effects,IdDict(),IdDict())
PublicTrial(sample,action) = PublicTrial(sample,action,nothing)

struct ActiveMechanism
    rule::JointMechanism
    condition::GuardSearch
    counterexamples::Vector{String}
    unknown::Vector{String}
    meter_scopes::Set{Tuple}
    port_conditions::Dict{Tuple{PublicActionKey,Int},NamedTuple}
end

ActiveMechanism(rule,condition,refuted,unknown) = ActiveMechanism(rule,condition,refuted,unknown,Set{Tuple}())
ActiveMechanism(rule,condition,refuted,unknown,scopes) =
    ActiveMechanism(rule,condition,refuted,unknown,scopes,Dict{Tuple{PublicActionKey,Int},NamedTuple}())

include("ContrastOrigins.jl")
include("PortConditions.jl")

trial_domain(obs) = (obs.game_id,obs.levels_completed,size(last(obs.frames)))

# A reader is owned by a frozen batch of trials. Only physical frame
# measurements are shared across rules. In particular, trial verdicts still
# depend on the exact (possibly newly refined) mechanism.
mutable struct TrialFrameReader
    parts::IdDict{Matrix{UInt8},NamedTuple{(:groups,:owner),Tuple{Vector{MotionShape},Matrix{Int}}}}
    measured::IdDict{Matrix{UInt8},NamedTuple{(:groups,:enclosure),Tuple{Vector{MotionShape},Vector{Any}}}}
    keys::GuardKeys
    requests::Int
    clicks::IdDict{MotionShape,Dict{Pixel,String}}
    click_requests::Int
    supports::IdDict{MotionShape,NamedTuple}
    support_requests::Int
    support_builds::Int
    scenes::IdDict{Matrix{UInt8},RelationNumericInputs}
    role_postings::IdDict{Matrix{UInt8},RolePostings}
    role_requests::Int
end

function trial_component_reader(seed_frame=nothing,seed_regions=nothing)
    reader=TrialFrameReader(IdDict(),IdDict(),GuardKeys(),0,IdDict(),0,IdDict(),0,0,IdDict(),IdDict(),0)
    if !isnothing(seed_regions)
        reader.parts[seed_frame]=(;seed_regions.groups,seed_regions.owner)
    end
    return reader
end
(reader::TrialFrameReader)(frame)=get!(() -> color_components(frame),reader.parts,frame)

# Each view indexes the same ordered physical groups (or their enclosed
# targets) throughout this frozen frame. Only the postings can be shared.
# An invocation still binds the current template, position and competitors.
function trial_role_index(reader,frame)
    reader isa TrialFrameReader || return nothing
    reader.role_requests+=1
    postings=get!(RolePostings,reader.role_postings,frame)
    EffectRoleIndex(IdDict(),postings,nothing,NamedTuple[])
end

# Scope tests need only the visible support and point in this frozen
# batch. No click verdict, association or prediction is shared across rules.
function trial_click_profile(reader::TrialFrameReader,support,point)
    reader.click_requests+=1
    profiles=get!(Dict{Pixel,String},reader.clicks,support)
    return get!(() -> click_profile(support,point),profiles,point)
end

# A training rule and an observed trial can each be tested against many
# other partners. Only the occupied cells and colours determine this grid.
# Rebind the actual point on every use and never retain a match or verdict.
function trial_click_binding(reader::TrialFrameReader,support,point)
    reader.support_requests+=1
    previous=get(reader.supports,support,nothing)
    if isnothing(previous) || previous.cells!=support
        previous=(;cells=copy(support),signature=click_support_signature(support))
        reader.supports[support]=previous
        reader.support_builds+=1
    end
    click_role_signature(previous.signature,point)
end

# The original owner matrix indexes the unsorted physical groups. The
# later enclosure sort changes neither a component nor its membership.
function trial_click_support(reader,frame,point)
    regions=reader(frame)
    x,y=point
    checkbounds(Bool,regions.owner,y+1,x+1) || return nothing
    regions.groups[regions.owner[y+1,x+1]]
end

function trial_click_inputs(reader,rule,groups,action;frame=nothing)
    reader isa TrialFrameReader && rule.action_id==6 && !isnothing(rule.click) &&
        any(e->e.family!=:selection,rule.effects) || return nothing,nothing
    point=(action["x"],action["y"])
    support=isnothing(frame) ? point_component(groups,point) : trial_click_support(reader,frame,point)
    isnothing(support) && return (;support=nothing),nothing
    return trial_click_binding(reader,support,point),
           trial_click_binding(reader,rule.click.support,rule.click.point)
end

function trial_click_matches(reader,scope,trial,groups=nothing)
    isnothing(scope) && return false
    if reader isa TrialFrameReader
        id,x,y=action_key(trial.action)
        id==6 || return false
        regions=reader(trial.sample.before)
        checkbounds(Bool,regions.owner,y+1,x+1) || return false
        support=regions.groups[regions.owner[y+1,x+1]]
        return trial_click_profile(reader,support,(x,y)) == trial_click_profile(reader,scope.support,scope.point)
    end
    binding=transition_binding(trial.action,isnothing(groups) ? public_components(trial.sample.before) : groups)
    return !isnothing(binding) && binding.profile==click_profile(scope.support,scope.point)
end

function trial_measurements(frame,reader)
    if reader isa TrialFrameReader
        reader.requests+=1
        return get!(reader.measured,frame) do
            groups=sort!(copy(reader(frame).groups);by=public_component_order)
            (;groups,enclosure=enclosure_pairs(groups))
        end
    end
    groups=isnothing(reader) ? public_components(frame) : trial_public_components(frame,reader)
    return (;groups,enclosure=enclosure_pairs(groups))
end

function report_trial_work!(reader)
    if reader.role_requests>0
        count_work!("trial_role_index_requests",reader.role_requests)
        count_work!("trial_role_index_frames",length(reader.role_postings))
        count_work!("trial_role_index_views",sum(length,values(reader.role_postings);init=0))
    end
    if reader.click_requests>0
        computed=sum(length,values(reader.clicks);init=0)
        count_work!("historical_click_profiles",computed)
        count_work!("historical_click_profiles_skipped",reader.click_requests-computed)
    end
    if reader.support_requests>0
        count_work!("historical_click_support_builds",reader.support_builds)
        count_work!("historical_click_support_reuses",reader.support_requests-reader.support_builds)
    end
    count_work!("guard_key_serializations",length(reader.keys.encoded))
    count_work!("guard_key_serializations_skipped",reader.keys.requests-length(reader.keys.encoded))
    count_work!("historical_frame_measurements",length(reader.measured))
    count_work!("historical_frame_measurements_skipped",reader.requests-length(reader.measured))
end

# Effect bindings can outlive the component reader. Keep their shapes owned
# and keep the original group order associated with the owner matrix.
trial_public_components(frame,components) = sort!(copy.(components(frame).groups);by=public_component_order)

function activate_trial_domain!(knowledge,obs,limits)
    domain = trial_domain(obs)
    domain == knowledge.trial_scope && return
    if !isnothing(knowledge.trial_scope)
        # A cold RESET has no prior domain. Defer compilation of the complete
        # refit until a real boundary is crossed.
        Base.invokelatest(refit_trial_domain!,knowledge,domain,limits)
    end
    knowledge.trial_scope = domain
end

function refit_trial_domain!(knowledge,domain,limits)
    knowledge.trial_archive[knowledge.trial_scope] = knowledge.trials
    knowledge.condition_archive[knowledge.trial_scope] = knowledge.observed_conditions
    knowledge.trials = pop!(knowledge.trial_archive,domain,PublicTrial[])
    knowledge.observed_conditions = pop!(knowledge.condition_archive,domain,Dict{String,ActiveMechanism}())
    frame_components=trial_component_reader()
    knowledge.active = [fit_joint_condition(rule,knowledge.trials,limits;knowledge,association_scope=domain,
        frame_components) for rule in knowledge.rules]
    return nothing
end

function prior_trials(config)
    directory = isnothing(config.learning) ? nothing : get(config.learning,"prior_evidence",nothing)
    observations = Dict{String,PublicEffects}()
    isnothing(directory) && return (;events=Any[],pairs=Tuple[],trials=PublicTrial[],observations)
    events = Any[]
    pairs = Tuple[]
    trials = PublicTrial[]
    ids = Set{String}()
    confirmation_groups=Dict{String,Union{String,Nothing}}()
    for name in readdir(directory;join=true)
        isdir(name) && realpath(name) == name && isdir(joinpath(name,"commands")) || continue
        sources = recover_run(RunStore(name);read_only=true)
        if get(config.execution,"frozen_evaluation",false) && get(config.learning,"association",false)
            merge!(confirmation_groups,recorded_policy_groups(RunStore(name),sources))
        end
        replay_effects!(observations,[sources])
        history = Int[]
        previous = nothing
        for item in sources
            ref = item.event["event_id"]
            ref ∈ ids && error("Repeated earlier intervention")
            push!(ids,ref)
            push!(events,item.event)
            action = item.observation.action
            if action["id"] != 0
                !isnothing(previous) || error("Earlier action lacks the reset context")
                push!(pairs,(previous,item))
                push!(trials,PublicTrial(motion_example(previous,item;history),action,observations[ref]))
            end
            append_command_history!(history,previous,item)
            previous = item
        end
    end
    isempty(trials) && error("Prior evidence contains no actionable events")
    return (;events,pairs,trials,observations,confirmation_groups)
end

function initialize_trial_evidence!(knowledge,prior)
    isempty(knowledge.trials) || error("Initial trial archive already contains observations")
    merge!(knowledge.observations,prior.observations)
    append!(knowledge.trials,prior.trials)
    return knowledge
end

function discard_trial_memo!(trial,rule)
    delete!(trial.assessments,rule)
    delete!(trial.role_trials,rule)
    delete!(trial.cache_inputs,rule)
end

# A fitted rule contains its numeric search frontier. IdDict keys in a
# trial are strong references, including keys whose answer was nothing.
# Use the just-committed object graph, which excludes generated trial
# memo entries. The same id may denote several live versions at once.
function retire_trial_memos!(trials,owners)
    expired=JointMechanism[]
    examined=retired=0
    for trial in trials
        empty!(expired)
        for rule in keys(trial.cache_inputs)
            examined+=1
            haskey(owners,rule) || push!(expired,rule)
        end
        for rule in expired
            discard_trial_memo!(trial,rule)
        end
        retired+=length(expired)
    end
    examined>0 && count_work!("trial_memos_examined",examined)
    retired>0 && count_work!("trial_memos_retired",retired)
    return (;examined,retired)
end

# A direct intervention owns a label even when the same instance was
# previously evaluated. It must never enter the set of derived entries.
function record_trial_assessment!(trial,rule,answer::JointTrialAssessment)
    delete!(trial.cache_inputs,rule)
    delete!(trial.role_trials,rule)
    trial.assessments[rule]=answer
end

function refresh_trial_inputs!(trial,rule,components)
    # Explicit joint-only labels are observations, independent of a generated
    # assessment. Never turn a frozen intervention into a port label.
    if !haskey(trial.cache_inputs,rule) && haskey(trial.assessments,rule)
        return
    end
    row=trial.sample
    # Open numeric searches have mutable claims and work cursors. The numeric
    # reader already owns their memo and checks its validity at each read.
    if any(m->!isnothing(m.numeric),rule.effects)
        trial.cache_inputs[rule]="numeric"
    else
        partition(frame)=isnothing(components) ? nothing : components(frame).groups
        key=content_hash(JSON.json(Vector{UInt8},(rule,trial.action,row.before_id,row.event_id,
            row.previous_actions,row.previous_transients,size(row.before),content_hash(vec(row.before)),
            size(row.after),content_hash(vec(row.after)),partition(row.before),partition(row.after),trial.effects)))
        get(trial.cache_inputs,rule,nothing)==key && return
        trial.cache_inputs[rule]=key
    end
    delete!(trial.assessments,rule)
    delete!(trial.role_trials,rule)
end

function evaluate_joint_trial(rule, trial;frame_components=nothing,numeric_cache=nothing,joint_compiler=nothing)
    trial.action["id"] == rule.action_id || return nothing
    # A direct joint label remains authoritative even for an unbound click.
    !haskey(trial.cache_inputs,rule) && haskey(trial.assessments,rule) && return trial.assessments[rule]
    row=trial.sample
    # Geometry alone can rule out a derived assessment. Do that before
    # hashing the rule, both partitions, the response and its entire history.
    # A geometry mismatch never consumes or creates a reusable verdict.
    observed_click,trained_click=trial_click_inputs(frame_components,rule,nothing,trial.action;frame=row.before)
    if !isnothing(observed_click) &&
            (isnothing(observed_click.support) || !same_click_geometry(observed_click,trained_click))
        haskey(trial.cache_inputs,rule) && discard_trial_memo!(trial,rule)
        count_work!("trial_click_outside")
        return nothing
    end
    refresh_trial_inputs!(trial,rule,frame_components)
    return get!(trial.assessments,rule) do
        (;groups,enclosure)=trial_measurements(row.before,frame_components)
        moving=any(m->m.family==:translation,rule.effects)
        role_index=moving ? trial_role_index(frame_components,row.before) : nothing
        meters = isnothing(trial.effects) ? MeterBinding[] : trial_meters(trial.effects)
        # An assessment retains the verdict and bound roles. Ordinary
        # forecasts separately materialize the explanatory alternatives.
        inputs=if frame_components isa TrialFrameReader && numeric_cache isa TrialProgramCache
            TrialNumericInputs(numeric_cache,get!(RelationNumericInputs,frame_components.scenes,row.before))
        else
            numeric_cache
        end
        evaluation = evaluate_joint_rule(rule,row.before,groups,enclosure,trial.action;
            meters,observed_click,trained_click,role_index,relative_transfer=true,measurement_transfer=true,history=row.previous_actions,
            before_ref=row.before_id,trial_consensus_only=true,numeric_cache=inputs,joint_compiler)
        if evaluation.reason in ("competing_measurement_successors","entry_colors_out_of_scope") &&
                any(m->m.family==:measurement,rule.effects)
            return measured_motion_ports(rule,trial,evaluation.fragments,groups,frame_components;
                outside=evaluation.reason=="entry_colors_out_of_scope")
        end
        # A unique, visible mover may meet a different colour at the
        # prospective landing. Use an observed contradiction for discovery
        # without ever extending the model's predictive entry scope.
        outside=evaluation.reason=="entry_colors_out_of_scope" && length(rule.effects)==1 &&
            only(rule.effects).family==:translation && !haskey(only(evaluation.fragments),:entry_alternatives)
        assessable_binding(evaluation) || outside || return nothing
        after=trial_measurements(row.after,frame_components)
        assessed = measure_joint((model=rule,fragments=evaluation.fragments),row.after;
            effects=trial.effects,groups=after.groups,enclosure=after.enclosure,
            role_index=moving ? trial_role_index(frame_components,row.after) : nothing)
        verdict = joint_query_truth(assessed.assessments)
        outside && verdict!=disproven && return nothing
        labels=port_verdicts(evaluation.fragments,assessed.assessments)
        return JointTrialAssessment(verdict,effect_role.(evaluation.fragments),measured_scope(evaluation.fragments),labels)
    end
end

function trial_meters(effects)
    result = Dict(meter_identity(binding)=>binding for binding in effects.live_meters)
    for effect in effects.effects
        if effect.family == :count
            for b in get(effect.context,:domain,CountDomain()).exclusions
                result[meter_identity(b)] = b
            end
        end
        effect.family == :measurement && (result[effect.context.instance] = effect.context.binding)
    end
    return collect(values(result))
end

function measured_scope(fragments)
    ids = Tuple(meter_pattern(part.binding) for part in fragments if part.family == :measurement)
    isempty(ids) && return nothing
    return (ids,Tuple(part.value for part in fragments if part.family == :translation))
end

function role_contrasts(rule,trial;frame_components=nothing)
    effects = trial.effects
    (isnothing(effects) || rule.action_id != trial.action["id"] || rule.action_id == 6 ||
        length(rule.effects) != 1 || only(rule.effects).family != :translation ||
        !endpoint_effects_observed(effects) || scene_translation_unresolved(effects) ||
        haskey(effects.public_delta,"levels_completed") || haskey(effects.public_delta,"state")) &&
        return NamedTuple[]
    refresh_trial_inputs!(trial,rule,frame_components)
    return get!(trial.role_trials,rule) do
        model = only(rule.effects)
        sample = trial.sample
        groups = isnothing(frame_components) ? public_components(sample.before) : trial_public_components(sample.before,frame_components)
        shapes = model.enclosed ? [e.target for e in enclosure_pairs(groups)] : groups
        prototype = position_offsets(model.template)
        candidates = [s for s in shapes if length(s) == length(prototype) && position_offsets(s) == prototype]
        # Labels describe individual aligned roles within an actually ambiguous scene.
        length(candidates) >= 2 || return NamedTuple[]
        after = nothing
        rows = NamedTuple[]
        for shape in candidates
            delta=if isnothing(model.output_relation)
                Tuple(model.values)
            else
                value=open_effect_value(model.output_relation,shape,groups;before_ref=sample.before_id,history=sample.previous_actions)
                isnothing(value) && continue
                value.value
            end
            part = (;family=:translation,basis=shape,value=anchor(shape),expected=delta)
            destination_colors(sample.before,[part]) == rule.entry_colors || continue
            changes = [f for f in effects.effects if f.family == :translation && f.before == shape]
            verdict = if length(changes) == 1
                Tuple(only(changes).values) == delta
            elseif isempty(changes) && effects.complete && isempty(effects.residual)
                # A remaining source and absent destination are an observable non-move.
                isnothing(after) && (after = Set(public_components(sample.after)))
                target = [(x+delta[1],y+delta[2],c) for (x,y,c) in shape]
                shape in after && target ∉ after || continue
                false
            else
                continue
            end
            push!(rows,(;event=sample.event_id,before=sample.before_id,origin=part.value,color=first(shape)[3],
                verdict,pixels=Dict(role_boundary_pixels(shape,sample.before))))
        end
        rows
    end
end

function fit_role_boundary(rule,trials;frame_components=nothing)
    rows = [r for t in trials for r in role_contrasts(rule,t;frame_components)]
    positives = filter(r->r.verdict,rows)
    length(unique(r.origin for r in positives)) >= 2 && length(unique(r.event for r in positives)) >= 2 ||
        return nothing
    colors = sort!(unique(r.color for r in positives))
    negatives = filter(r->!r.verdict && r.color in colors,rows)
    isempty(negatives) && return nothing
    # Keep every equally consistent literal. An unseen pixel or disagreement
    # between surviving explanations makes the new role undecided.
    atoms = Tuple{Pixel,UInt8}[]
    for (offset,pigment) in first(positives).pixels
        all(r->get(r.pixels,offset,nothing) == pigment,positives) || continue
        all(r->haskey(r.pixels,offset) && r.pixels[offset] != pigment,negatives) || continue
        push!(atoms,(offset,pigment))
    end
    isempty(atoms) && return nothing
    reads = sort!(unique([ref for r in vcat(positives,negatives) for ref in (r.before,r.event)]))
    return (;predicate=RoleBoundary(sort!(atoms),colors,reads),support=unique(r.event for r in positives))
end

function fit_joint_condition(rule, trials, limits;frontier=nothing,knowledge=nothing,certificate=nothing,joint_compiler=nothing,
                             association_scope=isnothing(knowledge) ? nothing : knowledge.trial_scope,
                             frame_components=trial_component_reader())
    rule = refine_measurement_scope(rule,trials;work=something(get(limits,:guard_work,nothing),1),
        language=isnothing(knowledge) ? nothing : knowledge.role_language,frame_components)
    chosen = JointTrialAssessment[]
    rows = MotionExample[]
    actions = PublicActionKey[]
    numeric_cache=any(m->!isnothing(m.numeric),rule.effects) ? TrialProgramCache() : nothing
    for trial in trials
        evaluated = evaluate_joint_trial(rule,trial;frame_components,numeric_cache,joint_compiler)
        isnothing(evaluated) && continue
        push!(chosen,evaluated)
        push!(rows,trial.sample)
        push!(actions,action_key(trial.action))
    end
    ids = [row.event_id for row in rows]
    support = findall(item -> item.verdict == proven, chosen)
    broken = findall(item -> item.verdict == disproven, chosen)
    isnothing(certificate) || (certificate.support_count[]=length(support))
    unknowns = ids[findall(item -> item.verdict == unknown_truth, chosen)]
    scopes = Set{Tuple}()
    for i in support
        scope = chosen[i].meter_scope
        isnothing(scope) || push!(scopes,scope)
    end
    alternatives = Vector{MotionPredicate}[]
    role = fit_role_boundary(rule,trials;frame_components)
    if !isnothing(role)
        role_truth(i) = evaluate_predicate(role.predicate,rows[i].before,only(chosen[i].roles).binding,(0,0),())
        if all(i->role_truth(i) == proven,support) && all(i->role_truth(i) == disproven,broken)
            push!(alternatives,MotionPredicate[role.predicate])
        end
    end
    default = findfirst(e->e.family == :translation,rule.effects)
    association = get(limits,:association,false)
    local_guards = get(limits,:relation_guards,false)
    methods = guard_method_language(knowledge)
    published_only = !association && !local_guards
    if association || !isempty(support) && !isempty(broken) && (local_guards || !isnothing(methods))
        indices = sort!([support;broken])
        for slot in eachindex(rule.effects)
            bound = filter(i->checkbounds(Bool,chosen[i].roles,slot) &&
                !isnothing(chosen[i].roles[slot].relation_binding),eachindex(chosen))
            examples = [AssociationExample(rows[i],chosen[i].roles[slot].relation_binding,chosen[i].verdict) for i in bound]
            index = if association && !isnothing(knowledge)
                scoped_associations!(knowledge.association_indexes,association_scope,rule.id,slot,examples)
            end
            !isempty(support) && issubset(indices,bound) || continue
            local_sources = if !association
                sources = effect_port_guard_sources(examples)
                any(e->e.verdict==proven,sources) && any(e->e.verdict==disproven,sources) || continue
                if (local_guards || !isnothing(methods)) && !isnothing(knowledge)
                    index = scoped_association_index!(knowledge.association_indexes,association_scope,rule.id,slot)
                    if local_guards
                        sources=rank_guard_sources!(knowledge.association_indexes,association_scope,rule.id,slot,sources)
                    end
                end
                sources
            end
            operands = published_only ? () : published_guard_operands(knowledge)
            isnothing(index) && (index=AssociationIndex())
            role_proposal = if local_guards && !isnothing(local_sources)
                phase_guard_recall(association_scope,local_sources,last(examples))
            end
            query = construct_relation(examples;index,role_proposal,registered=association && !isnothing(knowledge),
                operands,port=slot,methods,local_sources,published_only,guard_scope=rule.id,joint_work=get(limits,:guard_work,nothing),
                search_history=isnothing(knowledge) ? nothing : get(knowledge.access.languages,GUARD_SEARCH_HISTORY,nothing))
            isnothing(query) && continue
            all(i->evaluate_relation_predicate(query,rows[i].before,chosen[i].roles[slot].relation_binding,
                rows[i].before_id) == chosen[i].verdict,indices) || continue
            push!(alternatives,MotionPredicate[slot == default ? query : EffectPortPredicate(slot,query)])
        end
    end
    components = [frame_components(row.before) for row in rows]
    guard_keys=frame_components isa TrialFrameReader ? frame_components.keys : GuardKeys()
    pool = effect_predicate_pool(rule,rows,chosen,support,limits;components,guard_keys,actions)
    test = cached_predicate_values((atom,i)->effect_condition_value(atom,chosen[i].roles,default,rows[i].before,rows[i].previous_actions,
        components[i],rows[i].previous_transients,rows[i].before_id))
    prior=if length(rule.effects)>1 && !isnothing(get(limits,:guard_work,nothing)) && !isnothing(knowledge)
        index=findfirst(m->m.rule.id==rule.id,knowledge.active)
        isnothing(index) ? nothing : knowledge.active[index]
    end
    port_conditions=fit_port_conditions!(pool.pool,rule,rows,chosen,actions,limits,test,guard_keys,prior;pool.origins)
    function grounded_roles()
        function role_record(m,role)
            grounding=(;family=String(m.family),m.values,role.delta,
                support=isnothing(role.binding) ? nothing : role.binding.support)
            isnothing(certificate) && return grounding
            if get(certificate,:frozen_guard,false)
                grounding=merge(grounding,(query_input=effect_role_query(m.family,role),))
            end
            isnothing(m.output_relation) || return merge(grounding,(open_output=m.output_relation.structure,))
            return grounding
        end
        return [(;before=row.before_id,default,roles=role_record.(rule.effects,out.roles))
            for (row,out) in zip(rows,chosen)]
    end
    query_scope=isnothing(certificate) ? rule.id : (;kind="open_effect_condition",definition=rule.id,
        certificate.event,certificate.queries)
    input_population = if !isdisjoint(actions[support],actions[broken])
        map(eachindex(rows)) do i
            row,out=rows[i],chosen[i]
            transients=isnothing(row.previous_transients) ? nothing : sort!(collect(row.previous_transients))
            roles=[(;role.delta,support=isnothing(role.binding) ? nothing : role.binding.support)
                for role in out.roles]
            fine=semantic_hash([size(row.before),content_hash(vec(row.before)),row.previous_actions,transients,roles])
            (;event=row.event_id,before=row.before_id,weight=1,action=actions[i],old=rule.id,fine,
                output=out.verdict==unknown_truth ? nothing : out.verdict==proven)
        end
    end
    found = search_guard_branches(ids,support,broken,pool.pool,test;frontier,query_scope,groundings=grounded_roles,max_work=get(limits,:guard_work,nothing),
        max_atoms=nothing,local_scopes=true,keep_frontier=false,certificate,input_population,guard_keys)
    # A role contrast was measured on *all* indistinguishable movers in
    # the original scene. A fit on unique movers alone did not see those
    # rivals and cannot substitute the empty guard (or a seed-only colour)
    # for the witnessed role selector.
    bound_roles=!isnothing(role) && any(terms->role.predicate in terms,alternatives)
    found.feasible && !(bound_roles && isempty(broken)) &&
        append!(alternatives,guard_alternatives(found.atoms))
    if isempty(broken) && !isempty(support) && !bound_roles
        # The unconditional explanation and each evidenced sufficient literal
        # agree at the source. A crossed context can distinguish them later.
        for atom in sort(pool.pool;by=guard_keys)
            all(i->test(atom,i)==proven,support) && push!(alternatives,MotionPredicate[atom])
        end
    end
    feasible = !isempty(alternatives)
    extra(terms) = !isnothing(role) && role.predicate in terms ? role.support : ()
    coverage = guard_coverage(ids,support,alternatives,test;extra,guard_keys)
    updated = GuardSearch(feasible ? pack_guards(alternatives,guard_keys) : MotionPredicate[],coverage.common,
        feasible ? ids[broken] : String[],feasible ? setdiff(ids[support],coverage.common) : ids[broken],
        found.complete && pool.complete,feasible,found.visited,found.frontier,coverage.separate)
    updated=bind_contrast_origins(updated,pool.origins,rows,chosen,actions,eachindex(rows),
        i->chosen[i].verdict,test,guard_keys;consumer=(;kind="joint",rule=rule.id))
    return ActiveMechanism(rule,updated,ids[broken],unknowns,scopes,port_conditions)
end

function update_joint_condition(current, rule, trial, trials, limits;knowledge=nothing,frame_components=trial_component_reader())
    if !isnothing(current) && any(e->!isnothing(e.numeric),rule.effects)
        return fit_joint_condition(current.rule,trials,limits;knowledge,frontier=current.condition.frontier,frame_components)
    end
    if length(rule.effects)==1 && !isnothing(current) && isempty(current.counterexamples) && isempty(current.condition.atoms) &&
            current.condition.complete && isempty(role_contrasts(rule,trial;frame_components))
        evaluated = evaluate_joint_trial(rule,trial;frame_components)
        isnothing(evaluated) && return current
        ref = trial.sample.event_id
        if evaluated.verdict == unknown_truth
            return ActiveMechanism(rule,current.condition,String[],[current.unknown;ref],current.meter_scopes)
        elseif evaluated.verdict == proven
            support = [current.condition.support;ref]
            condition = GuardSearch(MotionPredicate[],support,String[],String[],true,true,1)
            scope = evaluated.meter_scope
            scopes = isnothing(scope) ? current.meter_scopes : union(current.meter_scopes,[scope])
            return ActiveMechanism(rule,condition,String[],current.unknown,scopes)
        end
    end
    return fit_joint_condition(rule,trials,limits;knowledge,frontier=isnothing(current) ? nothing : current.condition.frontier,
        frame_components)
end

mechanism_numeric(model)=[numeric_meaning(m.numeric) for m in model.rule.effects if !isnothing(m.numeric)]

active_id(model::ActiveMechanism)=mechanism_version(model,nothing)

numeric_row_version(r)=semantic_hash([r.before,r.after,r.state,r.capacity,string(r.phase),r.reads])

# These fields are the entire non-numeric prefix of the version. The
# receipt comparison and the final digest must use exactly the same data.
function mechanism_version_prefix(model::ActiveMechanism,atoms)
    fields = Any[model.rule.id,atoms,model.condition.feasible,model.condition.complete]
    isempty(model.condition.origins) || push!(fields,contrast_revisions(model.condition))
    isempty(model.meter_scopes) || push!(fields,sort!(collect(model.meter_scopes);by=repr))
    fields
end

# A revision needs the ordered numeric alternatives both for its identity and
# for its semantic evidence. Ordinary version checks still stream one effect.
function mechanism_version(model::ActiveMechanism,numeric,readings=nothing)
    fields = mechanism_version_prefix(model,predicate_records(model.condition.atoms))
    finish_mechanism_version!(fields,model,numeric,readings)
end

function finish_mechanism_version!(fields,model,numeric,readings)
    index=0
    for effect in model.rule.effects
        if !isnothing(effect.numeric)
            frontier = effect.numeric
            index+=1
            terms=isnothing(numeric) ? numeric_meaning(frontier) : numeric[index]
            encoded=isnothing(readings) ? terms : revision_version_column!(readings,terms)
            push!(fields,(frontier.order,encoded,
                [let r=frontier.rows[e]
                    isnothing(readings) ? numeric_row_version(r) : revision_row!(readings,r)
                 end for e in frontier.order]))
        end
    end
    digest=isnothing(readings) ? content_hash(JSON.json(fields)) : revision_digest!(revision_version_json,readings,fields)
    return "mechanism-" * digest
end

predicate_meaning(p::EffectPortPredicate) = (;kind="effect_port",p.port,predicate=predicate_meaning(p.predicate))
predicate_meaning(p::CompetingGuards) = (;kind="competing_guards",
    alternatives=[predicate_meanings(branch) for branch in p.alternatives])
predicate_meaning(p::MotionPredicate) = predicate_record(p)
predicate_meanings(atoms) = Any[predicate_meaning(p) for p in atoms]

function mechanism_meaning(model,numeric=mechanism_numeric(model))
    return (;effect=mechanism_key(model.rule),numeric,
        conditions=predicate_meanings(model.condition.atoms),
        feasible=model.condition.feasible,measurement_scopes=sort!(collect(model.meter_scopes);by=repr))
end
mechanism_digest(model) = semantic_hash(JSON.parse(JSON.json(mechanism_meaning(model))))

function continue_numeric_construction!(knowledge,work;visual_meters=())
    owners=Dict{Tuple{Symbol,String,Int},Tuple{Symbol,Union{String,Int},Int}}()
    for (kind,models) in ((:active,pairs(knowledge.active)),(:observed,pairs(knowledge.observed_conditions)))
        for (index,active) in models, (slot,model) in pairs(active.rule.effects)
            isnothing(model.numeric) && continue
            key=(kind,kind==:observed ? index : active.rule.id,slot)
            owners[key]=(kind,index,slot)
        end
    end
    for (id,meter) in visual_meters, action in keys(meter.dynamics.frontiers)
        owners[(:resource,id,action)]=(:resource,id,action)
    end
    filter!(k->haskey(owners,k),knowledge.numeric_rotation)
    append!(knowledge.numeric_rotation,sort!(collect(setdiff(keys(owners),knowledge.numeric_rotation));by=repr))
    isempty(owners) && return
    # Rotate between owners as well as syntax, guards and receipt rows inside
    # each frontier. New scopes enter after the work already waiting.
    for _ in 1:work
        key=popfirst!(knowledge.numeric_rotation)
        kind,index,slot=owners[key]
        if kind==:resource
            advance_numeric!(visual_meters[index].dynamics.frontiers[slot],1)
        else
            table=kind==:active ? knowledge.active : knowledge.observed_conditions
            model=table[index]
            next=advance_numeric_port(model.rule,slot,1)
            table[index]=ActiveMechanism(next,model.condition,model.counterexamples,model.unknown,model.meter_scopes,model.port_conditions)
        end
        push!(knowledge.numeric_rotation,key)
    end
end

function frozen_knowledge_digest(knowledge)
    interpretations = [(active_id(model),model.rule.references,model.condition.support,guard_branch_reads(model.condition),
        model.counterexamples,model.unknown) for model in knowledge.active]
    programs = [(p.publication,p.definition,p.depth,p.sources,p.steps,p.shared,p.available_after,
        p.parameters,sort!([(k,v.version,sort!(collect(keys(v.confirmed)))) for (k,v) in p.interfaces];by=first))
        for p in knowledge.programs]
    policies = [(p.publication,p.definition,p.depth,p.model,p.body,p.training,p.available_after)
        for p in knowledge.policies]
    depths = [(id,knowledge.definition_depths[id]) for id in sort!(collect(keys(knowledge.definition_depths)))]
    projections = sort!([(id,scope.version,[row.event for row in scope.trials])
        for (id,scope) in knowledge.projections.scopes];by=first)
    observed = sort!([(key,active_id(model),model.condition.support,guard_branch_reads(model.condition),model.counterexamples)
        for (key,model) in knowledge.observed_conditions];by=first)
    material=Any[interpretations,[trial.sample.event_id for trial in knowledge.trials],
        programs,policies,depths,projections,observed,construction_release(knowledge.constructions)]
    ports=[(m.rule.id,port_versions(m)) for m in knowledge.active if !isempty(m.port_conditions)]
    append!(ports,[(k,port_versions(knowledge.observed_conditions[k]))
        for k in sort!(collect(keys(knowledge.observed_conditions))) if !isempty(knowledge.observed_conditions[k].port_conditions)])
    isempty(ports) || push!(material,ports)
    return content_hash(JSON.json(material))
end

function archive_trial!(knowledge, trial, limits;deferred_open_rules=(),frame_components=trial_component_reader())
    any(t -> t.sample.event_id == trial.sample.event_id, knowledge.trials) && error("Repeated public feedback")
    push!(knowledge.trials,trial)
    updated = ActiveMechanism[]
    old = Dict(model.rule.id=>model for model in knowledge.active)
    meters=isnothing(trial.effects) ? MeterBinding[] : trial_meters(trial.effects)
    counts=!isempty(meters) && any(r->r.action_id==trial.action["id"] && any(m->m.family==:count,r.effects),knowledge.rules)
    if counts
        pre=trial_public_components(trial.sample.before,frame_components)
        post=public_components(trial.sample.after)
        known=Set(r.id for r in knowledge.rules)
        work=JointMechanism[]
        witnesses=Dict{Tuple,Vector{MeterBinding}}()
        for rule in knowledge.rules, candidate in revised_count_scopes(rule,trial,meters,pre,post;known,witnesses,frame_components)
            candidate.id in known && continue
            push!(known,candidate.id);push!(work,candidate)
        end
        append!(knowledge.rules,work)
    end
    for rule in knowledge.rules
        current = get(old,rule.id,nothing)
        if !isnothing(current) && rule.id in deferred_open_rules
            push!(updated,current)
            continue
        elseif !isnothing(current) && rule.action_id != trial.action["id"] &&
                (!isnothing(current.condition.frontier) || pending_port_search(current))
            current = fit_joint_condition(rule,knowledge.trials,limits;knowledge,frontier=current.condition.frontier,frame_components)
        elseif isnothing(current) || rule.action_id == trial.action["id"]
            current = update_joint_condition(current,rule,trial,knowledge.trials,limits;knowledge,frame_components)
        end
        push!(updated,current)
    end
    knowledge.active = updated
    return old
end

function count_scope_changes(old,models,sample,action)
    count_refinements=NamedTuple[]
    for model in models
        r=model.rule
        startswith(r.id,"domain-refinement-") && r.training_event==sample.event_id && !haskey(old,r.id) || continue
        prior=get(old,r.parent,nothing)
        isnothing(prior) && continue
        new=only(r.effects)
        key=count_domain_ref(new.count_domain,new.template)
        for (slot,m) in enumerate(prior.rule.effects)
            m.family==:count && m.template==new.template &&
                r.id=="domain-refinement-"*semantic_hash([prior.rule.id,slot,key]) || continue
            source=findfirst(v->v.event==sample.event_id,new.readings)
            isnothing(source) && continue
            old_scope=count_domain_ref(m.count_domain,m.template)
            push!(count_refinements,(;event=sample.event_id,before=sample.before_id,action,
                source=prior.rule.training_event,prior_version=active_id(prior),replacement_version=active_id(model),
                old_scope,new_scope=key,template=new.template,visibility=new.visibility,from_all_visible=m.count_domain.include_displays,
                before_exclusions=count_exclusions(m.count_domain,m.template),
                exclusions=count_exclusions(new.count_domain,new.template),new_reading=new.readings[source]))
        end
    end
    return count_refinements
end

function mechanism_key(rule; composing=false)
    patch = rule.patch
    observation = composing && !isnothing(patch) && any(m->isnothing(m.numeric),rule.effects) ?
        (patch.shape,patch.moving,patch.fixed) : nothing
    portable_pigment = !isnothing(rule.click) && rule.click.local_pigment
    meaning = [rule.action_id,
        [(item.family,item.template,portable_pigment ? nothing : item.position,effect_key_values(item),
          item.visibility,item.family==:count ? count_domain_ref(item.count_domain,item.template) : nothing,item.enclosed,isnothing(item.measurement) ? nothing :
            (meter_layout(item.measurement),meter_window(item.measurement.face.box),item.measurement.face.fill))
            for item in rule.effects],
        any(effect->effect.family == :count,rule.effects) ? rule.anchors : Pixel[],
        rule.spacing,rule.entry_colors,isnothing(rule.parent)]
    if !isnothing(rule.click)
        click = rule.click
        push!(meaning,(geometry(click.support),relative_click(click.point,click.support),
            click.local_pigment ? nothing : anchor(click.support)))
    end
    if any(m->!isnothing(m.output_relation),rule.effects)
        push!(meaning,[isnothing(m.output_relation) ? nothing : m.output_relation.structure for m in rule.effects])
    end
    composing && push!(meaning,observation)
    return content_hash(JSON.json(meaning))
end

function effect_query_interface(q)
    interface=response_field(q,:output_interface)
    isnothing(interface) || return interface
    expression=response_field(q,:expression)
    definition=isnothing(expression) ? nothing : response_field(expression,:definition)
    return isnothing(definition) ? nothing : response_field(definition,:stable_id)
end

function record_typed_output_refutation!(feedback,head,event,query,sequence;dependencies=nothing,updates=nothing)
    key=(head.definition,head.scope)
    previous=get(feedback,key,nothing)
    if isnothing(previous) || (previous.sequence,previous.query) < (sequence,query)
        evidence=(;status=:refuted,event,query,sequence)
        effect_feedback_changed!(updates,dependencies,key,previous,evidence)
        feedback[key]=evidence
    end
end

function learn_joint_output!(access,observation,claims,effects;changes=nothing)
    prediction=observation.prediction
    all(q->q.before_ref==effects.before_id && q.action==effects.action,claims) ||
        error("Joint observation changed its original action or before scene")
    samples=get!(Vector{NamedTuple},access.joint_output_events,prediction.scope)
    all(r->r.row!=observation.row,samples) || return nothing
    base=Base.structdiff(prediction,(;alternatives=nothing,revision=nothing))
    prior=joint_prediction_with_observations(base,samples)
    prior==prediction || error("Joint learning did not start from the originally frozen relation")
    receipt=(;event=effects.event_id,before=effects.before_id,prediction.binding,observation.row)
    revised=joint_prediction_with_observations(base,[samples;[receipt]])
    push!(samples,receipt)
    joint_alternatives(revised) || return nothing
    alternative=joint_alternatives(prior)
    queries=sort!(unique([q.query_ref for q in claims if q.guard=="proven" && (alternative || q.holds===true)]))
    previous=alternative ? prior.revision : joint_output_revision(prior.scope,[prior.row])
    gain=(;receipt...,prediction.definition,prediction.scope,queries,previous,revision=revised.revision,
        consumer="joint_prediction_with_observations")
    record_learning_change!(changes,receipt.event,gain.consumer,queries,(gain.definition,gain.scope),
        previous,gain.revision,gain)
    return gain
end

function settle_residual_omissions(q,model,part,before,after,groups,boundary,effects,confirmation_groups)
    q.before_ref==effects.before_id && q.action==effects.action &&
        q.holds===true && q.semantics==:sufficient || error("Residual comparison changed its frozen claim")
    group=confirmation_group(confirmation_groups,effects.event_id)
    outside=outside_confirmation_sources(confirmation_groups,effects.event_id,control_training_reads(q))
    pattern=effects.pattern
    readable=outside && !isnothing(boundary) && query_window(boundary,:final,-1;global_extent=true).readable &&
        !isnothing(pattern) && all(w->w.alignment==:aligned,pattern.windows)
    actual=if readable
        probe=(;model.family,q.operand)
        quantity_output(model.family) && (probe=merge(probe,(numeric_scope=numeric_read_contract(model,part;value_only=true),)))
        reading=read_output_observation(probe,before,after,groups)
        isnothing(reading) ? nothing : reading.value
    end
    results=map(q.residual_omissions.rivals) do rival
        status=!outside ? :training_group : isnothing(actual) ? :unread : actual==q.value ? :retained_supported :
            actual==rival.expected ? :omitted_supported : :both_refuted
        (;rival.column,status)
    end
    return (;group,actual,results)
end

function settle_parent_predictions(q,row,groups)
    observed=row.status in (:supported,:refuted) ? row.raw_value : nothing
    value=observed isa Tuple ? observed : (observed,)
    comparisons=map(q.parent_predictions) do parent
        outcome=if parent.status!=:predicted
            parent.status
        elseif isnothing(observed)
            :unread
        elseif value==parent.value
            row.status==:supported ? :shared_support : :parent_supported
        else
            row.status==:supported ? :derived_supported : :both_refuted
        end
        (;parent.definition,outcome)
    end
    outside=outside_confirmation_sources(groups,row.event,control_training_reads(q))
    return (;observed,outside,comparisons)
end

function joint_control_receipt_queries(claims,checks,ports,groups,event)
    by_guard=Dict{Tuple{String,Symbol},Vector{Int}}()
    for (i,q) in pairs(claims)
        q.guard=="proven" && q.holds===true || continue
        push!(get!(Vector{Int},by_guard,(q.predicate,q.semantics)),i)
    end
    qualified=Set{String}()
    for indices in values(by_guard)
        Set(claims[i].port for i in indices)==ports || continue
        all(indices) do i
            q, row = claims[i], checks[i]
            hasproperty(q,:qualification_origin) && row.status==:supported &&
                outside_confirmation_sources(groups,event,control_training_reads(q))
        end || continue
        union!(qualified,(claims[i].query_ref for i in indices))
    end
    return qualified
end

function settle_effect_queries!(knowledge,forecasts,after,effects,groups;learn=true,boundary=nothing,before_frame=nothing,
                                original_program_outputs=Dict(),sequence=0,joint_output_gains=nothing,dependency_updates=nothing,
                                learning_changes=nothing,confirmation_groups=nothing,typed_control_gains=nothing,
                                residual_omission_queries=(),remember_residual_omissions=false,joint_control_receipt=true,track_joint=false,
                                joint_goal_plans=false)
    checks = NamedTuple[]
    search_evidence=NamedTuple[]
    attribution=GUARD_ATTRIBUTION[] ? NamedTuple[] : nothing
    for group in forecasts
        isempty(group.claims) && continue
        measured=measure_joint(group.choice,after;effects,groups,boundary)
        # Within one jointly bound explanation, an unknown sibling cannot
        # transfer model credit. Its readable raw observations still survive.
        assessments=measured.assessments
        receipt_actual=measured.actual
        if !isempty(original_program_outputs)
            assessments=copy(assessments)
            receipt_actual=copy(receipt_actual)
            for q in group.claims
                reread=get(original_program_outputs,q.query_ref,nothing)
                (isnothing(reread) || get(q,:window,:final)!=:final) && continue
                receipt_actual[q.channel]=reread.value
                assessments[q.channel]=reread.value==q.value ? "supported" : "refuted"
            end
        end
        incomplete=any(==("unknown"),values(assessments))
        joint=any(==("refuted"),values(assessments)) ? :refuted : incomplete ? :unresolved : :established
        if get(group,:qualification,nothing)=="joint_role_placement"
            all(independent_effect_port,group.claims) || error("Unwitnessed placement experiment")
            joint=:unresolved
        end
        composed=any(e->!isnothing(typed_joint_proof(e)),group.choice.model.effects)
        observation=compiled_joint_observation(group.choice.fragments,receipt_actual)
        alternatives=!isnothing(observation) && joint_alternatives(observation.prediction)
        if !isnothing(observation)
            all(q->get(q,:joint_prediction,nothing)==observation.prediction,group.claims) ||
                error("Joint effect queries changed their frozen prediction")
            (alternatives || observation.status!=:unresolved) && (joint=observation.status)
        elseif joint==:established && !isnothing(typed_joint_image(group.choice.model))
            joint=:unresolved
        end
        covered = if composed
            ports=Set(q.port for q in group.claims if q.guard=="proven" && (alternatives || q.holds===true))
            ports==Set(eachindex(group.choice.model.effects))
        else
            false
        end
        if composed && joint==:established && !covered
            joint=:unresolved
        end
        if learn && covered && !isnothing(observation) && !isnothing(observation.row) &&
                hasproperty(observation.prediction,:scope)
            prediction=observation.prediction
            gain=learn_joint_output!(knowledge.access,observation,group.claims,effects;changes=learning_changes)
            (isnothing(gain) || isnothing(joint_output_gains)) || push!(joint_output_gains,gain)
            if alternatives
                status=joint==:established ? :supported : :refuted
                knowledge.query_feedback[(prediction.definition,prediction.revision)]=(;status,event=effects.event_id)
            end
        end
        first_check=length(checks)+1
        # A template is local to one measured joint response. Per-query program
        # outputs and output-relation history can change individual verdicts.
        shared=group.claims isa SharedReceiptClaims && isempty(original_program_outputs) &&
            all(p->!hasproperty(p,:output_relation) || isnothing(p.output_relation),group.choice.model.effects)
        first_answers=shared ? zeros(Int,length(group.claims.templates)) : nothing
        for (ordinal,q) in enumerate(group.claims)
            if shared
                slot=group.claims.slots[ordinal]
                prior_index=first_answers[slot]
                if prior_index!=0
                    push!(checks,merge(checks[prior_index],(;q.definition,q.qualification,q.query_ref)))
                    continue
                end
                first_answers[slot]=length(checks)+1
            end
            reread=get(original_program_outputs,get(q,:query_ref,nothing),nothing)
            actual = get(measured.actual,q.channel,nothing)
            reason = get(measured.reasons,q.channel,:unbound_role)
            window,phase=get(q,:window,:final),get(q,:phase,-1)
            # Local mechanism declarations currently target the last public
            # response frame. Indexed endpoint measurements use their own reader.
            if window!=:final
                actual=nothing;reason=:unavailable_effect_phase
            elseif !isnothing(reread)
                actual=reread.value
                reason=:original_program_output
            end
            settled=nothing
            residual_read=false
            if hasproperty(q,:residual_omissions)
                isnothing(before_frame) && error("Residual comparison lacks its frozen before frame")
                settled=settle_residual_omissions(q,group.choice.model.effects[q.port],group.choice.fragments[q.port],
                    before_frame,after,groups,boundary,effects,confirmation_groups)
                if !isnothing(settled.actual)
                    if learn && remember_residual_omissions
                        scope=residual_omission_probe(q).scope
                        readings=knowledge.constructions.residual_omission_observations
                        if !haskey(readings,scope)
                            readings[scope]=effects.event_id
                            mark_cognitive_write!(:knowledge)
                        end
                    end
                    if isnothing(reread) && q.query_ref in residual_omission_queries
                        actual=settled.actual
                        reason=:residual_omission_observation
                        residual_read=true
                    end
                end
            end
            observable=!isnothing(actual)
            effect=observable && !isnothing(q.value) ? actual==q.value : nothing
            applicability=q.guard=="proven" ? :applicable : q.guard=="disproven" ? :inapplicable : :unknown
            independent=residual_read || !isnothing(reread) || length(group.choice.model.effects)==1 || independent_effect_port(q)
            status = isnothing(q.holds) ? (applicability==:inapplicable && q.semantics==:sufficient ? :inapplicable : :unknown) :
                isnothing(effect) || incomplete && !independent ? :unknown : effect==q.holds ? :supported : :refuted
            row=(;q.definition,q.channel,q.context,qualification=get(q,:qualification,q.context),query_ref=get(q,:query_ref,nothing),
                definition_version=get(q,:definition_version,q.definition),semantic_digest=get(q,:semantic_digest,q.definition),
                actual,raw_value=actual,raw_effect=effect,observable,observation_reason=reason,
                applicability,agreement=status,status,independent,joint_status=joint,phase,window,event=effects.event_id)
            isnothing(observation) || (row=merge(row,(;joint_row=observation.row)))
            alternatives && (row=merge(row,(;joint_port_status=Symbol(get(assessments,q.channel,"unknown")))))
            isnothing(settled) || (row=merge(row,(residual_omissions=settled,)))
            comparison=hasproperty(q,:parent_predictions) ? settle_parent_predictions(q,row,confirmation_groups) : nothing
            isnothing(comparison) || (row=merge(row,(parent_comparison=comparison,)))
            if get(q,:open_owner,nothing)!==nothing || hasproperty(q,:port) && hasproperty(group.choice.model,:effects) &&
                    hasproperty(group.choice.model.effects[q.port],:output_relation) && !isnothing(group.choice.model.effects[q.port].output_relation)
                prior=get(knowledge.query_feedback,(row.definition,row.qualification),nothing)
                row=merge(row,(prior_evidence=isnothing(prior) ? nothing : (;prior.status,prior.event),))
            end
            if get(q,:open_owner,nothing)!==nothing && q.holds===true && status in (:supported,:refuted)
                head=typed_output_interface(group.choice.model.effects[q.port])
                if !isnothing(head) && effect_query_interface(q)==head && q.open_owner==group.choice.model.id
                    reading=(;interface=head,operand=q.operand,value=actual,model=group.choice.model.id,
                        port=q.port,query=q.query_ref,status)
                    row=merge(row,(;typed_observation=reading))
                    if learn
                        observed=get!(Vector{NamedTuple},knowledge.access.output_events,effects.event_id)
                        # Keep the typed observation on the wire unchanged. The
                        # private index also remembers which original final
                        # reads can certify a later joint preparation.
                        reads=get(q,:output_reads,())
                        if joint_goal_plans && status==:supported && independent && observable &&
                                joint==:established && phase == -1 && window==:final && q.guard=="proven" &&
                                !isempty(reads) && first(reads).definition==head
                            goal_source=(;q.definition_version,q.channel,q.before_ref,q.action)
                            reading=merge(reading,(;goal_source))
                        end
                        any(r->(r.model,r.port,r.interface,r.operand,r.value)==
                            (reading.model,reading.port,head,reading.operand,actual),observed) || push!(observed,reading)
                        if status==:refuted && q.semantics==:sufficient && !isempty(reads)
                            first(reads).definition==head || error("A typed counterexample changed its output definition")
                            record_typed_output_refutation!(knowledge.query_feedback,first(reads),effects.event_id,q.query_ref,sequence;
                                dependencies=knowledge.dependencies,updates=dependency_updates)
                        end
                    end
                end
            end
            push!(checks,row)
        end
        group_checks=@view checks[first_check:end]
        whole_joint=joint_control_receipt && composed
        joint_validations=if learn && whole_joint && joint==:established &&
                any(q->hasproperty(q,:qualification_origin),group.claims)
            joint_control_receipt_queries(group.claims,group_checks,Set(eachindex(group.choice.model.effects)),
                confirmation_groups,effects.event_id)
        else
            ()
        end
        for (q,row) in zip(group.claims,group_checks)
            confirmation_groups isa ReceiptSources && consume_source_declaration!(confirmation_groups,q.reads)
            status=row.status
            if learn && sequence>0 && !isnothing(confirmation_groups)
                if isnothing(attribution)
                    observe_guard_search!(search_evidence,q,row,sequence,confirmation_groups;knowledge)
                else
                    collect_guard_attribution!(attribution,q,row,confirmation_groups)
                end
            end
            joint_support=joint==:established && q.guard=="proven" && q.holds===true
            if learn && status in (:supported,:refuted) && (!composed || status==:refuted || joint_support)
                key=(q.definition,get(q,:qualification,q.context))
                previous=get(knowledge.query_feedback,key,nothing)
                evidence=(;status,event=effects.event_id)
                hasproperty(q,:output_reads) && (evidence=merge(evidence,(;sequence)))
                composed && status==:supported && (evidence=merge(evidence,(;joint=true)))
                if hasproperty(q,:qualification_origin)
                    retained=isnothing(previous) ? nothing : get(previous,:control_validation,nothing)
                    validation=status==:supported ? retained : nothing
                    eligible=whole_joint ? q.query_ref in joint_validations :
                        status==:supported && q.holds===true && (row.independent || composed && joint_support) &&
                            outside_confirmation_sources(confirmation_groups,effects.event_id,control_training_reads(q))
                    if eligible
                        validation=(event=effects.event_id,query=q.query_ref,sequence,
                            group=confirmation_group(confirmation_groups,effects.event_id))
                        comparison=get(row,:parent_comparison,nothing)
                        if !isnothing(comparison)
                            distinctions=[p.definition for p in comparison.comparisons if p.outcome==:derived_supported]
                            isempty(distinctions) || (validation=merge(validation,(parent_distinctions=distinctions,)))
                        end
                    end
                    evidence=merge(evidence,(control_validation=validation,))
                    pending=!isempty(q.output_revalidation)
                    original=pending ? nothing : retained
                    current=pending && validation==retained ? nothing : validation
                    if q.semantics==:sufficient && isnothing(original)!=isnothing(current)
                        gain=(;q.query_ref,q.definition,q.qualification,previous=original,current)
                        isnothing(typed_control_gains) || push!(typed_control_gains,gain)
                        record_learning_change!(learning_changes,effects.event_id,"typed_effect_control",q.definition,q.qualification,
                            isnothing(original) ? :unqualified : :qualified,isnothing(current) ? :unqualified : :qualified,gain)
                    end
                end
                effect_feedback_changed!(dependency_updates,knowledge.dependencies,key,previous,evidence;track_joint)
                knowledge.query_feedback[key]=evidence
                index_effect_feedback!(effect_definition_memo(),key,q)
            end
        end
    end
    isnothing(attribution) || settle_guard_attributions!(search_evidence,attribution,sequence,confirmation_groups;knowledge)
    if learn && sequence>0 && (!isempty(search_evidence) || haskey(knowledge.access.languages,GUARD_SEARCH_HISTORY))
        prior=get(knowledge.access.languages,GUARD_SEARCH_HISTORY,nothing)
        records=isnothing(prior) ? NamedTuple[] : prior.records
        for record in search_evidence
            record in records || push!(records,record)
        end
        knowledge.access.languages[GUARD_SEARCH_HISTORY]=(;records,cutoff=effects.event_id,sequence)
        mark_cognitive_write!(:knowledge)
    end
    return checks
end

relation_condition_key(rule) = semantic_hash([mechanism_key(rule;composing=true),
    isnothing(rule.click) ? nothing : rule.click.offsets])

function add_condition_support!(knowledge,key,model,ref,limits,frame_components)
    guard = model.condition
    if !isempty(guard.origins) || !isempty(model.port_conditions)
        # The new answer can be a joint positive with one or more unmeasured
        # ports. Re-read this mechanism before enlarging any proof domain.
        knowledge.observed_conditions[key]=fit_joint_condition(model.rule,knowledge.trials,limits;
            knowledge,frame_components,frontier=guard.frontier)
        return
    end
    local_support = Dict{String,Vector{String}}()
    for (branch,events) in guard.local_support
        others = filter(!=(ref),events)
        isempty(others) || (local_support[branch] = others)
    end
    condition = GuardSearch(guard.atoms,union(guard.support,[ref]),guard.excluded,filter(!=(ref),guard.unresolved),
        guard.complete,guard.feasible,guard.visited,guard.frontier,local_support,guard.origins)
    rule = refine_measurement_scope(model.rule,knowledge.trials;frame_components)
    knowledge.observed_conditions[key] = ActiveMechanism(rule,condition,model.counterexamples,
        model.unknown,model.meter_scopes,model.port_conditions)
end

function revise_observed_conditions!(knowledge,agenda,proposal,observed,limits;frame_components=trial_component_reader())
    revisions = NamedTuple[]
    tests = isnothing(proposal) ? () : proposal.tests
    checked = isnothing(observed.feedback) ? () : observed.feedback.tests
    trial = last(knowledge.trials)
    if !isnothing(observed.producer)
        for domain in get(observed.producer,:domains,())
            source=agenda.producers[domain.key].rule
            key=relation_condition_key(source)
            haskey(knowledge.observed_conditions,key) && continue
            fitted=fit_joint_condition(source,knowledge.trials,limits;knowledge,frame_components)
            knowledge.observed_conditions[key]=fitted
        end
    end
    # Directly observed ambiguous transitions can teach which role responded
    # even when no earlier proposal was bindable.
    if !isnothing(observed.producer)
        source = agenda.producers[observed.producer.key].rule
        key = relation_condition_key(source)
        direct = role_contrasts(source,trial;frame_components)
        if !haskey(knowledge.observed_conditions,key) && !(any(r->r.verdict,direct) && any(r->!r.verdict,direct))
            learned = fit_joint_condition(source,knowledge.trials,limits;knowledge,frame_components)
            if (learned.condition.feasible && (!isempty(learned.condition.support) || !isempty(learned.condition.local_support))) || !isnothing(learned.condition.frontier)
                knowledge.observed_conditions[key] = learned
                push!(revisions,(;producer=observed.producer.key,event=observed.event,previous=nothing,
                    version=active_id(learned),support=learned.condition.support,branch_support=guard_branch_reads(learned.condition),excluded=learned.condition.excluded,
                    atoms=predicate_record.(learned.condition.atoms),status=:proposed))
            end
        elseif !haskey(knowledge.observed_conditions,key) && any(r->r.verdict,direct) &&
                any(r->!r.verdict,direct)
            learned = fit_joint_condition(source,knowledge.trials,limits;knowledge,frame_components)
            if !isnothing(role_boundary_condition(learned.condition))
                knowledge.observed_conditions[key] = learned
                push!(revisions,(;producer=observed.producer.key,event=observed.event,previous=nothing,
                    version=active_id(learned),support=learned.condition.support,branch_support=guard_branch_reads(learned.condition),excluded=learned.condition.excluded,
                    atoms=predicate_record.(learned.condition.atoms),status=:compared_roles))
            end
        end
    end
    for (key,earlier) in collect(knowledge.observed_conditions)
        numeric=any(e->!isnothing(e.numeric),earlier.rule.effects)
        if numeric && earlier.rule.action_id==trial.action["id"] &&
                any(e->!isnothing(e.numeric) && !haskey(e.numeric.rows,trial.sample.event_id),earlier.rule.effects)
            earlier=fit_joint_condition(earlier.rule,knowledge.trials,limits;knowledge,frame_components,frontier=earlier.condition.frontier)
            knowledge.observed_conditions[key]=earlier
        elseif !isnothing(earlier.condition.frontier)
            earlier = fit_joint_condition(earlier.rule,knowledge.trials,limits;knowledge,frame_components,frontier=earlier.condition.frontier)
            knowledge.observed_conditions[key] = earlier
        end
        atom = role_boundary_condition(earlier.condition)
        isnothing(atom) && continue
        rows = role_contrasts(earlier.rule,trial;frame_components)
        isempty(rows) && continue
        # Unknown observations are open. A directly observed disagreement
        # with an admissible appearance triggers re-fitting before the next step.
        contradicted = any(rows) do r
            r.color in atom.colors || return false
            any(atom.offsets) do (offset,pigment)
                haskey(r.pixels,offset) && (r.pixels[offset] == pigment) != r.verdict
            end
        end
        contradicted || continue
        updated = fit_joint_condition(earlier.rule,knowledge.trials,limits;knowledge,frame_components)
        if updated.condition.feasible && !isempty(updated.condition.atoms)
            knowledge.observed_conditions[key] = updated
        else
            delete!(knowledge.observed_conditions,key)
        end
        push!(revisions,(;producer=key,event=observed.event,previous=active_id(earlier),
            version=haskey(knowledge.observed_conditions,key) ? active_id(updated) : nothing,
            support=updated.condition.support,branch_support=guard_branch_reads(updated.condition),excluded=updated.condition.excluded,
            atoms=predicate_record.(updated.condition.atoms),status=:rechecked_roles))
    end
    isempty(knowledge.observed_conditions) && !any(row->row.status == :refuted,checked) && return revisions
    ref = trial.sample.event_id
    observed.event == ref || error("An effect condition requires the matching confirmed trial")
    published = Set(relation_condition_key(model.rule) for model in knowledge.active)
    revised = Set{String}()
    for (test,verdict) in zip(tests,checked)
        verdict.status in (:refuted,:established) || continue
        key = relation_condition_key(test.rule)
        key in published && continue
        previous = get(knowledge.observed_conditions,key,nothing)
        if verdict.status == :refuted
            push!(revised,key)
            fitted = fit_joint_condition(test.rule,knowledge.trials,limits;knowledge,frame_components)
            verified = fitted.condition.feasible && ref in fitted.condition.excluded
            if verified || !isnothing(fitted.condition.frontier)
                knowledge.observed_conditions[key] = fitted
            else
                delete!(knowledge.observed_conditions,key)
            end
            push!(revisions,(;producer=test.key,event=ref,previous=isnothing(previous) ? nothing : active_id(previous),
                version=verified ? active_id(fitted) : nothing,support=fitted.condition.support,branch_support=guard_branch_reads(fitted.condition),
                excluded=fitted.condition.excluded,atoms=predicate_record.(fitted.condition.atoms),
                status=verified ? :repaired : :unresolved))
        elseif !isnothing(previous) && any(row->row.version == active_id(previous),get(test,:conditions,()))
            add_condition_support!(knowledge,key,previous,ref,limits,frame_components)
            push!(revised,key)
        end
    end
    isnothing(observed.producer) && return revisions
    producer = observed.producer.key
    rule = agenda.producers[producer].rule
    key = relation_condition_key(rule)
    previous = get(knowledge.observed_conditions,key,nothing)
    (isnothing(previous) || key in published || key in revised) && return revisions
    trial_result = evaluate_joint_trial(previous.rule,trial)
    (isnothing(trial_result) || trial_result.verdict != proven) && return revisions
    frame = trial.sample.before
    default = findfirst(e->e.family == :translation,rule.effects)
    accepts = [effect_condition_value(atom,trial_result.roles,default,frame,trial.sample.previous_actions,nothing,
        trial.sample.previous_transients,trial.sample.before_id) for atom in previous.condition.atoms]
    truth = all(==(proven),accepts) ? proven : unknown_truth
    if truth == proven
        add_condition_support!(knowledge,key,previous,ref,limits,frame_components)
    else
        fitted = fit_joint_condition(rule,knowledge.trials,limits;knowledge,frame_components)
        verified = fitted.condition.feasible && ref in guard_support_reads(fitted.condition)
        verified && (knowledge.observed_conditions[key] = fitted)
        push!(revisions,(;producer,event=ref,previous=active_id(previous),
            version=verified ? active_id(fitted) : active_id(previous),support=fitted.condition.support,branch_support=guard_branch_reads(fitted.condition),
            excluded=fitted.condition.excluded,atoms=predicate_record.(fitted.condition.atoms),
            status=verified ? :refined : :unresolved))
    end
    return revisions
end

function register_source_roles!(language,schema,compiled,port,before)
    output=compiled.output
    groups=public_components(before)
    for i in (iszero(port) ? eachindex(output.effects) : (port:port))
        effect=output.effects[i]
        members=if effect.family==:count
            get(effect.context,:before_members,())
        elseif effect.family==:measurement
            (g for g in groups if in_display(g,effect.context.binding))
        else
            (effect.before,)
        end
        for g in members
            isempty(g) && continue
            # These are shape-defined pre-action supports. Keeping the source
            # definition and port does not confer its effect/control eligibility.
            any(==(g),groups) || continue
            template=shape_template(g)
            # The schema and residual links use sliced ports. Consumers of
            # role evidence reopen the unsliced public effect confirmation.
            receipt_port=compiled.receipt_ports[i]
            ref="definition-role/"*schema.ref*"/"*semantic_hash([receipt_port,template])
            reads=String[schema.sources...;output.before_id;output.event_id]
            for proof in get(schema,:residual_sources,())
                proof["consumer_event"]==output.event_id && proof["port"]==i || continue
                union!(reads,[proof["source_before"],proof["event"],proof["before_ref"]])
            end
            add_role_occurrences!(language,ref,(;parent=schema.ref,port=receipt_port,template,
                observed_at=output.event_id,reads=sort!(unique!(reads))))
        end
    end
end

"""Extend a witnessed output question over its observed action/scene domain, including holds and unreadable roles."""
function output_comparison_domain(seeds,observed,events)
    isempty(seeds) && return seeds
    domain=collect(NamedTuple,seeds)
    template=Set(shape_template(x.effect.before) for x in seeds)
    actions=Set(x.command["id"] for x in seeds)
    seen=Set(x.event for x in seeds)
    sample=first(seeds)
    family=sample.effect.family
    for key in sort!(collect(keys(observed)))
        key in seen && continue
        prev,post=events[key]
        obs=prev.observation
        (obs.game_id,obs.levels_completed)==(sample.prior.observation.game_id,sample.prior.observation.levels_completed) || continue
        out=observed[key]
        out.action["id"] in actions || continue
        before=last(obs.frames)
        roles=[g for g in public_components(before) if shape_template(g) in template]
        bound=length(roles)==1 ? only(roles) : ColorCell[]
        ports=findall(e->e.family==family && e.before==bound,out.effects)
        port=length(ports)==1 ? only(ports) : 0
        expected=nothing
        if port>0
            e=out.effects[port]
            expected=family==:pigment ? (last(e.values),) : Tuple(e.values)
        else
            e=LocalEffect(family,bound,ColorCell[],copy(sample.effect.values),Pixel[],(;))
            if !isempty(bound) && !isnothing(out.pattern) && all(w->w.alignment==:aligned,out.pattern.windows)
                final=last(post.observation.frames)
                if family==:pigment
                    vals=unique(final[y+1,x+1] for (x,y,_) in bound)
                    length(vals)==1 && (expected=(Int(only(vals)),))
                elseif out.complete && isempty(out.residual) && bound in public_components(final)
                    expected=(0,0)
                end
            end
        end
        push!(domain,(;event=key,before_ref=prev.event["event_id"],before,effect=e,pattern=out.pattern,
            command=out.action,prior=prev,result=post,previous_action=obs.action["id"],port,expected))
    end
    return domain
end

"""Use the same public quantity binding and receipt reader during construction and dispatch."""
function register_quantity_output!(knowledge,schema,model,seeds,observed,events,corpus,library;
                                   seed_batch=IdDict{Any,Any}())
    effect=only(model.effects)
    family=effect.family
    first_source=first(seeds)
    original=first_source.prior.observation
    sources=NamedTuple[]
    for key in sort!(collect(keys(observed)))
        out=observed[key]
        out.action==first_source.command || continue
        prior,result=events[key]
        obs=prior.observation
        (obs.game_id,obs.levels_completed)==(original.game_id,original.levels_completed) || continue
        before,after=last(obs.frames),last(result.observation.frames)
        boundary=receipt_query_boundary(obs,result.observation)
        groups=public_components(before)
        # A reading learned from this reply cannot be used as its own before binding.
        meters=filter(b->b.calibrated_at!=key,trial_meters(out))
        binding=numeric_operand(effect,before,groups,meters)
        if family==:measurement && !isnothing(binding) && binding.instance!=meter_identity(effect.measurement)
            binding=nothing
        end
        readable=!isnothing(out.pattern) && out.pattern.boundary==:continuous &&
            all(w->w.alignment==:aligned,out.pattern.windows)
        before_ref=prior.event["event_id"]
        common=(;event=key,before=before_ref,domain=trial_domain(obs),pattern=out.pattern,phase=:final,command=out.action,
            previous_action=numeric_receipt_predecessor(out.action["id"],prior,events),
            cutoff=get(result.event,"sequence",nothing),interface_rows=nothing)
        if isnothing(binding)
            push!(sources,merge(common,(;rows=Tuple[],expected=nothing,readable=false,
                role=nothing,operand=nothing,observed_windows=NamedTuple[],residual_sources=(),numeric_scope=nothing)))
            continue
        end
        part=merge(bound_quantity_fragment(effect,binding,meters),(;expected=nothing))
        post=public_components(after)
        measured=measure_joint((;model,fragments=[part]),after;effects=out,groups=post,boundary)
        value=only(values(measured.actual))
        expected=readable && !isnothing(value) ? (value,) : nothing
        numeric_scope=numeric_read_contract(effect,part;value_only=true)
        operand=program_input(part)
        windows=NamedTuple[]
        links=Any[]
        if !isnothing(expected)
            after_binding=numeric_operand(effect,after,post,meters)
            after_members=isnothing(after_binding) ? MotionShape[] : after_binding.members
            points=quantity_source_points(numeric_scope,binding.members,after_members,before)
            phase_proofs=get(get(corpus,:residual_proofs,Dict()),key,())
            windows=construction_windows((;effect=nothing,pattern=out.pattern,prior,result,phase_proofs);points)
            for proof in get(schema,:residual_sources,())
                proof["consumer_event"]==key || continue
                port=proof["port"]
                checkbounds(Bool,out.effects,port) && out.effects[port].family==family || continue
                e=out.effects[port]
                instance=family==:count ? count_domain_ref(e.context.domain,e.context.prototype) : e.context.instance
                instance==binding.instance && push!(links,proof)
            end
        end
        push!(sources,merge(common,(;rows=[(binding.value,)],expected,readable,role=semantic_hash(operand),operand,
            observed_windows=windows,residual_sources=links,numeric_scope)))
    end
    known=unique(s.expected for s in sources if !isnothing(s.expected))
    length(known)>=2 || return
    root=semantic_hash([schema.ref,string(family),numeric_calibration_reads(effect),
        [s.event for s in sources],[s.before for s in sources],mechanism_key(model)])
    language=output_construction_language(family,library;access=knowledge.access)
    return register_output_task!(knowledge,schema.ref,model,family,root,nothing,nothing,sources,language;
        seed_batch,library_ready=!isnothing(library))
end

function activate_constructed_schemas!(knowledge,corpus,pairs,limits;library=nothing)
    events=Dict(b.event["event_id"]=>(a,b) for (a,b) in pairs)
    register_typed_joint_sources!(knowledge.constructions,corpus.compiled,events)
    observed=Dict(o.event_id=>o for o in corpus.observed)
    compiled=Dict(x.output.event_id=>x for x in corpus.compiled)
    owners=Set(r.id for r in knowledge.rules)
    activated=String[]
    frame_components=trial_component_reader()
    seed_batch=IdDict{Any,Any}()
    language_size=length(knowledge.role_language)
    has_parameter(t)=t isa Parameter || t isa Call && any(has_parameter,t.children)
    for schema in corpus.schemas
        body=schema.pattern
        scalar=body.name in ("count_shift","display_shift")
        joint=body.name=="pair"
        value_is_open=!scalar && !joint && body.name!="selection" && has_parameter(last(body.children))
        examples = if (value_is_open || scalar) && all(>(0),schema.ports)
            map(zip(schema.sources,schema.ports)) do (event,port)
                pre,_=events[event]
                output=compiled[event].output
                (;event,before_ref=pre.event["event_id"],before=last(pre.observation.frames),
                    effect=output.effects[port],output.pattern,command=output.action,prior=pre,result=last(events[event]),
                    previous_action=pre.observation.action["id"],port)
            end
        else
            NamedTuple[]
        end
        open_relation=compile_open_effect_relation(examples)
        joint_plan=joint && all(iszero,schema.ports) ? compile_open_joint(schema,compiled,events) : nothing
        for (event,port) in zip(schema.sources,schema.ports)
            output=compiled[event].output
            pre,post=events[event]
            before=last(pre.observation.frames)
            after=last(post.observation.frames)
            register_source_roles!(knowledge.role_language,schema,compiled[event],port,before)
            if port==0 && isnothing(joint_plan)
                all(e->e.family in (:count,:measurement),output.effects) || continue
            end
            parts=port==0 ? output.effects : [output.effects[port]]
            slice=PublicEffects(output.event_id,output.before_id,output.action,output.frame_before,output.frame_after,
                parts,output.residual,output.alternatives,output.public_delta,output.complete,output.candidate_roles,
                output.live_meters,output.uncertain_meters)
            model=observed_joint_model(slice,before,after;references=[schema.ref])
            if !isempty(examples) && event==first(schema.sources)
                if scalar
                    register_quantity_output!(knowledge,schema,model,examples,observed,events,corpus,library;seed_batch)
                else
                    domain=output_comparison_domain(examples,observed,events)
                    src=[merge(row,(phase_proofs=get(get(corpus,:residual_proofs,Dict()),row.event,()),)) for row in domain]
                    register_output_construction!(knowledge,schema,src,model,library;seed_batch)
                end
            end
            value_is_open && isnothing(open_relation) && continue
            executable=isnothing(joint_plan) ? bind_open_effect_models(model,open_relation) : bind_open_joint(model,joint_plan)
            for (typed,world) in Iterators.flatten((((true,m) for m in executable),
                    ((false,m) for m in competing_count_domains(model,slice,before,after))))
                id=typed ? "constructed-"*semantic_hash([schema.ref,mechanism_key(world)]) :
                    "scoped-count-"*mechanism_key(world)
                id in owners && continue
                # The competing count is independently learned from pixels.
                # The display definition is not an Integer/count coercion.
                rule=JointMechanism(id,world.action_id,world.effects,typed ? [schema.ref] : String[],event,world.anchors,
                    world.spacing,world.entry_colors,world.parent,nothing,world.click)
                active=fit_joint_condition(rule,knowledge.trials,limits;knowledge,frame_components)
                push!(knowledge.rules,rule);push!(knowledge.active,active)
                push!(owners,id);push!(activated,id)
            end
        end
    end
    if length(knowledge.role_language)>language_size
        for table in (knowledge.active,knowledge.observed_conditions), index in keys(table)
            active=table[index]
            any(e->!isnothing(e.numeric) && needs_numeric_roles(e.numeric,knowledge.role_language),
                active.rule.effects) || continue
            table[index]=fit_joint_condition(active.rule,knowledge.trials,limits;
                frontier=active.condition.frontier,knowledge,frame_components)
        end
    end
    return activated
end

function prepare_effect_learning!(knowledge, config, store, pairs, repo_root; existing_job=nothing,verify_only=false)
    isempty(pairs) && return nothing
    for (pre,post) in pairs
        register_evidence_obligation!(store,pre)
        register_evidence_obligation!(store,post)
    end
    batch = learning_batch(pairs)
    evidence = batch["evidence_snapshot_id"]
    job = if isnothing(existing_job)
        knowledge.learning_jobs += 1
        path = store_path(store,"learning","job-" * lpad(knowledge.learning_jobs,6,'0'))
        mkpath(path)
        atomic_json(joinpath(path,"batch.json"),batch)
        path
    else
        read_json(joinpath(existing_job,"batch.json")) == batch || error("Recovered learning input differs")
        existing_job
    end
    learning = config.learning
    publication_dir = store_path(store,"publication")
    input=joinpath(job,"input")
    manifest_path=joinpath(input,"manifest.json")
    provenance=joinpath(job,"construction-input.json")
    historical=isfile(manifest_path) && !isfile(provenance)
    if historical
        # Older efforts keep their original term spelling and origin contract.
        frozen=read_json(manifest_path)
        signature=stitch_input(input,frozen,"signature")
        corpus=relation_corpus(pairs;previous_signature=signature,observations=knowledge.observations)
        base=LibrarySnapshot(frozen["library_base_version"],stitch_input(input,frozen,"initial_library"))
        head=(;ref=nothing,snapshot=base)
        activated=String[]
    else
        isfile(provenance) || atomic_json(provenance,learning_head(publication_dir))
        initial=current_learning_library(publication_dir;head=read_json(provenance))
        corpus=relation_corpus(pairs;previous_signature=initial.signature,library=initial.snapshot,prior_constructions=initial.evidence,
            observations=knowledge.observations,residual_proofs=recorded_residual_sources(store,pairs))
        head=publish_constructed_definitions!(publication_dir,corpus.schemas,corpus.signature)
        base=head.snapshot
        refresh_guard_methods!(knowledge,head)
        activated=activate_constructed_schemas!(knowledge,corpus,pairs,mechanism_limits(config);library=head)
        knowledge.definition_depths=definition_depths(base.entries)
    end
    observation_path=joinpath(job,"observations.json")
    if isfile(observation_path)
        saved=read_json(observation_path)
        recorded=parse_json(JSON.json(public_effect_record.(corpus.observed)))
        recorded==saved["events"] || error("Resumed effects differ from the frozen public evidence")
        if verify_only
            get(saved,"construction_head",nothing)==head.ref && get(saved,"activated",nothing)==activated ||
                error("Replayed effect construction differs from the recorded owners")
        end
        if get(saved,"role_resolution_version",0)==1
            saved["interface_failures"]==parse_json(JSON.json(corpus.interface_failures)) &&
                saved["role_questions"]==parse_json(JSON.json(corpus.role_questions)) &&
                saved["scope_complete"]===corpus.complete ||
                error("Changed role resolution on resume")
        end
        if get(saved,"open_program_version",0)==1
            keys(saved["bindings"])==keys(corpus.bindings) || error("Lost bound public effect")
            for (key,binding) in corpus.bindings
                parse_json(JSON.json(binding["open_program"]))==saved["bindings"][key]["open_program"] ||
                    error("Resumed effect diagram differs from original program")
            end
        end
    else
        open_relations=[(;rule=rule.id,port,relation=m.output_relation)
            for rule in knowledge.rules if rule.id in activated for (port,m) in enumerate(rule.effects)
            if !isnothing(m.output_relation)]
        atomic_json(observation_path,Dict("open_program_version"=>1,"scope_complete"=>corpus.complete,
            "role_resolution_version"=>1,"role_questions"=>corpus.role_questions,
            "interface_failures"=>corpus.interface_failures,
            "events"=>public_effect_record.(corpus.observed),"bindings"=>corpus.bindings,
            "dispositions"=>corpus.dispositions,"indexed_questions"=>corpus.indexed_questions,"construction_head"=>head.ref,"activated"=>activated,
            "open_relations"=>open_relations,"scope"=>motion_guard_limits(config)))
    end
    if isempty(corpus.programs)
        learning_assessment!(job,batch,"no_eligible_terms"; complete=true,verify_only)
        return nothing
    end
    verify_only && !isfile(manifest_path) && error("Lost effect input during recovery")
    config_text = read(learning["policy_file"], String)
    supervision = read_json(store_path(store,"supervision.json"))
    content_hash(config_text) == supervision["policy_sha256"] || error("Session policy changed since launch")
    manifest = if isfile(manifest_path)
        read_json(manifest_path)
    else
        freeze_stitch_job(input,basename(job),evidence,base,corpus.signature,
            corpus.programs,corpus.origins,corpus.slots;repo_root,config_text,
            engine_identity=supervision["engine_identity"],input_scope_complete=corpus.complete,
            intent="effect", consumer="joint-mechanisms", obligation_refs=[row[2] for row in batch["inputs"]],
            counterexample_store=store)
    end
    return (; job,batch,evidence,input,manifest,corpus,pairs)
end

function live_effect_pair(invalid,pre,post)
    return all(s->s.event["event_id"] ∉ invalid && s.event["response_blob"] ∉ invalid,(pre,post))
end

function collect_effect_learning!(knowledge,config,store,prepared,status;verify_only=false)
    (;job,batch,evidence,input,manifest,corpus,pairs) = prepared
    # A verified search can finish after its source has been withdrawn.
    # Keep its receipt without letting it publish or consume the old proof.
    learning_batch(pairs)==batch && evidence==batch["evidence_snapshot_id"] ||
        error("Effect consumer changed the verified batch")
    if !all(pair->live_effect_pair(knowledge.dependencies.invalid,pair...),pairs)
        learning_assessment!(job,batch,"withdrawn_effect_source";status,verify_only)
        return nothing
    end
    supervision = read_json(store_path(store,"supervision.json"))
    status["policy_sha256"] == manifest["config_file"]["sha256"] == supervision["policy_sha256"] ||
        error("Worker ran a different policy")
    if status["code"] ∉ (0,10) || !isdir(joinpath(job,"output"))
        learning_assessment!(job,batch,"worker_incomplete"; status,verify_only)
        return nothing
    end
    publication_dir = store_path(store,"publication")
    checked = read_stitch_rounds(input,joinpath(job,"output"))
    checked.manifest["evidence_snapshot_id"] == evidence && checked.text == corpus.programs &&
        (checked.origins == corpus.origins || checked.origins == exact_effect_origins(corpus,checked.entries)) &&
        checked.signature == corpus.signature ||
        error("Verified learning job does not agree with replayed evidence")
    summary = checked.summary
    termination_reason = isnothing(summary) ? nothing : summary["termination_reason"]
    fixed_point = termination_reason == "verified_compression_fixed_point"
    complete = termination_reason in ("verified_compression_fixed_point","input_scope_incomplete") &&
        !isempty(checked.verified) && last(checked.verified)["round_outcome"] == "no_positive_gain"
    if isempty(checked.verified) || isempty(last(checked.verified)["calls"])
        learning_assessment!(job,batch,"no_proved_definition_call"; complete, status,verify_only,
            termination_reason, fixed_point)
        return nothing
    end
    incoming=JointMechanism[]
    function qualify(published)
        empty!(incoming)
        append!(incoming,read_joint_mechanisms(published,corpus,pairs))
        return !isempty(incoming)
    end
    digest=publish_stitch!(publication_dir,checked;current_evidence=evidence,validate_consumer=qualify)
    if isnothing(digest)
        learning_assessment!(job,batch,"unresolved_effect_consumer";complete=false,status,termination_reason,fixed_point,verify_only)
        return nothing
    end
    published=read_published_stitch(publication_dir;publication=digest)
    library=current_learning_library(publication_dir)
    knowledge.definition_depths=definition_depths(library.snapshot.entries)
    refresh_guard_methods!(knowledge,library)
    composing = !isnothing(config.planning) && haskey(config.planning,"goal")
    qualified_key(rule)=(mechanism_key(rule;composing),Tuple(sort(rule.references)))
    known = Dict{Tuple{String,Tuple{Vararg{String}}},JointMechanism}(
        qualified_key(rule)=>rule for rule in knowledge.rules)
    for rule in incoming
        get!(known,qualified_key(rule),rule)
    end
    knowledge.rules = sort!(collect(values(known));by=rule->rule.id)
    limits = mechanism_limits(config)
    current_models = Dict(model.rule.id=>model for model in knowledge.active)
    frame_components=trial_component_reader()
    knowledge.active = [get(() -> fit_joint_condition(rule,knowledge.trials,limits;knowledge,frame_components),current_models,rule.id)
        for rule in knowledge.rules]
    persist_relation_certificates!(store,knowledge.active;knowledge)
    learning_assessment!(job,batch,"published"; complete, status, termination_reason, fixed_point,verify_only,
        publication=digest, definitions=published.bundle["new_definition_ids"],
        current_mechanisms=active_id.(knowledge.active))
    return digest
end

function online_learn!(knowledge,config,store,pairs,repo_root; existing_job=nothing)
    prepared = prepare_effect_learning!(knowledge,config,store,pairs,repo_root;existing_job)
    isnothing(prepared) && return nothing
    status = wait_worker(prepared.job,store_path(store))
    return collect_effect_learning!(knowledge,config,store,prepared,status)
end

function open_condition_slot(knowledge,id)
    index=findfirst(m->m.rule.id==id,knowledge.active)
    isnothing(index) || return (knowledge.active,index)
    key=findfirst(m->m.rule.id==id,knowledge.observed_conditions)
    return isnothing(key) ? nothing : (knowledge.observed_conditions,key)
end

function open_condition_domain(model)
    guard=model.condition
    return (;version=active_id(model),meaning=mechanism_digest(model),
        support=sort!(unique([guard.support;reduce(vcat,values(guard.local_support);init=String[])])),
        counterexamples=sort!(copy(model.counterexamples)),unknown=sort!(copy(model.unknown)),guard.feasible)
end

function repair_open_effect_condition!(store,knowledge,duty,event,limits;advance,optimize,continuation=nothing,frozen_guard=false)
    gains=NamedTuple[]
    for q in duty.queries
        isnothing(continuation) || continue
        cause=effect_qualification_withdrawal(knowledge.query_feedback,q.definition,q.qualification)
        cause==event || error("A necessary open-output counterexample lost its original withdrawal")
        prior=duty.prior[q.query_ref]
        if isnothing(prior) || prior.status!=:refuted
            push!(gains,(;q.query_ref,q.definition,q.qualification,prior,
                after=(status=:refuted,event=cause),consumer="frozen_effect_queries"))
        end
    end
    slot=open_condition_slot(knowledge,duty.rule.id)
    isnothing(slot) && error("The refuted open effect has no condition owner")
    table,key=slot
    source=findfirst(t->t.sample.event_id==event,knowledge.trials)
    isnothing(source) && error("The open effect has no original confirmed intervention in its condition corpus")
    current=table[key]
    original=knowledge.trials[source]
    function request(status,missing)
        queries=[q.query_ref for q in duty.queries]
        id=semantic_hash(["open-effect-revision",duty.rule.id,duty.parent,event,queries])
        return (;id,rule=duty.rule.id,parent=duty.parent,event,before=original.sample.before_id,
            domain=knowledge.trial_scope,action=original.action,queries,missing,status,window=:final)
    end
    if isnothing(continuation) && any(isnothing,duty.fragments)
        missing=findall(isnothing,duty.fragments)
        return (;parent=duty.parent,rule=duty.rule.id,event,queries=duty.queries,status="awaiting_joint_binding",gains,
            missing,original_domain=duty.domain,branches=NamedTuple[],next_query=request("awaiting_joint_binding",missing))
    end
    record_trial_assessment!(knowledge.trials[source],duty.rule,
        JointTrialAssessment(disproven,effect_role.(duty.fragments),
            any(isnothing,duty.fragments) ? nothing : measured_scope(duty.fragments)))
    branches=NamedTuple[]
    certificate=(;store,branches,support_count=Ref(0),event,queries=getproperty.(duty.queries,:query_ref),frozen_guard)
    while true
        empty!(branches)
        current=optimize(()->fit_joint_condition(duty.rule,knowledge.trials,limits;
            frontier=current.condition.frontier,knowledge,certificate))
        event in current.counterexamples || error("An open-output condition did not retain the original counterexample")
        table[key]=current
        current.condition.complete && break
        current.condition.visited>0 && !isnothing(current.condition.frontier) ||
            error("Necessary open-output fitting did not advance its original condition domain")
        advance()
    end
    status=iszero(certificate.support_count[]) ? "awaiting_supporting_response" : "finite_scope_evaluated"
    result=(;parent=duty.parent,rule=duty.rule.id,event,queries=duty.queries,status,branches,gains,original_domain=duty.domain,domain=open_condition_domain(current),
        counterexamples=sort!(copy(current.counterexamples)),replacement=active_id(current),meaning=mechanism_meaning(current))
    return status=="awaiting_supporting_response" ? merge(result,(next_query=request(status,Int[]),)) : result
end

function record_open_learning!(changes,result)
    for gain in result.gains
        record_learning_change!(changes,result.event,gain.consumer,gain.query_ref,(gain.definition,gain.qualification),
            response_field(something(gain.prior,(;)),:status,:unobserved),gain.after.status,gain)
    end
end

function watch_open_repair!(knowledge,r)
    group=("public-intervention",r.domain)
    watch=(kind=:range,space=group,pattern=(r.action["id"],))
    register_consumer!(knowledge.dependencies,r.id,(kind=:open_repair,request=r.id);
        reads=[r.event,r.before,r.rule,r.parent,r.queries...],watches=[watch])
end

function install_open_repair!(knowledge,duty,report)
    request=get(report,:next_query,nothing)
    isnothing(request) && return
    prior=get(knowledge.open_repairs,request.id,nothing)
    attempts=isnothing(prior) ? Dict{String,String}() : prior.attempts
    knowledge.open_repairs[request.id]=(;request,duty,attempts)
    watch_open_repair!(knowledge,request)
end

function activate_relation_publications!(knowledge)
    rewrite(p::MotionPredicate) = p
    rewrite(p::EffectPortPredicate) = EffectPortPredicate(p.port,rewrite(p.predicate))
    rewrite(g::CompetingGuards) = CompetingGuards([MotionPredicate[rewrite(p) for p in terms] for terms in g.alternatives])
    function rewrite(p::RelationPredicate)
        state=relation_learning_state(knowledge,p.certificate_sha)
        return published_relation_predicate(p,state.active)
    end
    function activate(model)
        g = model.condition
        atoms = MotionPredicate[rewrite(p) for p in g.atoms]
        local_support = Dict{String,Vector{String}}()
        for (before,after) in zip(guard_alternatives(g.atoms),guard_alternatives(atoms))
            extra = get(g.local_support,guard_identity(before),String[])
            isempty(extra) || (local_support[guard_identity(after)] = copy(extra))
        end
        condition = GuardSearch(atoms,g.support,g.excluded,g.unresolved,
            g.complete,g.feasible,g.visited,g.frontier,local_support,g.origins)
        return ActiveMechanism(model.rule,condition,model.counterexamples,model.unknown,model.meter_scopes,model.port_conditions)
    end
    map!(activate,knowledge.active,knowledge.active)
    for (key,model) in knowledge.observed_conditions
        knowledge.observed_conditions[key] = activate(model)
    end
end

function update_trial_archive!(knowledge,trial,obs,successor,limits,required_open;frozen,new_scene,frame_components=trial_component_reader())
    return if frozen
        Dict()
    elseif new_scene
        previous = Dict(m.rule.id=>m for m in knowledge.active)
        # A scene transition is evidence for a public outcome. Its local
        # geometry has a separate domain and cannot train either scene's rule.
        boundary = (:transition,trial_domain(obs),trial_domain(successor))
        push!(get!(Vector{PublicTrial},knowledge.trial_archive,boundary),trial)
        activate_trial_domain!(knowledge,successor,limits)
        previous
    else
        frame=trial.sample.before
        receipt=knowledge.receipt
        regions = if !isnothing(receipt) && receipt.event==trial.sample.before_id &&
                frame === last(obs.frames) && !isempty(receipt.frames) && size(last(receipt.frames).owner)==size(frame)
            last(receipt.frames)
        end
        if !isnothing(regions)
            frame_components.parts[frame]=(;regions.groups,regions.owner)
        end
        archive_trial!(knowledge,trial,limits;
            deferred_open_rules=union(Set(r.rule.id for r in required_open),
                Set(owner.request.rule for owner in values(knowledge.open_repairs) if owner.request.domain==knowledge.trial_scope)),
            frame_components)
    end
end

function construction_source_schema(entry,body,sources,params,port)
    slots=[wire_slot(i-1) for i in eachindex(params)]
    source=wire_text(instantiate_wire(body,slots))
    args=wire_text.(slots)
    n=length(sources)
    return (;ref=entry["stable_id"],entry,sources,inputs=fill(source,n),substitutions=fill(args,n),
        slot_sorts=fill(params,n),ports=fill(port,n))
end

# The earlier occurrence may have been withdrawn while a background
# computation was pending. Only uncommitted work can start again under a
# surviving occurrence of the identical definition.
function current_output_task(knowledge,task;restart=false)
    index=knowledge.dependencies
    key=get(task,:base_question,nothing)
    !isnothing(key) && "construction/"*key in index.invalid && return nothing
    layout=get(task,:role_layout,nothing)
    isnothing(layout) && return task
    role=get(knowledge.role_language,task.selector,nothing)
    !isnothing(role) && role_signature(role)==role_signature(layout) || return nothing
    !isnothing(live_role_occurrence(index,task.selector,role,==(layout))) && return task
    restart || return nothing
    replacement=live_role_occurrence(index,task.selector,role)
    isnothing(replacement) && return nothing
    return merge(task,(role_layout=replacement,))
end

function accept_constructed_output!(knowledge,task,candidate,directory,limits)
    isnothing(current_output_task(knowledge,task)) && return nothing
    image=candidate.image
    evidence=candidate.observation
    good=Set(evidence.supported)
    length(good)>=2 && isempty(evidence.refuted) && isempty(evidence.errors) || return nothing
    all(in(good),get(task,:extended_sources,())) || return nothing
    # Constant answers and duplicate readings do not establish this open relation.
    rows=[s for s in task.front.sources if s.event in good]
    Set(s.event for s in rows)==good || return nothing
    all(s->s.readable && !isempty(s.rows) && !isnothing(s.expected),rows) || return nothing
    length(unique(s.expected for s in rows))>=2 || return nothing
    partition=get(image,:input_partition,nothing)
    isnothing(partition) || length(rows)==length(task.front.sources) || return nothing
    registry,defs=registry_from(image.signature,image.library)
    body=decode_program(image.program,registry)
    vocabulary=construction_vocabulary(image.signature,image.library,[body])
    compact=(;vocabulary...,image.program)
    compiled=relation_definition(image.program,compact.signature,compact.library)
    id=compiled["stable_id"]
    parents=[e["stable_id"] for e in compact.library]
    uses=get(image,:method_applications,())
    invoked=unique(String[id for use in uses for id in construction_method_calls(use.term)])
    # An incremental catalog evaluates new definitions only on the original task.
    !isempty(task.inherited) && isempty(intersect(task.inherited,[parents;invoked])) && return nothing
    atoms=sort!([op["descriptor"]["layout"]["name"] for op in compact.signature["operators"]
        if get(get(op,"descriptor",Dict()),"kind",nothing)=="Atom"])
    selectors=isnothing(task.selector) ? String[] : [task.selector]
    structure=(;input_atoms=atoms,kind="typed_before_rows",family=string(task.family),selectors,
        role_layout=task.role_layout,row_program=image.program,signature=compact.signature,library=compact.library,definition=compiled)
    if !isnothing(partition) && partition.version in (6,7)
        before_relations=sort!(unique(a.relation for a in partition.attributes if hasproperty(a,:relation)))
        structure=merge(structure,(;before_relations))
    end
    sources=[r.event for r in rows]
    samples=[(;s.event,s.before,s.role,s.operand,s.rows,s.expected,s.observed_windows,s.residual_sources,s.command,
        s.cutoff,s.previous_action,s.interface_rows,phase="final") for s in rows]
    samples=[hasproperty(source,:output_observation) ? merge(sample,(;source.output_observation)) : sample
        for (sample,source) in zip(samples,rows)]
    if quantity_output(task.family)
        samples=[merge(sample,(;source.numeric_scope)) for (sample,source) in zip(samples,rows)]
    end
    frozen_samples=parse_json(JSON.json(samples))
    evidence_ref=semantic_hash(frozen_samples)
    predictors=output_prediction_parents(compiled["definition"]["body"],registry,defs)
    # A source question does not relearn its own accepted output through a descendant.
    !isempty(predictors) && any(in(task.accepted),parents) && return nothing
    before=if !isnothing(partition) && partition.version in (6,7)
        verified_before_residual_relations(compact,structure.before_relations,task.family,frozen_samples)
    else
        ()
    end
    forecasts=!isnothing(partition) && length(predictors)==1 ? Dict{String,Tuple}() : nothing
    composition=if length(predictors)>1
        if !isnothing(partition) && partition.version==7
            attributes=parse_json(JSON.json(partition.attributes))
            joint_prediction_evidence(compact,predictors,frozen_samples;before,attributes)
        else
            joint_prediction_evidence(compact,predictors,frozen_samples)
        end
    elseif length(predictors)==1
        proof=prediction_parent_evidence(compact,only(predictors),frozen_samples;forecasts)
        isempty(proof.changed) ? nothing : proof
    end
    !isempty(predictors) && isnothing(composition) && return nothing
    if !isnothing(partition)
        # Reconstruct the actual partition before publication, also for an
        # in-flight candidate restored from an older checkpoint.
        rewrite=Ref{NamedTuple}()
        original=parse_json(JSON.json(partition))
        minimality=if isempty(predictors)
            verify_base_residual_partition(compact,task.family,original,frozen_samples;before,rewrite)
        elseif length(predictors)==1
            verify_parent_residual_partition(compact,only(predictors),original,frozen_samples,forecasts;before,rewrite)
        else
            verify_joint_residual_partition(compact,predictors,original,frozen_samples,composition.readings;before,rewrite)
        end
        partition=merge(partition,(;minimality,rewrite=rewrite[]))
    end
    reads=unique([sources;[r.before for r in rows];isnothing(task.role_layout) ? String[] : task.role_layout.reads])
    if quantity_output(task.family)
        for source in rows
            union!(reads,quantity_scope_reads(source.numeric_scope))
        end
    end
    for row in rows
        for proof in row.residual_sources
            union!(reads,[proof["event"],proof["source_before"],proof["before_ref"]])
        end
        for window in row.observed_windows, proof in get(window,:proofs,())
            union!(reads,[proof["event"],proof["source_before"],proof["before_ref"]])
        end
    end
    method_dependencies=String[]
    if !isempty(invoked)
        methods=Dict(r.symbol=>r.p for r in task.front.rules if r.kind==:method)
        bound=bind_construction_supports(uses,methods,task.base_question,reads,knowledge.dependencies.invalid)
        isnothing(bound) && return nothing
        uses=bound.applications
        method_dependencies=bound.dependencies
        union!(reads,bound.reads)
    end
    isdisjoint(reads,knowledge.dependencies.invalid) && isdisjoint(parents,knowledge.dependencies.invalid) ||
        return nothing
    rel=(;task.family,structure,sources,reads,certificate=(;question=task.base_question,catalog=task.front.catalog,evidence,evidence_ref),image=compact)
    isnothing(partition) || (rel=merge(rel,(residual_partition=partition,)))
    wm=replace_open_outputs(task.model,[bind_open_output(only(task.model.effects),rel)])
    rid="constructed-"*semantic_hash([task.parent,mechanism_key(wm)])
    rule=JointMechanism(rid,wm.action_id,wm.effects,unique([task.parent;id;parents]),
        wm.training_event,wm.anchors,wm.spacing,wm.entry_colors,wm.parent,wm.patch,wm.click)
    schemas=NamedTuple[]
    params=only(op["descriptor"]["layout"]["parameter_sorts"] for op in image.signature["operators"] if op["symbol"]==body["operator"])
    layout=registry[body["operator"]]["descriptor"]["layout"]
    # The branch head has a default only within the proved constraint.
    # Sharing it as a scalar would give that default to unseen input classes.
    heads=isnothing(partition) && isnothing(composition) ? layout["head"] : ()
    for (i,head) in enumerate(heads)
        head["kind"]=="Call" || continue
        used=Int[]
        walk_wire(head) do n,_
            n["kind"]=="Param" && push!(used,n["index"])
        end
        sort!(unique!(used))
        isempty(used) && continue
        # Preserve shared variables of the measured head when it becomes callable.
        wire=construction_scalar_head(head,used)
        types=params[used.+1]
        output=first(task.front.output[i])
        entry=constructed_definition(registered_pattern(wire),types,output,registry)
        sub=construction_source_schema(entry,wire,sources,types,i)
        push!(schemas,merge(sub,(derived_head=(;output=id,port=i,columns=used,evidence_ref),)))
    end
    version=isnothing(partition) ? 1 : 3
    proof=(;version,question=task.base_question,catalog=task.front.catalog,structure,samples,evidence_ref)
    isempty(uses) || (proof=merge(proof,(;method_applications=uses)))
    isnothing(partition) || (proof=merge(proof,(;input_partition=partition)))
    if !isnothing(composition)
        proof=length(predictors)==1 ? merge(proof,(;prediction_parent=composition)) :
            merge(proof,(;prediction_parents=composition))
    end
    primary=construction_source_schema(compiled,compiled["definition"]["body"],sources,["SceneBefore"],1)
    push!(schemas,merge(primary,(typed_evidence=proof,)))
    # A stable definition can have more than one complete proof. Compare the
    # whole published record, including its question, samples and derivation.
    known=get(task,:accepted_proofs,nothing)
    proof_key=semantic_hash(constructed_source_record(last(schemas)))
    !isnothing(known) && proof_key in known && return nothing
    publication=publish_constructed_definitions!(directory,schemas,compact.signature)
    added=get(publication,:new_evidence,0)
    isnothing(known) || push!(known,proof_key)
    id in task.accepted && iszero(added) && return nothing
    changed=Dict{String,Any}[get(publication,:new_methods,())...,get(publication,:supported_methods,())...]
    stage_output_methods!(knowledge,publication,changed)
    bind_partition_publication!(knowledge,task,partition,id,evidence_ref,compact)
    bind_method_publication!(knowledge,task,rows,id,evidence_ref,invoked;method_dependencies)
    model_added=!any(r->r.id==rid,knowledge.rules)
    if model_added
        active=fit_joint_condition(rule,knowledge.trials,limits;knowledge)
        push!(knowledge.rules,rule)
        push!(knowledge.active,active)
    end
    push!(task.accepted,id)
    return (;definition=id,model=rid,question=task.base_question,evidence,proof=evidence_ref,model_added,
        definition_added=id in get(publication,:new_definitions,()),new_evidence=added)
end

"""Evaluate one candidate on the frozen comparison domain, retaining the exact unfinished query."""
function advance_output_judgment!(bank,key,task,image,work)
    state=get!(bank.evaluations,key) do
        start=(;image,source=1,run=nothing,evaluation=nothing,
            observation=(supported=String[],refuted=String[],unknown=String[],errors=String[]))
        isnothing(output_probe(image)) ? start : merge(start,(;forecasts=Dict{String,Tuple}()))
    end
    while state.source<=length(task.front.sources) && work>0
        source=task.front.sources[state.source]
        if !source.readable || isempty(source.rows) || isnothing(source.expected)
            verdict=:unknown
            work-=1
        else
            if isnothing(state.run)
                providers=output_provider_names(state.image)
                bindings=[source.before,source.rows,get(source,:interface_rows,nothing),get(source,:previous_action,nothing)]
                quantity=get(source,:numeric_scope,nothing)
                isnothing(quantity) || push!(bindings,(quantity.family,quantity.instance))
                scene=semantic_hash([bindings,sort!(collect(providers))])
                evaluation=get!(bank.scenes,scene) do
                    relation_effect_inputs(state.image,source.rows,source.before;providers,name=primary_output_atom(task.family),
                        previous_action=get(source,:previous_action,nothing),interface_rows=get(source,:interface_rows,nothing))
                end
                purpose=hasproperty(state.image,:attribute_probe) ? :observation : :prediction
                run=relation_execution(state.image.program,evaluation,state.image.signature;
                    slots=["SceneBefore"],library=state.image.library,purpose)
                state=merge(state,(;run,evaluation))
                bank.evaluations[key]=state
            end
            verdict=try
                r=advance_relation_execution!(state.run,state.evaluation,work)
                work-=r.work
                r.status==:incomplete && return nothing
                r.status==:completed || error("A frozen construction input changed during evaluation")
                if hasproperty(state,:forecasts)
                    row=singleton_output_row(r.table)
                    isnothing(row) || (state.forecasts[source.event]=row)
                end
                output_verdict(r.table,source.expected)
            catch ex
                ex isa OverflowError || rethrow()
                work=0
                :errors
            end
        end
        push!(getproperty(state.observation,verdict),source.event)
        state=merge(state,(source=state.source+1,run=nothing,evaluation=nothing))
        bank.evaluations[key]=state
    end
    state.source<=length(task.front.sources) && return nothing
    delete!(bank.evaluations,key)
    forecasts=get(state,:forecasts,nothing)
    measured=isnothing(forecasts) ? state.observation : merge(state.observation,(;forecasts))
    if hasproperty(state.image,:attribute_probe)
        measured=merge(measured,(attribute_probe=state.image.attribute_probe,))
    end
    store_generation_result!(task.front,state.image,measured)
    return (;state.image,state.observation,forecasts)
end

const RESIDUAL_OUTPUT_SEED_VERSION=4

function queue_output_seeds!(task,seeds)
    isempty(seeds) && return
    if !isnothing(DISCOVERY_TRACES[])
        added=0
        for seed in seeds
            route=(;kind="seed",probe=output_probe(seed),attribute=get(seed,:attribute_probe,nothing))
            path=generation_path(task.front,seed,route)
            image=merge(seed,(generation_paths=NamedTuple[path],))
            remember_generation!(task.front,image) && continue
            prior=findfirst(s->s.program==seed.program,task.seeds)
            if isnothing(prior)
                added+=1
                insert!(task.seeds,added,image)
            else
                old=task.seeds[prior]
                paths=get(old,:generation_paths,NamedTuple[])
                any(p->p.definition==path.definition,paths) ||
                    (task.seeds[prior]=merge(old,(generation_paths=[paths;path],)))
            end
        end
        return
    end
    pending=Set(s.program for s in task.seeds)
    fresh=unique(s->s.program,[s for s in seeds if s.program ∉ pending && !haskey(task.front.tested,s.program)])
    prepend!(task.seeds,fresh)
end

function extend_output_construction!(knowledge,probe,relation,observations,library)
    bank=knowledge.constructions
    original=bank.tasks[probe.origin]
    source_events=Set(relation.sources)
    prior=[s for s in original.front.sources if s.event in source_events]
    Set(getproperty.(prior,:event))==source_events || error("Output refinement lost its original training sources")
    allunique(s.event for s in [prior;observations]) || error("Output refinement has a duplicate source")
    language=output_construction_language(original.family,library;access=knowledge.access)
    root=semantic_hash([probe.origin,probe.definition,probe.scope,getproperty.(observations,:event)])
    sources=[prior;observations]
    register_output_task!(knowledge,original.parent,original.model,original.family,root,original.selector,
        original.role_layout,sources,language;library_ready=true)
    key=semantic_hash([root,original.selector])
    bank.tasks[key]=merge(bank.tasks[key],(extended_sources=getproperty.(sources,:event),))
    return key
end

function extend_joint_output_construction!(knowledge,rule,probe,observations,directory)
    bank=knowledge.constructions
    composition=typed_joint_proof(first(rule.effects))
    base=semantic_hash([probe.domain,probe.action,Tuple(typed_joint_port_key.(rule.effects))])
    owner=bank.joint_problems[get(composition,:problem,base)]
    order=[s.event for s in composition.sources]
    previous=get(owner,:observations,Dict{String,NamedTuple}())
    sources=Dict(ref=>owner.sources[ref] for ref in order if haskey(owner.sources,ref))
    retained=Dict{String,NamedTuple}(ref=>previous[ref] for ref in order if haskey(previous,ref))
    all(ref->haskey(sources,ref) || haskey(retained,ref),order) || error("Joint refinement lost its published sources")
    library=current_learning_library(directory)
    reopened=joint_reopened_ports(probe.ports,observations)
    parents=map(probe.ports) do port
        i=port.port
        tasks=[o.samples[i] for o in observations]
        task=if i in reopened
            scoped=merge(port,(scope=semantic_hash([probe.scope,i]),))
            extend_output_construction!(knowledge,scoped,rule.effects[i].output_relation,tasks,library)
        end
        (;port.definition,port.evidence,port.origin,task)
    end
    new_events=getproperty.(observations,:event)
    for o in observations
        (haskey(sources,o.event) || haskey(retained,o.event)) && error("Joint refinement has a duplicate receipt")
        retained[o.event]=o
    end
    key=semantic_hash([composition.certificate,probe.scope,new_events])
    refinement=(;previous=composition.certificate,probe.rule,probe.scope,events=new_events,parents)
    bank.joint_problems[key]=merge(owner,(;sources,order=[order;new_events],observations=retained,
        tried=Set{Tuple}(),dirty=true,refinement))
    return key
end

# Only the requested slice can produce its publication witness. Other
# outputs accepted during the same intervention keep separate provenance.
function construction_slice_publication(feedback,adopted,image,catalog)
    feedback.status in ("ordinary_slice_already_due","construction_slice_reordered") || return feedback
    feedback.selected==feedback.question==adopted.question && feedback.catalog==catalog &&
        feedback.program==image.program || error("Detached construction slice publication")
    witness=(;adopted.question,adopted.definition,adopted.proof,catalog)
    return merge(feedback,(publication=witness,))
end

function advance_output_constructions!(knowledge,work,directory,limits;query_work=64,diagnosis=nothing,feedback=nothing,
                                       path_changes=nothing)
    positive_integer(query_work) || throw(ArgumentError("Invalid output evaluation slice"))
    bank=knowledge.constructions
    activated=NamedTuple[]
    ledger=COMPRESSION_RUN[]
    suggestions=!isnothing(ledger) && lock(() -> !isempty(ledger.exact_joins.suggestions),ledger.lock)
    library=suggestions ? current_learning_library(directory) : nothing
    suggestions && stage_join_attribute_suggestions!(knowledge,library)
    checked=Set{String}()
    prediction_batch=IdDict{Any,Any}()
    for slice in 1:work
        isempty(bank.queue) && break
        key=slice==1 ? window_construction_slice(bank,diagnosis,feedback;knowledge) : popfirst!(bank.queue)
        push!(bank.queue,key)
        previous=bank.tasks[key]
        task=current_output_task(knowledge,previous;restart=true)
        if task!==previous
            delete!(bank.evaluations,key)
            isnothing(task) && continue
            bank.tasks[key]=task
        end
        if !isnothing(path_changes) && key ∉ checked
            revalidate_generation_cache!(task.front,knowledge.dependencies.invalid,path_changes)
            push!(checked,key)
        end
        diagnostics=NamedTuple[]
        if get(task,:prediction_catalog_version,0)!=OUTPUT_PREDICTION_CATALOG_VERSION && !haskey(bank.evaluations,key)
            key==task.base_question && register_output_construction_interest!(knowledge,task)
            isnothing(library) && (library=current_learning_library(directory))
            reopen_prediction_catalog!(knowledge,task,library)
            queue_output_seeds!(task,joint_prediction_seeds(task.front;diagnostics))
            task=bank.tasks[key]=merge(task,(;prediction_catalog_version=OUTPUT_PREDICTION_CATALOG_VERSION))
        end
        if get(task,:residual_seeded,0)!=RESIDUAL_OUTPUT_SEED_VERSION &&
                isempty(task.inherited) && !haskey(bank.evaluations,key)
            queue_output_seeds!(task,residual_output_seeds(task.front,task.family;diagnostics))
            task=bank.tasks[key]=merge(task,(;residual_seeded=RESIDUAL_OUTPUT_SEED_VERSION))
        end
        image=if haskey(bank.evaluations,key)
            bank.evaluations[key].image
        else
            f=task.front
            seed=f.seed_next
            queued=!isempty(task.seeds) && seed
            candidate=queued ? take_output_seed!(task,prediction_batch) : nothing
            f.seed_next=!seed
            queued ? candidate : next_construction_image!(f)
        end
        if slice==1 && !isnothing(feedback) && !isnothing(feedback[])
            feedback[]=merge(feedback[],(;program=isnothing(image) ? nothing : image.program))
        end
        if isnothing(image)
            record_partition_conflicts!(knowledge,task,diagnostics)
            continue
        end
        if !isnothing(DISCOVERY_TRACES[]) && !hasproperty(image,:generation_paths)
            route=(;kind="seed",probe=output_probe(image),attribute=get(image,:attribute_probe,nothing))
            image=merge(image,(generation_paths=NamedTuple[generation_path(task.front,image,route)],))
            remember_generation!(task.front,image)
        end
        if !isnothing(path_changes)
            live=revalidate_generation(image,knowledge.dependencies.invalid,path_changes,:candidate)
            if isnothing(live)
                delete!(bank.evaluations,key)
                continue
            end
            image=live
            if haskey(bank.evaluations,key)
                bank.evaluations[key]=merge(bank.evaluations[key],(;image))
            end
        end
        cached=get(task.front.tested,image.program,(;))
        candidate=if !isnothing(output_probe(image)) && !haskey(bank.evaluations,key) && hasproperty(cached,:forecasts)
            (;image,observation=cached,forecasts=cached.forecasts)
        else
            advance_output_judgment!(bank,key,task,image,query_work)
        end
        if isnothing(candidate)
            record_partition_conflicts!(knowledge,task,diagnostics)
            continue
        elseif !isnothing(candidate.forecasts)
            if hasproperty(image,:attribute_probe)
                attribute=image.attribute_probe
                missing=[s.event for s in task.front.sources if !haskey(candidate.forecasts,s.event)]
                seeds=NamedTuple[]
                if isempty(missing)
                    append!(seeds,residual_output_seeds(task.front,task.family;required_attribute=attribute,diagnostics))
                    append!(seeds,joint_prediction_seeds(task.front;required_attribute=attribute,diagnostics))
                    for parents_in_scope in reopened_joint_parent_scopes(knowledge,task,attribute)
                        append!(seeds,joint_prediction_seeds(task.front;required_attribute=attribute,parents_in_scope,diagnostics))
                    end
                    for parent in output_construction_seeds(task.front,task.family)
                        hasproperty(parent,:prediction_probe) || continue
                        prior=get(get(task.front.tested,parent.program,(;)),:forecasts,nothing)
                        isnothing(prior) && continue
                        append!(seeds,corrected_prediction_seeds(task.front,parent,prior;required_attribute=attribute,diagnostics))
                    end
                else
                    record_missing_construction_attribute!(knowledge,task,attribute,missing)
                end
            else
                seeds=joint_prediction_seeds(task.front;required=image.prediction_probe,diagnostics)
                append!(seeds,corrected_prediction_seeds(task.front,image,candidate.forecasts;diagnostics))
            end
            queue_output_seeds!(task,seeds)
            record_partition_conflicts!(knowledge,task,diagnostics)
            continue
        end
        record_partition_conflicts!(knowledge,task,diagnostics)
        adopted=accept_constructed_output!(knowledge,task,candidate,directory,limits)
        if !isnothing(adopted)
            push!(activated,adopted)
            if slice==1 && !isnothing(feedback) && !isnothing(feedback[]) && key==task.base_question
                feedback[]=construction_slice_publication(feedback[],adopted,image,task.front.catalog)
            end
        end
    end
    advance_typed_joint_sources!(knowledge,directory,limits,work;published=!isempty(activated))
    return activated
end

# Phase relations share the construction bank and the ordinary dependency
# graph. They are not scalar ExpectedRows seeds. They graduate only after a
# later paid, separately confirmed, nonempty prediction at the same binding.
# A surface is an index for finding potentially relevant programs. A
# concrete definition also seals this binding, training suffix and proof.
effect_surface(p)=(p.phase.index,p.old,p.value)
function effect_program_id(p)
    # More confirmation rows do not change an executable guard.
    semantic_hash(merge(p,(;guards=[g.g for g in p.guards])))
end
effect_instance_key(image)=(image.binding.command,effect_surface(image.program)...,
    effect_program_id(image.program),image.definition)

# A revoked program cannot supply an authorization. Its observed errors
# can still identify the specific contrast that a replacement must resolve.
phase_failure_key(image,event)=(image.binding.command,image.binding.extent,effect_surface(image.program)...,event)
phase_training(image)=Tuple{String,String}[(s.before,s.event) for s in image.sources]

function remember_phase_failure!(bank,image,before,event,wrong)
    route=image.path.route
    (haskey(image.program,:transport_version) || isempty(route.selected) || isempty(wrong)) && return
    key=phase_failure_key(image,event)
    rows=get!(Vector{NamedTuple},bank.effect_failures,key)
    any(x->x.parent==image.definition,rows) && error("Repeated phase refutation")
    push!(rows,(;parent=image.definition,before,ports=copy(route.selected),training=phase_training(image),
        wrong=sort!(unique!(collect(Pixel,wrong)))))
end

function phase_repair_witnesses!(out,bank,image)
    route=image.path.route
    (haskey(image.program,:transport_version) || length(route.selected)<2) && return
    sources=image.sources
    training=nothing
    for w in route.deletions
        for (a,b) in ((w.left,w.right),(w.right,w.left))
            i,x,y=a
            s=sources[i]
            key=phase_failure_key(image,s.event)
            prior=get(bank.effect_failures,key,nothing)
            isnothing(prior) && continue
            t=sources[first(b)]
            for old in prior
                old.before==s.before && (x,y) in old.wrong && w.removed ∉ old.ports &&
                    issubset(old.ports,route.selected) && (t.before,t.event) in old.training || continue
                isnothing(training) && (training=Set(phase_training(image)))
                issubset(old.training,training) || continue
                push!(out,(;image.definition,old.parent,s.before,s.event,w.removed,counterexample=a,earlier=b))
            end
        end
    end
end

# An experiment may discriminate competing trials but may never add those
# cells to a committed relation. Keep the original proposal when an admitted
# caller already covers this command.
function phase_repair_witnesses(bank,selected,parts)
    rows=NamedTuple[]
    isempty(bank.effect_failures) && return rows
    any(p->!isnothing(p.admission) && !isempty(p.cells),parts) && return rows
    for (r,p) in zip(selected,parts)
        r.image.definition==p.definition || error("Switched repair audience")
        if isnothing(p.admission) && !isempty(p.cells)
            phase_repair_witnesses!(rows,bank,r.image)
        end
    end
    sort!(rows;by=r->(r.definition,r.parent,r.removed,r.counterexample,r.earlier))
end

function queue_output_seeds!(bank::RelationConstructionBank,images)
    for image in images
        key=effect_instance_key(image)
        if haskey(bank.effect_images,key)
            bank.effect_images[key].image==image || error("Changed live effect binding")
            continue
        end
        get!(bank.effect_seeds,key,image)==image || error("Conflicting effect seed")
    end
end

function effect_method_current(index,row)
    row.image.definition in index.invalid && return false
    isdisjoint(row.image.path.sources,index.invalid) || return false
    return isnothing(row.admission) || (row.admission.id ∉ index.invalid &&
        row.admission.before ∉ index.invalid && row.admission.event ∉ index.invalid)
end

function stage_effect_images!(knowledge,command,rows,d;groups=nothing,read_generation=nothing,parts=())
    bank=knowledge.constructions
    index=knowledge.dependencies
    fixed=all(r->length(r.views)==length(first(rows).views),rows)
    coverage=Dict{Tuple,Set{Pixel}}()
    active=Set{String}()
    for (key,row) in collect(bank.effect_images)
        key[1]==command || continue
        if effect_method_current(index,row) && (fixed != isnothing(key[2]))
            push!(active,row.image.definition)
            get!(Set{Pixel},coverage,effect_surface(row.image.program))
        else
            delete!(bank.effect_images,key)
        end
    end
    for part in parts
        part.definition in active || continue
        haskey(part,:release) && part.release.fit.status=="blocked" && continue
        closed=coverage[effect_surface(part)]
        for (x,y,_) in part.cells
            push!(closed,(x,y))
        end
    end
    run=isnothing(read_generation) ? nothing : begin_read_generation(read_generation,rows,groups,index.invalid)
    generated=effect_invention_images(rows,command;decomposition=d,coverage,
        generator=isnothing(run) ? nothing : run.pass)
    # This pass has already consumed its parent. A new grant can affect
    # only a later request from an independent source.
    generation=isnothing(run) ? nothing : settle_read_generation!(read_generation,run,index.invalid)
    queue_output_seeds!(bank,generated.images)
    accepted=NamedTuple[]
    catalog=isempty(bank.effect_seeds) ? nothing : effect_catalog(d)
    for key in sort!(collect(keys(bank.effect_seeds));by=semantic_hash)
        key[1]==command || continue
        image=pop!(bank.effect_seeds,key)
        check_effect_image(image,d,catalog)
        if image.definition in index.invalid || !isdisjoint(index.invalid,image.path.sources)
            continue
        end
        register_consumer!(index,image.definition,
            (;kind=:effect_construction,question=image.path.question,generation=image.path.definition);
            reads=image.path.sources)
        image.definition in index.invalid && continue
        bank.effect_images[key]=(;image,admission=nothing)
        push!(accepted,image)
    end
    instances=[(;definition=image.definition,program=effect_program_id(image.program)) for image in accepted]
    batch=(;generated.paths,generated.missing,accepted,instances)
    return isnothing(generation) ? batch : merge(batch,(;read_generation=generation))
end

# A separate invocation for this output sort prevents scalar admission or
# supersession from accidentally qualifying a relation. No held-out result
# contributes to the generation that it assesses.
function advance_output_constructions!(knowledge,::Val{:phase_writes},entry,pattern,results,groups;read_generation=nothing,parts=(),repair_probes=false)
    bank,index=knowledge.constructions,knowledge.dependencies
    event=entry.event["event_id"]
    command=action_key(entry.event["action"])
    decisions=NamedTuple[]
    empty_batch=(;decisions,paths=NamedTuple[],accepted=NamedTuple[],missing=String[])
    if isempty(entry.observation.frames) || entry.observation.state!="NOT_FINISHED" ||
            !eligible_history(pattern,command[1],size(last(entry.observation.frames)))
        for row in sort!(collect(values(bank.effect_images));by=r->r.image.definition)
            push!(decisions,(;row.image.definition,status="boundary"))
        end
        empty!(bank.effect_images)
        empty!(bank.effect_seeds)
        empty!(bank.effect_failures)
        return empty_batch
    end
    request=(;scope=(;before=event,command,extent=size(last(entry.observation.frames))))
    rows=effect_training_prefix(knowledge.trials,request;invalid=index.invalid).rows
    by_id=Dict(r.definition=>r for r in results)
    length(by_id)==length(results) || error("Duplicate phase relation charge")
    for (key,row) in sort!(collect(bank.effect_images);by=p->last(p).image.definition)
        key[1]==command || continue
        image=row.image
        id=image.definition
        if !effect_method_current(index,row)
            push!(decisions,(;definition=id,status="withdrawn"))
            delete!(bank.effect_images,key)
            continue
        end
        result=get(by_id,id,nothing)
        isnothing(result) && continue
        !isnothing(row.admission) && row.admission.event==event && error("Reused holdout")
        event in image.path.sources && error("Self-certified image")
        status=result.status
        if status=="refuted"
            repair_probes && remember_phase_failure!(bank,image,pattern.before,event,result.wrong)
            revalidate_consumers!(index;withdrawn=(id,))
            delete!(bank.effect_images,key)
        elseif status=="supported"
            training=String[s.event for s in image.sources]
            separation=assess_source_independence(groups,event,training)
            if !isnothing(row.admission)
                status="used"
            elseif separation.status==:separate && length(separation.source_groups)>=2 &&
                    pattern.before ∉ image.path.sources && separation.group ∉ index.invalid
                proof=(;definition=id,event,before=pattern.before,separation.group,separation.source_groups)
                admission=(;proof...,id=semantic_hash(proof))
                register_consumer!(index,admission.id,(;kind=:effect_admission,proof...);
                    reads=String[id,event,pattern.before,separation.group,separation.source_groups...])
                if admission.id ∉ index.invalid
                    bank.effect_images[key]=(;image,admission)
                    push!(decisions,(;definition=id,status="admitted",admission))
                    continue
                end
                status="withdrawn"
            else
                status="not_independent"
                # A single origin group cannot promote itself by repetition.
                # Re-open induction only when a distinct new origin arrived.
                if length(separation.source_groups)<2 && separation.status==:separate
                    delete!(bank.effect_images,key)
                    status="additional_training"
                end
            end
        elseif status=="no_targets" && get(image.program,:transport_version,0) in (2,4,5) &&
                !isempty(rows) && last(rows).event_id==event
            if missing_frontier_write(image.program,last(rows))
                status="new_obligation"
                delete!(bank.effect_images,key)
            else
                status="awaiting_recurrence"
            end
        elseif status=="no_targets" && isnothing(row.admission)
            # A guard outside its domain has supplied no negative example.
            status="awaiting_recurrence"
        end
        push!(decisions,(;definition=id,status))
    end
    length(rows)>=2 || return empty_batch
    next=stage_effect_images!(knowledge,command,rows,derive_effect_decompositions();groups,read_generation,parts)
    return (;decisions,next...)
end
