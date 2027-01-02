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
    coverage_previous::Int
end

# A continuous sample has one shared predecessor. Receipt writers must
# supply both links for an isolation boundary.
RelationSample(fields::Vararg{Any,16})=RelationSample(fields...,fields[7])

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
    confirmation_groups::Dict{Int,Union{String,Nothing}}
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
    # Only the latest confirmed attempt. Immutable decisions contain the entire chain.
    query_heads::Dict{String,NamedTuple}
end

RelationAgenda() = RelationAgenda(TransitionMemory(),RelationSample[],Dict(),Dict(),Dict(),Dict(),Dict(),Dict(),Set(),Dict(),Dict(),Set(),Set(),Dict(),Set(),
    Dict(),Dict(),Dict(),Dict(),Dict(),NamedTuple[],OutcomeRelationWitness[],RelationUseIndex(),Dict(),Set(),1,1,0,nothing,nothing,Dict(),Dict())

relation_context(obs) = semantic_hash([obs.levels_completed,size(last(obs.frames)),
    content_hash(vec(last(obs.frames))),sort(obs.available_actions)])

function relation_receipt(obs,context)
    frames = [(size(frame),content_hash(vec(frame))) for frame in @view(obs.frames[1:end-1])]
    return semantic_hash([context,frames])
end

relation_ref(row::RelationSample) = row.effects.event_id
relation_refs(row::RelationSample) = [row.effects.before_id,relation_ref(row)]
relation_trial_origin(agenda,index) = agenda.confirmation_groups[index]
known_trial_groups(agenda,indices) = Set(g for i in indices for g in (relation_trial_origin(agenda,i),) if !isnothing(g))
function distinct_trial_groups(agenda,indices)
    groups=[relation_trial_origin(agenda,i) for i in indices]
    return nothing ∉ groups && allunique(groups)
end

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

function observed_failure_index(agenda,context,action,previous)
    !refined_history(history_scope(agenda,context)) &&
        return get(agenda.failures,(context,previous_key(agenda,previous),action),nothing)
    current = relation_history_key(agenda,context,previous)
    for index in Iterators.reverse(get(agenda.visits,(context,action),Int[]))
        row = agenda.samples[index]
        row.state == "GAME_OVER" && relation_history_key(agenda,context,row.coverage_previous) == current && return index
    end
    return nothing
end

observed_failure(agenda,context,action,previous) =
    !isnothing(observed_failure_index(agenda,context,action,previous))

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

include("SlotProgress.jl")
include("SlotPreparation.jl")
include("SlotSources.jl")

function record_public_outcome!(agenda,index,fact_flow;slot_progress=nothing)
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
    if !isnothing(slot_progress)
        outcome=merge(outcome,(;slot_progress))
        alignment=slot_preparation(slot_progress)
        isnothing(alignment) || (outcome=merge(outcome,(slot_preparation=alignment,)))
    end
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
    quantity_output(model.family) && return [fragment.expected-fragment.basis]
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

function relation_test_check(test,after,effects;groups,boundary)
    verdict = measure_joint((model=test.rule,fragments=test.fragments),after;effects,groups,boundary)
    truth = joint_query_truth(verdict.assessments)
    status = truth == disproven ? :refuted : truth == proven ? :established : :unresolved
    return (;producer=test.key,test.scope,status,test.expected,actual=verdict.actual,judgments=verdict.assessments)
end

function scientific_hypothesis_ref(test,measurements)
    (isempty(measurements) || any(isnothing,test.fragments)) && return nothing
    return response_digest(bound_effect_hypothesis(test))
end

function relation_checks(proposal,after,effects;groups=nothing,boundary=nothing,measurements=Dict())
    isnothing(proposal) && return nothing
    isnothing(groups) && !isempty(proposal.tests) && (groups = public_components(after))
    results = NamedTuple[]
    for test in proposal.tests
        stamp=scientific_hypothesis_ref(test,measurements)
        row=get(measurements,stamp,nothing)
        push!(results,isnothing(row) ? relation_test_check(test,after,effects;groups,boundary) : row)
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

