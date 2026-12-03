include("RelationUse.jl")

"""Index confirmed transfers, including those with no identified public effect."""
struct RelationSample
    effects::PublicEffects
    level::Int
    attempt::Int
    context::String
    next_context::String
    receipt::String
    preceding::Int
    history_depth::Int
    state::String
    advanced::Bool
    unchanged::Bool
    available::Vector{Int}
    binding::Union{Nothing,NamedTuple}
    dependency::Union{Nothing,String}
    contact::Union{Nothing,ContactSample}
    site_changes::Vector{NamedTuple}
end

mutable struct RelationProducer
    rule::JointMechanism
    relations::Vector{String}
    support::Vector{Int}
    refuted::Vector{Int}
    competition_trials::Dict{Tuple,Vector{NamedTuple}}
end

RelationProducer(rule,relations,support,refuted) = RelationProducer(rule,relations,support,refuted,Dict())

struct OutcomeRelationWitness
    steps::Vector{Pair{Int,String}}
    comparison::Int
    outcome::Int
    comparisons::Vector{Int}
end

OutcomeRelationWitness(steps,comparison,outcome) = OutcomeRelationWitness(steps,comparison,outcome,[comparison])

mutable struct RelationAgenda
    transitions::TransitionMemory
    samples::Vector{RelationSample}
    confirmation_groups::Dict{Int,String}
    producers::Dict{String,RelationProducer}
    by_action::Dict{String,Vector{String}}
    by_relation::Dict{String,Vector{String}}
    lineages::Dict{MotionShape,String}
    produced_at::Dict{String,Vector{Int}}
    relation_replays::Set{Tuple{String,Tuple,PublicActionKey}}
    visits::Dict{Tuple{String,PublicActionKey},Vector{Int}}
    context_comparisons::Dict{Tuple{Int,PublicActionKey,String},Vector{Int}}
    checked_effects::Set{Tuple}
    pairs::Set{Tuple{String,PublicActionKey,PublicActionKey}}
    failures::Dict{Tuple{String,PublicActionKey,PublicActionKey},Int}
    reopened::Set{Tuple{String,PublicActionKey,PublicActionKey}}
    delayed::Dict{String,Vector{Tuple{Int,String}}}
    advancement::Dict{Tuple{Int,Int},Vector{Int}}
    advancement_roles::Dict{Int,Tuple}
    advancement_counterexamples::Dict{NamedTuple,Int}
    preparation_roles::Dict{Int,Tuple}
    outcomes::Vector{NamedTuple}
    outcome_relations::Vector{OutcomeRelationWitness}
    uses::RelationUseIndex
    history_scopes::Dict{String,RelationHistoryScope}
    preparations::Set{Tuple{Int,String,Int}}
    attempt::Int
    start::Int
    previous::Int
    restart::Union{Nothing,NamedTuple}
    preparing::Union{Nothing,NamedTuple}
    policy_obligations::Dict{Tuple{String,String},NamedTuple}
end

RelationAgenda() = RelationAgenda(TransitionMemory(),RelationSample[],Dict(),Dict(),Dict(),Dict(),Dict(),Dict(),Set(),Dict(),Dict(),Set(),Set(),Dict(),Set(),
    Dict(),Dict(),Dict(),Dict(),Dict(),NamedTuple[],OutcomeRelationWitness[],RelationUseIndex(),Dict(),Set(),1,1,0,nothing,nothing,Dict())

relation_context(obs) = semantic_hash([obs.levels_completed,size(last(obs.frames)),
    content_hash(vec(last(obs.frames))),sort(obs.available_actions)])

function relation_receipt(obs,context)
    frames = [(size(frame),content_hash(vec(frame))) for frame in @view(obs.frames[1:end-1])]
    return semantic_hash([context,frames])
end

relation_ref(row::RelationSample) = row.effects.event_id
relation_refs(row::RelationSample) = [row.effects.before_id,relation_ref(row)]
relation_trial_origin(agenda,index) = agenda.confirmation_groups[index]

function observed_action_gain(row)
    change = get(row.effects.public_delta,"available_actions",nothing)
    return isnothing(change) ? Int[] : sort!(collect(setdiff(change["after"],change["before"])))
end
previous_key(agenda,index) = index == 0 ? (0,-1,-1) : action_key(agenda.samples[index].effects.action)
click_profile(support,point) = semantic_hash([6,shape_template(support),Tuple(relative_click(point,support))])
primitive_profile(id) = string(id)

function effect_experiment_scope(level,action,history,test)
    conditions = Tuple(sort!(unique([model.version for model in get(test,:conditions,NamedTuple[])])))
    inputs=[(port=program_input(part),layout=get(part,:rival_layout,())) for part in test.fragments]
    return (level,action,history,test.key,conditions,semantic_hash(inputs),String(canonical_bytes(test.expected)))
end

function observed_failure(agenda,context,action,previous)
    !refined_history(history_scope(agenda,context)) &&
        return haskey(agenda.failures,(context,previous_key(agenda,previous),action))
    current = relation_history_key(agenda,context,previous)
    return any(get(agenda.visits,(context,action),Int[])) do index
        row = agenda.samples[index]
        row.state == "GAME_OVER" && relation_history_key(agenda,context,row.preceding) == current
    end
end

function visible_role_multiset(groups)
    total = sum(length,groups;init=0)
    return Tuple(sort!([semantic_hash(shape_template(group)) for group in groups if 4length(group) <= total]))
end

function witnessed_outcome_requirements(agenda,index)
    requirements = NamedTuple[]
    while true
        permission = findfirst(edge -> edge.usage == :dispatch_legality,relation_inputs(agenda,index))
        isnothing(permission) && break
        edge = relation_inputs(agenda,index)[permission]
        index = edge.writer
        push!(requirements,(;index,event=edge.writer_event,edge.action,relation="available_action"))
    end
    return reverse!(requirements)
end

function witnessed_outcome_relation(agenda,index)
    outcome = agenda.samples[index]
    action = action_key(outcome.effects.action)
    first(action) == 6 && isnothing(outcome.binding) && return nothing
    # A persisting role can explain a later result even when unrelated frames
    # separate preparation and consumption. Its matched omission remains an
    # experimental comparison; the outcome record labels the link a hypothesis.
    contrasts = unique([(f.writer,f.producer,f.comparison) for f in relation_inputs(agenda,index)
        if f.usage == :omission_contrast && !isnothing(f.producer) && f.comparison > 0])
    if !isempty(contrasts)
        steps = unique([source=>producer for (source,producer,_) in contrasts])
        comparisons = unique([at for (_,_,at) in contrasts])
        return OutcomeRelationWitness(steps,first(comparisons),index,comparisons)
    end
    steps = Pair{Int,String}[]
    current = outcome
    available = Set(outcome.available)
    while current.preceding != 0
        at = current.preceding
        preparation = agenda.samples[at]
        preparation.state == "NOT_FINISHED" && !preparation.advanced &&
            preparation.attempt == outcome.attempt && preparation.level == outcome.level &&
            preparation.next_context == current.context && Set(preparation.available) == available &&
            preparation.effects.complete && isempty(preparation.effects.residual) || break
        profile = isnothing(preparation.binding) ? primitive_profile(preparation.effects.action["id"]) :
            preparation.binding.appearance
        keys = get(agenda.by_action,profile,String[])
        producer = findfirst(key->at in agenda.producers[key].support,keys)
        isnothing(producer) && break
        push!(steps,at=>keys[producer])
        comparisons = get(agenda.visits,(preparation.context,action),Int[])
        history = relation_history_key(agenda,preparation.context,preparation.preceding)
        comparison = findlast(comparisons) do compared
            row = agenda.samples[compared]
            unsuccessful = row.state == "NOT_FINISHED" || row.state == "GAME_OVER" &&
                relation_history_key(agenda,preparation.context,row.preceding) == history
            compared < at && compared ∉ agenda.uses.rebound_receipts && !row.advanced && unsuccessful &&
                (first(action) != 6 || !isnothing(row.binding) && row.binding.appearance == outcome.binding.appearance)
        end
        if !isnothing(comparison)
            return OutcomeRelationWitness(reverse!(steps),comparisons[comparison],index)
        end
        current = preparation
    end
    return nothing
end

outcome_relation_chain(agenda,witness) =
    [(;event=relation_ref(agenda.samples[at]),producer) for (at,producer) in witness.steps]

function record_public_outcome!(agenda,index,fact_flow)
    row = agenda.samples[index]
    result = row.state == "WIN" ? :win : row.state == "GAME_OVER" ? :failure :
        row.advanced ? :advancement : nothing
    isnothing(result) && return nothing
    withdrawals = result == :failure ? NamedTuple[] : withdraw_omitted_outcomes!(agenda,index)
    requirements = witnessed_outcome_requirements(agenda,index)
    preparation = isempty(requirements) ? nothing : last(requirements)
    witness = result == :failure || fact_flow.ambiguous_omission ? nothing : witnessed_outcome_relation(agenda,index)
    isnothing(witness) || push!(agenda.outcome_relations,witness)
    chain = isnothing(witness) ? nothing : outcome_relation_chain(agenda,witness)
    inputs = relation_inputs(agenda,index)
    preparation_status = if !isnothing(witness) || !isempty(requirements)
        :witnessed
    elseif fact_flow.unresolved_conditions
        :condition_unknown
    elseif fact_flow.eligible_before == 0
        :missing_producer
    elseif isempty(inputs)
        :no_observed_consumer
    else
        :missing_comparison
    end
    outcome = (;index,result,preparation_status,event=relation_ref(row),before=row.effects.before_id,
        attempt=row.attempt,level=row.level,preparation,requirements,dependency=row.dependency,
        relationship=isnothing(witness) ? nothing : (;producer=first(chain).producer,
            preparation=first(chain).event,chain,
            comparison=relation_ref(agenda.samples[witness.comparison]),
            comparisons=relation_ref.(agenda.samples[witness.comparisons]),status=:hypothesis),
        local_effects_complete=row.effects.complete && isempty(row.effects.residual))
    isempty(withdrawals) || (outcome=merge(outcome,(withdrawn_preparations=withdrawals,)))
    push!(agenda.outcomes,outcome)
    return outcome
end

function effect_relation(family,prototype,values)
    return string(family) * "-" * semantic_hash([prototype,values])
end

function program_effect_relation(family,prototype,values,domain=nothing)
    meaning = family == :count ? (members=prototype,domain=count_domain_ref(something(domain,CountDomain()),prototype)) : prototype
    return effect_relation(family,meaning,values)
end

function producer_relations(rule,fragments=nothing)
    return [program_effect_relation(model.family,
        isnothing(model.measurement) ? model.template : meter_pattern(model.measurement),
        producer_values(model,rule,isnothing(fragments) ? nothing : fragments[i]),
        model.count_domain) for (i,model) in pairs(rule.effects)]
end

function producer_values(model,rule,fragment)
    if model.family==:selection
        return Tuple(relative_click(model.values,rule.click.support))
    elseif isnothing(model.output_relation) || isnothing(fragment)
        return model.values
    end
    return model.family==:pigment ? [fragment.value,fragment.expected] : collect(fragment.expected)
end

function observed_producer!(agenda,sample,before,after;groups=nothing)
    output = sample.effects
    (sample.advanced || isempty(output.effects)) && return nothing
    if !endpoint_effects_observed(output)
        all(e->local_output_observed(output,e),output.effects) || return nothing
    end
    rule = observed_joint_model(output,before,after;before_groups=groups)
    rule.action_id==6 && isnothing(rule.click) && return nothing
    primary=index_observed_rule!(agenda,sample,output,rule)
    domains=[index_observed_rule!(agenda,sample,output,world) for world in
        competing_count_domains(rule,output,before,after;groups)]
    return merge(primary,(;domains))
end

function index_observed_rule!(agenda,sample,output,rule)
    action=rule.action_id
    relations = producer_relations(rule)
    scope = rule.click
    profile = action == 6 ? click_profile(scope.support,scope.point) : primitive_profile(action)
    origin = isnothing(scope) ? (0,0) : anchor(scope.support)
    visibility = [[(x-origin[1],y-origin[2],c) for (x,y,c) in model.visibility] for model in rule.effects]
    guards = isnothing(scope) ? [model.position for model in rule.effects] :
        relative_effect_roles(scope) ? scope.offsets : [origin]
    port_keys=[m.family==:count ? ("count",count_domain_ref(m.count_domain,m.template)) :
        m.family==:measurement ? ("measurement",meter_identity(m.measurement)) : relation
        for (m,relation) in zip(rule.effects,relations)]
    shape_claim=all(m->!isnothing(m.numeric),rule.effects) || isnothing(rule.patch) ? nothing : (rule.patch.moving,rule.patch.fixed)
    key = semantic_hash([profile,port_keys,guards,visibility,rule.spacing,rule.entry_colors,shape_claim])
    producer = get!(agenda.producers,key) do
        push!(get!(Vector{String},agenda.by_action,profile),key)
        for relation in unique(relations)
            push!(get!(Vector{String},agenda.by_relation,relation),key)
        end
        RelationProducer(rule,relations,Int[],Int[])
    end
    for relation in setdiff(relations,producer.relations)
        push!(producer.relations,relation)
        push!(get!(Vector{String},agenda.by_relation,relation),key)
    end
    i=length(agenda.samples)
    i in producer.support || push!(producer.support,i)
    if sample.state=="NOT_FINISHED"
        occurrences=get!(Vector{Int},agenda.produced_at,sample.context)
        i in occurrences || push!(occurrences,i)
    end
    evidence_scope = output.complete ? :observed_transition : scene_translation_unresolved(output) ?
        :observed_scene_coordinates : :observed_endpoints
    return (;key,relations,scope=evidence_scope)
end

function relation_checks(proposal,after,effects;groups=nothing,boundary=nothing)
    isnothing(proposal) && return nothing
    isnothing(groups) && !isempty(proposal.tests) && (groups = public_components(after))
    results = NamedTuple[]
    for test in proposal.tests
        verdict = measure_joint((model=test.rule,fragments=test.fragments),after;effects,groups,boundary)
        truth = joint_query_truth(verdict.assessments)
        status = truth == disproven ? :refuted : truth == proven ? :established : :unresolved
        push!(results,(producer=test.key,scope=test.scope,status,expected=test.expected,
            actual=verdict.actual,judgments=verdict.assessments))
    end
    result = if !isempty(results)
        any(row->row.status == :established,results) ? :established :
            all(row->row.status == :refuted,results) ? :refuted : :unresolved
    elseif effects.complete && !isempty(effects.effects)
        :observed
    else
        :unresolved
    end
    return (;intent=proposal.intent,result,tests=results)
end

# Only record continuity of the publicly observed colored support. Treat a
# replacement at the pointer, including a transient replacement, as unknown.
function click_continuity(support,groups,point,frames,regions,static_scene)
    static_scene && return (;stationary_pointer=true,static_pointer_scene=true,stationary_surrounds=String[])
    x,y = point
    surrounds = filter(groups) do shape
        shape === support && return false
        left,right = extrema(first,shape)
        left <= x <= right || return false
        top,bottom = extrema(c->c[2],shape)
        return top <= y <= bottom
    end
    for (i,frame) in enumerate(frames)
        parts = isnothing(regions) ? color_components(frame) : regions.frames[i]
        if !checkbounds(Bool,frame,y+1,x+1) || parts.groups[parts.owner[y+1,x+1]] != support
            return (;stationary_pointer=false,static_pointer_scene=false,stationary_surrounds=String[])
        end
        filter!(surrounds) do shape
            u,v,_ = first(shape)
            checkbounds(Bool,frame,v+1,u+1) && parts.groups[parts.owner[v+1,u+1]] == shape
        end
    end
    return (;stationary_pointer=true,static_pointer_scene=false,stationary_surrounds=semantic_hash.(surrounds))
end

# Flood the complement of the role's support within its bounding box. Escape to
# any edge distinguishes an open notch from a hole enclosed in all four directions.
function pointer_zone(region,point)
    support = effect_points(region.support)
    point in support && return :support
    left,right,top,bottom = region.bounds
    queue = Pixel[point]
    seen = Set(queue)
    for (x,y) in queue
        (x==left || x==right || y==top || y==bottom) && return :box_gap
        for (dx,dy) in FOUR_NEIGHBORS
            cell = (x+dx,y+dy)
            (cell in seen || cell in support) && continue
            push!(seen,cell)
            push!(queue,cell)
        end
    end
    return :hole
end

function preceding_click_role(agenda,previous,part)
    regions = get(part,:rival_regions,nothing)
    (previous == 0 || isnothing(regions)) && return nothing
    row = agenda.samples[previous]
    (row.advanced || row.state != "NOT_FINISHED" || isnothing(row.binding) ||
        !get(row.binding,:stationary_pointer,false)) && return nothing
    x,y = row.binding.point
    hits = filter(regions) do region
        left,right,top,bottom = region.bounds
        left <= x <= right && top <= y <= bottom
    end
    length(hits) == 1 || return nothing
    region = only(hits)
    owner = part.basis == region.support ? :bound : :rival
    zone = pointer_zone(region,(x,y))
    if zone != :support && !get(row.binding,:static_pointer_scene,false)
        semantic_hash(region.support) in get(row.binding,:stationary_surrounds,()) || return nothing
    end
    return (;owner,zone)
end

function observe_relations!(agenda,before,after,effects,contact,site_changes,proposal;
                            groups=nothing,after_groups=nothing,after_regions=nothing,
                            context_obligation=nothing,
                            confirmation_group::Union{Nothing,String}=nothing)
    prev,next = before.observation,after.observation
    advanced = next.levels_completed > prev.levels_completed
    nothing_visible = same_intervention_context(prev,next) && all(==(last(prev.frames)),next.frames)
    binding = if effects.action["id"] == 6
        point = action_key(effects.action)[2:3]
        observed_groups = isnothing(groups) ? public_components(last(prev.frames)) : groups
        support = point_component(observed_groups,point)
        if !isnothing(support)
            lineage = get!(() -> effects.before_id * "-" * join(point,"-"),agenda.lineages,support)
            continuity = click_continuity(support,observed_groups,point,next.frames,after_regions,nothing_visible)
            (;lineage,point,appearance=click_profile(support,point),continuity...)
        end
    end
    prior = agenda.previous == 0 ? nothing : agenda.samples[agenda.previous]
    dependency = !isnothing(prior) && !isnothing(proposal) &&
        proposal.intent in (:distinguish_changed_context,:test_delayed_effect,:test_history_response,:prepare_history_response,
            :complete_preparation,:continue_outcome_preparation,:continue_outcome_relation) ?
        relation_ref(prior) : nothing
    next_context = relation_context(next)
    depth = isnothing(prior) ? 1 : prior.history_depth+1
    sample = RelationSample(effects,prev.levels_completed,agenda.attempt,relation_context(prev),
        next_context,relation_receipt(next,next_context),agenda.previous,depth,next.state,advanced,nothing_visible,prev.available_actions,
        binding,dependency,contact,site_changes)
    push!(agenda.samples,sample)
    index = length(agenda.samples)
    agenda.confirmation_groups[index] = isnothing(confirmation_group) ? effects.event_id : confirmation_group
    action = action_key(effects.action)
    previous = previous_key(agenda,sample.preceding)
    push!(get!(Vector{Int},agenda.visits,(sample.context,action)),index)
    if haskey(effects.public_delta,"available_actions") && !advanced && next.state == "NOT_FINISHED"
        before_groups = isnothing(groups) ? public_components(last(prev.frames)) : groups
        agenda.preparation_roles[index] = visible_role_multiset(before_groups)
    end
    if sample.preceding != 0 && agenda.samples[sample.preceding].unchanged
        push!(agenda.pairs,(sample.context,previous,action))
    end
    context_primary = !isnothing(proposal) && proposal.intent==:distinguish_changed_context
    context_primary && (context_obligation=proposal.obligation)
    comparison = if !isnothing(context_obligation) && !isnothing(binding)
        confirm_changed_context!(agenda,sample,binding,context_obligation,index)
    end
    feedback = relation_checks(proposal,last(next.frames),effects;groups=after_groups,boundary=receipt_query_boundary(prev,next))
    if !isnothing(proposal) && proposal.intent in
            (:recover_confirmed_progress,:restore_failure_experiment_context,:explore_observed_frontier_path)
        observed = sample.next_context == proposal.obligation.expected &&
            sample.advanced == proposal.obligation.advanced && sample.state == "NOT_FINISHED"
        feedback = merge(feedback,(result=observed ? :established : :refuted,))
    elseif !isnothing(proposal) && (proposal.intent in (:probe_observed_advancement,:continue_outcome_relation) ||
            proposal.intent == :execute_relation_policy &&
            get(proposal.obligation,:public_outcome,nothing) == "advancement")
        feedback = merge(feedback,(result=sample.advanced ? :established : :refuted,))
        if proposal.intent == :probe_observed_advancement && !sample.advanced
            transfer = proposal.obligation.transfer
            if !isnothing(transfer)
                counterexample = get!(agenda.advancement_counterexamples,transfer,index)
                feedback = merge(feedback,(;withdrawn_transfer=(;
                    scope=transfer,event=relation_ref(agenda.samples[counterexample]))))
            end
        end
    elseif !isnothing(proposal) && proposal.intent in (:test_preparation_omission,:test_rebound_omission)
        source = agenda.samples[proposal.obligation.consumer]
        same = same_relation_response(sample,source)
        status = sample.unchanged ? :changed_to_no_effect : same ? :same_response : :different_response
        feedback = merge(feedback,(;result=:observed,omission=(;status,writer=proposal.obligation.writer,
            consumer=relation_ref(source),baseline_effects=length(source.effects.effects),
            candidates=proposal.obligation.candidates,uncontrolled=proposal.obligation.uncontrolled,
            isolated=proposal.obligation.isolated,
            scope=get(proposal.obligation,:paired_scope,:observed_context))))
    elseif !isnothing(proposal) && proposal.intent == :prepare_public_outcome
        legal = proposal.obligation.action in next.available_actions
        feedback = merge(feedback,(result=next.state == "NOT_FINISHED" && legal ? :established : :refuted,))
    elseif !isnothing(proposal) && proposal.intent == :execute_relation_policy &&
            hasproperty(proposal.obligation,:public_available)
        legal = all(in(observed_action_gain(sample)),proposal.obligation.public_available)
        feedback = merge(feedback,(result=next.state == "NOT_FINISHED" && legal ? :established : :refuted,))
    elseif context_primary
        isnothing(comparison) || (feedback=merge(feedback,(;result=:observed,comparison)))
    end
    if !isnothing(feedback)
        history = !isempty(proposal.tests) && (action[1] == 6 ||
            proposal.intent in (:test_concrete_effect,:execute_relation_policy)) ?
            relation_history_key(agenda,sample.context,sample.preceding) : nothing
        for (row,test) in zip(feedback.tests,proposal.tests)
            producer = agenda.producers[row.producer]
            row.status == :refuted && push!(producer.refuted,index)
            moving = findfirst(part->haskey(part,:entry_alternatives),test.fragments)
            if !isnothing(moving) && row.status in (:established,:refuted)
                part = test.fragments[moving]
                trials = get!(Vector{NamedTuple},producer.competition_trials,part.entry_alternatives)
                click_role = preceding_click_role(agenda,sample.preceding,part)
                push!(trials,(;index,origin=part.value,layout=part.rival_layout,click_role,row.status))
            end
            if !isnothing(history) && row.status in (:established,:refuted)
                scope = effect_experiment_scope(sample.level,action,history,test)
                push!(agenda.checked_effects,scope)
            end
        end
    end
    residual_questions=[sequence_residual_queries(before,after,effects);transient_residual_queries(before,after,effects)]
    transitions = observe_transitions!(agenda.transitions,prev,next,effects.event_id,effects.before_id,
        proposal,groups,after_groups;context=sample.context,after_regions,pattern=effects.pattern,
        residuals=residual_questions,history=endpoint_history(agenda,sample.context;before_ref=effects.before_id))
    if !isempty(transitions.checks)
        feedback = merge(feedback,(transition_checks=transitions.checks,))
        if proposal.intent in (:test_endpoint_transform,:apply_endpoint_transform)
            statuses = getproperty.(transitions.checks,:status)
            result = if :established in statuses && :refuted in statuses
                :distinguished
            elseif all(==(:refuted),statuses)
                :refuted
            elseif all(==(:established),statuses)
                :established
            else
                :unresolved
            end
            feedback = merge(feedback,(;result))
        end
    end
    contract = observed_producer!(agenda,sample,last(prev.frames),last(next.frames);groups)
    fact_flow = record_relation_use!(agenda,index,prev,next,proposal,contract,feedback,groups,after_groups,after_regions)
    public_outcome = record_public_outcome!(agenda,index,fact_flow)
    if !isnothing(contract) && !isnothing(prior) && prior.unchanged && next.state == "NOT_FINISHED" &&
            index ∉ agenda.uses.rebound_receipts && sample.preceding ∉ agenda.uses.rebound_receipts
        contrasted = any(get(agenda.visits,(sample.context,action),Int[])) do at
            row = agenda.samples[at]
            at ∉ agenda.uses.rebound_receipts && row.unchanged && previous_key(agenda,row.preceding) != previous
        end
        if contrasted
            push!(get!(Vector{Tuple{Int,String}},agenda.delayed,prior.context),(index,contract.key))
        end
    end
    if advanced
        state = (first(action),first(previous))
        push!(get!(Vector{Int},agenda.advancement,state),index)
        if first(action) != 6
            before_groups = isnothing(groups) ? public_components(last(prev.frames)) : groups
            agenda.advancement_roles[index] = visible_role_multiset(before_groups)
        end
        empty!(agenda.lineages)
    else
        links = [(effect.before,effect.after,agenda.lineages[effect.before]) for effect in effects.effects
            if effects.complete && effect.family in (:translation,:pigment) && haskey(agenda.lineages,effect.before)]
        for (source,_,_) in links
            delete!(agenda.lineages,source)
        end
        for (_,target,lineage) in links
            agenda.lineages[target] = lineage
        end
    end
    failure = if next.state == "GAME_OVER"
        scope = (sample.context,previous,action)
        novel = !haskey(agenda.failures,scope)
        agenda.failures[scope] = index
        (;scope,novel,context=sample.context,history=relation_ref.(agenda.samples[agenda.start:end]),
            attribution=:unresolved)
    end
    agenda.previous = advanced ? 0 : index
    unresolved = copy(effects.alternatives)
    isempty(effects.residual) || push!(unresolved,"unexplained_pixel_changes")
    nothing_visible && push!(unresolved,"possible_delayed_effect")
    observation = (;event=effects.event_id,before=effects.before_id,context=sample.context,after=sample.next_context,
        confirmation_group=agenda.confirmation_groups[index],
        attempt=sample.attempt,prior=sample.preceding == 0 ? nothing : relation_ref(agenda.samples[sample.preceding]),
        reached=(;advanced,state=next.state),binding,contact=isnothing(contact) ? nothing : contact.event,
        site_transitions=[row.observed for row in site_changes],producer=contract,feedback,failure,unresolved,
        public_outcome,fact_flow,residual_questions,transition_observations=transitions.learned,witnessed_transitions=transitions.witnessed)
    return isnothing(comparison) ? observation : merge(observation,(;context_comparison=comparison))
end

function outcome_preparations(agenda,obs,decision,context)
    offers = NamedTuple[]
    appearances = nothing
    current_history = relation_history_key(agenda,context,agenda.previous)
    for outcome in Iterators.reverse(agenda.outcomes)
        (outcome.result == :failure || isempty(outcome.requirements) ||
            outcome.preparation.action in obs.available_actions) && continue
        for (step,preparation) in enumerate(outcome.requirements)
            preparation.action in obs.available_actions && continue
            row = agenda.samples[preparation.index]
            Set(row.available) == Set(obs.available_actions) || continue
            if isnothing(row.binding)
                isnothing(appearances) && (appearances = visible_role_multiset(decision.groups))
                get(agenda.preparation_roles,preparation.index,nothing) == appearances || continue
            end
            candidates = findall(decision.ranked) do option
                key = action_key(option.action)
                first(key) == row.effects.action["id"] || return false
                observed = get(agenda.visits,(context,key),Int[])
                any(i->relation_history_key(agenda,context,agenda.samples[i].preceding) == current_history,observed) &&
                    return false
                isnothing(row.binding) && return true
                support = point_component(decision.groups,key[2:3])
                return !isnothing(support) && click_profile(support,key[2:3]) == row.binding.appearance
            end
            isempty(candidates) && continue
            reads = relation_refs(agenda.samples[outcome.index])
            for required in outcome.requirements
                append!(reads,relation_refs(agenda.samples[required.index]))
            end
            links = [(;required.event,required.action,required.relation) for required in outcome.requirements]
            obligation = (;outcome=outcome.event,preparation=relation_ref(row),action=preparation.action,
                relation=preparation.relation,scope=row.context == context ? "observed_instance" : "new_instance",
                chain=links,step)
            unique!(reads)
            for candidate in candidates
                push!(offers,(;action=decision.ranked[candidate].action,intent=:prepare_public_outcome,tests=NamedTuple[],reads,obligation))
            end
        end
    end
    return offers
end
outcome_preparation(args...;kwargs...) = first_offer(outcome_preparations(args...;kwargs...))

function partition_experiments(agenda,scene,obs,context,regions)
    offers = NamedTuple[]
    (isnothing(regions) || 6 ∉ obs.available_actions) && return offers
    index = findlast(!isnothing,regions.topology)
    isnothing(index) && return offers
    change = regions.topology[index]
    change.status == "observed_overlap" || return offers
    affected = BitSet(merge.after for merge in change.merges)
    for split in change.splits
        union!(affected,first.(split.after))
    end
    isempty(affected) && return offers
    labels = last(regions.frames).owner
    for candidate in scene
        candidate.broad && continue
        x,y = candidate.point
        label = labels[y+1,x+1]
        label in affected || continue
        action = click_action(candidate.point)
        haskey(agenda.visits,(context,action_key(action))) && continue
        obligation = (;source=regions.event,response_frame=index-1,region=label,
            binding=candidate.instance,status="unresolved")
        push!(offers,(;action,intent=:probe_partition_binding,tests=NamedTuple[],reads=[regions.event],obligation))
    end
    return offers
end
partition_experiment(args...;kwargs...) = first_offer(partition_experiments(args...;kwargs...))

function matches_outcome_binding(row,action,groups)
    id,x,y = action_key(action)
    id == row.effects.action["id"] || return false
    id == 6 || return true
    isnothing(row.binding) && return false
    support = point_component(groups,(x,y))
    return !isnothing(support) && click_profile(support,(x,y)) == row.binding.appearance
end

function rebound_outcome_action(row,decision)
    candidate = findfirst(item->matches_outcome_binding(row,item.action,decision.groups),decision.ranked)
    return isnothing(candidate) ? nothing : decision.ranked[candidate].action
end

function equivalent_effect_roles(agenda,source,target)
    first,second = agenda.producers[source],agenda.producers[target]
    first.relations == second.relations || return nothing
    a,b = first.rule.click,second.rule.click
    relative_effect_roles(a) && relative_effect_roles(b) || return nothing
    a.offsets == b.offsets && all(!isnothing,a.offsets) || return nothing
    return (;source,target,offsets=a.offsets)