function bound_effect_result(request,rows)
    readings=[Dict(port.channel=>port for port in row.ports) for row in rows]
    all(p->!isnothing(p.value) && p.judgment in ("supported","refuted"),Iterators.flatten(values.(readings))) ||
        return (:pending,:unread_bound_effect_ports)
    request.premise.comparison==:effect_at_bound_condition && return (:resolved,:bound_effect_observed)
    all_refuted=all(r->any(p->p.judgment=="refuted",values(r)),readings)
    hypotheses=request.hypotheses
    for i in eachindex(hypotheses), j in i+1:length(hypotheses)
        a,b=hypotheses[i],hypotheses[j]
        for p in a.ports, q in b.ports
            p.channel==q.channel && p.operand==q.operand && a.expected[p.channel]!=b.expected[q.channel] || continue
            x,y=readings[i][p.channel],readings[j][q.channel]
            x.value==y.value || continue
            all_refuted && return (:resolved,:bound_hypotheses_refuted)
            x.judgment!=y.judgment && return (:resolved,:bound_effects_distinguished)
        end
    end
    return (:pending,:indistinguishable_bound_effects)
end

"""Evaluate the selected bound queries on their original response, once per hypothesis."""
function read_scientific_questions(ticket,before,event,effects,after;groups,boundary)
    responses=Dict{String,NamedTuple}()
    measurements=Dict{String,NamedTuple}()
    checked=Dict{String,NamedTuple}()
    readers=get(ticket,:scientific_readers,Dict())
    isempty(readers) && return (;responses,measurements,checked)
    context=relation_context(before.observation)
    for (id, reader) in sort!(collect(readers);by=first)
        (;record,tests)=reader
        request=record.request
        response_digest(record)==id && record.before_ref==before.event["event_id"]==effects.before_id==event["before_ref"] &&
            record.cutoff==before.event["sequence"]<event["sequence"] && record.context==context &&
            record.action==effects.action==event["action"] && effects.event_id==event["event_id"] &&
            request.window==:final && request.phase==-1 && length(request.hypotheses)==length(tests) ||
            error("Scientific reader changed its original prefix, action or window")
        rows=map(request.hypotheses,tests) do h,test
            hypothesis=response_digest(h)
            response_digest(bound_effect_hypothesis(test))==hypothesis ||
                error("Scientific reader changed a frozen hypothesis")
            row=get!(measurements,hypothesis) do
                relation_test_check(test,after,effects;groups,boundary)
            end
            ports=[(;p.channel,value=get(row.actual,p.channel,nothing),judgment=row.judgments[p.channel]) for p in h.ports]
            return (;hypothesis,ports)
        end
        status,reason=bound_effect_result(request,rows)
        if status==:resolved
            for (row,test) in zip(rows,tests)
                checked[row.hypothesis]=test
            end
        end
        observed=(;event=effects.event_id,response_blob=event["response_blob"],hypotheses=rows,status,reason)
        literal=get(reader,:literal_count,nothing)
        if !isnothing(literal)
            readings=Any[]
            for (hypothesis,row) in zip(request.hypotheses,rows)
                i=only(i for (i,port) in pairs(hypothesis.ports) if literal_reader(port)==literal.reader)
                push!(readings,row.ports[i].value)
            end
            value=!isempty(readings) && allequal(response_digest.(readings)) ? first(readings) : nothing
            truth=isnothing(value) ? nothing : response_digest(value)==response_digest(literal.value)
            observed=merge(observed,(;literal_count=(;literal,value,truth)))
        end
        responses[id]=observed
    end
    return (;responses,measurements,checked)
end

# Only record continuity of the publicly observed colored support. Treat a
# replacement at the pointer, including a transient replacement, as unknown.
function click_continuity(support,groups,point,frames,regions,static_scene,boundary,trace)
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
        stationary = if isnothing(trace)
            query_window(boundary,:indexed,i-1;global_extent=true).readable &&
                checkbounds(Bool,frame,y+1,x+1) && parts.groups[parts.owner[y+1,x+1]] == support
        else
            trace.phases[i].component==:held
        end
        if !stationary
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
                            context_obligation=nothing,scientific=nothing,partitions=nothing,
                            confirmation_group::Union{Nothing,String}=nothing,
                            role_binding_contracts=(),learning_changes=nothing,click_trace=nothing,endpoint_view=nothing,
                            progress_entry=nothing)
    prev,next = before.observation,after.observation
    advanced = next.levels_completed > prev.levels_completed
    nothing_visible = same_intervention_context(prev,next) && all(==(last(prev.frames)),next.frames)
    binding = if effects.action["id"] == 6
        point = action_key(effects.action)[2:3]
        observed_groups = isnothing(groups) ? public_components(last(prev.frames)) : groups
        support = point_component(observed_groups,point)
        if !isnothing(support)
            lineage = get!(() -> effects.before_id * "-" * join(point,"-"),agenda.lineages,support)
            boundary=receipt_query_boundary(prev,next)
            static_scene=boundary.reason==:continuous && nothing_visible
            continuity = click_continuity(support,observed_groups,point,next.frames,after_regions,static_scene,boundary,click_trace)
            binding=(;lineage,point,appearance=click_profile(support,point),continuity...)
            isnothing(click_trace) ? binding : merge(binding,(click_target=click_trace.selected,))
        end
    end
    boundary=receipt_query_boundary(prev,next)
    coverage_previous=agenda.previous
    preceding=boundary.history==:isolated || effects.action["id"]==7 ? 0 : coverage_previous
    prior = preceding == 0 ? nothing : agenda.samples[preceding]
    dependency = !isnothing(prior) && !isnothing(proposal) &&
        proposal.intent in (:distinguish_changed_context,:test_delayed_effect,:test_history_response,:test_context_suffix,
            :test_context_transfer,:test_conditional_history,:prepare_history_response,
            :complete_preparation,:continue_outcome_preparation,:continue_outcome_relation) ?
        relation_ref(prior) : nothing
    next_context = relation_context(next)
    depth = isnothing(prior) ? 1 : prior.history_depth+1
    sample = RelationSample(effects,prev.levels_completed,agenda.attempt,relation_context(prev),
        next_context,relation_receipt(next,next_context),preceding,depth,next.state,advanced,nothing_visible,prev.available_actions,
        binding,dependency,contact,site_changes,coverage_previous)
    push!(agenda.samples,sample)
    index = length(agenda.samples)
    agenda.confirmation_groups[index] = confirmation_group
    role_bindings=if !isempty(role_binding_contracts)
        settle_role_binding_probes!(agenda,role_binding_contracts,before,after,index;
            groups=isnothing(groups) ? public_components(last(prev.frames)) : groups,
            after_groups=isnothing(after_groups) ? public_components(last(next.frames)) : after_groups,
            boundary=receipt_query_boundary(prev,next),changes=learning_changes,
            click_site=isnothing(click_trace) ? nothing : click_trace.selected)
    end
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
    measurements=isnothing(scientific) ? Dict() : scientific.measurements
    feedback = relation_checks(proposal,last(next.frames),effects;groups=after_groups,
        boundary=receipt_query_boundary(prev,next),measurements)
    if !isnothing(proposal) && proposal.intent==:explore_observed_frontier_path &&
            hasproperty(proposal,:preparation) && hasproperty(proposal.preparation,:policy_sha256)
        # A branching policy commits to a set of public successors, not
        # a scalar expected context. Use the same frozen history scopes as
        # the route and service settlements, including their unread status.
        proof=proposal.preparation
        frontier_preparation_action(proof)==effects.action || error("Unbound frontier branch receipt")
        answer=frontier_preparation_outcome(agenda,proof,index)
        result=answer.matched ? :established : get(answer,:status,nothing)==:unread ? :unresolved : :refuted
        feedback=merge(feedback,(;result))
    elseif !isnothing(proposal) && proposal.intent in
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
                stamp=scientific_hypothesis_ref(test,measurements)
                if !haskey(measurements,stamp) || haskey(scientific.checked,stamp)
                    push!(agenda.checked_effects,effect_experiment_scope(sample.level,action,history,test))
                end
            end
        end
    end
    if !isnothing(scientific) && !isempty(scientific.checked)
        history=relation_history_key(agenda,sample.context,sample.preceding)
        for test in values(scientific.checked)
            push!(agenda.checked_effects,effect_experiment_scope(sample.level,action,history,test))
        end
    end
    residual_questions=[sequence_residual_queries(before,after,effects);transient_residual_queries(before,after,effects;endpoint_view)]
    transitions = observe_transitions!(agenda.transitions,prev,next,effects.event_id,effects.before_id,
        proposal,groups,after_groups;context=sample.context,after_regions,partitions,pattern=effects.pattern,
        residuals=residual_questions,history=endpoint_history(agenda,sample.context;before_ref=effects.before_id),endpoint_view)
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
    slot_progress = advanced || next.state=="WIN" ? witnessed_slot_progress(before,after,progress_entry) : nothing
    public_outcome = record_public_outcome!(agenda,index,fact_flow;slot_progress)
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
        scope = (sample.context,previous_key(agenda,sample.coverage_previous),action)
        novel = !haskey(agenda.failures,scope)
        agenda.failures[scope] = index
        (;scope,novel,context=sample.context,history=relation_ref.(agenda.samples[agenda.start:end]),
            attribution=:unresolved)
    end
    agenda.previous = boundary.history==:continuous ? index : 0
    unresolved = copy(effects.alternatives)
    isempty(effects.residual) || push!(unresolved,"unexplained_pixel_changes")
    nothing_visible && push!(unresolved,"possible_delayed_effect")
    observation = (;event=effects.event_id,before=effects.before_id,context=sample.context,after=sample.next_context,
        confirmation_group=agenda.confirmation_groups[index],
        coverage_prior=coverage_previous==0 ? nothing : relation_ref(agenda.samples[coverage_previous]),
        attempt=sample.attempt,prior=sample.preceding == 0 ? nothing : relation_ref(agenda.samples[sample.preceding]),
        reached=(;advanced,state=next.state),binding,contact=isnothing(contact) ? nothing : contact.event,
        site_transitions=[row.observed for row in site_changes],producer=contract,feedback,failure,unresolved,
        public_outcome,fact_flow,residual_questions,transition_observations=transitions.learned,witnessed_transitions=transitions.witnessed)
    hasproperty(transitions,:slot_search) && (observation=merge(observation,(;transitions.slot_search)))
    phase_response = phase_response_summary(effects.pattern;endpoint_view)
    isnothing(phase_response) || (observation=merge(observation,(;phase_response)))
    isnothing(role_bindings) || (observation=merge(observation,(;role_bindings)))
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
        origins = known_trial_groups(agenda,comparable)
        return length(contexts) >= 2 && length(origins) >= 2 && !contradicted ? :replicated : :unverified
    end
    return length(Set(agenda.samples[index].binding.point for index in witnesses)) >= 2 &&
        length(Set(agenda.samples[index].binding.lineage for index in witnesses)) >= 2 &&
        length(known_trial_groups(agenda,witnesses)) >= 2 &&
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
                                enclosure=nothing,role_index=nothing,competing_only=false,rejections=nothing)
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
    numeric_cache = isnothing(condition_view) ? nothing : get(condition_view,:numeric_cache,nothing)
    guard_leaves_cache = isnothing(condition_view) ? nothing : get(condition_view,:guard_leaves_cache,nothing)
    condition_key = isnothing(condition_view) ? relation_condition_key : get(condition_view,:condition_key,relation_condition_key)
    version = isnothing(condition_view) ? active_id : get(condition_view,:version,active_id)
    for key in ids
        producer = agenda.producers[key]
        models = isnothing(condition_view) ? () : get(condition_view.models,condition_key(producer.rule),())
        if competing_only && !any(m->!isnothing(binding_role(m.condition,guard_leaves_cache)),models)
            targets = [role.target for role in enclosure]
            ambiguous(effect) = effect.family == :translation &&
                length(model_candidates(effect,groups,targets,role_index)) > 1
            any(ambiguous,producer.rule.effects) || continue
        end
        scope = verified_instance(agenda,producer,context,point,previous,obs.levels_completed)
        function reject(reason; result=nothing, rule=producer.rule, condition=nothing)
            isnothing(rejections) || push!(rejections,(;key,scope,reason,result,rule,condition))
            return false
        end
        scope == :counterexample && (reject("local_counterexample"); continue)
        # Unrestricted matches of a deterministic relative footprint are still
        # experiments until there are concrete outcomes at multiple bindings.
        rule = producer.rule
        first_comparison = isnothing(role_index) ? 1 : length(role_index.comparisons)+1
        conditions = NamedTuple[]
        if isempty(models)
            # Even an unconditioned rule can have a numeric output which reads
            # the prior command. The receipt view owns the settled history.
            source = isnothing(condition_view) ? nothing : get(condition_view,:source,nothing)
            source isa GuardQueryFrame && source.frame !== frame && error("Stale relation query frame")
            before_ref = source isa GuardQueryFrame ? source.event : source
            history = isnothing(before_ref) ? nothing : get(condition_view,:history,nothing)
            settled_commands(history,1) && last(history)==obs.action["id"] || (history=nothing)
            eval = evaluate_joint_rule(rule,frame,groups,enclosure,action;meters,relative_transfer=true,role_index,
                history=guard_input(history,action["id"]),before_ref,numeric_cache)
            assessable_binding(eval) || reject(eval.reason;result=eval) || continue
        else
            matches = NamedTuple[]
            for model in models
                known = candidate_evaluation(model,frame,groups,enclosure,action,condition_view.history;
                    meters,numeric_cache,guard_leaves_cache,transients=condition_view.transients,role_index,relative_transfer=true,source=get(condition_view,:source,nothing),
                    components=get(condition_view,:components,nothing))
                if !assessable_binding(known)
                    isnothing(rejections) || reject(known.reason;result=known,rule=model.rule,
                        condition=rejected_condition(model,known,action,frame,condition_view))
                    continue
                end
                # The condition may be shared with another training instance. Bind this
                # producer's roles as well before attributing that instance's prediction.
                bound = if model.rule === rule
                    known
                else
                    candidate_evaluation(model,frame,groups,enclosure,action,condition_view.history;rule,
                        meters,numeric_cache,guard_leaves_cache,transients=condition_view.transients,role_index,relative_transfer=true,
                        source=get(condition_view,:source,nothing),components=get(condition_view,:components,nothing))
                end
                if !assessable_binding(bound) || plan_channels(bound.fragments) != plan_channels(known.fragments)
                    isnothing(rejections) || reject(assessable_binding(bound) ? "channel_mismatch" : bound.reason;result=bound,
                        condition=(;version=version(model),reads=condition_view.reads(model)))
                    continue
                end
                push!(matches,(;model,bound))
            end
            isempty(matches) && continue
            eval = first(matches).bound
            all(match->plan_channels(match.bound.fragments) == plan_channels(eval.fragments),matches) ||
                reject("competing_channels") || continue
            for match in matches
                model = match.model
                push!(conditions,(;version=version(model),reads=condition_view.reads(model)))
                if scope == :unverified && !isempty(model.condition.excluded)
                    scope = verified_instance(agenda,producer,context,point,previous,obs.levels_completed;
                        condition=model.condition)
                end
            end
        end
        expected = plan_channels(eval.fragments)
        isnothing(expected) && (reject("unknown_channels"); continue)
        competing = findfirst(part->haskey(part,:entry_alternatives),eval.fragments)
        competition_reads = String[]
        pointer = nothing
        projection_scope = :not_requested
        if !isnothing(competing)
            scope,competition_reads,pointer = competition_scope(agenda,producer,context,previous,obs.levels_completed,
                scope,eval.fragments[competing],isempty(conditions) ? () : (match.model for match in matches))
            scope == :withdrawn && (reject("withdrawn_role"); continue)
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
                reject("unverified_projection";result=eval)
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