end

unverified_competing_role(test) = test.scope == :unverified &&
    any(part->haskey(part,:entry_alternatives),get(test,:fragments,()))

function outcome_preparation_step(agenda,witness,step,obs,decision,context,target;
                                  meters,condition_view,confirmed=String[],prepared_roles=NamedTuple[])
    at, producer = witness.steps[step]
    source = agenda.samples[at]
    Set(source.available) == Set(obs.available_actions) || return nothing
    history = relation_history_key(agenda,context,agenda.previous)
    for item in decision.ranked
        action = item.action
        action["id"] == source.effects.action["id"] || continue
        key = action_key(action)
        if step == 1 && any(index->relation_history_key(agenda,context,agenda.samples[index].preceding) == history,
                get(agenda.visits,(context,key),Int[]))
            continue
        end
        observed_failure(agenda,context,action_key(action),agenda.previous) && continue
        tests = prepare_relation_tests(agenda,context,obs,decision.groups,action;meters,condition_view)
        matching = findfirst(test->test.key == producer,tests)
        equivalence = nothing
        if isnothing(matching)
            for (index,test) in enumerate(tests)
                test.scope in (:bound,:replicated) || continue
                equivalence = equivalent_effect_roles(agenda,producer,test.key)
                isnothing(equivalence) && continue
                matching = index
                break
            end
        end
        isnothing(matching) && continue
        contract = tests[matching]
        unverified_competing_role(contract) && continue
        expected = contract.expected
        all(test->test.expected == expected,tests) || continue
        comparison,outcome = agenda.samples[[witness.comparison,witness.outcome]]
        chain = outcome_relation_chain(agenda,witness)
        obligation = (;producer=contract.key,target,comparison=relation_ref(comparison),
            preparation=relation_ref(source),outcome=relation_ref(outcome),index=witness.outcome,
            sought=contract.relations,scope=:hypothesis,chain,step,confirmed)
        isnothing(equivalence) || (obligation = merge(obligation,(;role_equivalence=equivalence)))
        reads = unique([reduce(vcat,relation_refs.(agenda.samples[witness.comparisons]));relation_refs(outcome);confirmed;
            [ref for (index,_) in witness.steps for ref in relation_refs(agenda.samples[index])]])
        intent = step == 1 ? :establish_outcome_relation : :continue_outcome_preparation
        role_reads = outcome_preparation_reads(agenda,prepared_roles)
        isnothing(role_reads) && continue
        isempty(role_reads) || (obligation=merge(obligation,(;role_reads)))
        return (;action,intent,tests=[contract],reads,obligation,witness,prepared_roles)
    end
    return nothing
end

function outcome_preparation_reads(agenda,roles)
    reads = NamedTuple[]
    for role in roles
        fact = get(agenda.uses.roles,role.support,nothing)
        !isnothing(fact) && fact.writer==role.writer && fact.output_port==role.port || return nothing
        writer = relation_ref(agenda.samples[role.writer])
        push!(reads,(;writer,role.port,usage="outcome_preparation",support=semantic_hash(role.support)))
    end
    return reads
end

function confirmed_outcome_roles(agenda,proposal)
    current = length(agenda.samples)
    sample = agenda.samples[current]
    source = first(proposal.witness.steps[proposal.obligation.step])
    prior = get(proposal,:prepared_roles,NamedTuple[])
    roles = NamedTuple[]
    # Only a source input and a matching current receipt can license replacing
    # an earlier port. Unrelated changes and transient losses remain unknown.
    observed = relation_inputs(agenda,current)
    training = relation_inputs(agenda,source)
    for role in prior
        consumed = any(training) do a
            a.usage==:observed_input && a.writer==role.source && a.output_port==role.port &&
                any(b->b.usage==:observed_input && b.writer==role.writer &&
                    b.output_port==role.port && b.input_port==a.input_port,observed)
        end
        consumed || push!(roles,role)
    end
    for (port,effect) in enumerate(sample.effects.effects)
        effect.family in (:pigment,:translation) && !isempty(effect.after) || continue
        push!(roles,(;source,writer=current,port,support=effect.after))
    end
    return roles
end

function prepare_outcome_relations(agenda,obs,decision,context;meters,condition_view)
    offers = NamedTuple[]
    for witness in Iterators.reverse(agenda.outcome_relations)
        target = rebound_outcome_action(agenda.samples[witness.outcome],decision)
        isnothing(target) && continue
        next = outcome_preparation_step(agenda,witness,1,obs,decision,context,target;meters,condition_view)
        isnothing(next) || push!(offers,next)
    end
    return offers
end
prepare_outcome_relation(args...;kwargs...) = first_offer(prepare_outcome_relations(args...;kwargs...))

function advancement_probes(agenda,obs,decision,context)
    isempty(agenda.advancement) && return NamedTuple[]
    previous = previous_key(agenda,agenda.previous)
    current_history = relation_history_key(agenda,context,agenda.previous)
    available = Set(obs.available_actions)
    domain = Tuple(sort!(collect(available)))
    scene = nothing
    choices = NamedTuple[]
    for item in decision.ranked
        key = action_key(item.action)
        history = get(agenda.advancement,(first(key),first(previous)),nothing)
        isnothing(history) && continue
        prior = get(agenda.visits,(context,key),Int[])
        any(index->!agenda.samples[index].advanced &&
            relation_history_key(agenda,context,agenda.samples[index].preceding) == current_history,prior) && continue
        profile = if first(key) == 6
            point = key[2:3]
            support = point_component(decision.groups,point)
            isnothing(support) && continue
            click_profile(support,point)
        else
            isnothing(scene) && (scene = visible_role_multiset(decision.groups))
            scene
        end
        transfer = (level=obs.levels_completed,action=first(key),previous=first(previous),
            role=profile,available=domain)
        for index in Iterators.reverse(history)
            row = agenda.samples[index]
            Set(row.available) == available || continue
            new_instance = row.context != context
            if new_instance
                # A failed experiment withdraws the broad transfer claim.
                # Other bindings still compete through normal exploration.
                haskey(agenda.advancement_counterexamples,transfer) && continue
            else
                relation_history_key(agenda,context,row.preceding) == current_history || continue
            end
            matches = first(key) == 6 ? !isnothing(row.binding) && row.binding.appearance == profile :
                get(agenda.advancement_roles,index,nothing) == profile
            matches || continue
            push!(choices,(;action=item.action,row,transfer=new_instance ? transfer : nothing,
                prior=length(prior),rank=item.rank))
            break
        end
    end
    sort!(choices;by=item->(!isnothing(item.transfer),item.prior,item.rank))
    return map(choices) do best
        obligation = (;source=relation_ref(best.row),expected="public_advancement",
            scope=isnothing(best.transfer) ? "observed_instance" : "new_instance",
            source_level=best.row.level,transfer=best.transfer)
        return (;action=best.action,intent=:probe_observed_advancement,tests=NamedTuple[],
            reads=relation_refs(best.row),obligation)
    end
end
advancement_probe(args...;kwargs...) = first_offer(advancement_probes(args...;kwargs...))

function verified_instance(agenda,producer,context,action,previous,level;condition=nothing)
    history = relation_history_key(agenda,context,previous)
    exact(index) = begin
        row = agenda.samples[index]
        row.context == context && action_key(row.effects.action) == action &&
            relation_history_key(agenda,context,row.preceding) == history
    end
    any(exact,producer.refuted) && return :counterexample
    clashes = any(get(agenda.visits,(context,action),Int[])) do index
        exact(index) && agenda.samples[index].unchanged
    end
    clashes && return :counterexample
    any(exact,producer.support) && return :bound
    refined_history(history_scope(agenda,context)) && return :unverified
    # Both local effects and disagreement remain in the same index.
    # Evidence for visual transfer excludes terminal outcomes.
    support = filter(producer.support) do index
        row = agenda.samples[index]
        !scene_translation_unresolved(row.effects) &&
            (isnothing(condition) || relation_ref(row) in condition.support)
    end
    witnesses = [index for index in support for row in (agenda.samples[index],)
        if row.level == level && row.state == "NOT_FINISHED" && !isnothing(row.binding)]
    contradicted = any(producer.refuted) do index
        row = agenda.samples[index]
        row.level == level && (isnothing(condition) || relation_ref(row) ∉ condition.excluded)
    end
    if action[1] != 6
        comparable = [index for index in support for row in (agenda.samples[index],)
            if row.level == level && row.state == "NOT_FINISHED" &&
                first(previous_key(agenda,row.preceding)) == first(previous_key(agenda,previous))]
        contexts = Set(agenda.samples[index].context for index in comparable)
        origins = Set(relation_trial_origin(agenda,index) for index in comparable)
        return length(contexts) >= 2 && length(origins) >= 2 && !contradicted ? :replicated : :unverified
    end
    return length(Set(agenda.samples[index].binding.point for index in witnesses)) >= 2 &&
        length(Set(agenda.samples[index].binding.lineage for index in witnesses)) >= 2 &&
        length(Set(relation_trial_origin(agenda,index) for index in witnesses)) >= 2 &&
        !contradicted ? :replicated : :unverified
end

function compare_pointer_roles(agenda,producer,trials,previous,part,level,context)
    refined_history(history_scope(agenda,context)) && return nothing
    role = preceding_click_role(agenda,previous,part)
    isnothing(role) && return nothing
    checked = [t for t in trials if !isnothing(get(t,:click_role,nothing)) &&
        agenda.samples[t.index].level == level && agenda.samples[t.index].state == "NOT_FINISHED" &&
        !refined_history(history_scope(agenda,agenda.samples[t.index].context))]
    passed = filter(t->t.status == :established,checked)
    failed = filter(t->t.status == :refuted,checked)
    (isempty(failed) || length(unique(t.origin for t in passed)) < 2 ||
        length(unique(agenda.samples[t.index].context for t in passed)) < 2) && return nothing
    owner = first(passed).click_role.owner
    all(t->t.click_role.owner == owner,passed) || return nothing
    # Preserve the finite version space. Body, enclosed complements and open
    # notches can be indistinguishable in training and disagree at a new point.
    zones = (:support,:hole,:box_gap)
    hypotheses = NamedTuple[]
    for mask in 1:7
        accepted = [z for (i,z) in enumerate(zones) if !iszero(mask & (1 << (i-1)))]
        all(t->t.click_role.zone in accepted,passed) || continue
        any(t->t.click_role.owner == owner && t.click_role.zone in accepted,failed) && continue
        push!(hypotheses,(;owner,zones=accepted,accepts=role.owner == owner && role.zone in accepted))
    end
    isempty(hypotheses) && return nothing
    agreement = all(h->h.accepts,hypotheses) ? :supported :
        any(h->h.accepts,hypotheses) ? :split : :excluded
    matching = filter(t->t.click_role == role,passed)
    replicated = agreement == :supported && length(unique(t.origin for t in matching)) >= 2 &&
        length(unique(agenda.samples[t.index].context for t in matching)) >= 2
    excluded = Set(t.index for t in failed)
    any(i->agenda.samples[i].level == level && i ∉ excluded,producer.refuted) && return nothing
    refs = reduce(vcat,(vcat(relation_refs(agenda.samples[t.index]),
        relation_refs(agenda.samples[agenda.samples[t.index].preceding])) for t in checked))
    append!(refs,relation_refs(agenda.samples[previous]))
    return (;kind=:preceding_click_in_competing_region,observed=role,hypotheses,agreement,replicated,
        supports=[relation_ref(agenda.samples[t.index]) for t in passed],
        excludes=[relation_ref(agenda.samples[t.index]) for t in failed],reads=unique!(refs))
end

function competition_scope(agenda,producer,context,previous,level,scope,part,models)
    trials = get(producer.competition_trials,part.entry_alternatives,())
    history = relation_history_key(agenda,context,previous)
    reads = String[]
    positions = Set{Pixel}()
    witnessed = false
    last_negative = 0
    for trial in trials
        row = agenda.samples[trial.index]
        row.level == level && row.state == "NOT_FINISHED" || continue
        relation_history_key(agenda,context,row.preceding) == history || continue
        ref = relation_ref(row)
        push!(reads,ref)
        if trial.status == :refuted
            # This concrete comparison no longer distinguishes the proposed
            # effect unless a revised condition separates the negative receipt.
            if trial.layout == part.rival_layout && trial.origin == part.value &&
                    !any(model->ref in model.condition.excluded,models)
                last_negative = trial.index
            end
        elseif isempty(models) || any(model->ref in model.condition.support,models)
            push!(positions,trial.origin)
            witnessed |= row.context == context && trial.origin == part.value
        end
    end
    pointer = compare_pointer_roles(agenda,producer,trials,previous,part,level,context)
    if !isnothing(pointer)
        append!(reads,pointer.reads)
        pointer.agreement == :excluded && return (:withdrawn,reads,pointer)
        return (pointer.replicated ? :replicated : :unverified,reads,pointer)
    end
    if last_negative > 0
        new_support = any(producer.support) do at
            at > last_negative || return false
            row = agenda.samples[at]
            row.level == level && row.state == "NOT_FINISHED" &&
                relation_history_key(agenda,context,row.preceding) == history &&
                any(e->e.family == :translation && e.before == part.basis &&
                    Tuple(e.values) == part.expected,row.effects.effects)
        end
        return (new_support ? :unverified : :withdrawn,reads,nothing)
    end
    # A unique palette is a hypothesis. Transfer needs positive receipts from
    # distinct competing roles and the regular condition/replication checks.
    qualified = witnessed || scope == :replicated && length(positions) >= 2
    return (qualified ? scope : :unverified,reads,nothing)
end

function witnessed_motion_channel(rule,fragments,frame)
    length(rule.effects) == length(fragments) == 1 || return false
    part = only(fragments)
    part.family == :translation && part.expected != (0,0) || return false
    return visible_support(frame,part.basis) && destination_colors(frame,[part]) == rule.entry_colors
end