function phase_response_prediction(kind,action,previous,current_support,previous_support,query)
    if kind == :preceding_command && isnothing(previous)
        return nothing
    end
    active = kind == :scene_invariant || kind == :current_command && action in current_support ||
        kind == :preceding_command && previous in previous_support
    return active ? query.response : fill(query.initial,length(query.response))
end

function shared_endpoint_query(agenda,indices)
    pairs = Dict{String,PublicActionKey}()
    for i in indices
        row = agenda.samples[i]
        query = endpoint_phase_query(row.effects.pattern)
        isnothing(query) && continue
        action = action_key(row.effects.action)
        old = get!(pairs,query.scope,action)
        # One endpoint query can have distinct observed commands in this scene.
        # The sources keep their complete command, legal domain and prefix.
        old==action || return query
    end
    return nothing
end

"""Bind one frozen public phase query to whichever complete command is available."""
function phase_response_reader(agenda,obs,context;interpretation_index=nothing,dynamic_interpretations=false)
    agenda.previous == 0 && return nothing
    preceding = agenda.samples[agenda.previous]
    preceding.next_context == context && preceding.state == "NOT_FINISHED" || return nothing
    indices = sort!([i for ((prefix,_),rows) in agenda.visits if prefix==context for i in rows];rev=true)
    length(indices) >= 2 || return nothing
    query = nothing
    for i in indices
        query = recovering_phase_query(agenda.samples[i].effects.pattern)
        isnothing(query) || break
    end
    isnothing(query) && (query=shared_endpoint_query(agenda,indices))
    isnothing(query) && return nothing
    readings = Dict{Tuple{String,Symbol},Vector{Union{Nothing,String}}}()
    sources = NamedTuple[]
    for i in indices
        row = agenda.samples[i]
        pattern = row.effects.pattern
        boundary = isnothing(pattern) ? :missing_pattern : pattern.boundary
        observed = get!(readings,(row.receipt,boundary)) do
            phase_pattern_values(pattern,query)
        end
        event,before = relation_ref(row),row.effects.before_id
        previous = row.preceding == 0 ? nothing : previous_key(agenda,row.preceding)
        push!(sources,(;event,before,action=action_key(row.effects.action),previous,
            available=sort(row.available),group=agenda.confirmation_groups[i],observed))
    end
    positive = filter(s->s.observed==query.response,sources)
    length(positive) >= 2 || return nothing
    current_support = Set(s.action for s in positive)
    previous_support = Set(s.previous for s in positive if !isnothing(s.previous))
    hypotheses = filter((:current_command,:scene_invariant,:preceding_command)) do kind
        kind == :preceding_command && isempty(previous_support) && return false
        all(sources) do source
            expected = phase_response_prediction(kind,source.action,source.previous,current_support,previous_support,query)
            isnothing(expected) || phase_prediction_result(expected,source.observed) != :refuted
        end
    end
    length(hypotheses) >= 2 || return nothing
    previous = action_key(preceding.effects.action)
    before_ref = relation_ref(preceding)
    reads = unique([before_ref;[ref for s in sources for ref in (s.before,s.event)]])
    tried = Set((s.previous,s.action) for s in sources if all(!isnothing,s.observed))
    versions = Dict(kind=>semantic_hash([string(kind),context,query.scope,
        kind==:current_command ? sort!(collect(current_support)) :
        kind==:preceding_command ? sort!(collect(previous_support)) : ()]) for kind in hypotheses)
    declared_sources = [(;s.event,s.before,s.action,s.previous,s.available,s.group,
        response_digest=semantic_hash(s.observed)) for s in sources]
    return function bind(command)
        action = action_key(command)
        first(action) in obs.available_actions && (previous,action) ∉ tried &&
            !observed_failure(agenda,context,action,agenda.previous) || return nothing
        first(action)==6 && !all(v->strict_integer(v) && 0<=v<64,action[2:3]) && return nothing
        alternatives = [(;kind,version=versions[kind],
            expected=phase_response_prediction(kind,action,previous,current_support,previous_support,query))
            for kind in hypotheses]
        outcomes = [Tuple(m.expected) for m in alternatives]
        separation = length(outcomes)-maximum(count(==(outcome),outcomes) for outcome in unique(outcomes))
        separation > 0 || return nothing
        obligation = (;query.scope,before_ref,context,action=command,previous,query,sources=declared_sources,alternatives)
        if dynamic_interpretations
            distinction=phase_action_object_distinction(query,alternatives,command)
            isnothing(distinction) && return nothing
            obligation=merge(obligation,(;distinction))
        end
        offer=(;action=command,intent=:test_phase_response,tests=NamedTuple[],reads,obligation,separation)
        action_object_read=action_object_phase_read(interpretation_index,context,query.scope,before_ref,
            command,declared_sources,alternatives)
        return isnothing(action_object_read) ? offer : merge(offer,(;action_object_read))
    end
end

function phase_response_experiments(agenda,obs,decision,context;reader=phase_response_reader(agenda,obs,context))
    isnothing(reader) && return NamedTuple[]
    for row in decision.ranked
        offer = reader(row.action)
        isnothing(offer) || return NamedTuple[offer]
    end
    return NamedTuple[]
end

function ordered_preparation_offers!(offers,agenda,obs,context,before)
    isnothing(before) && return
    delayed=get(agenda.delayed,context,())
    isempty(delayed) && return
    live=public_history_cell(agenda,context,agenda.previous)
    examined=Set{Tuple}()
    for (index,producer) in Iterators.reverse(delayed)
        row=agenda.samples[index]
        prefix=agenda.samples[row.preceding]
        a,b=prefix.effects.action,row.effects.action
        a["id"] in obs.available_actions && b["id"] in obs.available_actions || continue
        identity=(action_key(a),action_key(b),producer)
        identity in examined && continue
        relation_history_key(agenda,context,prefix.preceding)==live.value || continue
        witness=delayed_control(agenda,index)
        isnothing(witness) && continue
        sought=copy(agenda.producers[producer].relations)
        all(producer in agenda.by_relation[relation] for relation in sought) || continue
        push!(examined,identity)
        baseline=agenda.samples[witness.control]
        reads=unique([witness.reads;live.reads;before])
        for reverse in (false,true)
            reverse && a==b && continue
            first,next=reverse ? (b,a) : (a,b)
            observed_failure(agenda,context,action_key(first),agenda.previous) && continue
            route=(context,(:reversed_preparation,agenda.attempt,index),action_key(first))
            (reverse ? route in agenda.relation_replays : (agenda.attempt,context,index) in agenda.preparations) && continue
            trial=(;reverse,origin=prefix.effects.before_id,prefix=relation_ref(prefix),consumer=relation_ref(row),
                control_before=baseline.effects.before_id,control=relation_ref(baseline),entry=before,
                history=(;live.scope.width,live.scope.receipts),context)
            obligation=(;context,first,next,producer,sought,reads,index,witness.control,step=1,
                trial,before,scope=trial.consumer)
            intent=reverse ? :reverse_preparation : :establish_preparation
            push!(offers,(;action=first,intent,tests=NamedTuple[],reads,obligation))
        end
    end