function prepare_relation_tests(agenda,context,obs,groups,action;meters=(),condition_view=nothing,
                                enclosure=nothing,role_index=nothing,competing_only=false)
    point = action_key(action)
    role = action["id"] == 6 ? point_component(groups,point[2:3]) : nothing
    action["id"] == 6 && isnothing(role) && return NamedTuple[]
    profile = isnothing(role) ? primitive_profile(action["id"]) : click_profile(role,point[2:3])
    ids = get(agenda.by_action,profile,String[])
    isempty(ids) && return NamedTuple[]
    frame = last(obs.frames)
    isnothing(enclosure) && (enclosure = enclosure_pairs(groups))
    competition = isnothing(condition_view) ? nothing : get(condition_view,:competition,nothing)
    isnothing(role_index) && !isnothing(competition) && (role_index = EffectRoleIndex(competition))
    previous = agenda.previous
    tests = NamedTuple[]
    for key in ids
        producer = agenda.producers[key]
        models = isnothing(condition_view) ? () : get(condition_view.models,relation_condition_key(producer.rule),())
        if competing_only && !any(m->!isnothing(role_boundary_condition(m.condition)),models)
            targets = [role.target for role in enclosure]
            ambiguous(effect) = effect.family == :translation &&
                length(model_candidates(effect,groups,targets,role_index)) > 1
            any(ambiguous,producer.rule.effects) || continue
        end
        scope = verified_instance(agenda,producer,context,point,previous,obs.levels_completed)
        scope == :counterexample && continue
        # Unrestricted matches of a deterministic relative footprint are still
        # experiments until there are concrete outcomes at multiple bindings.
        rule = producer.rule
        first_comparison = isnothing(role_index) ? 1 : length(role_index.comparisons)+1
        conditions = NamedTuple[]
        if isempty(models)
            eval = evaluate_joint_rule(rule,frame,groups,enclosure,action;meters,relative_transfer=true,role_index)
            assessable_binding(eval) || continue
        else
            matches = NamedTuple[]
            for model in models
                known = candidate_evaluation(model,frame,groups,enclosure,action,condition_view.history;
                    meters,transients=condition_view.transients,role_index,relative_transfer=true,source=get(condition_view,:source,nothing),
                    components=get(condition_view,:components,nothing))
                assessable_binding(known) || continue
                # The condition may be shared with another training instance. Bind this
                # producer's roles as well before attributing that instance's prediction.
                bound = if model.rule === rule
                    known
                else
                    candidate_evaluation(model,frame,groups,enclosure,action,condition_view.history;rule,
                        meters,transients=condition_view.transients,role_index,relative_transfer=true,
                        source=get(condition_view,:source,nothing),components=get(condition_view,:components,nothing))
                end
                assessable_binding(bound) && plan_channels(bound.fragments) == plan_channels(known.fragments) || continue
                push!(matches,(;model,bound))
            end
            isempty(matches) && continue
            eval = first(matches).bound
            all(match->plan_channels(match.bound.fragments) == plan_channels(eval.fragments),matches) || continue
            for match in matches
                model = match.model
                push!(conditions,(;version=active_id(model),reads=condition_view.reads(model)))
                if scope == :unverified && !isempty(model.condition.excluded)
                    scope = verified_instance(agenda,producer,context,point,previous,obs.levels_completed;
                        condition=model.condition)
                end
            end
        end
        expected = plan_channels(eval.fragments)
        isnothing(expected) && continue
        competing = findfirst(part->haskey(part,:entry_alternatives),eval.fragments)
        competition_reads = String[]
        pointer = nothing
        projection_scope = :not_requested
        if !isnothing(competing)
            scope,competition_reads,pointer = competition_scope(agenda,producer,context,previous,obs.levels_completed,
                scope,eval.fragments[competing],isempty(conditions) ? () : (match.model for match in matches))
            scope == :withdrawn && continue
            isnothing(pointer) || push!(conditions,(;version=semantic_hash([string(pointer.kind),[(string(h.owner),string.(h.zones)) for h in pointer.hypotheses],
                pointer.supports,pointer.excludes]),reads=pointer.reads,comparison=pointer))
        end
        if scope == :unverified && !isnothing(pointer) && pointer.agreement != :excluded &&
                witnessed_motion_channel(rule,eval.fragments,frame)
            projection_scope = :candidate_motion_channel
        elseif scope != :bound && (isnothing(rule.click) ? scope == :replicated : !rule.click.local_pigment)
            guard = (complete=true,)
            projected = projection_patch((model=(;rule,condition=guard),fragments=eval.fragments),frame)
            if !isnothing(projected)
                projection_scope = :frame_patch
            elseif !isnothing(pointer) && pointer.agreement != :excluded && witnessed_motion_channel(rule,eval.fragments,frame)
                # Only the measured displacement is under test. Residual pixels
                # and the successor scene have no prediction in this contract.
                projection_scope = pointer.replicated ? :witnessed_motion_channel : :candidate_motion_channel
            else
                continue
            end
        end
        reads = unique([ref for index in [producer.support;producer.refuted]
            for ref in relation_refs(agenda.samples[index])])
        append!(reads,competition_reads)
        for condition in conditions
            append!(reads,condition.reads)
        end
        scope_history = history_scope(agenda,context)
        if refined_history(scope_history)
            append!(reads,relation_ref.(agenda.samples[frontier_prior(agenda,previous,scope_history.width)]))
        end
        comparisons = isnothing(role_index) ? NamedTuple[] : role_index.comparisons[first_comparison:end]
        for query in comparisons
            append!(reads,query.reads)
        end
        push!(tests,(;key,rule,scope,expected,eval.fragments,reads=unique!(reads),conditions,
            relations=producer.relations,comparisons,projection_scope))
    end
    if any(test->test.scope == :bound,tests)
        filter!(test->test.scope == :bound,tests)
    end
    return tests
end

function experimental_response_score(scores,action,groups)
    haskey(scores,action_key(action)) && return scores[action_key(action)]
    id = action["id"]
    (id != 6 || isempty(scores) || haskey(scores,id)) && return get(scores,id,0.0)
    point = (action["x"],action["y"])
    support = point_component(groups,point)
    isnothing(support) && return 0.0
    return get(scores,(id,click_profile(support,point)),0.0)
end

function separates_current_effects(obligation,tests)
    !isnothing(obligation) && get(obligation,:comparison,nothing) == :distinguish_concrete_effects &&
        distinguish_predictions([test.expected for test in tests]).separated > 0
end

function relation_experiments(agenda,obs,decision,interventions,context;meters=(),uncertainty=Dict{Int,Float64}(),
                             circuit_ref=nothing,history_model=nothing,frontier=nothing,circuit_comparison=nothing)
    offers = history_test_proposals(history_model,decision,obs.available_actions)
    supplied = as_offers(interventions)
    intervention = first_offer(supplied)
    previous = agenda.previous
    prior = previous == 0 ? nothing : agenda.samples[previous]
    condition_view = get(decision,:condition_view,nothing)
    if !isnothing(agenda.restart)
        failure = agenda.restart
        recovery_trace = [failure.prefix;failure.experiment_path]
        if failure.cursor <= length(recovery_trace)
            row = agenda.samples[recovery_trace[failure.cursor]]
            action = row.effects.action
            bound = context == row.context && row.level == obs.levels_completed &&
                action["id"] in obs.available_actions
            if bound && !isnothing(frontier)
                bound = frontier_state(agenda,context,previous) ==
                    frontier_state(agenda,row.context,row.preceding)
            end
            if bound
                obligation = (;failure=failure.event,source=relation_ref(row),
                    expected=row.next_context,advanced=row.advanced,step=failure.cursor)
                intent = failure.cursor <= length(failure.prefix) ?
                    :recover_confirmed_progress : :restore_failure_experiment_context
                push!(offers,(;action,intent,tests=NamedTuple[],
                    reads=unique([failure.event;relation_refs(row)]),obligation))
            end
        end
        if !isnothing(frontier) && !isempty(agenda.uses.omissions) && obs.levels_completed == failure.level
            omitted = current_omission_experiment(frontier,agenda,obs,decision,context)
            if isnothing(omitted)
                node = frontier_state(agenda,context,previous)
                prior_events = frontier_prior(agenda,previous,history_scope(agenda,context).width)
                history_reads = relation_ref.(agenda.samples[prior_events])
                omitted = frontier_omission_route(frontier,agenda,obs,decision,first(decision.ranked).action,node,history_reads)
            end
            if !isnothing(omitted)
                push!(offers,merge(omitted,(;revises_failure=failure.event,reads=unique([failure.event;omitted.reads]))))
            end
        end
        # The original first action is excluded only in its own public context.
        altered(row) = failure.initial != context || action_key(row.action) != failure.first
        rows = [(action=row.action,rank=row.rank) for row in decision.ranked if altered(row)]
        for choice in supplied
            if altered(choice) && all(row->row.action != choice.action,rows)
                push!(rows,(action=choice.action,rank=(0,0)))
            end
        end
        if !isnothing(frontier)
            node = frontier_state(agenda,context,previous)
            tried = get(frontier.outcomes,node,nothing)
            if !isnothing(tried)
                filter!(row->!haskey(tried,action_key(row.action)),rows)
            end
            if isempty(rows)
                fresh = frontier_new_configuration(frontier,node,obs.available_actions)
                if !isnothing(fresh)
                    push!(rows,(action=concrete_action(fresh),rank=(0,0)))
                end
            end
        end
        if !isempty(rows)
            function rank_revision(row)
                key = action_key(row.action)
                support = key[1] == 6 ? point_component(decision.groups,key[2:3]) : nothing
                role = isnothing(support) ? nothing : click_profile(support,key[2:3])
                return (observed_failure(agenda,context,key,previous),
                    !isnothing(failure.role) && role != failure.role,
                    length(get(agenda.visits,(context,key),Int[])),row.rank)
            end
            for row in sort!(rows;by=rank_revision)
                push!(offers,(;action=row.action,intent=:revise_failed_trace,tests=NamedTuple[],
                    reads=[failure.event],obligation=failure))
            end
        end
    end
    if !isnothing(agenda.preparing)
        plan = agenda.preparing
        if get(plan,:kind,nothing) == :outcome_relation
            target = plan.obligation.target
            outcome = agenda.samples[plan.witness.outcome]
            role_reads = outcome_preparation_reads(agenda,plan.prepared_roles)
            if !isnothing(prior) && relation_ref(prior) == plan.event && context == plan.context &&
                    !isnothing(role_reads) && plan.witness in agenda.outcome_relations
                if target["id"] ∉ obs.available_actions || !matches_outcome_binding(outcome,target,decision.groups)
                    target = rebound_outcome_action(outcome,decision)
                end
                if !isnothing(target)
                    step = plan.obligation.step + 1
                    confirmed = plan.confirmed
                    if step > length(plan.witness.steps)
                        if !observed_failure(agenda,context,action_key(target),previous)
                            obligation = merge(plan.obligation,(;target,confirmed,established=plan.event,role_reads))
                            push!(offers,(;action=target,intent=:continue_outcome_relation,tests=NamedTuple[],
                                reads=plan.reads,obligation))
                        end
                    else
                        next = outcome_preparation_step(agenda,plan.witness,step,obs,decision,context,target;
                            meters,condition_view,confirmed,prepared_roles=plan.prepared_roles)
                        isnothing(next) || push!(offers,next)
                    end
                end
            end
        elseif !isnothing(prior) && prior.unchanged && context == plan.context &&
                prior.effects.action == plan.first && plan.next["id"] in obs.available_actions
            tests = prepare_relation_tests(agenda,context,obs,decision.groups,plan.next;meters,condition_view)
            if any(test->test.key == plan.producer && test.scope == :bound,tests)
                push!(offers,(;action=plan.next,intent=:complete_preparation,tests,reads=plan.reads,obligation=plan))
            end
        end
    end
    for (index,producer) in get(agenda.delayed,context,Tuple{Int,String}[])
        row = agenda.samples[index]
        prefix = agenda.samples[row.preceding]
        key = (agenda.attempt,context,index)
        key in agenda.preparations && continue
        prefix.effects.action["id"] in obs.available_actions && row.effects.action["id"] in obs.available_actions ||
            continue
        sought = agenda.producers[producer].relations
        all(producer in agenda.by_relation[relation] for relation in sought) || continue
        reads = unique([relation_refs(prefix);relation_refs(row)])
        obligation = (;context,first=prefix.effects.action,next=row.effects.action,producer,sought,reads,index)
        push!(offers,(;action=prefix.effects.action,intent=:establish_preparation,tests=NamedTuple[],
            reads,obligation))
    end
    append!(offers,prepare_outcome_relations(agenda,obs,decision,context;meters,condition_view))
    for choice in supplied
        comparison = get(choice,:effect_experiment,nothing)
        if separates_current_effects(comparison,get(choice,:tests,()))
            push!(offers,(;choice.action,intent=:test_concrete_effect,choice.tests,reads=String[],obligation=comparison))
        end
    end
    omission = current_omission_experiment(frontier,agenda,obs,decision,context)
    isnothing(omission) || push!(offers,omission)
    append!(offers,observed_relation_tasks(agenda,obs,decision,context;meters))
    append!(offers,advancement_probes(agenda,obs,decision,context))
    append!(offers,outcome_preparations(agenda,obs,decision,context))
    if !isnothing(frontier) && (isnothing(history_model) || history_scope(agenda,context).receipts)
        contrast = frontier_history_probe(frontier,agenda,obs,context)
        isnothing(contrast) || push!(offers,contrast)
    end
    # A visited action can acquire a new question. Its earlier visit only
    # settles the same public binding, model and condition after a real read.
    current_history = relation_history_key(agenda,context,agenda.previous)
    index = EffectRoleIndex(isnothing(condition_view) ? nothing : get(condition_view,:competition,nothing))
    for item in decision.ranked
        action = item.action
        action["id"] == 6 && continue
        haskey(agenda.by_action,primitive_profile(action["id"])) || continue
        key = action_key(action)
        observed_failure(agenda,context,key,agenda.previous) && continue
        tests = prepare_relation_tests(agenda,context,obs,decision.groups,action;meters,condition_view,role_index=index,competing_only=true)
        competing = filter(t->unverified_competing_role(t) &&
            effect_experiment_scope(obs.levels_completed,key,current_history,t) ∉ agenda.checked_effects,tests)
        if !isempty(competing)
            obligation = (comparison=:distinguish_moving_roles,producers=[test.key for test in competing])
            push!(offers,(;action,intent=:test_concrete_effect,tests,reads=String[],obligation))
        end
    end
    rows = if !isnothing(prior) && (prior.unchanged || !isnothing(history_model))
        first_action = action_key(prior.effects.action)
        filter(decision.ranked) do row
            key = action_key(row.action)
            prior.unchanged ? (context,first_action,key) ∉ agenda.pairs : !haskey(agenda.visits,(context,key))
        end
    else
        ()
    end
    unseen(row) = !isnothing(history_model) && !haskey(history_model.edges,history_action(row.action))
    has_history_target = !isnothing(history_model) && any(unseen,rows)
    # A model with no unresolved input here cannot reserve the coverage slot.
    rebound = rebound_omission_experiment(agenda,obs,decision,context)
    isnothing(rebound) || push!(offers,rebound)
    if !isempty(rows) && (prior.unchanged || has_history_target)
        priority(row) = (row.action["id"] == 6,
            !isnothing(intervention) && row.action != intervention.action,
            length(get(agenda.visits,(context,action_key(row.action)),Int[])))
        baseline = argmin(row->(priority(row),row.rank),rows)
        information(row) = isnothing(circuit_ref) ? 0.0 : experimental_response_score(uncertainty,row.action,decision.groups)
        circuit = isnothing(circuit_ref) ? baseline : argmin(row->(priority(row),-information(row),row.rank),rows)
        preferred = isnothing(history_model) ? circuit :
            argmin(row->(priority(row),!unseen(row),-information(row),row.rank),rows)
        if !isnothing(circuit_ref) && !isnothing(circuit_comparison)
            circuit_comparison[]=(;baseline=baseline.action,circuit=circuit.action,preferred=preferred.action,
                history_active=!isnothing(history_model),rows=[(;row.action,row.rank,priority=priority(row),
                    unseen=unseen(row),information=information(row)) for row in rows])
        end
        prefix_reads = isnothing(history_model) ? String[] : unique!([
            [s.event for s in recorded_history_prefix(agenda,context).steps];get(history_model,:reads,String[])])
        for row in sort(rows;by=r->r.action!=preferred.action,alg=Base.Sort.MergeSort)
            history = if unseen(row)
                (;scope=history_model.scope,state=history_model.state,answer="unknown",changed_action=row.action != circuit.action)
            end
            prior.unchanged || !isnothing(history) || continue
            tests = prepare_relation_tests(agenda,context,obs,decision.groups,row.action;meters,condition_view)
            reads = relation_refs(prior)
            if prior.unchanged
                push!(offers,(;action=row.action,intent=:test_delayed_effect,tests,reads,
                    obligation=(prefix=relation_ref(prior),prefix_before=prior.effects.before_id,
                        action=prior.effects.action,history=nothing,baseline=baseline.action)))
            end
            if !isnothing(history)
                # The model content address identifies a derived prediction. The
                # event ledger retains the public steps actually read to bind it.
                push!(offers,(;action=row.action,intent=:test_history_response,tests,reads=union(reads,prefix_reads),
                    obligation=(prefix=relation_ref(prior),action=prior.effects.action,history,baseline=baseline.action)))
            end
        end
    end
    for choice in supplied
        action = choice.action
        tests = get(choice,:tests,nothing)
        isnothing(tests) && (tests = prepare_relation_tests(agenda,context,obs,decision.groups,action;meters,condition_view))
        if hasproperty(choice,:changed_context)
            push!(offers,(;action,intent=:distinguish_changed_context,tests,reads=choice.changed_context.reads,
                obligation=choice.changed_context))
        elseif !isempty(tests)
            push!(offers,(;action,intent=:test_concrete_effect,tests,reads=String[],
                obligation=get(choice,:effect_experiment,nothing)))
        end
    end
    return offers
end

function relation_experiment(agenda,obs,decision,intervention,context;kwargs...)
    offers = relation_experiments(agenda,obs,decision,intervention,context;kwargs...)
    return isempty(offers) ? transition_experiment(agenda,obs,decision,context) : first(offers)
end

function observed_relation_tasks(agenda,obs,decision,context;meters)
    previous = agenda.previous
    history = relation_history_key(agenda,context,previous)
    condition_view = get(decision,:condition_view,nothing)
    examined = Set{PublicActionKey}()
    candidates = NamedTuple[]
    for index in Iterators.reverse(get(agenda.produced_at,context,Int[]))
        row = agenda.samples[index]
        action = row.effects.action
        key = action_key(action)
        key in examined && continue
        push!(examined,key)
        route = (context,history,key)
        (route in agenda.relation_replays || observed_failure(agenda,context,key,previous)) && continue
        action["id"] in obs.available_actions || continue
        tests = prepare_relation_tests(agenda,context,obs,decision.groups,action;meters,condition_view)
        isempty(tests) && continue
        any(unverified_competing_role,tests) && continue
        all(test->test.expected == first(tests).expected,tests) || continue
        priority = any(test->test.scope in (:bound,:replicated),tests) ? 0 : 1
        obligation = (;route,prior=relation_ref(row))
        push!(candidates,(;action,intent=:establish_observed_relation,tests,reads=relation_refs(row),
            obligation,priority))
    end
    return sort!(candidates;by=row->row.priority,alg=Base.Sort.MergeSort)
end
observed_relation_task(args...;kwargs...) = first_offer(observed_relation_tasks(args...;kwargs...))

mutable struct ServiceRound
    number::Int
    remaining::Set{String}
    blocked::Dict{String,NamedTuple}
    receipts::Set{String}
    pending::Dict{String,NamedTuple}
end
ServiceRound(n,remaining,blocked,receipts) = ServiceRound(n,remaining,blocked,receipts,Dict{String,NamedTuple}())
ServiceRound() = ServiceRound(0,Set{String}(),Dict{String,NamedTuple}(),Set{String}())

function endpoint_question_observation(obligation,claims)
    variable=obligation.endpoint_variable
    predictions=NamedTuple[]
    reads=String[]
    for model in obligation.models
        found=get(claims,(variable,model.definition,model.version),nothing)
        isnothing(found) && return nothing
        q,t=found
        q.predicted_value==model.value || return nothing
        push!(predictions,(;q.query_ref,model.definition,model.version,model.value))
        union!(reads,t.reads)
    end
    return (;variable,obligation.predicate,obligation.context,predictions,reads,
        attempt=endpoint_question_attempt(obligation))
end

function endpoint_reading_observation(obligation,trials,before_ref,action)
    variable=obligation.endpoint_variable
    by_version=Dict(t.id=>t for t in trials if hasproperty(t,:binding))
    readings=Dict{String,NamedTuple}()
    alternatives=Dict{String,Dict{String,Any}}()
    reads=String[]
    predictions=NamedTuple[]
    for model in obligation.models
        trial=get(by_version,model.version,nothing)
        isnothing(trial) && return nothing
        options=get!(alternatives,model.version) do
            Dict{String,Any}(a.definition=>a.value for a in trial.alternatives if a.applicable==proven)
        end
        ("reading",trial.instance,trial.input,-1)==variable && get(options,model.definition,nothing)==model.value ||
            return nothing
        readings[model.version]=trial.binding
        union!(reads,trial.reads)
        query_ref=semantic_hash(["endpoint-reading",before_ref,action_key(action),variable,model.definition,model.version])
        push!(predictions,(;query_ref,model.definition,model.version,model.value))
    end
    return (;variable,obligation.predicate,obligation.context,predictions,reads,readings,
        attempt=endpoint_question_attempt(obligation))
end

endpoint_question_attempt(obligation)=semantic_hash([obligation.context,obligation.models])

function public_relation_question(proposal)
    reason=proposal.reason
    if proposal.source==:base && reason=="uncovered"
        return (;kind=:visited_public_binding,window=:final,proposal.action)
    end
    proposal.source==:relation || return nothing
    if reason in ("probe_observed_advancement","continue_outcome_relation")
        return (;kind=:advancement,window=:final,expected=true)
    elseif reason=="distinguish_changed_context"
        obligation=last(proposal.subject)
        return (;kind=:changed_context_response,window=:ordered_receipt,obligation.prior,obligation.previous_context,
            obligation.context,obligation.appearance,obligation.prior_confirmed_tests)
    elseif reason=="test_delayed_effect"
        obligation=last(proposal.subject)
        hasproperty(something(obligation,(;)),:prefix_before) || return nothing
        return (;kind=:delayed_response,window=:ordered_receipts,obligation.prefix,obligation.prefix_before,
            input=obligation.action,followup=proposal.action)
    elseif reason=="test_rebound_omission"
        obligation=last(proposal.subject)
        hasproperty(something(obligation,(;)),:consumer_event) || return nothing
        return (;kind=:rebound_response,window=:ordered_receipts,proposal.question,obligation.source_event,
            obligation.writer_event,obligation.consumer_event,obligation.consumer_before,obligation.before,obligation.source_context,
            obligation.comparison_context,obligation.history_width,obligation.history_receipts,
            obligation.uncontrolled,obligation.reads)
    elseif reason=="prepare_public_outcome"
        obligation=last(proposal.subject)
        action=get(something(obligation,(;)),:action,nothing)
        action isa Int || return nothing
        return (;kind=:action_available,window=:final,action,expected=true)
    end
    return nothing
end

function freeze_question_contracts(arbitration,item,before_ref,proofs,relation_task;circuit=nothing,history=nothing,
                                   program_numeric=nothing,spatial_probe=nothing,prefix_queries=nothing)
    endpoints = isnothing(relation_task) ? () : get(relation_task,:transitions,())
    claims=Dict{Tuple,Tuple}((q.variable,t.key,t.version)=>(q,t) for t in endpoints for q in get(t,:query_refs,())
        if hasproperty(q,:variable) && q.before_ref==before_ref)
    supports=Set{Tuple}()
    served=Set(arbitration.served)
    for p in arbitration.candidates
        p.source==:endpoint && p.action==item.action && p.question in served || continue
        variable=get(something(p.subject[5],(;)),:endpoint_variable,())
        !isempty(variable) && first(variable)=="support" && push!(supports,variable)
    end
    if !isempty(supports)
        for t in endpoints, q in get(t,:query_refs,())
            q.before_ref==before_ref && q.independent && q.window!=:recovery || continue
            view=support_observation(q.operand,q.expected,q.phase)
            !isnothing(view) && view.variable in supports || continue
            claims[(view.variable,t.key,t.version)]=(merge(view,(;q.query_ref)),t)
        end
    end
    bindings=Dict(b.question=>b.note for b in get(arbitration,:program_binding_offers,()))
    result = NamedTuple[]
    for id in arbitration.served
        p = arbitration.choice.question==id ? arbitration.choice : first(p for p in arbitration.candidates
            if p.question==id && p.action==item.action && get(p,:ready,true))
        model = if p.source==:circuit && !isnothing(circuit)
            (;kind=:circuit,digest=circuit.digest,model_ref=circuit.model_ref)
        elseif p.reason=="test_history_response" && !isnothing(history)
            target=get(something(p.subject[5],(;)),:history,nothing)
            ticket=isnothing(target) ? nothing : get(target,:ticket,nothing)
            found=isnothing(ticket) ? nothing : findfirst(t->response_field(t,:id)==ticket,get(history,:future_tests,()))
            if !isnothing(found)
                forecast=history.future_tests[found]
                (;kind=:history,digest=history.digest,model_ref=response_field(forecast,:model_ref),ticket)
            elseif isnothing(ticket)
                (;kind=:history,digest=history.digest,model_ref=history.model_ref)
            end
        end
        obligation=p.source==:endpoint ? p.subject[5] : nothing
        observation=if !isnothing(obligation) && hasproperty(obligation,:endpoint_variable)
            if first(obligation.endpoint_variable)=="reading"
                endpoint_reading_observation(obligation,get(item,:meter_predictions,()),before_ref,item.action)
            else
                endpoint_question_observation(obligation,claims)
            end
        end
        !isnothing(obligation) && hasproperty(obligation,:endpoint_variable) && isnothing(observation) && continue
        numeric = p.source==:program && p.reason=="test_program_numeric_step" ? program_numeric : nothing
        references = if !isnothing(numeric)
            [port.query for port in numeric.ports]
        elseif !isnothing(observation)
            [q.query_ref for q in observation.predictions]
        elseif p.source == :effect_discrimination
            definitions = Set(p.subject)
            [q.query_ref for f in get(item,:forecasts,()) for q in f.claims
                if !isnothing(q.holds) && q.definition in definitions]
        elseif hasproperty(p,:model_outputs)
            effect_queries=Dict(q.query_ref=>q for f in item.forecasts for q in f.claims)
            for output in p.model_outputs
                q=get(effect_queries,output.query_ref,nothing)
                !isnothing(q) && q.before_ref==before_ref && q.action==item.action && q.holds===true &&
                    all(k->getproperty(q,k)==getproperty(output,k),keys(output)) ||
                    error("Base model service lost a necessary pre-action effect query")
            end
            [q.query_ref for q in p.model_outputs]
        elseif p.source == :endpoint
            ids = Set(p.subject[3])
            [q.query_ref for t in endpoints if t.key in ids for q in get(t,:query_refs,()) if !hasproperty(q,:variable)]
        elseif p.source==:relation && !isnothing(relation_task) && relation_task.intent==Symbol(p.reason)
            [q.query_ref for t in endpoints for q in get(t,:query_refs,())]
        else
            [q.query_ref for q in proofs if q.question==id]
        end
        public_query=isnothing(prefix_queries) ? public_relation_question(p) :
            get(() -> public_relation_question(p),prefix_queries,id)
        record=(;question=id,p.source,p.subject,p.reason,before_ref,action=item.action,queries=sort!(unique(references)),model)
        if haskey(bindings,id)
            note=bindings[id]
            binding=(;definition=note["program"],publication=note["publication"],step=note["step"],
                query=note["command_role_query"],reads=note["event_reads"])
            record=merge(record,(;program_binding=binding))
        end
        isnothing(observation) || (record=merge(record,(;observation)))
        isnothing(public_query) || (record=merge(record,(;public_query)))
        isnothing(numeric) || (record=merge(record,(;program_numeric=numeric)))
        if p.source==:spatial && length(p.subject)==3
            forecast=get(something(spatial_probe,(;)),:forecast,nothing)
            !isnothing(spatial_probe) && p.subject[2]==(isnothing(forecast) ? spatial_probe.binding.point : forecast.frontier) &&
                last(p.subject)==spatial_probe.scope && item.action==spatial_probe.action ||
                error("Spatial question changed its frozen role or command")
            record=merge(record,(;spatial_probe))
        elseif p.source==:spatial && hasproperty(p,:survey_scope)
            !isnothing(spatial_probe) && hasproperty(spatial_probe,:survey) && spatial_probe.scope==p.survey_scope &&
                p.subject==(p.reason,spatial_probe.survey.viewpoint) && item.action==spatial_probe.action ||
                error("Survey service changed its original viewpoint or command")
            record=merge(record,(;spatial_probe))
        end
        push!(result,record)
    end
    return result
end

function endpoint_reading_checks(contracts,before,after,event;groups=nothing)
    observations=[c.observation for c in contracts if hasproperty(c,:observation) && hasproperty(c.observation,:readings)]
    isempty(observations) && return ()
    prior,final=last(before.frames),last(after.frames)
    boundary=receipt_query_boundary(before,after)
    if isnothing(groups) && any(s.family=="count" for o in observations for s in values(o.readings))
        groups=(public_components(prior),public_components(final))
    end
    old_groups,new_groups=something(groups,(nothing,nothing))
    measured=Dict{String,Union{Nothing,Int}}()
    rows=NamedTuple[]
    for o in observations, p in o.predictions
        scope=o.readings[p.version]
        actual=get!(measured,p.version) do
            window=query_window(boundary,:final,-1;global_extent=scope.family=="count")
            input=frozen_numeric_value(scope,prior,old_groups)
            window.readable && !isnothing(input) && input==scope.before ? frozen_numeric_value(scope,final,new_groups) : nothing
        end
        observable=!isnothing(actual)
        agreement=!observable ? :unknown : actual==p.value ? :established : :refuted
        push!(rows,(;p.query_ref,o.variable,predicted_value=p.value,definition_version=p.version,
            semantic_digest=p.definition,event,applicability=:applicable,independent=true,observable,observed_value=actual,agreement))
    end
    return rows
end

function endpoint_question_feedback(observation,checks,event)
    actual=nothing
    supported=false
    refuted=false
    projected=first(observation.variable)=="support"
    for prediction in observation.predictions
        row=get(checks,prediction.query_ref,nothing)
        isnothing(row) && continue
        view=projected ? support_observation(row.operand,row.expected,row.phase) : row
        !isnothing(view) && view.variable==observation.variable && view.predicted_value==prediction.value && row.definition_version==prediction.version &&
            row.semantic_digest==prediction.definition && (isnothing(event) || row.event==event) ||
            error("Endpoint question settled with a different frozen answer")
        row.applicability==:applicable && row.independent && row.observable || continue
        observed=projected ? (isnothing(row.raw_value) ? nothing : row.raw_value==observation.variable[4]) : row.observed_value
        isnothing(observed) && continue
        if !isnothing(actual) && actual!=observed
            error("One endpoint variable produced inconsistent readings from one receipt")
        end
        actual=observed
        agrees=prediction.value==actual
        (projected || row.agreement==(agrees ? :established : :refuted)) ||
            error("Endpoint verdict disagrees with its measured value")
        supported|=agrees
        refuted|=!agrees
    end
    status,reason=if isnothing(actual)
        (:pending,:endpoint_unobserved)
    elseif observation.predicate==:check_prediction
        (:resolved,:checked_endpoint_prediction)
    elseif supported && refuted
        (:resolved,:distinguished_predictions)
    else
        (:pending,:no_competing_outcome)
    end
    return (;status,reason,observed_value=actual)
end