end

function ordered_preparation_followup!(offers,agenda,obs,decision,plan,context,before;meters,condition_view)
    plan.context==context && plan.event==before && agenda.previous!=0 || return
    row=agenda.samples[agenda.previous]
    row.unchanged && relation_ref(row)==before && row.effects.before_id==plan.trial.entry &&
        row.effects.action==plan.first && plan.next["id"] in obs.available_actions || return
    witness=delayed_control(agenda,plan.index)
    !isnothing(witness) && witness.control==plan.control || return
    cell=public_history_cell(agenda,context,row.preceding)
    cell.value==witness.cell.value && plan.trial.history==(;cell.scope.width,cell.scope.receipts) || return
    observed_failure(agenda,context,action_key(plan.next),agenda.previous) && return
    reverse=plan.trial.reverse
    tests=reverse ? NamedTuple[] : prepare_relation_tests(agenda,context,obs,decision.groups,plan.next;meters,condition_view)
    reverse || any(t->t.key==plan.producer && t.scope==:bound,tests) || return
    intent=reverse ? :complete_reversed_preparation : :complete_preparation
    reads=unique([plan.reads;before])
    obligation=merge(plan,(;step=2,reads,before))
    push!(offers,(;action=plan.next,intent,tests,reads,obligation))
end

function relation_experiments(agenda,obs,decision,interventions,context;meters=(),uncertainty=Dict{Int,Float64}(),
                             empty_followups=nothing,allow_failure_revision=true,
                             circuit_ref=nothing,history_model=nothing,frontier=nothing,circuit_comparison=nothing,information_order=nothing,
                             role_control_index=nothing,click_sites=nothing,joint_roles=false,phase_responses=true,
                             phase_reader=nothing,role_interpretation_index=nothing,before_ref=nothing,
                             position_bank=nothing,position_method=:spectral,position_trace=nothing)
    offers = history_test_proposals(history_model,decision,obs.available_actions)
    append!(offers,role_binding_offers(agenda,obs,decision;control_index=role_control_index,click_sites,joint_roles,
        interpretation_index=role_interpretation_index,before_ref))
    if phase_responses
        reader=isnothing(phase_reader) ? phase_response_reader(agenda,obs,context) : phase_reader
        append!(offers,phase_response_experiments(agenda,obs,decision,context;reader))
    end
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
                    frontier_state(agenda,row.context,row.coverage_previous)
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
        if allow_failure_revision && !isempty(rows)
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
        elseif hasproperty(plan,:trial)
            ordered_preparation_followup!(offers,agenda,obs,decision,plan,context,before_ref;meters,condition_view)
        end
    end
    ordered_preparation_offers!(offers,agenda,obs,context,before_ref)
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
    unseen(row) = !isnothing(history_model) && guard_command(row.action["id"]) &&
        !haskey(history_model.edges,history_action(row.action))
    has_history_target = !isnothing(history_model) && any(unseen,rows)
    # A model with no unresolved input here cannot reserve the coverage slot.
    rebound = rebound_omission_experiment(agenda,obs,decision,context)
    isnothing(rebound) || push!(offers,rebound)
    if !isempty(rows) && (prior.unchanged || has_history_target)
        priority(row) = (row.action["id"] == 6,
            !isnothing(intervention) && row.action != intervention.action,
            length(get(agenda.visits,(context,action_key(row.action)),Int[])))
        scored=!isnothing(circuit_ref) && (isnothing(information_order) || comparable_information(rows,uncertainty))
        order=relation_order_record(rows,priority,unseen,uncertainty,relation_ref(prior),prior.unchanged,
            !isnothing(history_model),scored;score=r->experimental_response_score(uncertainty,r.action,decision.groups))
        isnothing(information_order) || (information_order[]=order)
        if scored && !isnothing(circuit_comparison)
            circuit_comparison[]=(;order.baseline,order.circuit,order.preferred,order.history_active,order.rows)
        end
        prefix_reads = isnothing(history_model) ? String[] : unique!([
            [s.event for s in recorded_history_prefix(agenda,context).steps];get(history_model,:reads,String[])])
        for row in sort(rows;by=r->r.action!=order.preferred,alg=Base.Sort.MergeSort)
            history = if unseen(row)
                (;scope=history_model.scope,state=history_model.state,answer="unknown",changed_action=row.action != order.circuit)
            end
            prior.unchanged || !isnothing(history) || continue
            tests = prepare_relation_tests(agenda,context,obs,decision.groups,row.action;meters,condition_view)
            reads = relation_refs(prior)
            if prior.unchanged
                push!(offers,(;action=row.action,intent=:test_delayed_effect,tests,reads,
                    obligation=(prefix=relation_ref(prior),prefix_before=prior.effects.before_id,
                        action=prior.effects.action,history=nothing,baseline=order.baseline)))
            end
            if !isnothing(history)
                # The model content address identifies a derived prediction. The
                # event ledger retains the public steps actually read to bind it.
                push!(offers,(;action=row.action,intent=:test_history_response,tests,reads=union(reads,prefix_reads),
                    obligation=(prefix=relation_ref(prior),action=prior.effects.action,history,baseline=order.baseline)))
            end
        end
    end
    for choice in supplied
        action = choice.action
        tests = get(choice,:tests,nothing)
        if isnothing(tests)
            # Only the negative result can be carried from this round's object
            # pass. A changed context still has its own independent question.
            absent=!isnothing(empty_followups) && action_key(action) in empty_followups
            tests=absent ? NamedTuple[] :
                prepare_relation_tests(agenda,context,obs,decision.groups,action;meters,condition_view)
        end
        if hasproperty(choice,:changed_context)
            push!(offers,(;action,intent=:distinguish_changed_context,tests,reads=choice.changed_context.reads,
                obligation=choice.changed_context))
        elseif !isempty(tests)
            push!(offers,(;action,intent=:test_concrete_effect,tests,reads=String[],
                obligation=get(choice,:effect_experiment,nothing)))
        end
    end
    isnothing(position_bank) || position_experiments!(offers,position_bank,obs,decision,agenda,context,before_ref;
        meters,condition_view,method=position_method,reviews=position_trace)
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
                                groups=nothing,meters=(),condition_view=nothing,empty_followups=nothing)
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
            independent = length(known_trial_groups(agenda,support))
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
        if isempty(tests)
            isnothing(empty_followups) || push!(empty_followups,action_key(action))
            continue
        end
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
        origin = frontier_state(agenda,first_sample.context,first_sample.coverage_previous)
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
            row.attempt == first.attempt && row.context == expected && row.state == "NOT_FINISHED" &&
                row.effects.action["id"]!=7 && (index==start || row.preceding==index-1) || break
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
    elseif proposal.intent in (:establish_preparation,:reverse_preparation)
        plan = proposal.obligation
        hasproperty(plan,:trial) || return
        if proposal.intent==:reverse_preparation
            push!(agenda.relation_replays,(plan.context,(:reversed_preparation,agenda.attempt,plan.index),action_key(plan.first)))
        else
            push!(agenda.preparations,(agenda.attempt,plan.context,plan.index))
        end
        row=last(agenda.samples)
        source=agenda.samples[plan.index]
        row.unchanged && readable_ordered_response(row) && row.effects.before_id==plan.before &&
            row.effects.action==plan.first && distinct_trial_groups(agenda,
                (plan.control,source.preceding,plan.index,length(agenda.samples))) || return
        agenda.preparing=merge(plan,(event=relation_ref(row),))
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