function public_relation_answer(query,receipt,event)
    if query.kind==:changed_context_response
        comparison = isnothing(receipt) || receipt.event!=event ? nothing : get(receipt,:context_comparison,nothing)
        if isnothing(comparison) || any(k->getproperty(query,k)!=getproperty(comparison,k),
                (:prior,:previous_context,:context,:appearance)) ||
                comparison.confirmed_tests!=query.prior_confirmed_tests+1
            return (;status=:pending,reason=:needs_context_comparison,observed=nothing)
        end
        return (;status=:resolved,reason=:context_response_observed,observed=comparison.response_changed)
    elseif query.kind==:delayed_response
        observed=isnothing(receipt) || receipt.event!=event ? nothing : get(receipt,:delayed_response,nothing)
        if !isnothing(observed)
            a,b=observed.initial,observed.followup
            a.event==query.prefix && a.before==query.prefix_before && b.before==a.event && b.event==event &&
                observed.initial_action==query.input && observed.followup_action==query.followup ||
                error("Follow-up response changed its original consecutive command windows")
            if a.same_context && all(==(0),a.changes) && !isnothing(b.final_changes)
                return (;status=:resolved,reason=:ordered_followup_observed,observed)
            end
        end
        return (;status=:pending,reason=:followup_window_unresolved,observed)
    elseif query.kind==:rebound_response
        readings=isnothing(receipt) || receipt.event!=event ? nothing : get(receipt,:rebound_responses,nothing)
        observed=isnothing(readings) ? nothing : get(readings,query.question,nothing)
        if !isnothing(observed) && !isnothing(observed.source.final_changes) && !isnothing(observed.response.final_changes)
            return (;status=:resolved,reason=:rebound_windows_observed,observed)
        end
        return (;status=:pending,reason=:rebound_window_unresolved,observed)
    elseif query.kind==:prefix_contrast_response
        readings=isnothing(receipt) || receipt.event!=event ? nothing : get(receipt,:prefix_responses,nothing)
        observed=isnothing(readings) ? nothing : get(readings,query.question,nothing)
        if !isnothing(observed) && !isnothing(observed.baseline.final_changes) && !isnothing(observed.response.final_changes)
            return (;status=:resolved,reason=:ordered_prefix_contrast_observed,observed)
        end
        return (;status=:pending,reason=:prefix_contrast_window_unresolved,observed)
    end
    if isnothing(receipt) || receipt.event!=event || receipt.window!=query.window
        return (;status=:pending,reason=:needs_public_receipt,observed=nothing)
    end
    observed = if query.kind==:advancement
        receipt.advanced || receipt.state=="WIN"
    elseif query.kind==:action_available
        receipt.state=="NOT_FINISHED" && query.action in receipt.available_actions
    elseif query.kind==:visited_public_binding
        return (;status=:resolved,reason=:visited_declared_public_binding,observed=true)
    end
    return isnothing(observed) ? (;status=:pending,reason=:needs_public_receipt,observed) :
        (;status=:resolved,reason=:public_result_observed,observed)
end

function question_result(contract,checks,observations;event=nothing)
    source = contract.source
    if hasproperty(contract,:observation)
        measured=endpoint_question_feedback(contract.observation,checks,event)
        return measured.status,measured.reason
    end
    rows = [checks[k] for k in contract.queries if haskey(checks,k)]
    verdict(r) = let v = get(r,:agreement,r.status); v==:established ? :supported : v end
    verdicts = Set(verdict(r) for r in rows)
    if source == :frontier && contract.reason == "distinguish_public_frontier"
        return (:resolved,:visited_public_action)
    elseif source==:experiment && first(first(contract.subject))==:public_parameters
        return (:resolved,:visited_scheduled_public_binding)
    elseif source==:intervention && contract.reason in ("sample_action_alternative","probe_visible_object","distinguish_uncovered_coordinate")
        return (:resolved,:visited_declared_public_binding)
    elseif source==:circuit
        frozen = get(contract,:model,nothing)
        scored = get(observations,:circuit,nothing)
        if !isnothing(frozen) && !isnothing(scored) && response_field(scored,:prediction)==frozen.digest &&
                response_field(scored,:model_ref)==frozen.model_ref
            members = response_field(scored,:members,())
            statuses = [response_field(m,:status) for m in members]
            isempty(statuses) && return (:pending,:needs_model_prediction)
            any(==("structural_conflict"),statuses) && return (:pending,:model_members_revised)
            all(==("scored"),statuses) && return (:pending,:likelihood_updated)
        end
        return (:pending,:needs_qualified_model_observation)
    elseif contract.reason=="test_history_response"
        frozen=get(contract,:model,nothing)
        feedback=get(observations,:history,nothing)
        if !isnothing(frozen) && !isnothing(feedback) && response_field(feedback,:prediction)==frozen.digest
            if hasproperty(frozen,:ticket)
                answers=filter(r->response_field(r,:ticket)==frozen.ticket,
                    response_field(feedback,:future_tests,()))
                if !isempty(answers)
                    answer=only(answers)
                    status=response_field(answer,:status)
                    status in ("matched","mismatched") && return (:resolved,:future_test_observed)
                    protocols=filter(r->response_field(r,:ticket)==frozen.ticket,
                        response_field(feedback,:protocols,()))
                    running=isempty(protocols) || response_field(only(protocols),:status)=="continuation"
                    return (:pending,status=="continuation" && running ? :awaiting_next_input : :requires_declared_future_sequence)
                end
            else
                history_verdict=response_field(feedback,:verdict)
                history_verdict in ("supported","refuted") && return (:resolved,:history_prediction_checked)
            end
        end
    elseif source==:relation && contract.reason=="prepare_history_response"
        routes=get(observations,:history_routes,nothing)
        answer=isnothing(routes) ? nothing : get(routes,contract.question,nothing)
        isnothing(answer) && return (:pending,:needs_history_preparation_receipt)
        return (:resolved,answer.matched ? :history_preparation_observed : :history_preparation_refuted)
    elseif source == :effect_discrimination && contract.reason=="test_constructed_effect_output"
        if !isempty(rows) && length(rows)==length(contract.queries) && all(s->s in (:supported,:refuted),verdicts)
            return (:resolved,:constructed_output_observed)
        end
    elseif source == :effect_discrimination || source == :endpoint
        # Two outcomes on different ports can coexist. Only opposing forecasts
        # of the same observable can witness this particular discrimination.
        supported = Set{Any}()
        refuted = Set{Any}()
        for r in rows
            channel = get(r,:channel,get(r,:operand,nothing))
            isnothing(channel) && continue
            status = verdict(r)
            if status == :supported
                channel in refuted && return (:resolved,:distinguished_predictions)
                push!(supported,channel)
            elseif status == :refuted
                channel in supported && return (:resolved,:distinguished_predictions)
                push!(refuted,channel)
            end
        end
    elseif source == :repeat_confirmation
        c = observations.confirmation
        if !isnothing(c) && c.origin == first(contract.subject) && c.status == "completed" && isnothing(c.question)
            return (:resolved,:repeat_question_answered)
        end
    elseif source == :public_goal
        readings=get(observations,:program_bindings,nothing)
        g = hasproperty(contract,:program_binding) && !isnothing(readings) ?
            get(readings,contract.question,nothing) : observations.goal
        if !isnothing(g) && get(g,:scope,nothing)==first(contract.subject)
            if contract.reason=="observe_program_binding"
                g.query_status==:command_role_observed && g.before==contract.before_ref &&
                    g.action==contract.action && g.event==event && return (:resolved,:command_role_observed)
            elseif g.query_status in (:public_goal_observed,:preparation_observed)
                if contract.reason in ("regress_public_endpoint","repair_program_interface") && !isempty(contract.queries) &&
                        (length(rows)!=length(contract.queries) || verdicts!=Set([:supported]))
                    return (:pending,:awaiting_required_endpoint_outputs)
                end
                return (:resolved,g.query_status)
            end
        end
    elseif source == :program && hasproperty(contract,:program_numeric)
        ports = get(observations,:program_numeric,())
        measured = Set(r.query for r in ports if r.before==contract.before_ref && r.event==event &&
            r.applicability==:experimental && r.result in ("supported","refuted"))
        return Set(contract.queries) ⊆ measured ? (:resolved,:checked_program_numeric_prediction) :
            (:pending,:needs_observation)
    elseif source == :program && observations.program in ("completed","advance") &&
            !isempty(rows) && length(rows)==length(contract.queries) && verdicts==Set([:supported])
        return (:resolved,:required_step_outputs_observed)
    elseif source == :base && !isempty(rows) && length(rows)==length(contract.queries) &&
            all(s->s in (:supported,:refuted),verdicts)
        return (:resolved,:declared_action_outputs_checked)
    end
    return (:pending,isempty(rows) ? :needs_observation : :requires_further_evidence)
end

function settle_history_preparations(agenda,contracts,event)
    answers=Dict{String,NamedTuple}()
    for contract in contracts
        contract.source==:relation && contract.reason=="prepare_history_response" || continue
        route=contract.subject[5]
        index=length(agenda.samples)
        row=agenda.samples[index]
        relation_ref(row)==event["event_id"] && row.effects.before_id==contract.before_ref==event["before_ref"] &&
            contract.action==row.effects.action || error("History preparation lost its original confirmed action")
        output=history_test_output(agenda,index,route.scopes)
        matched=!row.advanced && row.state=="NOT_FINISHED" && output==route.expected
        answers[contract.question]=(;event=relation_ref(row),expected=route.expected,output,matched)
    end
    return answers
end

function settle_service!(state,ticket,event;checks=(),observations=(;confirmation=nothing,goal=nothing,program=nothing))
    event["action"] == ticket.choice.action && event["completion"] == "confirmed" ||
        error("Service requires the selected command's confirmed receipt")
    before = sort!(collect(keys(state.pending)))
    event["event_id"] in state.receipts && return (;event=event["event_id"],before,after=before,questions=NamedTuple[])
    state.number <= ticket.round <= state.number + 1 || error("Stale service round")
    for question in ticket.blocked
        blockers=get(ticket,:endpoint_blocked,nothing)
        reason=isnothing(blockers) ? :preconditions_unavailable : get(blockers,question,:preconditions_unavailable)
        previous=get(state.blocked,question,nothing)
        if isnothing(previous) || previous.reason!=reason
            state.blocked[question]=(;event=event["event_id"],reason,resume=:producer_ready)
        end
    end
    for question in ticket.ready
        delete!(state.blocked,question)
    end
    state.number = ticket.round
    state.remaining = setdiff(Set(ticket.ready),ticket.served)
    results = NamedTuple[]
    by_ref = Dict(r.query_ref=>r for r in checks if !isnothing(get(r,:query_ref,nothing)))
    for c in get(ticket,:contracts,())
        c.before_ref==event["before_ref"] && c.action==event["action"] && c.question in ticket.served ||
            error("Question was not frozen for this command")
        observation=get(c,:observation,nothing)
        measured=isnothing(observation) ? nothing : endpoint_question_feedback(observation,by_ref,event["event_id"])
        public_query=get(c,:public_query,nothing)
        public_answer=isnothing(public_query) ? nothing : public_relation_answer(public_query,
            get(observations,:public,nothing),event["event_id"])
        spatial_probe=get(c,:spatial_probe,nothing)
        spatial_answer=isnothing(spatial_probe) ? nothing : observations.spatial_probes[c.question]
        status,reason = if !isnothing(measured)
            measured.status,measured.reason
        elseif !isnothing(public_answer)
            public_answer.status,public_answer.reason
        elseif !isnothing(spatial_answer)
            spatial_answer.status,spatial_answer.reason
        else
            question_result(c,by_ref,observations;event=event["event_id"])
        end
        last_result = (;question=c.question,source=c.source,event=event["event_id"],c.before_ref,
            c.action,c.queries,status,reason,attempted=true)
        isnothing(measured) || (last_result=merge(last_result,(;observation,measured.observed_value)))
        isnothing(public_answer) || (last_result=merge(last_result,(;public_query,public_answer.observed)))
        isnothing(spatial_answer) || (last_result=merge(last_result,(;spatial_probe,spatial_answer.observed)))
        push!(results,last_result)
        if status==:resolved
            delete!(state.pending,c.question)
        else
            state.pending[c.question] = last_result
        end
    end
    push!(state.receipts,event["event_id"])
    return (;event=event["event_id"],before,after=sort!(collect(keys(state.pending))),questions=results)
end

"""Freeze the currently reachable questions. An action may serve multiple declarations."""
first_offer(offers) = isempty(offers) ? nothing : first(offers)
as_offers(x) = isnothing(x) ? () : x isa AbstractVector ? x : (x,)

function prospective_history_ticket(history)
    history isa AbstractDict && return get(history,"ticket",nothing)
    return hasproperty(history,:ticket) ? history.ticket : nothing
end

function task_arbitration(item,spatial,intervention,relation,experiment;
                          program,continuing_contact,conditional,object_probes,policy=nothing,
                          continuing_policy=false,policy_yield=false,frontier=nothing,confirmation=nothing,
                          program_offers=(),goal_offers=(),
                          comparison=nothing,endpoint=nothing,contrast=nothing,circuit=nothing,open_questions=(),
                          service=ServiceRound(),qualify=_->true)
    proposals = NamedTuple[]
    question_key(source,identity)=content_hash(JSON.json(Vector{UInt8},[string(source),identity]))
    function add(source,action,reason,question;separation=0,control=false,contrast=false,unvisited=false,information=0.0,
                 measure=nothing,identity=question,available=true)
        q = question_key(source,identity)
        unit = source==:circuit || information>0 ? :nats : separation>0 ? :excluded_models : control ? :control :
            contrast ? :controlled_contrast : unvisited ? :public_coverage : :observation
        comparison_domain=(;unit=string(unit),target=measure)
        comparison_scope=compute_digest(parse_json(JSON.json(comparison_domain)))
        push!(proposals,(;source,action,reason,question=q,subject=question,separation,control,contrast,unvisited,
            information,unit,comparison_domain,comparison_scope,ready=available && (source!=:circuit || information>0)))
    end
    for c in as_offers(circuit)
        isfinite(c.information) && c.information>=0 || continue
        target = get(c.obligation,:comparison_scope,(get(c.obligation,:circuit,nothing),
            get(c.obligation,:weight_version,nothing),get(c.obligation,:targets,nothing)))
        add(:circuit,c.action,string(c.intent),get(c.obligation,:question_scope,target);
            contrast=c.information>0,information=c.information,measure=target)
    end
    for c in as_offers(contrast)
        ids = sort!(unique(q.definition for f in c.forecasts for q in f.claims if !isnothing(q.holds)))
        add(:effect_discrimination,c.action,"distinguish_effect_definitions",ids;separation=c.separation,measure=ids)
    end
    for q in open_questions
        add(:effect_discrimination,q.action,"test_constructed_effect_output",[q.definition];
            contrast=true,measure=q.definition,identity=q.identity)
    end
    base = program ? :program : :base
    model_outputs = if base==:base && item.reason=="published_joint_effects" && !isnothing(get(item,:chosen,nothing))
        [(;q.port,q.channel,q.definition,q.definition_version,q.semantic_digest,q.query_ref) for q in
            required_effect_queries(item.chosen,eachindex(item.chosen.fragments),item.action)]
    else
        NamedTuple[]
    end
    subject=(item.reason,action_key(item.action))
    identity=isempty(model_outputs) ? subject :
        (subject,[(q.port,q.channel,q.definition,q.definition_version,q.semantic_digest) for q in model_outputs])
    add(base,item.action,item.reason,subject;identity,control=program || conditional || !isempty(model_outputs),
        unvisited=get(item,:unvisited,false),separation=isnothing(get(item,:experiment,nothing)) ? 0 : length(item.experiment["witnesses"]))
    isempty(model_outputs) || (proposals[end]=merge(last(proposals),(;model_outputs)))
    baseline = last(proposals)
    tickets = Dict{Tuple{String,PublicActionKey},NamedTuple}()
    ticket_key(p) = (p.question,action_key(p.action))
    function qualified_use(it;ports=nothing)
        chosen = get(it,:program_choice,get(it,:chosen,nothing))
        isnothing(chosen) && return true
        fragments = isnothing(ports) ? chosen.fragments : chosen.fragments[ports]
        return qualify((action=it.action,tests=[(;scope=:bound,fragments,expected=plan_channels(fragments))]))
    end
    for p in program_offers
        purpose = isnothing(p.forecast) ? nothing : (p.forecast.contract,p.forecast.target)
        use = (get(p.note,"service_question",p.note["use_scope"]),purpose)
        numeric = hasproperty(p.item,:program_numeric_probe)
        identity = numeric ? (use,action_key(p.item.action),
            [(f.instance,f.basis,f.expected) for f in program_fragments(p.item)]) : use
        if !qualified_use(p.item;ports=get(p.item,:program_ports,nothing))
            add(:program_observation,p.item.action,"observe_required_program_proof",use;identity)
            continue
        end
        experimental = get(p.note,"purpose","execute_program") == "test_program_interface"
        add(:program,p.item.action,p.item.reason,use;identity,control=!experimental,contrast=experimental)
        tickets[ticket_key(last(proposals))] = p
    end
    for g in goal_offers
        purpose = g.note["goal"]["definition"]
        use = (purpose,g.note["operation"],action_key(g.item.action))
        binding=get(g.note,"command_role_query",nothing)
        scope=isnothing(binding) ? nothing : get(binding,:scope,nothing)
        if isnothing(scope) && !qualified_use(g.item)
            add(:goal_observation,g.item.action,"observe_required_goal_proof",use)
            continue
        end
        identity=isnothing(scope) ? use : (use,scope)
        add(:public_goal,g.item.action,g.item.reason,use;identity,
            control=g.note["status"] == "ready",contrast=g.note["status"] == "experimental")
        isnothing(scope) || (proposals[end]=merge(last(proposals),(;program_binding_scope=scope)))
        tickets[ticket_key(last(proposals))] = g
    end
    if !isnothing(spatial)
        action=Dict("id"=>spatial.id)
        site=(spatial.reason,get(spatial,:frontier,nothing))
        scope=get(spatial,:probe_scope,nothing)
        subject=isnothing(scope) ? site : (site...,scope)
        identity=hasproperty(spatial,:survey_domain) ? (subject...,spatial.survey_domain) :
            isnothing(scope) ? subject : (subject...,action_key(action))
        add(:spatial,action,spatial.reason,subject;identity,
            control=continuing_contact || get(spatial,:effect_gain,0)>0 || !isnothing(get(spatial,:pose,nothing)))
        if hasproperty(spatial,:survey_scope)
            proposals[end]=merge(last(proposals),(;spatial.survey_scope))
        end
    end
    intervention_tickets = Dict{Tuple{String,PublicActionKey},NamedTuple}()
    for option in as_offers(intervention)
        binding = isnothing(option.candidate) ? nothing : option.candidate.instance
        purpose = get(option,:effect_experiment,get(option,:changed_context,nothing))
        subject = (option.reason,action_key(option.action),binding,get(something(purpose,(;)),:comparison,nothing),
            get(something(purpose,(;)),:producers,nothing),get(something(purpose,(;)),:context,nothing))
        add(:intervention,option.action,option.reason,subject;control=!isnothing(option.goal))
        intervention_tickets[ticket_key(last(proposals))] = option
    end
    relation_tickets = Dict{Tuple{String,PublicActionKey},NamedTuple}()
    endpoint_blocked=Dict{String,Symbol}()
    for (source,offers) in ((:relation,as_offers(relation)),(:endpoint,as_offers(endpoint))), task in offers
        qualified = qualify(task)
        ids = sort!(unique(t.key for t in get(task,:transitions,())))
        subject = (task.intent,action_key(task.action),ids,sort!(unique(t.key for t in get(task,:tests,()) if hasproperty(t,:key))),
            get(task,:obligation,nothing))
        obligation=something(get(task,:obligation,nothing),(;))
        observed_history=get(obligation,:history,nothing)
        continuation=prospective_history_ticket(observed_history)
        history_identity=hasproperty(observed_history,:scope) && hasproperty(observed_history,:state) ?
            (observed_history.scope,observed_history.state) : observed_history
        domain=if !isnothing(continuation)
            (:future_sequence,continuation)
        elseif task.intent==:prepare_history_response
            (task.intent,obligation.model_ref,obligation.column,obligation.prefix,obligation.step)
        else
            (task.intent,action_key(task.action),ids,subject[4],
                [(k,get(obligation,k,nothing)) for k in (:context,:previous_context,:target,:producer,:producers,
                    :scope,:sought,:relation,:expected,:binding,:region,:step,:first,:next,:action,:failure) if haskey(obligation,k)],
                history_identity,
                task.intent in (:probe_partition_binding,:test_delayed_effect) ? get(obligation,:source,get(obligation,:prefix,nothing)) : nothing)
        end
        ready=true
        measure=isempty(ids) ? domain : ids
        if source==:endpoint && hasproperty(obligation,:endpoint_variable)
            models=[m.definition for m in obligation.models]
            domain=(task.intent,action_key(task.action),obligation.endpoint_variable,obligation.predicate,models)
            measure=(obligation.endpoint_variable,models)
            id=question_key(source,domain)
            previous=get(service.pending,id,nothing)
            if !isnothing(previous) && get(previous,:observation,nothing)!==nothing &&
                    previous.observation.attempt==endpoint_question_attempt(obligation)
                ready=false
                endpoint_blocked[id]=:unchanged_endpoint_evidence
            end
        end
        add(source,task.action,string(task.intent),subject;identity=domain,measure,available=ready,
            control=qualified && task.intent in (:recover_confirmed_progress,:continue_outcome_relation,:complete_preparation),
            separation=max(get(task,:separation,0),get(task,:intent,nothing) == :distinguish_response_model ? 1 : 0),
            contrast=get(task,:information,0.0)>0 ||
                any(t->get(t,:contrast,false),get(task,:transitions,())))
        relation_tickets[(last(proposals).question,action_key(task.action))] = task
    end
    experiment_tickets = Dict{Tuple{String,PublicActionKey},NamedTuple}()
    for offer in as_offers(experiment)
        purpose=get(offer,:obligation,nothing)
        scope=isnothing(purpose) ? (:public_parameters,offer.round) : (:prefix_contrast,purpose.prefix,purpose.baseline)
        add(:experiment,offer.action,"distinguish_public_experiment",(scope,action_key(offer.action));
            contrast=!isnothing(purpose),unvisited=isnothing(purpose))
        experiment_tickets[ticket_key(last(proposals))]=offer
    end
    (isnothing(policy) || !qualify(policy)) || add(:relation_policy,policy.action,"execute_relation_policy",get(policy,:obligation,nothing);
        control=continuing_policy || !policy_yield)
    isnothing(confirmation) || add(:repeat_confirmation,confirmation.action,"confirm_changed_action",
        (confirmation.origin,get(confirmation,:question,nothing),get(confirmation,:mode,nothing));contrast=true)
    if !isnothing(comparison) && comparison.stage != :repeat
        add(:effect_comparison,comparison.action,string(comparison.stage),(comparison.series.reads[2],comparison.stage);
            contrast=true)
    end
    frontier_tickets = Dict{Tuple{String,PublicActionKey},NamedTuple}()
    if !isnothing(frontier)
        for task in frontier_offers(frontier.search,frontier.agenda,frontier.observation,frontier.decision,intervention,item.action)
            scope=task.obligation
            add(:frontier,task.action,string(task.intent),(task.intent,action_key(task.action),get(scope,:context,frontier.context),
                get(scope,:target,nothing),get(scope,:future_experiment,nothing),get(scope,:purpose,nothing));
                unvisited=task.intent==:distinguish_public_frontier)
            frontier_tickets[ticket_key(last(proposals))]=task
        end
    end
    available = filter(p->p.ready,proposals)
    questions = Set(p.question for p in available)
    active = intersect(questions,service.remaining)
    endpoint_pending=Set(id for (id,row) in service.pending if row.source==:endpoint && hasproperty(row,:observation))
    for id in setdiff(endpoint_pending,questions)
        get!(endpoint_blocked,id,:endpoint_binding_or_models_unavailable)
    end
    blocked = sort!(collect(union(setdiff(service.remaining,questions),keys(endpoint_blocked))))
    fresh = isempty(active)
    # Previously blocked questions rejoin a finite round when their producer
    # can supply a public command again. New questions wait for its boundary.
    resumed = intersect(questions,union(keys(service.blocked),endpoint_pending))
    function history_offer(p)
        p.source==:relation && p.reason=="test_history_response" || return nothing
        return get(something(p.subject[5],(;)),:history,nothing)
    end
    function continues_history(p)
        history=history_offer(p)
        !isnothing(history) && response_field(history,:continuation,false) || return false
        prior=get(service.pending,p.question,nothing)
        return !isnothing(prior) && prior.source==:relation && prior.reason==:awaiting_next_input
    end
    function starts_history(p)
        history=history_offer(p)
        isnothing(prospective_history_ticket(history)) && return false
        return !response_field(history,:continuation,false) && (response_field(history,:window,0)>1 ||
            !isnothing(response_field(history,:controlled_requirement)))
    end
    history_continuations=Set(p.question for p in available if continues_history(p))
    round_ready = fresh ? questions : union(active,resumed,history_continuations)
    committed_control=any(p->p.question in round_ready && (p.control || p.source==:repeat_confirmation),available)
    history_starts=isempty(history_continuations) && !committed_control ?
        Set(p.question for p in available if starts_history(p)) : Set{String}()
    union!(round_ready,history_starts)
    priority=isempty(history_continuations) ? history_starts : history_continuations
    selection=isempty(priority) ? round_ready : priority
    merit(p) = p.unit==:nats ? p.information : p.unit==:excluded_models ? Float64(p.separation) : 0.0
    service_index = length(service.receipts)
    function select_group(offers,ready_questions)
        grouped = Dict{PublicActionKey,Vector{NamedTuple}}()
        for p in offers
            push!(get!(Vector{NamedTuple},grouped,action_key(p.action)),p)
        end
        scopes = sort!(unique(p.comparison_scope for p in offers if p.question in ready_questions))
        scope = scopes[mod1(service_index+1,length(scopes))]
        eligible(p) = p.question in ready_questions && p.comparison_scope==scope
        rank(group) = (maximum((merit(p) for p in group if eligible(p));init=-Inf),
            length(Set(p.question for p in group if p.question in ready_questions)))
        winner = argmax(key->rank(grouped[key]),sort!(collect(keys(grouped))))
        group = grouped[winner]
        return group,argmax(merit,filter(eligible,group))
    end
    group,choice = select_group(available,selection)
    # The selected binding will cease to be unmeasured after this receipt.
    # A matching comparison can read it without competing for a command.
    shared_context_questions = sort!([p.question for p in group if p.source==:relation &&
        p.reason=="distinguish_changed_context" && p.question ∉ round_ready])
    unique!(shared_context_questions)
    program_bindings=Dict{String,Dict}()
    for p in group
        p.source==:public_goal && p.reason=="observe_program_binding" && haskey(tickets,ticket_key(p)) || continue
        note=tickets[ticket_key(p)].note
        binding=get(note,"command_role_query",nothing)
        !isnothing(binding) && !isnothing(get(binding,:scope,nothing)) || continue
        program_bindings[p.question]=note
    end
    ready = union(round_ready,shared_context_questions,keys(program_bindings))
    # These references describe every proposal served by the one public command.
    served = sort!(collect(intersect(ready,Set(p.question for p in group))))
    function without_source(source)
        any(p->p.source==source,available) || return choice
        remaining = filter(p->p.source!=source,available)
        questions = Set(p.question for p in remaining)
        eligible = intersect(round_ready,questions)
        preferred = intersect(priority,questions)
        # If the removed source owned every ready question, open the next round.
        isempty(eligible) && (eligible=questions)
        return last(select_group(remaining,isempty(preferred) ? eligible : preferred))
    end
    function ticket_for(source)
        choice.source==source && haskey(tickets,ticket_key(choice)) && return choice
        options = filter(p->p.source == source && p.question in round_ready &&
            !haskey(program_bindings,p.question) && haskey(tickets,ticket_key(p)),group)
        isempty(options) && return nothing
        if source == :program && any(p->p.reason!="test_program_numeric_step",options)
            filter!(p->p.reason!="test_program_numeric_step",options)
        end
        # A cursor only commits the selected prefix. Other programs sharing
        # the command remain ready until their own interface is served.
        return argmax(options) do p
            t = tickets[ticket_key(p)]
            (p.question in ready,source == :program && hasproperty(t.cursor,:repair) && !isnothing(t.cursor.repair),
                merit(p),source == :program && t.cursor.next_step > 1,
                source == :program && !isnothing(t.forecast) ? -length(t.forecast.path) : 0)
        end
    end
    program_ticket,goal_ticket = ticket_for(:program),ticket_for(:public_goal)
    if isnothing(program_ticket)
        eligible_numeric = filter(p->p.source==:program && p.reason=="test_program_numeric_step" &&
            haskey(tickets,ticket_key(p)),group)
        if !isempty(eligible_numeric)
            program_ticket = argmax(p->tickets[ticket_key(p)].cursor.next_step,eligible_numeric)
            push!(ready,program_ticket.question)
            program_ticket.question in served || push!(served,program_ticket.question)
            sort!(served)
        end
    end
    selected_tickets = Set{String}(p.question for p in (program_ticket,goal_ticket) if !isnothing(p))
    union!(selected_tickets,keys(program_bindings))
    filter!(q->!haskey(tickets,(q,action_key(choice.action))) || q in selected_tickets,served)
    sources = unique(p.source for p in group if p.question in served)
    function lookup(p)
        return isnothing(p) ? nothing : tickets[ticket_key(p)]
    end
    function same_action_ticket(table)
        key = ticket_key(choice)
        haskey(table,key) && return table[key]
        entry = findfirst(p->p.question in round_ready && p.question in served && haskey(table,ticket_key(p)),group)
        return isnothing(entry) ? nothing : table[ticket_key(group[entry])]
    end
    intervention_offer = same_action_ticket(intervention_tickets)
    relation_offer = same_action_ticket(relation_tickets)
    experiment_offer = same_action_ticket(experiment_tickets)
    if !isnothing(experiment_offer)
        duties=[(;question=q,proposal=experiment_tickets[(q,action_key(choice.action))]) for q in served
            if haskey(experiment_tickets,(q,action_key(choice.action)))]
        experiment_offer=merge(experiment_offer,(;duties))
    end
    frontier_task = same_action_ticket(frontier_tickets)
    program_binding_offers=[(;question,note=program_bindings[question]) for question in sort!(collect(keys(program_bindings)))]
    return (;choice,baseline,candidates=proposals,frontier_task,experiment_offer,sources,relation_offer,intervention_offer,service_index,program_offer=lookup(program_ticket),
        goal_offer=lookup(goal_ticket),round=service.number+fresh,
        ready=sort!(collect(ready)),history_continuations=sort!(collect(history_continuations)),
        history_starts=sort!(collect(history_starts)),shared_context_questions,
        blocked,endpoint_blocked,program_binding_offers,
        served,without_comparison=without_source(:effect_comparison),
        without_circuit=without_source(:circuit))
end

function confirm_changed_context!(agenda,sample,binding,obligation,index)
    action = action_key(sample.effects.action)
    prior_context = obligation.previous_context
    sample.context==obligation.context && sample.context!=prior_context && binding.appearance==obligation.appearance ||
        return nothing
    prior = get(agenda.visits,(prior_context,action),())
    isempty(prior) && return nothing
    previous = agenda.samples[last(prior)]
    current = get(agenda.visits,(sample.context,action),())
    relation_ref(previous)==obligation.prior && previous.level==sample.level &&
        previous.unchanged && !isnothing(previous.binding) && previous.binding.appearance==binding.appearance &&
        length(current)==1 && first(current)==index || return nothing
    scope = (sample.level,action,binding.appearance)
    comparisons = get!(Vector{Int},agenda.context_comparisons,scope)
    length(comparisons)==obligation.prior_confirmed_tests || return nothing
    previous_comparison = isempty(comparisons) ? nothing : relation_ref(agenda.samples[last(comparisons)])
    push!(comparisons,index)
    return (;prior=obligation.prior,previous_context=prior_context,context=sample.context,binding.appearance,
        previous_comparison,confirmed_tests=length(comparisons),response_changed=!sample.unchanged)
end

function changed_context_probes(agenda,obs,scene)
    offers = NamedTuple[]
    (agenda.previous == 0 || 6 ∉ obs.available_actions) && return offers
    latest = agenda.samples[agenda.previous]
    context,level = latest.next_context,obs.levels_completed
    candidates = NamedTuple[]
    for candidate in scene
        action = click_action(candidate.point)
        key = action_key(action)
        haskey(agenda.visits,(context,key)) && continue
        push!(candidates,(;action,key,candidate))
    end
    isempty(candidates) && return offers
    waiting = Dict(c.key=>c.candidate for c in candidates)
    appearances = Dict{PublicActionKey,String}()
    references = Dict{PublicActionKey,Int}()
    # A confirmed read remains available when later actions keep the current
    # context. Use the most recent comparable visit for each unmeasured binding.
    for index in reverse(eachindex(agenda.samples))
        row = agenda.samples[index]
        row.level==level && row.context!=context && row.unchanged && !isnothing(row.binding) || continue
        key = action_key(row.effects.action)
        candidate = get(waiting,key,nothing)
        isnothing(candidate) && continue
        last(agenda.visits[(row.context,key)])==index || continue
        appearance = get!(()->click_profile(candidate.support,candidate.point),appearances,key)
        appearance==row.binding.appearance || continue
        references[key] = index
        delete!(waiting,key)
        isempty(waiting) && break
    end
    for c in candidates
        index = get(references,c.key,0)
        index==0 && continue
        sample = agenda.samples[index]
        appearance = appearances[c.key]
        comparisons = get(agenda.context_comparisons,(level,c.key,appearance),nothing)
        count = isnothing(comparisons) ? 0 : length(comparisons)
        reads = unique([relation_refs(sample);relation_refs(latest)])
        count > 0 && union!(reads,(relation_ref(agenda.samples[last(comparisons)]),))
        obligation = (;reads,prior=relation_ref(sample),previous_context=sample.context,context,
            appearance,prior_confirmed_tests=count)
        push!(offers,(;c.action,probe=:representative,c.candidate,goal=nothing,fallback=nothing,
            changed_context=obligation,reason="distinguish_changed_object_context"))
    end
    return sort!(offers;by=p->p.changed_context.prior_confirmed_tests,alg=Base.Sort.MergeSort)
end

changed_context_probe(args...) = first_offer(changed_context_probes(args...))

"""Offer an experiment for a concrete effect whose current scope still needs a comparison."""
function object_effect_followups(agenda::RelationAgenda,obs,context,candidates;
                                groups=nothing,meters=(),condition_view=nothing)
    offers = NamedTuple[]
    options = NamedTuple[]
    level = obs.levels_completed
    for candidate in candidates
        profile = click_profile(candidate.support,candidate.point)
        if !haskey(agenda.by_action,profile)
            continue
        end
        for key in agenda.by_action[profile]
            producer = agenda.producers[key]
            support = [index for index in producer.support if agenda.samples[index].level == level]
            witnesses = agenda.samples[support]
            isempty(witnesses) && continue
            x,y = action_key(last(witnesses).effects.action)[2:3]
            distance = sum(abs,candidate.point .- (x,y))
            independent = length(Set(relation_trial_origin(agenda,index) for index in support))
            push!(options,(;candidate,distance,witnesses=independent))
        end
    end
    isempty(options) && return offers
    isnothing(groups) && (groups = public_components(last(obs.frames)))
    enclosure = enclosure_pairs(groups)
    role_index = EffectRoleIndex(isnothing(condition_view) ? nothing : get(condition_view,:competition,nothing))
    sort!(options;by=row->(haskey(agenda.lineages,row.candidate.support),
        -row.witnesses,row.distance,row.candidate.point))
    examined = Set{Tuple{Int,Int}}()
    history = relation_history_key(agenda,context,agenda.previous)
    for row in options
        candidate = row.candidate
        candidate.point in examined && continue
        push!(examined,candidate.point)
        action = click_action(candidate.point)
        observed_failure(agenda,context,action_key(action),agenda.previous) && continue
        tests = prepare_relation_tests(agenda,context,obs,groups,action;
            meters,condition_view,enclosure,role_index)
        isempty(tests) && continue
        pending = [test.key for test in tests if
            effect_experiment_scope(level,action_key(action),history,test) ∉ agenda.checked_effects]
        isempty(pending) && continue
        comparison = all(test->test.expected == first(tests).expected,tests) ?
            :effect_at_bound_condition : :distinguish_concrete_effects
        purpose = (;comparison,producers=pending,history)
        push!(offers,(;candidate,tests,purpose))
    end
    return offers
end
object_effect_followup(args...;kwargs...) = first_offer(object_effect_followups(args...;kwargs...))

function relation_task_record(proposal)
    reads = sort!(unique([proposal.reads;[ref for test in proposal.tests for ref in test.reads]]))
    contracts = [(producer=test.key,scope=test.scope,relations=test.relations,expected=test.expected,
        roles=[(family=part.family,port=program_input(part)) for part in test.fragments],reads=test.reads,
        conditions=get(test,:conditions,NamedTuple[]),projection_scope=get(test,:projection_scope,:not_requested))
        for test in proposal.tests]
    comparisons = [q for test in proposal.tests for q in get(test,:comparisons,())]
    record = (;intent=proposal.intent,action=proposal.action,reads,contracts,obligation=proposal.obligation)
    hasproperty(proposal,:transitions) && (record=merge(record,(transitions=proposal.transitions,)))
    hasproperty(proposal,:measurements) && (record=merge(record,(measurements=proposal.measurements,)))
    if hasproperty(proposal,:revises_failure)
        record = merge(record,(;proposal.revises_failure))
    end
    if haskey(proposal,:fact_reads)
        record = merge(record,(fact_reads=proposal.fact_reads,))
    end
    return isempty(comparisons) ? record : merge(record,(;competing_bindings=comparisons))
end

function agreed_role_contract(tests)
    any(t->hasproperty(t,:fragments) && any(isnothing,t.fragments),tests) && return nothing
    at = findfirst(t->t.scope in (:bound,:replicated),tests)
    isnothing(at) && return nothing
    basis = tests[at]
    length(tests) == 1 && return basis
    function operands(t)
        haskey(t,:roles) && return t.roles
        return [(family=p.family,port=program_input(p)) for p in t.fragments]
    end
    ports = operands(basis)
    # Full port equality includes each measurement instance and count domain.
    all(t->t.expected == basis.expected && operands(t) == ports,tests) || return nothing
    return basis
end

function relation_prediction(rec,item,prediction,task;role_proof=nothing,resource_proof=nothing)
    isempty(task.reads) && return prediction
    reads = sort!(unique([rec.before_ref;task.reads]))
    if !isnothing(role_proof) && get(role_proof,:reused,false)
        role_proof.proved_at in reads || push!(reads,role_proof.proved_at)
    end
    values = Dict{String,Any}()
    for trial in get(task,:transitions,())
        claim = trial.expected
        hasproperty(trial,:condition_proof) &&
            (values["transition-condition-" * trial.key]=trial.condition_proof)
        hasproperty(trial,:support_relation) &&
            (values["endpoint-relation-" * trial.key]=trial.support_relation)
        hasproperty(trial,:support_requests) &&
            (values["endpoint-support-requests-" * trial.key]=trial.support_requests)
        hasproperty(trial,:support_validation) &&
            (values["endpoint-confirmation-" * trial.key]=trial.support_validation)
        claim.known == 0 && continue
        values["endpoint-" * trial.key] = claim
        if hasproperty(trial,:domain_definition)
            values["endpoint-domain-" * trial.key]=(;trial.domain_ref,trial.domain_definition,trial.rebound,trial.version,trial.signature,
                trial.scope,trial.clauses,trial.reads)
        end
        for q in get(trial,:query_refs,())
            hasproperty(q,:slot) || continue
            values["endpoint-slot-" * q.query_ref]=q.slot
        end
        contracts=get(trial,:residual_contracts,())
        isempty(contracts) || (values["residual-" * trial.key]=contracts)
    end
    if task.intent == :test_rebound_omission
        # The historical response and the new external differences define an
        # experiment. A spatial model's default prediction cannot certify it.
        if !isnothing(prediction)
            for (name,value) in prediction.payload["predicted_values"]
                if startswith(name,"claim-") || startswith(name,"numeric-scope-")
                    values[name] = value
                end
            end
            append!(reads,prediction.payload["event_reads"])
        end
        return (before_ref=rec.before_ref,payload=Dict{String,Any}(
            "model_version"=>nothing,"binding"=>[],"action"=>item.action,"guard_truth"=>"unknown",
            "query_scope"=>sort!(collect(keys(values))),"predicted_values"=>values,
            "event_reads"=>sort!(unique!(reads)),"enumeration_complete"=>false,"assumptions"=>[string(task.intent)]))
    end
    representative = agreed_role_contract(task.contracts)
    admitted = !isnothing(representative)
    if !isnothing(role_proof)
        admitted &= compute_has_value(role_proof) &&
            get(role_proof.value,"entailed",false) === true
    end
    admitted &= isnothing(resource_proof) || resource_proof.status == :proven
    if admitted
        for (channel,value) in representative.expected
            values["relation-" * channel] = value
        end
    end
    for m in get(task,:measurements,())
        values["meter-"*m.id] = m
    end
    if task.intent == :execute_relation_policy &&
            get(task.obligation,:public_outcome,nothing) == "advancement" &&
            task.obligation.scope == :observed_instance
        values["public_advancement"] = true
        admitted = true
    end
    if isnothing(prediction)
        model_version = if length(task.contracts) == 1
            "relation-" * only(task.contracts).producer
        elseif hasproperty(task,:transitions) && !isempty(task.transitions)
            "endpoint-" * semantic_hash(sort!([t.version for t in task.transitions]))
        elseif !isnothing(representative)
            sources = sort!(unique(t.producer for t in task.contracts if t.scope in (:bound,:replicated)))
            "relation-" * semantic_hash(["matching-role-contracts",sources])
        end
        return (before_ref=rec.before_ref,payload=Dict{String,Any}(
            "model_version"=>model_version,
            "binding"=>[],"action"=>item.action,"guard_truth"=>admitted ? true : "unknown",
            "query_scope"=>sort!(collect(keys(values))),"predicted_values"=>values,
            "event_reads"=>reads,"enumeration_complete"=>false,"assumptions"=>[string(task.intent)]))
    end
    append!(prediction.payload["event_reads"],reads)
    unique!(prediction.payload["event_reads"])
    merge!(prediction.payload["predicted_values"],values)
    prediction.payload["query_scope"] = sort!(collect(keys(prediction.payload["predicted_values"])))
    return prediction
end

function failure_retry!(agenda;frontier=nothing)
    isempty(agenda.samples) && return nothing
    length(agenda.samples) >= agenda.start || return nothing
    ending = last(agenda.samples)
    ending.state == "GAME_OVER" || return nothing
    scope = (ending.context,previous_key(agenda,ending.preceding),action_key(ending.effects.action))
    last_level = findprev(row->row.advanced,agenda.samples,length(agenda.samples))
    first_index = isnothing(last_level) ? agenda.start : max(agenda.start,last_level+1)
    first_sample = agenda.samples[first_index]
    # RETRY needs a different experiment in the failed level.
    first_action = action_key(first_sample.effects.action)
    experiment_path = Int[]
    if isnothing(frontier)
        scope in agenda.reopened && return nothing
        length(first_sample.available) > 1 || 6 in first_sample.available || return nothing
    else
        origin = frontier_state(agenda,first_sample.context,first_sample.preceding)
        omission = frontier_omission_at(agenda,first_sample.context,first_sample.preceding,first_sample.available)
        directed = if isnothing(omission) && !isempty(agenda.uses.omissions)
            frontier_path(frontier,agenda,origin;seek_omission=true)
        end
        # Rebind the pending experiment after reopening, using its current witnesses.
        if isnothing(omission) && isnothing(directed) && isempty(frontier_untried(frontier,origin))
            reachable = frontier_path(frontier,agenda,origin)
            if isnothing(reachable) && isnothing(frontier_new_configuration(frontier,origin,first_sample.available))
                reachable = frontier_path(frontier,agenda,origin;include_configurations=true)
                isnothing(reachable) && return nothing
            end
            isnothing(reachable) || (experiment_path = reachable.route)
        end
    end
    push!(agenda.reopened,scope)
    return (;event=relation_ref(ending),initial=first_sample.context,first=first_action,
        level=first_sample.level,attempt=agenda.attempt,attribution=:unresolved,
        role=isnothing(first_sample.binding) ? nothing : first_sample.binding.appearance,
        prefix=Int[],experiment_path,cursor=1)
end

function winning_prefix(agenda,restart,context,level)
    level < restart.level || return Int[]
    # Learn only from one contiguous confirmed trace, never concatenate fragments
    # that merely share a rendered frame after potentially hidden state changes.
    for start in Iterators.reverse(eachindex(agenda.samples))
        first = agenda.samples[start]
        first.level == level && first.context == context && first.preceding == 0 || continue
        expected = context
        for index in start:length(agenda.samples)
            row = agenda.samples[index]
            row.attempt == first.attempt && row.context == expected && row.state == "NOT_FINISHED" || break
            expected = row.next_context
            row.advanced && row.level+1 == restart.level && return collect(start:index)
        end
    end
    return Int[]
end

function begin_relation_attempt!(agenda,restart;observation=nothing)
    agenda.attempt += 1
    agenda.start = length(agenda.samples)+1
    agenda.previous = 0
    agenda.restart = if isnothing(restart) || isnothing(observation)
        restart
    else
        prefix = winning_prefix(agenda,restart,relation_context(observation),observation.levels_completed)
        merge(restart,(;prefix))
    end
    agenda.preparing = nothing
    empty!(agenda.lineages)
    empty!(agenda.uses.roles)
    empty!(agenda.uses.permissions)
    empty!(agenda.uses.rebound)
end

function finish_relation_dispatch!(agenda,proposal;feedback=nothing)
    restart = agenda.restart
    agenda.restart = nothing
    agenda.preparing = nothing
    isnothing(proposal) && return
    if proposal.intent in (:recover_confirmed_progress,:restore_failure_experiment_context)
        row = last(agenda.samples)
        expected = proposal.obligation
        if row.next_context == expected.expected && row.advanced == expected.advanced &&
                row.state == "NOT_FINISHED"
            agenda.restart = merge(restart,(cursor=restart.cursor+1,))
        end
    elseif proposal.intent == :explore_observed_frontier_path && hasproperty(proposal,:revises_failure) &&
            !isnothing(feedback) && feedback.result == :established
        agenda.restart = restart
    elseif proposal.intent == :establish_preparation
        plan = proposal.obligation
        push!(agenda.preparations,(agenda.attempt,plan.context,plan.index))
        agenda.preparing = plan
    elseif proposal.intent in (:establish_outcome_relation,:continue_outcome_preparation) &&
            !isnothing(feedback) && feedback.result == :established
        row = last(agenda.samples)
        if row.state == "NOT_FINISHED" && !row.advanced
            confirmed = [proposal.obligation.confirmed;relation_ref(row)]
            agenda.preparing = (;kind=:outcome_relation,event=relation_ref(row),context=row.next_context,
                prepared_roles=confirmed_outcome_roles(agenda,proposal),proposal.witness,proposal.obligation,confirmed,reads=unique([proposal.reads;relation_refs(row)]))
        end
    elseif proposal.intent == :establish_observed_relation
        push!(agenda.relation_replays,proposal.obligation.route)
    end
end

