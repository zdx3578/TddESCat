struct JointTrialAssessment
    verdict::Truth
    roles::Vector{NamedTuple}
    meter_scope::Union{Nothing,Tuple}
end

struct PublicTrial
    sample::MotionExample
    action::Dict{String,Int}
    effects::Union{Nothing,PublicEffects}
    assessments::IdDict{JointMechanism,Union{Nothing,JointTrialAssessment}}
    role_trials::IdDict{JointMechanism,Vector{NamedTuple}}
end

PublicTrial(sample,action,effects) = PublicTrial(sample,action,effects,IdDict(),IdDict())
PublicTrial(sample,action) = PublicTrial(sample,action,nothing)

struct ActiveMechanism
    rule::JointMechanism
    condition::GuardSearch
    counterexamples::Vector{String}
    unknown::Vector{String}
    meter_scopes::Set{Tuple}
end

ActiveMechanism(rule,condition,refuted,unknown) = ActiveMechanism(rule,condition,refuted,unknown,Set{Tuple}())

mutable struct OnlineKnowledge
    rules::Vector{JointMechanism}
    active::Vector{ActiveMechanism}
    observed_conditions::Dict{String,ActiveMechanism}
    trials::Vector{PublicTrial}
    learning_jobs::Int
    definition_depths::Dict{String,Int}
    programs::Vector{Any}
    program_producers::Dict{String,Vector{Any}}
    policies::Vector{Any}
    policy_reads::Dict{Tuple{String,PublicActionKey},Vector{NamedTuple}}
    observations::Dict{String,PublicEffects}
    projections::ProjectionMemory
    trial_scope::Union{Nothing,Tuple}
    trial_archive::Dict{Tuple,Vector{PublicTrial}}
    condition_archive::Dict{Tuple,Dict{String,ActiveMechanism}}
    receipt::Union{Nothing,ReceiptRegions}
    query_feedback::Dict{Tuple{String,String},NamedTuple}
    relation_publications::Dict{String,Any}
    association_indexes::Dict{Tuple,Any}
    numeric_rotation::Vector{Tuple{Symbol,String,Int}}
    role_language::Dict{String,NamedTuple}
    open_repairs::Dict{String,NamedTuple}
    dependencies::DependencyIndex
end

OnlineKnowledge() = OnlineKnowledge(JointMechanism[],ActiveMechanism[],Dict(),PublicTrial[],0,Dict{String,Int}(),
    Any[],Dict(),Any[],Dict(),Dict{String,PublicEffects}(),ProjectionMemory(),nothing,Dict(),Dict(),nothing,Dict(),Dict(),Dict(),Tuple{Symbol,String,Int}[],Dict(),Dict(),DependencyIndex())

trial_domain(obs) = (obs.game_id,obs.levels_completed,size(last(obs.frames)))

function activate_trial_domain!(knowledge,obs,limits)
    domain = trial_domain(obs)
    domain == knowledge.trial_scope && return
    if !isnothing(knowledge.trial_scope)
        knowledge.trial_archive[knowledge.trial_scope] = knowledge.trials
        knowledge.condition_archive[knowledge.trial_scope] = knowledge.observed_conditions
        knowledge.trials = pop!(knowledge.trial_archive,domain,PublicTrial[])
        knowledge.observed_conditions = pop!(knowledge.condition_archive,domain,Dict{String,ActiveMechanism}())
        knowledge.active = [fit_joint_condition(rule,knowledge.trials,limits;knowledge,association_scope=domain) for rule in knowledge.rules]
    end
    knowledge.trial_scope = domain
end

function publish_receipt_regions!(knowledge,store,entry,view=receipt_regions(entry);previous=nothing)
    event = entry.event
    view.event == event["event_id"] || error("Grounding belongs to a different public receipt")
    frames = [(frame=index-1,shared_frame=shared_public_frame!(store,entry.observation.frames[index]),
        shape=size(regions.owner),regions=length(regions.groups),
        shared_boundaries=length(regions.boundaries),boundary_sha256=region_boundary_digest(regions),
        members_sha256=region_membership_digest(regions),changed_pixels=view.differences[index],
        topology=view.topology[index])
        for (index,regions) in enumerate(view.frames)]
    source_semantics = isnothing(view.pattern) ? nothing : consume_receipt_pattern(view.pattern,previous,entry)
    atomic_json(store_path(store,"grounding",view.event * ".json"),
        (;schema_version=1,event=view.event,before=event["before_ref"],frames,
            transient_colors=isnothing(view.transients) ? nothing : sort!(collect(view.transients)),
            response_blob=event["response_blob"],source_semantics))
    knowledge.receipt = view
    return view
end

function prior_trials(config)
    directory = isnothing(config.learning) ? nothing : get(config.learning,"prior_evidence",nothing)
    observations = Dict{String,PublicEffects}()
    isnothing(directory) && return (;events=Any[],pairs=Tuple[],trials=PublicTrial[],observations)
    events = Any[]
    pairs = Tuple[]
    trials = PublicTrial[]
    ids = Set{String}()
    for name in readdir(directory;join=true)
        isdir(name) && realpath(name) == name && isdir(joinpath(name,"commands")) || continue
        sources = recover_run(RunStore(name);read_only=true)
        replay_effects!(observations,[sources])
        history = Int[]
        previous = nothing
        for item in sources
            ref = item.event["event_id"]
            ref ∈ ids && error("Repeated earlier intervention")
            push!(ids,ref)
            push!(events,item.event)
            action = item.observation.action
            if action["id"] == 0
                empty!(history)
            else
                !isnothing(previous) && !isempty(history) || error("Earlier action lacks the reset context")
                push!(pairs,(previous,item))
                push!(trials,PublicTrial(motion_example(previous,item;history),action,observations[ref]))
            end
            push!(history,action["id"])
            previous = item
        end
    end
    isempty(trials) && error("Prior evidence contains no actionable events")
    return (;events,pairs,trials,observations)
end

public_components(frame) = sort!(color_components(frame).groups; by=shape->(length(shape),anchor(shape)))

function evaluate_joint_trial(rule, trial)
    trial.action["id"] == rule.action_id || return nothing
    # The confirmed frames and the rule's effect contract stay fixed while
    # additional trials can change the learned conditions.
    return get!(trial.assessments,rule) do
        row = trial.sample
        groups = public_components(row.before)
        meters = isnothing(trial.effects) ? MeterBinding[] : trial_meters(trial.effects)
        evaluation = evaluate_joint_rule(rule,row.before,groups,enclosure_pairs(groups),trial.action;
            meters,relative_transfer=true,measurement_transfer=true,history=row.previous_actions,before_ref=row.before_id)
        assessable_binding(evaluation) || return nothing
        assessed = measure_joint((model=rule,fragments=evaluation.fragments),row.after;effects=trial.effects)
        verdict = joint_query_truth(assessed.assessments)
        return JointTrialAssessment(verdict,effect_role.(evaluation.fragments),measured_scope(evaluation.fragments))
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

function role_contrasts(rule,trial)
    effects = trial.effects
    (isnothing(effects) || rule.action_id != trial.action["id"] || rule.action_id == 6 ||
        length(rule.effects) != 1 || only(rule.effects).family != :translation ||
        !endpoint_effects_observed(effects) || scene_translation_unresolved(effects) ||
        haskey(effects.public_delta,"levels_completed") || haskey(effects.public_delta,"state")) &&
        return NamedTuple[]
    return get!(trial.role_trials,rule) do
        model = only(rule.effects)
        sample = trial.sample
        groups = public_components(sample.before)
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
                value=open_effect_value(model.output_relation,shape,groups;before_ref=sample.before_id)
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

function fit_role_boundary(rule,trials)
    rows = [r for t in trials for r in role_contrasts(rule,t)]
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

function fit_joint_condition(rule, trials, limits;frontier=nothing,knowledge=nothing,certificate=nothing,
                             association_scope=isnothing(knowledge) ? nothing : knowledge.trial_scope)
    rule = refine_measurement_scope(rule,trials;work=something(get(limits,:guard_work,nothing),1),
        language=isnothing(knowledge) ? nothing : knowledge.role_language)
    chosen = JointTrialAssessment[]
    rows = MotionExample[]
    for trial in trials
        evaluated = evaluate_joint_trial(rule,trial)
        isnothing(evaluated) && continue
        push!(chosen,evaluated)
        push!(rows,trial.sample)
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
    role = fit_role_boundary(rule,trials)
    if !isnothing(role)
        role_truth(i) = evaluate_predicate(role.predicate,rows[i].before,only(chosen[i].roles).binding,(0,0),())
        if all(i->role_truth(i) == proven,support) && all(i->role_truth(i) == disproven,broken)
            push!(alternatives,MotionPredicate[role.predicate])
        end
    end
    default = findfirst(e->e.family == :translation,rule.effects)
    if get(limits,:association,false)
        indices = sort!([support;broken])
        for slot in eachindex(rule.effects)
            bound = filter(i->checkbounds(Bool,chosen[i].roles,slot) &&
                !isnothing(chosen[i].roles[slot].relation_binding),eachindex(chosen))
            examples = [AssociationExample(rows[i],chosen[i].roles[slot].relation_binding,chosen[i].verdict) for i in bound]
            index = isnothing(knowledge) ? AssociationIndex() :
                scoped_associations!(knowledge.association_indexes,association_scope,rule.id,slot,examples)
            !isempty(support) && issubset(indices,bound) || continue
            query = construct_relation(examples;index,registered=!isnothing(knowledge),
                operands=published_guard_operands(knowledge),port=slot)
            isnothing(query) && continue
            all(i->evaluate_relation_predicate(query,rows[i].before,chosen[i].roles[slot].relation_binding,
                rows[i].before_id) == chosen[i].verdict,indices) || continue
            push!(alternatives,MotionPredicate[slot == default ? query : EffectPortPredicate(slot,query)])
        end
    end
    pool = effect_predicate_pool(rule,rows,chosen,support,limits)
    components = [color_components(row.before) for row in rows]
    test = cached_predicate_values((atom,i)->effect_condition_value(atom,chosen[i].roles,default,rows[i].before,rows[i].previous_actions,
        components[i],rows[i].previous_transients,rows[i].before_id))
    function grounded_roles()
        function role_record(m,role)
            grounding=(;family=String(m.family),m.values,role.delta,
                support=isnothing(role.binding) ? nothing : role.binding.support)
            isnothing(certificate) || isnothing(m.output_relation) ||
                return merge(grounding,(open_output=m.output_relation.structure,))
            return grounding
        end
        return [(;before=row.before_id,default,roles=role_record.(rule.effects,out.roles))
            for (row,out) in zip(rows,chosen)]
    end
    query_scope=isnothing(certificate) ? rule.id : (;kind="open_effect_condition",definition=rule.id,
        certificate.event,certificate.queries)
    found = search_guard_branches(ids,support,broken,pool.pool,test;frontier,query_scope,groundings=grounded_roles,max_work=get(limits,:guard_work,nothing),
        max_atoms=nothing,local_scopes=true,keep_frontier=false,certificate)
    found.feasible && append!(alternatives,guard_alternatives(found.atoms))
    if isempty(broken) && !isempty(support)
        # The unconditional explanation and each evidenced sufficient literal
        # agree at the source. A crossed context can distinguish them later.
        for atom in sort(pool.pool;by=predicate_key)
            all(i->test(atom,i)==proven,support) && push!(alternatives,MotionPredicate[atom])
        end
    end
    feasible = !isempty(alternatives)
    extra(terms) = !isnothing(role) && role.predicate in terms ? role.support : ()
    coverage = guard_coverage(ids,support,alternatives,test;extra)
    updated = GuardSearch(feasible ? pack_guards(alternatives) : MotionPredicate[],coverage.common,
        feasible ? ids[broken] : String[],feasible ? setdiff(ids[support],coverage.common) : ids[broken],
        found.complete && pool.complete,feasible,found.visited,found.frontier,coverage.separate)
    return ActiveMechanism(rule,updated,ids[broken],unknowns,scopes)
end

function update_joint_condition(current, rule, trial, trials, limits;knowledge=nothing)
    if !isnothing(current) && any(e->!isnothing(e.numeric),rule.effects)
        return fit_joint_condition(current.rule,trials,limits;knowledge,frontier=current.condition.frontier)
    end
    if !isnothing(current) && isempty(current.counterexamples) && isempty(current.condition.atoms) &&
            current.condition.complete && isempty(role_contrasts(rule,trial))
        evaluated = evaluate_joint_trial(rule,trial)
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
    return fit_joint_condition(rule,trials,limits;knowledge,frontier=isnothing(current) ? nothing : current.condition.frontier)
end

include("MechanismLearning.jl")

function active_id(model::ActiveMechanism)
    fields = Any[model.rule.id,predicate_record.(model.condition.atoms),model.condition.feasible,model.condition.complete]
    isempty(model.meter_scopes) || push!(fields,sort!(collect(model.meter_scopes);by=repr))
    for effect in model.rule.effects
        if !isnothing(effect.numeric)
            frontier = effect.numeric
            push!(fields,(frontier.order,numeric_meaning(frontier),
                [let r=frontier.rows[e];semantic_hash([r.before,r.after,r.state,r.capacity,string(r.phase),r.reads]) end for e in frontier.order]))
        end
    end
    return "mechanism-" * content_hash(JSON.json(fields))
end

"""Identity of a single question frozen against the prefix preceding a command."""
function frozen_query_ref(definition_version, obligation, binding, before_ref, action, context, window, phase)
    material = (;definition_version,obligation,binding,before_ref,action,context,window=string(window),phase)
    return semantic_hash(JSON.parse(JSON.json(material)))
end

# An independent copy of a SHA-256 prefix can finish each definition using
# the exact original bytes, including its bound scope.
function query_hash_prefix(chunks...)
    ctx=SHA.SHA256_CTX()
    for chunk in chunks
        SHA.update!(ctx,sha_input(chunk))
    end
    return ctx
end

function complete_query_hash(prefix, chunks...)
    ctx=copy(prefix)
    for chunk in chunks
        SHA.update!(ctx,sha_input(chunk))
    end
    return bytes2hex(SHA.digest!(ctx))
end

function frozen_port_scope(version,binding,before_ref,action,context,port)
    # These are exactly the sorted canonical fields before "obligation".
    # Preserve JSON lowering for all protocol operands, including custom types.
    common=(;action,before_ref,binding,context,definition_version=version)
    body=canonical_bytes(JSON.parse(JSON.json(common)))
    head=query_hash_prefix(chop(body;tail=1),",\"obligation\":{\"definition\":\"")
    tail=string("\",\"port\":",port,"},\"phase\":-1,\"window\":\"final\"}")
    return (;head,tail)
end

# Internal fixed-port overload. The inserted value is always a SHA-256 hex digest.
frozen_query_ref(scope,definition) = complete_query_hash(scope.head,definition,scope.tail)

predicate_meaning(p::EffectPortPredicate) = (;kind="effect_port",p.port,predicate=predicate_meaning(p.predicate))
predicate_meaning(p::CompetingGuards) = (;kind="competing_guards",
    alternatives=[predicate_meaning.(branch) for branch in p.alternatives])
predicate_meaning(p::MotionPredicate) = predicate_record(p)

function mechanism_meaning(model)
    return (;effect=mechanism_key(model.rule),numeric=[numeric_meaning(m.numeric) for m in model.rule.effects if !isnothing(m.numeric)],
        conditions=predicate_meaning.(model.condition.atoms),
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
            table[index]=ActiveMechanism(next,model.condition,model.counterexamples,model.unknown,model.meter_scopes)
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
    return content_hash(JSON.json([interpretations,[trial.sample.event_id for trial in knowledge.trials],
        programs,policies,depths,projections,observed]))
end

function archive_trial!(knowledge, trial, limits;deferred_open_rules=())
    any(t -> t.sample.event_id == trial.sample.event_id, knowledge.trials) && error("Repeated public feedback")
    push!(knowledge.trials,trial)
    updated = ActiveMechanism[]
    old = Dict(model.rule.id=>model for model in knowledge.active)
    meters=isnothing(trial.effects) ? MeterBinding[] : trial_meters(trial.effects)
    counts=!isempty(meters) && any(r->r.action_id==trial.action["id"] && any(m->m.family==:count,r.effects),knowledge.rules)
    if counts
        pre,post=public_components(trial.sample.before),public_components(trial.sample.after)
        known=Set(r.id for r in knowledge.rules)
        work=JointMechanism[]
        witnesses=Dict{Tuple,Vector{MeterBinding}}()
        for rule in knowledge.rules, candidate in revised_count_scopes(rule,trial,meters,pre,post;known,witnesses)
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
        elseif !isnothing(current) && !isnothing(current.condition.frontier) && rule.action_id != trial.action["id"]
            current = fit_joint_condition(rule,knowledge.trials,limits;knowledge,frontier=current.condition.frontier)
        elseif isnothing(current) || rule.action_id == trial.action["id"]
            current = update_joint_condition(current,rule,trial,knowledge.trials,limits;knowledge)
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

function effect_key_values(model)
    if !isnothing(model.output_relation)
        return model.family==:pigment ? [first(model.values)] : Int[]
    end
    return model.family in (:selection,:count,:measurement) ? Int[] : model.values
end

function candidate_evaluation(active, before, groups, enclosure, action, history; transients=nothing,meters=(),components=nothing,
                              observed_click=nothing,trained_click=nothing,role_index=nothing,relative_transfer=false,source=nothing,rule=active.rule)
    binding_guard = isempty(active.condition.atoms) || !active.condition.feasible ? nothing :
        parts -> effect_condition_truth(active.condition.atoms,parts,before,history;transients,source,components,default=default_effect_port(rule.effects))
    role_condition = role_boundary_condition(active.condition)
    if source isa GuardQueryFrame
        source.frame === before || error("Open prediction belongs to another before frame")
    end
    before_ref=source isa GuardQueryFrame ? source.event : source
    result = evaluate_joint_rule(rule,before,groups,enclosure,action;
        meters,observed_click,trained_click,role_index,relative_transfer,binding_guard,role_condition,history,before_ref)
    assessable_binding(result) || return result
    scope = measured_scope(result.fragments)
    if !isnothing(scope) && scope ∉ active.meter_scopes
        return (truth=unknown_truth,fragments=result.fragments,reason="measurement_interaction_unproved")
    end
    active.condition.feasible ||
        return (truth=unknown_truth,fragments=result.fragments,reason="unresolved_condition")
    truth = effect_condition_truth(active.condition.atoms,result.fragments,before,history;transients,source,components)
    truth == proven && return result
    return (truth, fragments=result.fragments, reason=
        truth == disproven ? "learned_condition_false" : "learned_condition_unknown")
end

function effect_qualification_withdrawal(feedback,definition,qualification)
    previous=get(feedback,(definition,qualification),nothing)
    return !isnothing(previous) && previous.status==:refuted ? previous.event : nothing
end

function append_effect_port_queries!(queries,retired,feedback,p,reads,guard_bytes,predicate,truth,
                                    relation_reads,scope)
    (;version,digest,context,before_ref,action,qualification_prefix) = scope
    definition_prefix = query_hash_prefix(p.definition_head,guard_bytes,",")
    for outcome in p.alternatives
        expression_prefix = copy(definition_prefix)
        SHA.update!(expression_prefix,outcome.encoding)
        all_reads = isnothing(outcome.reads) || all(ref->ref in reads,outcome.reads) ?
            reads : union(reads,outcome.reads)
        combined = !p.scoped ? unknown_truth : disproven in (truth,outcome.applicability) ? disproven :
            unknown_truth in (truth,outcome.applicability) ? unknown_truth : proven
        guard = string(combined)
        for semantics in (:sufficient,:total)
            definition = complete_query_hash(expression_prefix,semantics==:total ? ",\"total\"]" : ",\"sufficient\"]")
            qualification = complete_query_hash(qualification_prefix,definition,p.qualification_tail)
            cause=effect_qualification_withdrawal(feedback,definition,qualification)
            revoked=!isnothing(cause)
            revoked && isnothing(retired) && continue
            holds = isnothing(outcome.value) ? nothing : combined==proven ? true :
                combined==disproven && semantics==:total ? false : nothing
            query_ref = frozen_query_ref(p.frozen_scope,definition)
            query = (;definition,definition_version=version,semantic_digest=digest,qualification,query_ref,before_ref,
                action,p.operand,window=:final,phase=-1,predicate,semantics,p.channel,context,guard,holds,
                value=outcome.value,reads=all_reads,port=p.slot,source_slice=p.slice,binding=p.witness,p.numeric_scope,
                expression=outcome.expression,relation_reads,definition_reads=outcome.definitions)
            isnothing(p.open_owner) || (query=merge(query,(;p.open_owner)))
            if revoked
                push!(retired,(;query,cause))
            else
                push!(queries,query)
            end
        end
    end
end

# Each declaration owns one effect query. A sufficient rule with a false guard
# abstains, while a total rule with the same guard predicts absence of this effect.
function frozen_effect_queries(active,selected,frame,history,context,feedback;source,transients,components=nothing,
                               origin=nothing,source_frame=nothing,slice_cache=nothing,action=nothing,
                               retired=nothing,state_history=nothing,version=active_id(active),digest=mechanism_digest(active))
    parts, rule = selected.fragments, active.rule
    active.condition.feasible && length(parts)==length(rule.effects) || return NamedTuple[]
    partial = selected.reason=="incomplete_effect_binding"
    partial || (!any(isnothing,parts) && selected.reason in ("published_joint_effects","learned_condition_false",
        "learned_condition_unknown","competing_measurement_successors","measurement_interaction_unproved")) || return NamedTuple[]
    default = default_effect_port(rule.effects)
    local_slices() = [independent_effect_slice(rule,slot,origin,source_frame) for slot in eachindex(parts)]
    need_slices = partial || length(parts)>1
    slices = if need_slices
        if all(isnothing,parts)
            fill(nothing,length(parts))
        else
            isnothing(slice_cache) ? local_slices() : get!(local_slices,slice_cache,rule.id)
        end
    end
    witnesses = need_slices ? [partial_effect_witness(part,model,frame,slice) for (part,model,slice) in zip(parts,rule.effects,slices)] : nothing
    channels = [isnothing(p) ? nothing : scope_key(p) for p in parts]
    operands = [isnothing(p) ? nothing : program_input(p) for p in parts]
    before_ref = source isa GuardQueryFrame ? source.event : source isa AbstractString ? source : nothing
    queries = NamedTuple[]
    history_cell = history_read_binding(state_history)
    scope=(;version,digest,context,before_ref,action,
        qualification_prefix=query_hash_prefix("[",canonical_bytes(digest),",\""))
    qual_scope=string("\",",canonical_bytes(context),",",canonical_bytes(history_cell),",")
    ports=map(eachindex(parts)) do slot
        part=parts[slot]
        channel=isnothing(part) ? string("unbound:",rule.id,":",slot) : channels[slot]
        slice=need_slices ? slices[slot] : nothing
        witness=need_slices ? witnesses[slot] : nothing
        scoped=!partial || (!isnothing(slice) && !isnothing(witness) && count(==(channel),channels)==1)
        images=isnothing(part) ? nothing : get(part,:images,nothing)
        expected=isnothing(part) ? nothing : part.expected
        expression=isnothing(part) ? nothing : get(part,:expression,nothing)
        options=isnothing(images) ? [(;expression,value=expected)] : images
        alternatives=map(options) do outcome
            (;expression=outcome.expression,value=outcome.value,encoding=JSON.json(Vector{UInt8},outcome.expression),
                applicability=get(outcome,:applicable,proven),reads=get(outcome,:reads,nothing),
                definitions=union(rule.references,get(outcome,:definitions,())))
        end
        operand=operands[slot]
        return (;slot,channel,slice,witness,scoped,operand,alternatives,
            open_owner=isnothing(rule.effects[slot].output_relation) ? nothing : rule.id,
            numeric_scope=isnothing(images) ? nothing : semantic_hash([version,slot,channel]),
            reads=isnothing(part) ? String[] : get(part,:reads,String[]),
            slice_reads=isnothing(slice) ? String[] : [slice.before;slice.reads],
            definition_head=string("[",JSON.json(rule.id),",",JSON.json(channel),","),
            qualification_tail=sha_input(string(qual_scope,canonical_bytes(operand),"]")),
            frozen_scope=frozen_port_scope(version,operand,before_ref,action,context,slot))
    end
    for terms in guard_alternatives(active.condition.atoms)
        witnesses_for_guard=guard_witnesses(active.condition,terms)
        reads_by_port=[unique([rule.training_event;witnesses_for_guard;active.condition.excluded;p.reads;p.slice_reads])
            for p in ports]
        for branch in effect_guard_predictions(terms,parts,frame,history;source,transients,parts=components,default)
            guard_bytes=JSON.json(Vector{UInt8},branch.guard)
            predicate=content_hash(guard_bytes)
            relation_reads=get(branch,:relations,())
            for p in ports
                append_effect_port_queries!(queries,retired,feedback,p,reads_by_port[p.slot],guard_bytes,predicate,
                    branch.truth,relation_reads,scope)
            end
        end
    end
    return queries
end

function freeze_effect_values!(values,forecasts)
    for group in forecasts
        for port in unique(q.port for q in group.claims if !isnothing(q.numeric_scope))
            q=first(q for q in group.claims if q.port==port)
            m,part=group.choice.model.effects[port],group.choice.fragments[port]
            values["numeric-scope-"*q.numeric_scope]=numeric_read_contract(m,part)
        end
        for q in group.claims
            record=(;q.holds,q.value,q.channel,q.guard,q.semantics,q.context,
                q.definition_version,q.semantic_digest,q.qualification,q.port,q.before_ref,q.window,q.phase,
                q.numeric_scope,q.expression,q.definition_reads,relation_reads=get(q,:relation_reads,()))
            values["claim-"*q.query_ref]=hasproperty(q,:open_owner) ? merge(record,(;q.open_owner)) : record
        end
    end
    return values
end

"""Record only the necessary ports actually read by the winning controller."""
function surviving_control_proofs(expected,claims,retired,source,sequences)
    proofs = Dict{String,NamedTuple}()
    matches(q) = q.holds===true && haskey(expected,q.channel) && isequal(q.value,expected[q.channel])
    for q in claims
        matches(q) && get!(proofs,q.channel,q)
    end
    rejected = filter(r->matches(r.query),retired)
    (isempty(rejected) || isnothing(sequences) || isnothing(source)) && return proofs
    cutoff=get(sequences,source,0)+1
    all(q->all(ref->get(sequences,ref,cutoff)<cutoff,q.reads),Iterators.flatten((values(proofs),(r.query for r in rejected)))) ||
        return Dict{String,NamedTuple}()
    scope=RelationScope("control",source,"required_effects","bound_action","before")
    evaluation=RelationEvaluation(scope,sequences,cutoff)
    ports=Dict(channel=>String[] for channel in keys(expected))
    choices=Dict{String,NamedTuple}()
    function witness(q)
        id=relation_witness!(evaluation,"control_claim",();detail=(q.definition,q.qualification),events=q.reads)
        push!(ports[q.channel],id)
        return id
    end
    for q in claims
        if matches(q) && all(ref->get(sequences,ref,cutoff)<cutoff,q.reads)
            choices[witness(q)]=q
        end
    end
    removals=[(witness(r.query),r.cause) for r in rejected]
    any(isempty,values(ports)) && return Dict{String,NamedTuple}()
    joined=[relation_witness!(evaluation,"or",nodes;detail=channel) for (channel,nodes) in ports]
    root=relation_witness!(evaluation,"and",joined;detail=sort!(collect(keys(ports))))
    for (id,cause) in removals
        withdraw_relation_premises!(evaluation,[id];cause)
    end
    memo=Dict{String,NamedTuple}()
    relation_support(evaluation,root;memo).valid || return Dict{String,NamedTuple}()
    empty!(proofs)
    for (channel,nodes) in ports
        alternative=findfirst(id->haskey(choices,id) && relation_support(evaluation,id;memo).valid,nodes)
        isnothing(alternative) || (proofs[channel]=choices[nodes[alternative]])
    end
    return proofs
end

function required_effect_queries(choice,ports,action;before_ref=nothing)
    hasproperty(choice,:proofs) || return NamedTuple[]
    queries=NamedTuple[]
    for i in ports
        part=choice.fragments[i]
        isnothing(part) && return NamedTuple[]
        q=get(choice.proofs,scope_key(part),nothing)
        isnothing(q) && return NamedTuple[]
        q.port==i && q.action==action && (isnothing(before_ref) || q.before_ref==before_ref) ||
            error("A required effect port belongs to a different public dispatch")
        push!(queries,q)
    end
    return queries
end

function adopted_control_proofs(selected,item,before_ref,goal_note,relation_task)
    selected.control && selected.action == item.action || return NamedTuple[]
    result = NamedTuple[]
    operation = isnothing(goal_note) ? nothing : get(goal_note,"operation",nothing)
    if selected.source == :public_goal && endpoint_preparation_note(goal_note)
        needed = Dict((t.key,t.version,t.signature)=>Set(t.required_ports) for t in goal_note["endpoint_queries"])
        !isempty(needed) && !any(isempty,values(needed)) || error("A ready endpoint goal has no required output proof")
        for t in get(something(relation_task,(;)),:transitions,())
            required=get(needed,(t.key,t.version,t.signature),nothing)
            isnothing(required) && continue
            found=Set{Tuple}()
            for q in get(t,:query_refs,())
                q.window==:final && q.operand in required || continue
                q.before_ref==before_ref && q.domain_ref==t.domain_ref && endpoint_port_qualified(t,q) ||
                    error("A required endpoint proof belongs to a different control domain")
                push!(found,q.operand)
                proof=(;kind=:endpoint,q.query_ref,q.definition_version,q.semantic_digest,
                    q.operand,q.before_ref,q.context,q.phase,q.window,q.domain_ref,action=item.action,
                    consumer=selected.source,question=selected.question)
                hasproperty(q,:variable) && (proof=merge(proof,(;q.variable,q.predicted_value)))
                hasproperty(q,:slot) && (proof=merge(proof,(;q.slot)))
                push!(result,proof)
            end
            found==required || error("A selected endpoint goal lost a necessary query")
            delete!(needed,(t.key,t.version,t.signature))
        end
        isempty(needed) || error("A selected endpoint goal has an incomplete dispatch ticket")
        return result
    end
    selected.source in (:base,:program,:public_goal) || return result
    if selected.source == :base
        selected.reason in ("published_joint_effects","establishes_observed_condition","revalidated_policy_step") ||
            return result
    elseif selected.source == :public_goal
        operation == "regress_public_goal" || return result
    end
    choice = selected.source == :program ? program_choice(item) : item.chosen
    isnothing(choice) && return result
    ports = selected.source == :program ? get(item,:program_ports,eachindex(choice.fragments)) : eachindex(choice.fragments)
    for q in required_effect_queries(choice,ports,item.action;before_ref)
        push!(result,(;kind=:effect,q.query_ref,q.definition,q.qualification,q.definition_version,q.semantic_digest,q.channel,
            q.port,q.operand,q.before_ref,q.context,q.phase,q.window,q.action,
            consumer=selected.source,question=selected.question))
    end
    return result
end

query_value_uses_hash_equality(value) = value isa Union{Integer,AbstractString,Nothing} ||
    value isa Union{AbstractVector,Tuple,NamedTuple} && all(query_value_uses_hash_equality,value)

query_identity(q) = (get(q,:definition,q),get(q,:context,nothing))

query_disagreement(queries) = query_disagreement(queries,query_identity,Any)

function query_disagreement(queries,identify,::Type{Key}) where Key
    domains=Dict{String,Dict{Key,Union{Nothing,Tuple{Any,Any}}}}()
    for q in queries
        statements=get!(Dict{Key,Union{Nothing,Tuple{Any,Any}}},domains,q.channel)
        identity=identify(q)
        answer=(q.holds,q.value)
        prior=get!(statements,identity,answer)
        !isnothing(prior) && prior!=answer && (statements[identity]=nothing)
    end
    best=0
    for statements in values(domains)
        counts=Dict{Any,Tuple{Int,Int}}()
        positives=0
        for answer in values(statements)
            (isnothing(answer) || isnothing(first(answer))) && continue
            holds,value=answer
            yes,no=get(counts,value,(0,0))
            counts[value]=(yes+holds,no+!holds)
            positives+=holds
        end
        isempty(counts) && continue
        # With an unseen outcome all positive claims fail. Matching this
        # outcome removes its positive failures and adds its negative ones.
        # Keep the old equality semantics even for values such as signed zero.
        worst=if all(query_value_uses_hash_equality,keys(counts))
            y,n=get(counts,nothing,(0,0))
            positives+min(n-y,minimum(negative-positive for (positive,negative) in values(counts)))
        else
            outcomes=Iterators.flatten(((nothing,),keys(counts)))
            minimum(sum(v==value ? no : yes for (value,(yes,no)) in counts) for v in outcomes)
        end
        best=max(best,worst)
    end
    return best
end

independent_effect_port(q) = get(q,:independent_port,
    !isnothing(get(q,:source_slice,nothing)) && !isnothing(get(q,:binding,nothing)))

function settle_effect_queries!(knowledge,forecasts,after,effects,groups;learn=true,boundary=nothing)
    checks = NamedTuple[]
    for group in forecasts
        isempty(group.claims) && continue
        measured=measure_joint(group.choice,after;effects,groups,boundary)
        # Within one jointly bound explanation, an unknown sibling cannot
        # transfer model credit. Its readable raw observations still survive.
        joint = any(==("refuted"),values(measured.assessments)) ? :refuted :
            any(==("unknown"),values(measured.assessments)) ? :unresolved : :established
        incomplete=any(==("unknown"),values(measured.assessments))
        for q in group.claims
            actual = get(measured.actual,q.channel,nothing)
            reason = get(measured.reasons,q.channel,:unbound_role)
            window,phase=get(q,:window,:final),get(q,:phase,-1)
            # Local mechanism declarations currently target the last public
            # response frame. Indexed endpoint measurements use their own reader.
            if window!=:final
                actual=nothing;reason=:unavailable_effect_phase
            end
            observable=!isnothing(actual)
            effect=observable && !isnothing(q.value) ? actual==q.value : nothing
            applicability=q.guard=="proven" ? :applicable : q.guard=="disproven" ? :inapplicable : :unknown
            independent=length(group.choice.model.effects)==1 || independent_effect_port(q)
            status = isnothing(q.holds) ? (applicability==:inapplicable && q.semantics==:sufficient ? :inapplicable : :unknown) :
                isnothing(effect) || incomplete && !independent ? :unknown : effect==q.holds ? :supported : :refuted
            row=(;q.definition,q.channel,q.context,qualification=get(q,:qualification,q.context),query_ref=get(q,:query_ref,nothing),
                definition_version=get(q,:definition_version,q.definition),semantic_digest=get(q,:semantic_digest,q.definition),
                actual,raw_value=actual,raw_effect=effect,observable,observation_reason=reason,
                applicability,agreement=status,status,independent,joint_status=joint,phase,window,event=effects.event_id)
            if get(q,:open_owner,nothing)!==nothing || hasproperty(q,:port) && hasproperty(group.choice.model,:effects) &&
                    hasproperty(group.choice.model.effects[q.port],:output_relation) && !isnothing(group.choice.model.effects[q.port].output_relation)
                row=merge(row,(prior_evidence=get(knowledge.query_feedback,(row.definition,row.qualification),nothing),))
            end
            push!(checks,row)
            if learn && status in (:supported,:refuted)
                knowledge.query_feedback[(q.definition,get(q,:qualification,q.context))] = (;status,event=effects.event_id)
            end
        end
    end
    return checks
end

function public_action_candidates(observation, max_action_coordinates;object_probes=false,regions=nothing)
    frame = last(observation.frames)
    groups = isnothing(regions) ? public_components(frame) :
        sort(last(regions.frames).groups; by=shape->(length(shape),anchor(shape)))
    enclosure = enclosure_pairs(groups)
    actions = Dict{String,Int}[]
    click_count = 0
    for id in observation.available_actions
        if id != 6
            push!(actions,Dict("id"=>id))
            continue
        end
        hinted = [position_offsets(item.target) for item in enclosure]
        visually_bound = sort(groups; by=s->(any(item->item.target == s,enclosure),
            position_offsets(s) ∉ hinted,length(s),anchor(s)))
        coordinates = unique(object_probes ? component_probe(shape) : (first(shape)[1],first(shape)[2])
            for shape in visually_bound)
        isempty(coordinates) && (coordinates = Pixel[(0,0)])
        for (x,y) in Iterators.take(coordinates,max_action_coordinates)
            push!(actions,Dict("id"=>6,"x"=>x,"y"=>y))
            click_count += 1
        end
    end
    return (; frame,groups,enclosure,actions,click_count)
end

action_key(a) = (a["id"],get(a,"x",-1),get(a,"y",-1))

function enabled_condition(knowledge, item, current, history; meters=())
    selected = filter(part -> part.family == :pigment, item.fragments)
    isempty(selected) && return nothing
    result = copy(current.frame)
    for part in selected, (x,y,_) in part.basis
        result[y+1,x+1] = UInt8(part.expected)
    end
    groups = public_components(result)
    enclosures = enclosure_pairs(groups)
    for other in knowledge.active
        isempty(other.condition.atoms) && continue
        for action in current.actions
            other.rule.action_id == action["id"] || continue
            original = candidate_evaluation(other,current.frame,current.groups,current.enclosure,action,history;meters)
            original.reason == "learned_condition_false" || continue
            hypothetical = candidate_evaluation(other,result,groups,enclosures,action,[history;item.model.rule.action_id];meters)
            hypothetical.truth == proven || continue
            target = plan_channels(hypothetical.fragments)
            isnothing(target) || return (; action, model=other, expected=target)
        end
    end
    return nothing
end

function resource_binding(rule, fragments)
    movers = [item for item in fragments if !isnothing(item) && item.family == :translation]
    isempty(movers) && return nothing
    [item.value for item in movers] == rule.anchors || return nothing
    return Tuple(sort!(scope_key.(movers)))
end

"""Queries for which the live alternatives prevent a definite control prediction."""
function disputed_control_channels(supports,forecasts)
    values = Dict{String,Any}()
    disputed = Set{String}()
    for choice in supports, (channel,value) in choice.expected
        known = get!(values,channel,value)
        isequal(known,value) || push!(disputed,channel)
    end
    for group in forecasts, claim in group.claims
        haskey(values,claim.channel) || continue
        if isnothing(claim.holds)
            # A sufficient condition can abstain. An unresolved total
            # prediction still supplies a competing successor on this query.
            claim.semantics == :total && push!(disputed,claim.channel)
        elseif isnothing(claim.value) || isequal(values[claim.channel],claim.value) != claim.holds
            push!(disputed,claim.channel)
        end
    end
    return disputed
end

function ranked_public_actions(knowledge, observation, history, attempts, max_action_coordinates;
        composing=false, required_action=nothing,sequence_by_event=nothing, programs_pending=false, program_cursor=nothing,meters=(),
        program_continuations=(),include_program_starts=isnothing(program_cursor),
        object_probes=false, regions=nothing,competition=nothing,guard_source=nothing,state_history=nothing)
    qualified_state_history=qualified_history_read(state_history)
    values = public_action_candidates(observation,max_action_coordinates;object_probes,regions)
    transients = isnothing(regions) ? receipt_transient_colors(observation.frames) : regions.transients
    guard_components = isnothing(regions) ? nothing : last(regions.frames)
    if programs_pending
        for action in program_click_actions(knowledge,program_cursor,values.groups,observation.available_actions;
                continuations=program_continuations,include_starts=include_program_starts)
            action in values.actions || push!(values.actions,action)
        end
    end
    if !isnothing(required_action) && required_action ∉ values.actions
        required_action["id"] in observation.available_actions || error("Unavailable experiment action")
        push!(values.actions,required_action)
    end
    models_by_action = Dict{Int,Vector{ActiveMechanism}}()
    published = Set(relation_condition_key(model.rule) for model in knowledge.active)
    for model in Iterators.flatten((knowledge.active,
            (m for (key,m) in knowledge.observed_conditions if key ∉ published)))
        push!(get!(Vector{ActiveMechanism},models_by_action,model.rule.action_id),model)
    end
    scene = hasproperty(observation,:levels_completed) ? relation_context(observation) :
        content_hash(JSON.json([frame_key(values.frame),sort(observation.available_actions)]))
    history_key = history_read_binding(qualified_state_history)
    context = content_hash(JSON.json([scene,last(history,min(length(history),goal_history_width(knowledge))),history_key]))
    versions = Dict{String,String}()
    version(model) = get!(() -> active_id(model),versions,model.rule.id)
    digests = Dict{String,String}()
    digest(model) = get!(() -> mechanism_digest(model),digests,model.rule.id)
    click_roles = Dict{String,NamedTuple}()
    click_bindings = IdDict{Vector{ColorCell},NamedTuple}()
    role_index = EffectRoleIndex(competition)
    frame_regions = isnothing(regions) ? nothing : last(regions.frames)
    no_models = ActiveMechanism[]
    slice_cache = Dict{String,Any}()
    source_frames = Ref{Union{Nothing,Dict}}(nothing)
    function source_frame(rule,selected)
        (length(rule.effects)>1 || selected.reason=="incomplete_effect_binding") && any(!isnothing,selected.fragments) || return nothing
        if isnothing(source_frames[])
            source_frames[]=Dict(t.sample.event_id=>t.sample.before for t in knowledge.trials)
        end
        return get(source_frames[],rule.training_event,nothing)
    end
    function evaluate_action(action)
        action["id"] in observation.available_actions || error("Unavailable public action")
        supports = []
        forecasts = NamedTuple[]
        meter_predictions = NamedTuple[]
        reasons = String[]
        blocked_parents = Set{String}()
        blocked_resources = Set{Tuple}()
        rejected = false
        relation_reads = []
        first_comparison = length(role_index.comparisons)+1
        models = get(models_by_action,action["id"],no_models)
        observed_click = action["id"] == 6 && any(model->!isnothing(model.rule.click),models) ?
            role_at_click(values.groups,(action["x"],action["y"]),frame_regions,click_bindings) : nothing
        for model in models
            scope = model.rule.click
            trained_click = isnothing(scope) ? nothing : get!(
                () -> click_role_signature(click_support_signature(scope.support),scope.point),click_roles,model.rule.id)
            selected = candidate_evaluation(model,values.frame,values.groups,values.enclosure,action,history;
                transients,meters,observed_click,trained_click,role_index,
                source=guard_source,components=guard_components)
            selected.truth == disproven || append!(meter_predictions,measurement_trials(model.rule,selected.fragments;freeze_read=true))
            retired = NamedTuple[]
            claims = frozen_effect_queries(model,selected,values.frame,history,context,knowledge.query_feedback;
                source=guard_source,transients,components=guard_components,
                origin=get(knowledge.observations,model.rule.training_event,nothing),
                source_frame=source_frame(model.rule,selected),slice_cache,action,retired,state_history=qualified_state_history,
                version=version(model),digest=digest(model))
            if !isnothing(qualified_state_history)
                with_history(q) = merge(q,(;reads=union(q.reads,qualified_state_history.reads)))
                claims = with_history.(claims)
                retired = [merge(r,(;query=with_history(r.query))) for r in retired]
            end
            isempty(claims) || push!(forecasts,(choice=(model=model.rule,fragments=selected.fragments),claims,qualification=selected.reason))
            for term in model.condition.atoms, atom in guard_leaves(term)
                inner_predicate(atom) isa RelationPredicate || continue
                selected.reason in ("published_joint_effects","learned_condition_false","learned_condition_unknown") || continue
                push!(relation_reads,merge(predicate_record(atom),Dict("truth"=>string(selected.truth),
                    "model"=>version(model))))
            end
            push!(reasons,selected.reason)
            rejected |= selected.truth == disproven
            selected.reason == "resource_precondition" && push!(blocked_parents,model.rule.id)
            if composing && any(effect->effect.family in (:count,:measurement) && only(effect.values) < 0,model.rule.effects) &&
                selected.reason in ("resource_precondition","incomplete_effect_binding","measurement_interaction_unproved")
                binding = resource_binding(model.rule,selected.fragments)
                isnothing(binding) || push!(blocked_resources,binding)
            end
            selected.truth == proven && relation_condition_key(model.rule) in published || continue
            expected = plan_channels(selected.fragments)
            isnothing(expected) && continue
            # A refuted declaration is excluded from the frozen set above.
            # Each positive effect used for control needs a surviving declaration.
            prefix = guard_source isa GuardQueryFrame ? guard_source.event : guard_source
            proofs = surviving_control_proofs(expected,claims,retired,prefix,sequence_by_event)
            issubset(keys(expected),keys(proofs)) || continue
            open_outputs_confirmed(model.rule,selected.fragments,proofs,knowledge.query_feedback) || continue
            push!(supports,(;model,selected.fragments,expected,proofs))
        end
        filter!(choice -> isnothing(choice.model.rule.parent) || choice.model.rule.parent ∉ blocked_parents,supports)
        if !isempty(blocked_resources)
            filter!(supports) do choice
                movers = filter(item->item.family == :translation,choice.fragments)
                Tuple(sort!(scope_key.(movers))) ∉ blocked_resources
            end
            push!(reasons,"shared_resource_binding_unproved")
        end
        sort!(supports;by=choice->(-length(choice.expected),version(choice.model)))
        disputed = disputed_control_channels(supports,forecasts)
        eligible = isempty(disputed) ? supports : filter(s->isdisjoint(keys(s.expected),disputed),supports)
        agreed = !isempty(eligible) && (!composing || isempty(disputed))
        reason = isempty(supports) ? (isempty(reasons) ? "uncovered" : join(sort!(unique(reasons)),",")) :
            agreed ? "published_joint_effects" : "competing_predictions"
        chosen = agreed ? first(eligible) : nothing
        projection = nothing
        projection_contract = nothing
        projection_probe = nothing
        projection_conflicts = NamedTuple[]
        if composing && !isnothing(chosen)
            agreed = all(other->issubset(keys(other.expected),keys(chosen.expected)),supports)
            if agreed
                evaluated = compatible_frame_projection(supports,chosen.expected,values.frame;
                    memory=knowledge.projections,history,action,public_input=observation,forecasts)
                projection_probe = evaluated.probe
                projection_conflicts = get(evaluated,:conflicts,NamedTuple[])
                if evaluated.conflict
                    agreed = false
                    reason = "competing_frame_projections"
                elseif isnothing(evaluated.choice)
                    agreed = false
                    reason = isnothing(projection_probe) ? "unproved_frame_projection" : last(projection_probe).status
                else
                    chosen,projection = evaluated.choice,evaluated.frame
                    projection_contract = evaluated.contract
                end
            else
                reason = "uncombined_effect_scopes"
            end
            agreed || (chosen = nothing)
        end
        follow = nothing
        priority = agreed ? 1 : rejected ? 4 : 3
        trial_count = get(attempts,action_key(action),0)
        experiment = nothing
        if isnothing(chosen) && length(supports) > 1
            split = distinguish_predictions([choice.expected for choice in supports])
            if split.separated > 0
                experiment = Dict("mechanism_versions"=>[version(choice.model) for choice in supports],
                    "witnesses"=>split.witnesses,"complete"=>split.complete,"work"=>split.work)
                trial_count == 0 && (priority = 2)
                reason = "discriminates_competing_predictions"
            end
        end
        if !isnothing(chosen) && !composing
            follow = enabled_condition(knowledge,chosen,values,history;meters)
            if !isnothing(follow)
                priority = 0
                reason = "establishes_observed_condition"
            elseif any(part->part.family == :selection,chosen.fragments) && 6 ∉ history
                priority = 0
                reason = "tests_changed_role_selection"
            end
        elseif isnothing(chosen) && action["id"] == 6 && last(history) == 6
            priority += 1
        end
        # All declarations in this ranking share the fixed public context.
        separation = query_disagreement(Iterators.flatten(group.claims for group in forecasts),q->q.definition,String)
        return (;action,chosen,reason,rejected,follow,experiment,forecasts,meter_predictions,state_history=qualified_state_history,
            separation,unvisited=trial_count==0,projection,projection_contract,
            projection_probe,projection_conflicts,relation_reads,role_comparisons=role_index.comparisons[first_comparison:end],
            rank=(priority,trial_count))
    end
    judged = [evaluate_action(action) for action in values.actions]
    sort!(judged;by=row->row.rank,alg=Base.Sort.MergeSort)
    return (;ranked=judged,values.click_count,values.groups,evaluate_action,
        public_observation=observation,public_history=history,state_history)
end

function coverage_record(decision, item, effects, assessment;checks=(),service=nothing,confirmation=nothing,
                         public_input=nothing,context_coverage=nothing,history=(),frames=nothing,program=nothing,relation_task=nothing,relation_result=nothing)
    scope = if isnothing(item.chosen)
        "unresolved"
    elseif !item.chosen.model.condition.complete
        "bounded_prediction_with_incomplete_conditions"
    else
        "predicted_queries_only"
    end
    obligations = copy(effects.alternatives)
    isempty(effects.residual) || push!(obligations,"unexplained_pixel_changes")
    isempty(effects.public_delta) || push!(obligations,"public_state_or_trace_needs_effect_model")
    isempty(assessment.assessments) && push!(obligations,"insufficient_public_support_for_prediction")
    if !isnothing(item.chosen) && !isnothing(item.chosen.model.rule.parent)
        push!(obligations,"unbound_joint_channels")
    end
    if 6 in (candidate.action["id"] for candidate in decision.ranked)
        push!(obligations,"unprobed_click_coordinates")
    end
    verdicts = Dict(get(c,:query_ref,nothing)=>c.status for c in checks)
    units = NamedTuple[]
    for f in get(item,:forecasts,())
        bindings = [isnothing(part) ? nothing : program_input(part) for part in f.choice.fragments]
        for q in f.claims
            push!(units,(;q.definition,q.query_ref,q.definition_version,q.channel,q.context,guard=q.predicate,q.semantics,
                role=bindings[q.port],pre_action_references=q.reads,expected=q.value,asserted=q.holds,
                verdict=get(verdicts,q.query_ref,:unknown)))
        end
    end
    transitions = NamedTuple[]
    feedback = isnothing(relation_result) ? nothing : relation_result.feedback
    contrasts = isnothing(feedback) ? () : get(feedback,:transition_checks,())
    checks_by_version = Dict((row.key,row.version)=>row for row in contrasts)
    if !isnothing(relation_task)
        for prediction in get(relation_task,:transitions,())
            result = get(checks_by_version,(prediction.key,prediction.version),nothing)
            push!(transitions,(;definition=prediction.key,prediction.version,prediction.scope,
                prediction.expected,prediction.reads,verdict=isnothing(result) ? :unknown : get(result,:query_status,result.status),
                phase=isnothing(result) ? nothing : get(result,:phase,nothing),actual=isnothing(result) ? nothing : result.actual))
        end
    end
    scoped = if !isnothing(context_coverage)
        key = action_key(item.action)
        fresh = all(r->r.key!=key,context_coverage.previous)
        (;context_coverage...,confirmed_key=key,event=effects.event_id,new_binding=fresh,remaining=context_coverage.unvisited-fresh)
    end
    domain = isnothing(public_input) ? nothing : (;scene=relation_context(public_input),context_coverage=scoped,
        level=public_input.levels_completed,available=sort(public_input.available_actions),
        parameter_count=sum(id->id==6 ? 4096 : 1,public_input.available_actions;init=0))
    return Dict("qualification"=>scope,"candidate_status"=>item.reason,
        "checked_queries"=>sort!(collect(keys(assessment.assessments))),"queries"=>units,
        "transition_queries"=>transitions,"relation_contracts"=>isnothing(relation_task) ? () : relation_task.contracts,
        "relation_checks"=>isnothing(feedback) ? () : get(feedback,:tests,()),
        "intervention"=>effects.event_id,"before"=>effects.before_id,"action"=>item.action,"domain"=>domain,
        "pre_action_history"=>history,"learned_history"=>get(item,:state_history,nothing),"ordered_frames"=>frames,"role_alternatives"=>effects.alternatives,
        "unexplained_pixels"=>length(effects.residual),"unresolved_measurements"=>effects.uncertain_meters,
        "confirmation_group"=>isnothing(confirmation) ? nothing : confirmation.origin,
        "decision_source"=>isnothing(service) ? nothing : service.choice.source,
        "served_questions"=>isnothing(service) ? () : service.served,
        "program_use"=>isnothing(program) ? nothing : get(program,"execution",get(program,"status",nothing)),
        "obligations"=>unique!(obligations))
end

function recovery_reads(rec, model)
    own_sources = [model.rule.training_event; guard_support_reads(model.condition); model.counterexamples]
    for p in model.condition.atoms, atom in guard_leaves(p)
        atom isa RoleBoundary && append!(own_sources,atom.reads)
    end
    count = maximum((atom isa HistorySuffix ? length(atom.actions) : atom isa RecentAction ? 1 : 0
        for p in model.condition.atoms for atom in guard_leaves(p));init=0)
    recent = min(count,length(rec.confirmed_refs))
    tail = @view rec.confirmed_refs[end-recent+1:end]
    return sort!(unique([rec.before_ref; own_sources; tail]))
end

relation_condition_key(rule) = semantic_hash([mechanism_key(rule;composing=true),
    isnothing(rule.click) ? nothing : rule.click.offsets])

function add_condition_support!(knowledge,key,model,ref)
    guard = model.condition
    local_support = Dict{String,Vector{String}}()
    for (branch,events) in guard.local_support
        others = filter(!=(ref),events)
        isempty(others) || (local_support[branch] = others)
    end
    condition = GuardSearch(guard.atoms,union(guard.support,[ref]),guard.excluded,filter(!=(ref),guard.unresolved),
        guard.complete,guard.feasible,guard.visited,guard.frontier,local_support)
    rule = refine_measurement_scope(model.rule,knowledge.trials)
    knowledge.observed_conditions[key] = ActiveMechanism(rule,condition,model.counterexamples,
        model.unknown,model.meter_scopes)
end

function revise_observed_conditions!(knowledge,agenda,proposal,observed,limits)
    revisions = NamedTuple[]
    tests = isnothing(proposal) ? () : proposal.tests
    checked = isnothing(observed.feedback) ? () : observed.feedback.tests
    trial = last(knowledge.trials)
    if !isnothing(observed.producer)
        for domain in get(observed.producer,:domains,())
            source=agenda.producers[domain.key].rule
            key=relation_condition_key(source)
            haskey(knowledge.observed_conditions,key) && continue
            fitted=fit_joint_condition(source,knowledge.trials,limits;knowledge)
            knowledge.observed_conditions[key]=fitted
        end
    end
    # Directly observed ambiguous transitions can teach which role responded
    # even when no earlier proposal was bindable.
    if !isnothing(observed.producer)
        source = agenda.producers[observed.producer.key].rule
        key = relation_condition_key(source)
        direct = role_contrasts(source,trial)
        if !haskey(knowledge.observed_conditions,key) && !(any(r->r.verdict,direct) && any(r->!r.verdict,direct))
            learned = fit_joint_condition(source,knowledge.trials,limits;knowledge)
            if (learned.condition.feasible && (!isempty(learned.condition.support) || !isempty(learned.condition.local_support))) || !isnothing(learned.condition.frontier)
                knowledge.observed_conditions[key] = learned
                push!(revisions,(;producer=observed.producer.key,event=observed.event,previous=nothing,
                    version=active_id(learned),support=learned.condition.support,branch_support=guard_branch_reads(learned.condition),excluded=learned.condition.excluded,
                    atoms=predicate_record.(learned.condition.atoms),status=:proposed))
            end
        elseif !haskey(knowledge.observed_conditions,key) && any(r->r.verdict,direct) &&
                any(r->!r.verdict,direct)
            learned = fit_joint_condition(source,knowledge.trials,limits;knowledge)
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
            earlier=fit_joint_condition(earlier.rule,knowledge.trials,limits;knowledge,frontier=earlier.condition.frontier)
            knowledge.observed_conditions[key]=earlier
        elseif !isnothing(earlier.condition.frontier)
            earlier = fit_joint_condition(earlier.rule,knowledge.trials,limits;knowledge,frontier=earlier.condition.frontier)
            knowledge.observed_conditions[key] = earlier
        end
        atom = role_boundary_condition(earlier.condition)
        isnothing(atom) && continue
        rows = role_contrasts(earlier.rule,trial)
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
        updated = fit_joint_condition(earlier.rule,knowledge.trials,limits;knowledge)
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
            fitted = fit_joint_condition(test.rule,knowledge.trials,limits;knowledge)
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
            add_condition_support!(knowledge,key,previous,ref)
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
        add_condition_support!(knowledge,key,previous,ref)
    else
        fitted = fit_joint_condition(rule,knowledge.trials,limits;knowledge)
        verified = fitted.condition.feasible && ref in guard_support_reads(fitted.condition)
        verified && (knowledge.observed_conditions[key] = fitted)
        push!(revisions,(;producer,event=ref,previous=active_id(previous),
            version=verified ? active_id(fitted) : active_id(previous),support=fitted.condition.support,branch_support=guard_branch_reads(fitted.condition),
            excluded=fitted.condition.excluded,atoms=predicate_record.(fitted.condition.atoms),
            status=verified ? :refined : :unresolved))
    end
    return revisions
end

function relation_condition_view(knowledge,rec,history,obs)
    models = Dict{String,Vector{ActiveMechanism}}()
    for model in knowledge.active
        push!(get!(Vector{ActiveMechanism},models,relation_condition_key(model.rule)),model)
    end
    for (key,model) in knowledge.observed_conditions
        haskey(models,key) || (models[key] = [model])
    end
    receipts = Dict{String,Vector{String}}()
    reads(model) = get!(() -> recovery_reads(rec,model),receipts,model.rule.id)
    components=isnothing(knowledge.receipt) || knowledge.receipt.event!=rec.before_ref ? nothing : last(knowledge.receipt.frames)
    return (;models,history,reads,source=rec.before_ref,components,
        transients=isnothing(knowledge.receipt) ?
        receipt_transient_colors(obs.frames) : knowledge.receipt.transients)
end

function predict_public(rec, item; plan_reads=String[],intervention_goal=nothing)
    choice = item.chosen
    if isnothing(choice)
        isnothing(intervention_goal) && return nothing
        return (before_ref=rec.before_ref,payload=Dict("model_version"=>intervention_goal.model,
            "binding"=>[Dict("slot"=>0,"ref"=>rec.before_ref * "-clicked-object")],
            "action"=>item.action,"guard_truth"=>true,"query_scope"=>["public_advancement"],
            "predicted_values"=>Dict{String,Any}("public_advancement"=>true),
            "event_reads"=>sort!(unique([rec.before_ref;plan_reads])),"enumeration_complete"=>false,
            "assumptions"=>[item.reason]))
    end
    measurements = String[ref for part in choice.fragments if part.family == :measurement
        for ref in (part.binding.face.source,part.binding.calibrated_at)]
    reads = sort!(unique([recovery_reads(rec,choice.model);plan_reads;measurements]))
    binding = [
        Dict("slot"=>i-1,"ref"=>rec.before_ref * "-query-" * key)
        for (i,key) in enumerate(sort!(collect(keys(choice.expected))))
    ]
    values = copy(choice.expected)
    if !isnothing(intervention_goal)
        values["public_advancement"] = true
        push!(binding,Dict("slot"=>length(binding),"ref"=>rec.before_ref * "-clicked-object"))
    end
    return (before_ref=rec.before_ref,payload=Dict("model_version"=>active_id(choice.model),
        "binding"=>binding,"action"=>item.action,"guard_truth"=>true,
        "query_scope"=>sort!(collect(keys(values))),"predicted_values"=>values,
        "event_reads"=>reads,"enumeration_complete"=>choice.model.condition.complete,
        "assumptions"=>[item.reason]))
end

function wait_worker(job, public_dir)
    path = joinpath(job,"worker-status.json")
    return open(joinpath(public_dir, "supervisor.lock"), "r") do lock
        while !isfile(path)
            ccall(:flock, Cint, (Cint, Cint), fd(lock), 6) == 0 &&
                error("Learning supervisor exited before reporting a worker result")
            systemerror("Unable to check supervisor liveness", Base.Libc.errno() != Base.Libc.EAGAIN)
            sleep(0.05)
        end
        read_json(path)
    end
end

function register_source_roles!(language,schema,output,port,before)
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
            ref="definition-role/"*schema.ref*"/"*semantic_hash([i,template])
            get!(language,ref) do
                reads=String[schema.sources...;output.before_id;output.event_id]
                for proof in get(schema,:residual_sources,())
                    proof["consumer_event"]==output.event_id && proof["port"]==i || continue
                    union!(reads,[proof["source_before"],proof["event"],proof["before_ref"]])
                end
                (;parent=schema.ref,port=i,template,observed_at=output.event_id,reads=sort!(unique!(reads)))
            end
        end
    end
end

function activate_constructed_schemas!(knowledge,corpus,pairs,limits)
    events=Dict(b.event["event_id"]=>(a,b) for (a,b) in pairs)
    compiled=Dict(x.output.event_id=>x for x in corpus.compiled)
    owners=Set(r.id for r in knowledge.rules)
    activated=String[]
    language_size=length(knowledge.role_language)
    has_parameter(t)=t isa Parameter || t isa Call && any(has_parameter,t.children)
    for schema in corpus.schemas
        body=schema.pattern
        scalar=body.name in ("count_shift","display_shift")
        joint=body.name=="pair"
        value_is_open=!scalar && !joint && body.name!="selection" && has_parameter(last(body.children))
        open_relation = if value_is_open && all(>(0),schema.ports)
            examples = map(zip(schema.sources,schema.ports)) do (event,port)
                pre,_=events[event]
                (;event,before_ref=pre.event["event_id"],before=last(pre.observation.frames),effect=compiled[event].output.effects[port])
            end
            compile_open_effect_relation(examples)
        end
        joint_plan=joint && all(iszero,schema.ports) ? compile_open_joint(schema,compiled,events) : nothing
        for (event,port) in zip(schema.sources,schema.ports)
            output=compiled[event].output
            pre,post=events[event]
            before=last(pre.observation.frames)
            after=last(post.observation.frames)
            register_source_roles!(knowledge.role_language,schema,output,port,before)
            value_is_open && isnothing(open_relation) && continue
            if port==0 && isnothing(joint_plan)
                all(e->e.family in (:count,:measurement),output.effects) || continue
            end
            parts=port==0 ? output.effects : [output.effects[port]]
            slice=PublicEffects(output.event_id,output.before_id,output.action,output.frame_before,output.frame_after,
                parts,output.residual,output.alternatives,output.public_delta,output.complete,output.candidate_roles,
                output.live_meters,output.uncertain_meters)
            model=observed_joint_model(slice,before,after;references=[schema.ref])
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
                active=fit_joint_condition(rule,knowledge.trials,limits;knowledge)
                push!(knowledge.rules,rule);push!(knowledge.active,active)
                push!(owners,id);push!(activated,id)
            end
        end
    end
    if length(knowledge.role_language)>language_size
        for table in (knowledge.active,knowledge.observed_conditions), index in keys(table)
            active=table[index]
            any(e->!isnothing(e.numeric) && length(e.numeric.role_language)<length(knowledge.role_language),
                active.rule.effects) || continue
            table[index]=fit_joint_condition(active.rule,knowledge.trials,limits;
                frontier=active.condition.frontier,knowledge)
        end
    end
    return activated
end

function prepare_effect_learning!(knowledge, config, store, pairs, repo_root; existing_job=nothing)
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
        activated=activate_constructed_schemas!(knowledge,corpus,pairs,mechanism_limits(config))
        knowledge.definition_depths=definition_depths(base.entries)
    end
    observation_path=joinpath(job,"observations.json")
    if isfile(observation_path)
        saved=read_json(observation_path)
        recorded=parse_json(JSON.json(public_effect_record.(corpus.observed)))
        recorded==saved["events"] || error("Resumed effects differ from the frozen public evidence")
    else
        open_relations=[(;rule=rule.id,port,relation=m.output_relation)
            for rule in knowledge.rules if rule.id in activated for (port,m) in enumerate(rule.effects)
            if !isnothing(m.output_relation)]
        atomic_json(observation_path,Dict("scope_complete"=>corpus.complete,
            "events"=>public_effect_record.(corpus.observed),"bindings"=>corpus.bindings,
            "dispositions"=>corpus.dispositions,"indexed_questions"=>corpus.indexed_questions,"construction_head"=>head.ref,"activated"=>activated,
            "open_relations"=>open_relations,"scope"=>motion_guard_limits(config)))
    end
    if isempty(corpus.programs)
        learning_assessment!(job,batch,"no_eligible_terms"; complete=true)
        return nothing
    end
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

function collect_effect_learning!(knowledge,config,store,prepared,status)
    (;job,batch,evidence,input,manifest,corpus,pairs) = prepared
    supervision = read_json(store_path(store,"supervision.json"))
    status["policy_sha256"] == manifest["config_file"]["sha256"] == supervision["policy_sha256"] ||
        error("Worker ran a different policy")
    if status["code"] ∉ (0,10) || !isdir(joinpath(job,"output"))
        learning_assessment!(job,batch,"worker_incomplete"; status)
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
        learning_assessment!(job,batch,"no_proved_definition_call"; complete, status,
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
        learning_assessment!(job,batch,"unresolved_effect_consumer";complete=false,status,termination_reason,fixed_point)
        return nothing
    end
    published=read_published_stitch(publication_dir;publication=digest)
    knowledge.definition_depths=definition_depths(current_learning_library(publication_dir).snapshot.entries)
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
    knowledge.active = [get(() -> fit_joint_condition(rule,knowledge.trials,limits;knowledge),current_models,rule.id)
        for rule in knowledge.rules]
    persist_relation_certificates!(store,knowledge.active;knowledge)
    learning_assessment!(job,batch,"published"; complete, status, termination_reason, fixed_point,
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

function save_learning_input(store,path,input)
    blob = write_cognitive_owner(store,codeunits(JSON.json(pack_cognition(input;store))))
    atomic_json(path,blob)
end

function load_learning_input(store,path)
    wire = parse_json(String(read_cognitive_owner(store,read_json(path))))
    return unpack_cognition(wire;store)
end

function pending_learning_work(store)
    work = NamedTuple[]
    for job in learning_jobs(store)
        path = joinpath(job,"input","manifest.json")
        isfile(path) && isnothing(visible_assessment(job)) || continue
        manifest = read_json(path)
        push!(work,(job=basename(job),source=manifest["evidence_snapshot_id"],
            manifest=content_hash(read(path)),frontier=joinpath(basename(job),"output","search-state")))
    end
    return work
end

function finalize_learning!(knowledge, config, store, pairs, repo_root; frozen)
    publications = String[]
    if !frozen
        for batch in Iterators.partition(pairs,config.learning["batch_confirmed_events"])
            publication = online_learn!(knowledge,config,store,batch,repo_root)
            isnothing(publication) || push!(publications,publication)
        end
    end
    pending = summarize_learning!(store)
    return (; publications,pending)
end

function collect_online_job!(knowledge,config,rec,job,status,publications,program_jobs,completed_cohorts;
                             live_agenda=nothing)
    if job.kind == :effect
        publication = collect_effect_learning!(knowledge,config,rec.store,job.prepared,status)
        isnothing(publication) || push!(publications,publication)
    elseif job.kind == :relation
        publication = collect_relation_learning!(knowledge,rec.store,job.prepared,status)
        isnothing(publication) || push!(publications,publication)
    elseif job.kind == :policy
        assessment = collect_policy_learning!(knowledge,rec.store,job.prepared,status;
            available_after=rec.before_ref,live_agenda)
        haskey(assessment,"publication") && push!(publications,assessment["publication"])
    else
        assessment = collect_program_learning!(knowledge,rec.store,job.prepared,status;
            available_after=rec.before_ref)
        push!(program_jobs,assessment)
        haskey(assessment,"publication") && push!(publications,assessment["publication"])
        if haskey(assessment,"cohort") && assessment["search_complete"] &&
                !isempty(get(assessment,"programs",[]))
            push!(completed_cohorts,assessment["cohort"])
        end
    end
end

"""Retain the decision fields consumed by settlement and bind them to the full public record."""
function receipt_dispatch_inputs(record, content, before, prediction, choice)
    keys_read = ("command_id", "before_ref", "action", "definition_refs", "circuit_prediction",
                 "history_prediction", "context_coverage", "public_relation_task", "adopted_proofs")
    compact = content isa AbstractString
    return (;decision_record=Dict(k=>record[k] for k in keys_read if haskey(record,k)),
            decision_sha256=compact ? String(content) : content_hash(content),fit_format=compact ? 2 : 1,
            read_events=isnothing(prediction) ? [before] : prediction.payload["event_reads"],
            choice=(;choice.action,choice.source,choice.question,choice.control))
end

"""The original decision carries the full declaration. Retain the fields read by receipt settlement."""
function receipt_action_item(item)
    fields = (:state_history,:program_choice,:program_ports,:program_probe,
              :program_application,:program_interface,:program_command,:program_numeric_probe)
    kept = (;(name=>getproperty(item,name) for name in fields if hasproperty(item,name))...)
    forecasts = map(item.forecasts) do group
        claims = map(group.claims) do q
            (;q.definition,q.definition_version,q.semantic_digest,q.context,q.qualification,q.query_ref,
                q.window,q.phase,q.predicate,q.semantics,q.channel,q.guard,q.holds,q.value,q.reads,q.port,
                definition_reads=get(q,:definition_reads,()),relation_reads=get(q,:relation_reads,()),
                independent_port=independent_effect_port(q))
        end
        (;group.choice,group.qualification,claims)
    end
    return (;item.action,item.chosen,item.reason,kept...,forecasts)
end

"""Record the confirmed intervention and score the original frozen decision once."""
Base.@nospecializeinfer function ingest_confirmed_intervention!(store,before,resulting,
                                        @nospecialize(state),@nospecialize(ticket),config,responses,backends;
                                        frozen,remaining,elapsed)
    (;knowledge,relations,attempts,history,pairs,experiments,service,intervention_memory,
        confirmations,effect_comparisons,exploration_frontier,count,continuation,goal_pending,
        contact_pending,program_cursor,program_attempts,program_frontier,program_refutations,sequence_events,
        measurement,policy_needs_review,policy_refutations,pending_policy,policy_counterexample,
        relation_policy_cursor,attempted_relation_policies,policy_experiment_after,spatial,
        spatial_origin,visual,consumed_depth) = state
    (;item,program_selected,program_attempt,relation_policy,decision_record,arbitration,
        confirmation,certified_repeat,comparison,experiment,intervention,spatial_choice,
        visual_ticket,relation_proposal,policy_gap,projected,projection_choice,program_note,
        program_forecast,contact_domain,plan,policy_note,goal_cursor,policy_task,comparison_context,
        conditional_response,task) = ticket
    decision = ticket.decision
    entry,obs,event = before,before.observation,resulting.event
    id = event["command_ref"]
    decision_record["command_id"] == id && decision_record["action"] == event["action"] &&
        before.event["event_id"] == decision_record["before_ref"] == event["before_ref"] ||
        error("Frozen decision and confirmed intervention differ")
    knowledge.receipt.event == event["before_ref"] &&
        !haskey(knowledge.observations,event["event_id"]) ||
        error("The confirmed intervention was already ingested or has a different predecessor")
    boundary = receipt_query_boundary(obs,resulting.observation)
    public_results = (;event=event["event_id"],window=:final,levels_completed=boundary.levels_after,
        advanced=boundary.advanced,state=boundary.state,terminal=boundary.terminal,
        available_actions=resulting.observation.available_actions,object_continuity=boundary.reason)
    limits = mechanism_limits(config)
    relation_tasks = !frozen
    sequence_enabled = !frozen && get(config.learning,"sequences",false)
    history_widths = get(something(config.search,Dict()),"history_lengths",[1,2,4])
    synthesis_work = get(something(config.search,Dict()),"synthesis_work_per_receipt",8)
    program_selected && !isnothing(program_attempt) && push!(program_attempts,program_attempt)
    if !isnothing(relation_policy)
        scope = relation_policy.cursor.policy.body["scope"]
        push!(attempted_relation_policies,(scope,relation_policy.context))
    end
    referenced_definitions = get(decision_record,"definition_refs",String[])
    decision_depth = maximum((knowledge.definition_depths[id] for id in referenced_definitions); init=0)
    consumed_depth = max(consumed_depth,decision_depth)
    if !isnothing(confirmation) && isnothing(certified_repeat)
        persist_effect_confirmation!(store,interrupt_effect_confirmation!(confirmations,"intervening_public_event"))
        isnothing(effect_comparisons) || (effect_comparisons.pending = nothing)
    end
    confirmation_feedback = observe_effect_confirmation!(confirmations,entry,resulting,item.action;
        selected=certified_repeat,history,store,response_window=confirmation_window(relation_proposal),
        controlled_contrast=!isnothing(comparison) && comparison.stage == :one_condition)
    persist_effect_confirmation!(store,confirmation_feedback)
    register_evidence_obligation!(store,resulting;frozen)
    if relation_tasks
        record_experiment_prefix!(experiments,obs.levels_completed,obs.available_actions,history,item.action,event["event_id"];cell=get(item,:state_history,nothing))
    end
    isnothing(experiment) || record_experiment_service!(experiments,store,experiment,event)
    sample = motion_example(entry,resulting;history,previous_regions=knowledge.receipt)
    before_regions = knowledge.receipt
    after_regions = receipt_regions(resulting;previous=entry,previous_regions=knowledge.receipt)
    after_groups = last(after_regions.frames).groups
    effects = observed_effects(entry,resulting;meters=measurement,before_regions,after_regions)
    intervention_feedback = observe_intervention!(intervention_memory,intervention,entry,resulting,effects;
        learn=!frozen,ordinal=count+1)
    knowledge.observations[effects.event_id] = effects
    if sequence_enabled
        push!(sequence_events,merge(resulting,(pre_history=get(item,:state_history,nothing),)))
    end
    spatial_feedback = nothing
    visual_feedback = nothing
    contact_feedback = nothing
    visual_observation = nothing
    site_transitions = NamedTuple[]
    motion_revision = nothing
    if !isnothing(spatial)
        contact_feedback = observe_visual_contact!(visual,spatial,entry,resulting;learn=!frozen)
        if obs.levels_completed == resulting.observation.levels_completed
            spatial_feedback = observe_spatial!(spatial,entry,resulting,effects)
            site_transitions = update_contact_sites!(visual,spatial,resulting)
            visual_observation = observe_visual!(visual,spatial,entry,resulting,spatial_feedback,effects)
            if !isnothing(spatial_feedback)
                origin = locate_role(sample.before,spatial)
                key = (origin,item.action["id"])
                if haskey(spatial.conditions,key)
                    evidence = motion_evidence(spatial,origin,item.action["id"],sample.before,last(history);current=true)
                    motion_revision = (origin,action=item.action["id"],status=evidence.status,
                        reads=evidence.reads,variables=sort!(collect(keys(spatial.conditions[key]));by=repr))
                end
            end
            pose = get(something(spatial_choice,(;)),:pose,nothing)
            region_probe = get(something(spatial_choice,(;)),:region_probe,nothing)
            if !isnothing(pose)
                verdict = if isnothing(spatial_feedback)
                    "unknown"
                else
                    agreement = spatial_feedback.continuable && spatial_feedback.after == spatial_choice.destination &&
                        spatial_feedback.orientation_before == pose.before &&
                        spatial_feedback.orientation_after == pose.after
                    agreement ? "supported" : "refuted"
                end
                visual_feedback = (contract="observed_role_orientation",expected=pose,verdict)
            elseif !isnothing(region_probe) && spatial_choice.destination == region_probe.point
                verdict = isnothing(spatial_feedback) ? "unknown" :
                    spatial_feedback.after == region_probe.point ? "supported" : "refuted"
                visual_feedback = (contract="observed_region_overlap",expected=region_probe,verdict)
            elseif !isnothing(visual.field) && !isnothing(get(something(spatial_choice,(;)),:expected,nothing))
                actual = visual_value(last(resulting.observation.frames),visual.field)
                if isnothing(spatial_feedback) || isnothing(actual)
                    visual_feedback = (actual=actual,verdict="unknown")
                else
                    agreement = spatial_feedback.after == spatial_choice.destination &&
                        actual == spatial_choice.expected
                    visual_feedback = (actual=actual,point=spatial_feedback.after,
                        verdict=agreement ? "supported" : "refuted")
                end
            end
            settle_visual_plan!(visual,visual_ticket,spatial_choice,resulting.observation,spatial_feedback,visual_feedback)
        else
            begin_visual_level!(visual,spatial)
            spatial = rebind_spatial(spatial,last(resulting.observation.frames),effects.event_id)
            spatial_origin = relation_context(resulting.observation)
        end
    end
    query_checks = settle_effect_queries!(knowledge,item.forecasts,sample.after,effects,after_groups;learn=!frozen,boundary)
    required_open=frozen ? NamedTuple[] : required_open_effect_repairs(knowledge,item.forecasts,query_checks,
        decision_record["adopted_proofs"],arbitration.choice,arbitration.contracts,sample.event_id)
    continuations=NamedTuple[]
    repair_readings=Dict{String,NamedTuple}()
    for c in arbitration.contracts
        hasproperty(c,:repair_probe) || continue
        fragments=arbitration.repair_bindings[c.question]
        answer=read_open_repair(knowledge,c,fragments,event,effects,sample.after,after_groups,boundary)
        repair_readings[c.question]=answer
        push!(continuations,(;answer,fragments))
    end
    assessment = isnothing(item.chosen) ? (actual=Dict(),assessments=Dict()) :
        measure_joint((model=item.chosen.model.rule,fragments=item.chosen.fragments),sample.after;
            effects,groups=after_groups,boundary)
    relation_feedback = if relation_tasks
        context_contract = findfirst(c->hasproperty(c,:public_query) && c.public_query.kind==:changed_context_response,
            arbitration.contracts)
        context_obligation = isnothing(context_contract) ? nothing : last(arbitration.contracts[context_contract].subject)
        observation = observe_relations!(relations,entry,resulting,effects,contact_feedback,site_transitions,
            relation_proposal;groups=decision.groups,after_groups,after_regions,context_obligation,
            confirmation_group=isnothing(confirmation_feedback) ? nothing : confirmation_feedback.origin)
        paused=Set(key for work in values(state.intervention_closure.unfinished)
            for key in get(work,:required_endpoints,()))
        if !frozen && !isnothing(observation.feedback)
            endpoints=get(observation.feedback,:transition_checks,())
            union!(paused,required_endpoint_repairs(relations.transitions,endpoints,decision_record["adopted_proofs"],
                arbitration.choice,arbitration.contracts,event["event_id"]))
        end
        expanded = expand_transition_frontier!(relations.transitions,synthesis_work;paused)
        historical=NamedTuple[]
        finish_relation_dispatch!(relations,relation_proposal;feedback=observation.feedback)
        if !isnothing(exploration_frontier)
            frontier_options!(exploration_frontier,relation_context(obs),decision.ranked,intervention)
            refined = frontier_observe!(exploration_frontier,relations)
            coverage=get(decision_record,"context_coverage",nothing)
            gain=frontier_binding_gain(exploration_frontier,relations,coverage)
            isnothing(gain) || (observation=merge(observation,(frontier_binding_gain=gain,)))
            if !isnothing(refined)
                observation = merge(observation,(history_refinement=refined,))
                if refined.status=="refined"
                    historical=reinterpret_endpoint_history!(relations,refined)
                    samples = [(;event=relation_ref(row),cell=public_history_cell(relations,row.context,row.preceding))
                        for row in relations.samples if relation_ref(row) in refined.evidence]
                    proof = bind_confirmation_history!(confirmations,first(samples).cell.definition,
                        [(;s.event,cell=content_hash(JSON.json(s.cell.value))) for s in samples])
                    for h in proof
                        persist_effect_confirmation!(store,effect_confirmation_record(confirmations.groups[h.origin]))
                    end
                    observation = merge(observation,(confirmation_history=proof,))
                end
            end
            route = confirm_frontier_route!(exploration_frontier,relations,relation_proposal)
            isnothing(route) || (observation = merge(observation,(frontier_continuation=route,)))
        end
        if !isempty(historical)
            observation=merge(observation,(history_reinterpretations=historical,))
            expanded=isnothing(expanded) ?
                (;scope="history",frontier=nothing,added=String[],condition=nothing,reinterpretations=historical) :
                merge(expanded,(reinterpretations=[expanded.reinterpretations;historical],))
        end
        if !isnothing(expanded)
            atomic_json(store_path(store,"learning","synthesis",effects.event_id * ".json"),
                (;event=effects.event_id,cursor=relations.transitions.cursor,expanded...))
        end
        observation
    end
    policy_conflicts = relation_tasks && !frozen ? invalidate_policy_reads!(knowledge,relations) : NamedTuple[]
    if !isnothing(policy_gap) && policy_gap.truth == :disproven
        relation_policy_cursor = nothing
    end
    circuit_feedback = relation_tasks && haskey(decision_record,"circuit_prediction") ?
        settle_circuit_prediction!(responses,store,decision_record["circuit_prediction"],relations;
            event,declarations=get(item,:forecasts,()),checks=query_checks,worker=get(backends,"circuit_python",nothing)) : nothing
    circuit_gain=frozen ? nothing : circuit_weight_learning(responses,get(decision_record,"circuit_prediction",nothing),circuit_feedback)
    circuit_effect_gain=frozen ? nothing : circuit_effect_projection_learning(responses,
        get(decision_record,"circuit_prediction",nothing),circuit_feedback)
    history_feedback = relation_tasks && haskey(decision_record,"history_prediction") ?
        settle_history_prediction!(responses,store,decision_record["history_prediction"],relations;event) : nothing
    model_comparison=compare_frozen_response_models(get(decision_record,"circuit_prediction",nothing),
        get(decision_record,"history_prediction",nothing),circuit_feedback,history_feedback,event)
    if relation_tasks && haskey(backends,"circuit_python")
        refinement = get(relation_feedback,:history_refinement,nothing)
        batch = config.learning["batch_confirmed_events"]
        worker = backends["circuit_python"]
        observe_response!(responses,relations;refinement,declarations=get(item,:forecasts,()),checks=query_checks)
        closed_test = !isnothing(history_feedback) && any(r->r.status!="continuation",get(history_feedback,:protocols,()))
        history_conflict=!isnothing(model_comparison) && "history_model" in model_comparison.revisions
        request_history_model!(responses,worker,relations,event["event_id"],batch;
            priority=!isnothing(refinement) || closed_test || history_conflict)
        request_response_model!(responses,worker,relations,event["event_id"],batch;
            policy=get(config.learning,"circuit_policy",nothing),store)
    end
    policy_experiment_after = nothing
    confirmed_step = program_selected || !isnothing(relation_policy) ?
        frozen_step_confirmation(before,resulting,ticket) : nothing
    relation_policy_feedback = if !isnothing(relation_policy)
        feedback = confirm_relation_policy!(relation_policy,relations,relation_feedback,resulting;dispatch=confirmed_step)
        relation_policy_cursor = feedback.cursor
        policy_experiment_after = feedback.experiment_after
        (;event=sample.event_id,feedback.result,feedback.branches,feedback.experiment_after,
            feedback.claim_scope,feedback.preparation,definition=relation_policy.cursor.policy.definition)
    end
    if !isnothing(relation_policy_cursor) && any(c->c.scope == relation_policy_cursor.policy.body["scope"],policy_conflicts)
        relation_policy_cursor = nothing
    end
    policy_recoveries = recover_relation_policy_steps!(relations,store,before,resulting)
    if !isnothing(relation_policy_cursor) && !isnothing(relation_policy_cursor.blocked) &&
            relation_policy_cursor.blocked.reason==:historical_policy_requires_replan
        relation_policy_cursor=nothing
    end
    resulting_history = if !isempty(relations.history_scopes)
        context=relation_context(resulting.observation)
        haskey(relations.history_scopes,context) ?
            confirmed_history_read(relations,resulting.observation,sample.event_id;context) : nothing
    end
    settle_public_goal!(policy_note,item.action,obs,resulting.observation,sample.event_id;state_history=resulting_history)
    if !isnothing(policy_note) && get(policy_note,"operation",nothing) == "observe_program_binding"
        settle_program_binding_observation!(policy_note,program_frontier,obs,effects,item.action,query_checks;store)
    end
    program_binding_observations = NamedTuple[]
    for binding in get(arbitration,:program_binding_offers,())
        note=binding.note
        settled=note === policy_note && haskey(note,"command_role_receipt") ? note :
            settle_program_binding_observation!(copy(note),program_frontier,obs,effects,item.action,query_checks;store)
        push!(program_binding_observations,(;binding.question,receipt=settled["command_role_receipt"],
            result=settled["public_goal_feedback"]))
    end
    abstraction_feedback = observe_abstraction_trial!(knowledge.projections,policy_note,item.action,
        sample.event_id,obs,resulting.observation,history)
    projection_feedback = if !isnothing(projected)
        local_feedback = projection_choice === item.chosen ? assessment :
            measure_joint((model=projection_choice.model.rule,fragments=projection_choice.fragments),sample.after;
                effects,groups=after_groups,boundary)
        check_projection!(knowledge.projections,projected,sample.before,sample.after,effects,
            local_feedback,limits.history_lengths;frozen,previous=obs,next=resulting.observation)
    end
    settled_cursor = program_selected ? program_cursor : nothing
    required_program = nothing
    if program_selected
        use_scope = program_note["use_scope"]
        program_assessment = hasproperty(item,:program_probe) ? measure_program_probe(item,sample.after,effects,after_groups;boundary) : assessment
        settled = program_receipt!(program_cursor,item,program_assessment,effects;dispatch=confirmed_step,use_scope)
        program_note["query_judgments"] = settled.checks
        program_note["confirmed_bindings"] = (;settled.step,settled.before,settled.event,settled.interface,
            settled.verified_outputs,settled.substitution)
        response = settled.response
        read_interface=get(item,:program_interface,nothing)
        if !isnothing(read_interface) && response in ("advance","completed")
            repaired=read_interface.revision
            current=get(program_cursor.program.interfaces,repaired.interface,nothing)
            if !isnothing(current) && current.version==repaired.version && read_interface.ready &&
                    !(sample.event_id in current.reads) && !(sample.event_id in program_cursor.program.sources)
                # Only an independently confirmed execution of this frozen version
                # can license a future call on the same interface valuation.
                current.confirmed[sample.event_id]=(event=sample.event_id,before=effects.before_id,
                    publication=program_cursor.program.publication,domain=program_interface_domain(obs),
                    interface=item.program_application.interface,
                    facts=program_interface_snapshot(last(obs.frames);previous_action=obs.action["id"],state_history=get(item,:state_history,nothing)))
                program_note["repaired_interface"]=(;current.interface,current.version,current.reads,
                    event=sample.event_id,read_interface.cell)
            end
            if haskey(program_refutations,repaired.scope)
                previous=program_refutations[repaired.scope]
                program_refutations[repaired.scope]=(;previous.event,previous.queries,repaired_event=sample.event_id)
            end
            program_cursor.repair=nothing
        end
        suffix_valid = true
        if !isnothing(program_forecast) && !isnothing(projection_feedback) && !projection_feedback.matching
            # Refute just this full-frame continuation. A local step can
            # have delivered every interface value it promised.
            program_note["projection_feedback"] = "goal_projection_refuted"
            suffix_valid = false
        end
        if !isnothing(program_forecast) && (length(program_forecast.path)>1 ||
                !isnothing(program_forecast.continuation) || hasproperty(program_forecast,:contact_target) ||
                goal_reads_history(get(program_forecast,:public_goal,nothing)))
            expected_history=qualified_history_read(get(first(program_forecast.path).successor,:state_history,nothing))
            if !isnothing(expected_history)
                matches=history_read_binding(expected_history)==history_read_binding(resulting_history)
                program_note["history_feedback"]=(expected=expected_history,actual=resulting_history,matched=matches)
                suffix_valid &= matches
            end
        end
        if response in ("advance","completed") && !isnothing(program_forecast) && length(program_forecast.path) == 1
            here = last(resulting.observation.frames)
            context = [history;item.action["id"]]
            achieved = if hasproperty(program_forecast,:public_goal) && isnothing(program_forecast.continuation)
                all(==(proven),projected_goal_relations(program_forecast.public_goal,
                    (frame=here,history=context,available_actions=resulting.observation.available_actions,state_history=resulting_history)))
            elseif hasproperty(program_forecast,:contact_target)
                !isnothing(planned_contact_step(contact_domain,program_forecast.contact_target,
                    resulting.observation,sample.event_id))
            elseif !isnothing(program_forecast.role)
                locate_role(here,program_forecast.role) == program_forecast.target
            else
                suffix_valid && here == last(program_forecast.path).frame
            end
            program_note["preparation_established"] = achieved
            program_note["public_outcome"] = resulting.observation.levels_completed > obs.levels_completed ||
                resulting.observation.state == "WIN"
            if achieved
                response = "completed"
                program_note["terminated_at_goal"] = true
                contact_pending = get(program_forecast,:contact_target,nothing)
            else
                suffix_valid = false
            end
        end
        if response in ("advance","completed") && !suffix_valid && !get(program_note,"preparation_established",false)
            program_note["local_feedback"] = response
            response = "goal_projection_refuted"
        end
        program_note["feedback"] = response
        adopted=frozen ? NamedTuple[] : adopted_program_counterexamples(
            query_checks,decision_record["adopted_proofs"],arbitration.choice,sample.event_id)
        isempty(adopted) || response=="effect_refuted" ||
            error("A refuted adopted program postcondition was graded as an unresolved binding")
        if response != "advance"
            if response == "effect_refuted"
                queries = sort!([c.query for c in settled.checks if c.result == "refuted"])
                program_refutations[use_scope] = (;event=sample.event_id,queries)
                if isempty(adopted)
                    gap = reopen_program_interface!(program_cursor,obs,settled,use_scope;
                        programs=knowledge.programs,state_history=get(item,:state_history,nothing))
                    if !isnothing(gap)
                        program_note["interface_revision"] = gap
                        if gap.scope == use_scope
                            program_refutations[use_scope] = (;event=sample.event_id,queries,suspended=program_cursor)
                        else
                            program_refutations[use_scope] = (;event=sample.event_id,queries,revision_scope=gap.scope)
                        end
                    end
                else
                    all(p->p.channel in queries,adopted) ||
                        error("A refuted program postcondition did not reach its original step")
                    application=item.program_application
                    step=program_cursor.program.steps[settled.step]
                    root=(;event=sample.event_id,program=program_cursor.program.definition,
                        publication=program_cursor.program.publication,settled.step,settled.interface,use_scope,
                        training_event=step["event_ref"],queries=adopted)
                    required_program=(;root,cursor=program_cursor,judgment=settled,original=confirmed_step,
                        application,state_history=qualified_history_read(get(item,:state_history,nothing)))
                    program_note["interface_refutation"] = root
                end
            elseif response in ("effect_query_unknown","output_binding_unproved","post_queries_unresolved")
                program_note["observation_obligation"] = (;scope=use_scope,event=sample.event_id,reason=response,
                    queries=[c.query for c in settled.checks if c.result != "supported" || c.binding != :observed])
                program_note["confirmed_waiting_observation"]=true
            end
            program_note["withdrawn_suffix"] = response == "completed" ? Int[] :
                collect(settled.step+1:length(program_cursor.program.steps))
            if response == "effect_refuted"
                delete!(program_frontier,program_execution_ref(program_cursor))
            else
                remember_program_prefix!(program_frontier,program_cursor)
            end
            (isnothing(program_cursor.repair) || !isnothing(required_program)) && (program_cursor = nothing)
        else
            remember_program_prefix!(program_frontier,program_cursor)
        end
    end
    program_interruptions = transport_program_frontier!(program_frontier,settled_cursor,effects,after_groups;frame=sample.after)
    program_recoveries = recover_program_steps!(program_frontier,settled_cursor,store,before,resulting,effects,after_groups;
        programs=knowledge.programs)
    if !isnothing(program_cursor) && any(r->r.origin == program_execution_ref(program_cursor),program_interruptions)
        program_cursor = nothing
    end
    transported = Base.IdSet()
    for prior in values(program_refutations)
        hasproperty(prior,:suspended) || continue
        suspended = prior.suspended
        suspended in transported && continue
        push!(transported,suspended)
        (!isnothing(suspended.repair) && suspended.repair.event != sample.event_id && isnothing(suspended.binding_gap)) || continue
        transport = transport_program_outputs!(suspended,effects,after_groups;frame=sample.after)
        if transport == :unresolved
            suspended.binding_gap = (event=sample.event_id,step=suspended.next_step,observations=String[])
            suspended.repair = merge(suspended.repair,(binding=:unresolved,binding_event=sample.event_id))
        end
    end
    if !isnothing(plan)
        truth = joint_query_truth(assessment.assessments)
        if truth == disproven
            policy_note["feedback"] = "withdrawn_after_feedback"
        else
            continuation = plan
            if truth == unknown_truth
                policy_note["feedback"] = "suspended_unobserved_query"
                policy_note["observation_obligation"] = (;event=sample.event_id,
                    queries=sort!([key for (key,value) in assessment.assessments if value=="unknown"]))
            end
        end
    end
    if !isnothing(goal_cursor)
        feedback = confirm_goal_step(goal_cursor,resulting.observation,assessment;state_history=resulting_history)
        policy_note["feedback"] = feedback.status
        if !isnothing(feedback.invalidation)
            feedback.invalidation["event_ref"] = sample.event_id
            policy_note["invalidation"] = feedback.invalidation
        end
        goal_pending = feedback.next
    end
    level_changed = obs.levels_completed != resulting.observation.levels_completed
    level_changed && (contact_pending = nothing)
    if level_changed
        program_cursor = nothing
        close_program_context!(program_frontier,program_refutations,sample.event_id)
    end
    new_scene = trial_domain(obs) != trial_domain(resulting.observation)
    old_observed = frozen || new_scene ? empty(knowledge.observed_conditions) : copy(knowledge.observed_conditions)
    old = if frozen
        Dict()
    elseif new_scene
        previous = Dict(m.rule.id=>m for m in knowledge.active)
        # A scene transition is evidence for a public outcome. Its local
        # geometry has a separate domain and cannot train either scene's rule.
        boundary = (:transition,trial_domain(obs),trial_domain(resulting.observation))
        push!(get!(Vector{PublicTrial},knowledge.trial_archive,boundary),PublicTrial(sample,item.action,effects))
        activate_trial_domain!(knowledge,resulting.observation,limits)
        previous
    else
        archive_trial!(knowledge,PublicTrial(sample,item.action,effects),limits;
            deferred_open_rules=union(Set(r.rule.id for r in required_open),
                Set(owner.request.rule for owner in values(knowledge.open_repairs) if owner.request.domain==knowledge.trial_scope)))
    end
    observed_condition_revisions = !frozen && !new_scene && !isnothing(relation_feedback) ?
        revise_observed_conditions!(knowledge,relations,relation_proposal,relation_feedback,limits) : NamedTuple[]
    frozen || continue_numeric_construction!(knowledge,synthesis_work;visual_meters=visual.meters)
    !frozen && !isempty(knowledge.relation_publications) && activate_relation_publications!(knowledge)
    frozen || persist_relation_certificates!(store,
        Iterators.flatten((knowledge.active,values(knowledge.observed_conditions)));knowledge)
    revisions = []
    pairs_to_check = Iterators.flatten((((get(old,m.rule.id,nothing),m) for m in knowledge.active),
        ((get(old_observed,k,nothing),m) for (k,m) in knowledge.observed_conditions)))
    for (prior,model) in pairs_to_check
        isnothing(prior) && continue
        active_id(prior) != active_id(model) || continue
        parent = active_id(prior)
        rejected = [q.query_ref for q in query_checks if get(q,:definition_version,nothing)==parent &&
            q.status == :refuted && q.event == sample.event_id]
        push!(revisions,Dict("withdrawn"=>parent,"replacement"=>active_id(model),
            "parent_meaning"=>mechanism_meaning(prior),"replacement_meaning"=>mechanism_meaning(model),
            "parent_semantics"=>mechanism_digest(prior),"replacement_semantics"=>mechanism_digest(model),
            "refuted_queries"=>rejected,"domain_continuous"=>!new_scene,
            "restored"=>!prior.condition.feasible && model.condition.feasible,
            "event_ref"=>sample.event_id,"counterexamples"=>model.counterexamples,
            "outstanding"=>[model.condition.unresolved; model.condition.excluded; model.unknown]))
    end
    count_refinements=count_scope_changes(old,knowledge.active,sample,item.action)
    monitored_policy = isnothing(pending_policy) ? policy_task : merge(pending_policy,(recheck=false,))
    policy_result = policy_task_feedback(monitored_policy,contact_feedback,entry,resulting,site_transitions,visual)
    if !isnothing(policy_result) && policy_result.result == :awaiting_visible_result
        pending_policy = policy_task
    elseif !isnothing(pending_policy) && policy_result.result == :continue &&
            !haskey(visual.site_entries,pending_policy.site)
        policy_result = merge(policy_result,(result=:invalidated_variant,))
    end
    if !isnothing(policy_result) && policy_result.result in (:refuted_branch,:invalidated_variant)
        if policy_result.result == :refuted_branch
            policy_refutations[monitored_policy.use_scope] = effects.event_id
        end
        if !isnothing(contact_feedback) && contact_feedback.outcome == :blocked
            policy_counterexample = (definition=monitored_policy.definition,
                event=contact_feedback.event,origin=contact_feedback.origin,action=contact_feedback.action,
                site=contact_feedback.point)
        end
    end
    if !isnothing(policy_result) && policy_result.result ∉ (:awaiting_visible_result,:continue)
        pending_policy = nothing
    end
    comparison_feedback = if !isnothing(effect_comparisons)
        settle_effect_comparison!(effect_comparisons,entry,resulting,comparison;remaining=remaining,response_window=confirmation_window(relation_proposal),
            context=comparison_context,conditional=conditional_response,
            state_history=get(ticket,:effect_history,nothing),
            allow_seed=!(!isnothing(certified_repeat) && isnothing(comparison)),
            confirmation_done=!isnothing(confirmation_feedback) && confirmation_feedback.status == "completed",
            local_checks=comparison_local_checks(relation_proposal,relation_feedback))
    end
    if !isnothing(effect_comparisons) && !isnothing(confirmation_feedback) &&
            confirmation_feedback.status != "pending" && confirmation_feedback.remaining > 0
        effect_comparisons.pending = nothing
    end
    transition_feedback = isnothing(relation_feedback) ? nothing : get(relation_feedback,:feedback,nothing)
    context_comparison = get(something(relation_feedback,(;)),:context_comparison,nothing)
    isnothing(context_comparison) || (public_results=merge(public_results,(;context_comparison)))
    endpoint_checks = [q for t in get(something(transition_feedback,(;)),:transition_checks,()) for q in get(t,:queries,())]
    contracts=get(arbitration,:contracts,())
    if any(c->get(something(get(c,:public_query,nothing),(;)),:kind,nothing)==:delayed_response,contracts) &&
            !isnothing(before_regions.pattern) && !isnothing(after_regions.pattern)
        delayed_response=(;initial_action=obs.action,followup_action=resulting.observation.action,
            initial=receipt_window_counts(before_regions.pattern),followup=receipt_window_counts(after_regions.pattern))
        public_results=merge(public_results,(;delayed_response))
    end
    rebound_responses=rebound_response_readings(relations,contracts,after_regions.pattern)
    isempty(rebound_responses) || (public_results=merge(public_results,(;rebound_responses)))
    prefix_responses=prefix_response_readings(store,contracts,after_regions.pattern)
    isempty(prefix_responses) || (public_results=merge(public_results,(;prefix_responses)))
    role_readings=Dict(c.question=>control_role_reading(c.evidence,obs,resulting.observation)
        for c in contracts if hasproperty(c,:evidence) && !isempty(c.evidence.roles))
    reading_checks=endpoint_reading_checks(contracts,obs,resulting.observation,event["event_id"];
        groups=(last(before_regions.frames).groups,after_groups))
    history_routes=settle_history_preparations(relations,contracts,event)
    spatial_probes=Dict(c.question=>spatial_probe_answer(c.spatial_probe,obs,resulting.observation)
        for c in contracts if hasproperty(c,:spatial_probe))
    service_result = settle_service!(service,arbitration,event;checks=Iterators.flatten((query_checks,endpoint_checks,reading_checks)),
        observations=(;public=public_results,confirmation=confirmation_feedback,circuit=circuit_feedback,history=history_feedback,spatial_probes,role_readings,repair_readings,
            history_routes,
            program_bindings=Dict(b.question=>b.result for b in program_binding_observations),
            goal=isnothing(policy_note) ? nothing : get(policy_note,"public_goal_feedback",nothing),
            program=isnothing(program_note) ? nothing : get(program_note,"feedback",nothing),
            program_numeric=isnothing(program_note) ? () : get(program_note,"query_judgments",())))
    check_record = Dict("event_ref"=>sample.event_id,"action"=>item.action,"round_trip_seconds"=>elapsed,
            "definition_refs"=>referenced_definitions,"consumed_definition_depth"=>decision_depth,
            "read_events"=>hasproperty(ticket,:read_events) ? ticket.read_events :
                isnothing(ticket.prediction) ? [sample.before_id] : ticket.prediction.payload["event_reads"],
            "expected"=>isnothing(item.chosen) ? Dict() : item.chosen.expected,
            "actual"=>assessment.actual,"assessments"=>assessment.assessments,"revisions"=>revisions,"count_domain_refinements"=>count_refinements,
            "public_outcome_facts"=>public_results,"effect_query_checks"=>query_checks,"abstraction_feedback"=>abstraction_feedback,
            "question_settlement"=>service_result,
            "circuit_prediction_feedback"=>circuit_feedback,"history_prediction_feedback"=>history_feedback,
            "independent_response_feedback"=>model_comparison,
            "evidence"=>public_effect_record(effects),"coverage"=>coverage_record(decision,item,effects,assessment;checks=query_checks,
                service=arbitration,confirmation=confirmation_feedback,public_input=obs,history,
                context_coverage=get(decision_record,"context_coverage",nothing),
                frames=[(;ordinal=i-1,blob=event["response_blob"],shape=size(frame))
                    for (i,frame) in enumerate(resulting.observation.frames)],program=program_note,
                relation_task=get(decision_record,"public_relation_task",nothing),relation_result=relation_feedback),
            "policy"=>policy_note,"program"=>program_note,"projection"=>projection_feedback,
            "task_feedback"=>advancement_feedback(task,entry,resulting,contact_feedback),
            "intervention_feedback"=>intervention_feedback,
            "repeat_confirmation"=>confirmation_feedback,
            "effect_comparison"=>comparison_feedback,
            "public_relation_feedback"=>relation_feedback,
            "observed_condition_revisions"=>observed_condition_revisions,
            "relation_policy_feedback"=>relation_policy_feedback,"relation_policy_invalidations"=>policy_conflicts,
            "confirmed_step_recoveries"=>(;programs=program_recoveries,policies=policy_recoveries),
            "learned_policy_feedback"=>policy_result,"program_interruptions"=>program_interruptions,
            "spatial_feedback"=>spatial_feedback,
            "visual_feedback"=>visual_feedback,"contact_feedback"=>contact_feedback,
            "site_transitions"=>site_transitions,
            "site_surveys"=>isnothing(visual) ? [] : take_site_surveys!(visual),
            "visual_observation"=>visual_observation,"motion_revision"=>motion_revision)
    isempty(program_binding_observations) || (check_record["program_binding_observations"]=program_binding_observations)
    isnothing(circuit_gain) || (check_record["circuit_weight_gain"]=circuit_gain)
    isnothing(circuit_effect_gain) || (check_record["circuit_effect_projection_gain"]=circuit_effect_gain)
    compact_fit = get(ticket,:fit_format,1)==2
    check_path = store_path(store,"checks",id * ".json")
    check_digest = atomic_json(check_path,check_record;digest=compact_fit)
    claims = Iterators.flatten(f.claims for f in item.forecasts)
    if !frozen && !isempty(revisions)
        recalculation = stitch_refutation_reads(revisions,claims,query_checks,sample.event_id)
        if !isempty(recalculation)
            atomic_json(store_path(store,"learning","stitch-counterexamples",sample.event_id * ".json"),
                (;event=sample.event_id,command=id,sequence=event["sequence"],decision=ticket.decision_sha256,
                    check=compact_fit ? check_digest : content_hash_file(check_path),reads=recalculation))
        end
    end
    fit = if compact_fit
        results = intervention_fit(check_record,claims,decision_record["adopted_proofs"],
            arbitration.choice,arbitration.contracts,event;frozen,compact=true,transitions=relations.transitions)
        (;results...,check=check_digest,required_open,continuations,required_program,open_limits=limits)
    end
    knowledge.receipt = after_regions
    attempts[action_key(item.action)] = get(attempts,action_key(item.action),0) + 1
    push!(history,item.action["id"])
    frozen || push!(pairs,(entry,resulting))
    entry = resulting
    count += 1
    policy_needs_review |= !isnothing(contact_feedback) || !isempty(site_transitions)
    return (;entry,count,continuation,goal_pending,contact_pending,program_cursor,policy_needs_review,
        pending_policy,policy_counterexample,relation_policy_cursor,policy_experiment_after,spatial,
        spatial_origin,consumed_depth,fit)
end

function save_intervention_work!(entry,state,work,commit)
    state.intervention_closure.unfinished[work.event]=work
    commit(entry,state,work)
end

function resume_intervention_semantics!(store,before,resulting,state,work;commit,limit=nothing,defer=false)
    # The confirmed ingestion root precedes this bounded writer. Every subsequent
    # mutation in source evaluation, fitting and settlement declares its owner.
    return Base.ScopedValues.with(INTERVENTION_WRITES=>Set([:intervention_closure])) do
        resume_intervention_writes!(store,before,resulting,state,work;commit,limit,defer)
    end
end

function resume_intervention_writes!(store,before,resulting,state,work;commit,limit,defer)
    event = resulting.event
    work.stage in (:source_semantics,:event_fit) &&
        work.event == event["event_id"] == state.knowledge.receipt.event &&
        work.before == before.event["event_id"] == event["before_ref"] &&
        work.response == event["response_blob"] ||
        error("Unfinished intervention does not match its confirmed receipt")
    pattern = state.knowledge.observations[work.event].pattern
    !isnothing(pattern) && pattern === state.knowledge.receipt.pattern ||
        error("The ingested observation and relation source differ")
    if work.stage==:source_semantics
        source=complete_intervention_stage!(store,before,resulting,state,work,commit)
        work = merge(work,(;stage=:event_fit,failure=nothing,source))
        save_intervention_work!(resulting,state,work,commit)
    elseif !isnothing(work.failure)
        work=merge(work,(;failure=nothing))
        save_intervention_work!(resulting,state,work,commit)
    end
    if defer && !isempty(work.required_endpoints) && !hasproperty(work,:endpoint_fit_memory)
        memory=isolated_endpoint_fits(state.relations.transitions,work.required_endpoints)
        binding=cognitive_click_binding(before.observation,event["action"])
        work=merge(work,(endpoint_fit_memory=memory,timeout_binding=binding))
        state.intervention_closure.unfinished[work.event]=work
    end
    advance()=save_intervention_work!(resulting,state,work,commit)
    optimize=required_endpoint_optimizer(work.event,limit)
    function remember(change)
        work=merge(work,change)
        state.intervention_closure.unfinished[work.event]=work
    end
    try
        optimize_open=required_endpoint_optimizer(work.event,limit;timing_scope="required_open_effect_optimization")
        optimize_program=required_endpoint_optimizer(work.event,limit;timing_scope="required_program_optimization")
        complete_intervention_stage!(store,before,resulting,state,work,commit;
            advance,optimize,optimize_open,optimize_program,remember)
    catch ex
        if ex isa RequiredCognitionTimeout
            failure=required_timeout_failure(ex)
            work=record_intervention_failure(work,failure)
            obs=resulting.observation
            action=event["action"]
            isolated=defer && ex.timing_scope=="required_endpoint_optimization" &&
                obs.state=="NOT_FINISHED" && (any(!=(action["id"]),obs.available_actions) ||
                    action["id"]==6 && 6 in obs.available_actions)
            if isolated && !hasproperty(work,:endpoint_fit_memory)
                memory=isolated_endpoint_fits(state.relations.transitions,work.required_endpoints)
                binding=cognitive_click_binding(before.observation,action)
                work=merge(work,(endpoint_fit_memory=memory,timeout_binding=binding))
            end
            save_intervention_work!(resulting,state,work,commit)
            isolated && return nothing
        elseif ex isa RequiredEndpointFitFailure
            work=record_endpoint_fit_failure(store,state,event,work,ex)
            save_intervention_work!(resulting,state,work,commit)
            defer && !isnothing(endpoint_failure_evidence(work)) && return nothing
        end
        rethrow()
    end
    commit(resulting,state,nothing)
    return nothing
end

function complete_intervention_stage!(store,before,resulting,state,work,commit;
        advance=()->nothing,optimize=run->run(),optimize_open=run->run(),optimize_program=run->run(),remember=_->nothing)
    try
        if work.stage==:source_semantics
            publish_receipt_regions!(state.knowledge,store,resulting,state.knowledge.receipt;previous=before)
            return record_minimum_pattern!(store,state,resulting.event,work)
        else
            adjudicate_intervention!(store,state,resulting.event,work;advance,optimize,optimize_open,optimize_program,remember)
        end
    catch ex
        ex isa Union{InterruptException,RequiredCognitionTimeout,RequiredEndpointFitFailure} && rethrow()
        current=get(state.intervention_closure.unfinished,work.event,work)
        failure = (;owner=String(current.stage),error=sprint(showerror,ex))
        save_intervention_work!(resulting,state,merge(current,(;failure)),commit)
        rethrow()
    end
end

"""Commit ingestion and the original ticket before evaluating source semantics."""
Base.@nospecializeinfer function settle_confirmed_intervention!(store,before,resulting,
        @nospecialize(state),@nospecialize(ticket),config,responses,backends;frozen,remaining,elapsed,commit)
    event = resulting.event
    settled,fit = try
        verify_cognitive_decision(store,ticket)
        result=ingest_confirmed_intervention!(store,before,resulting,state,ticket,config,responses,backends;
            frozen,remaining,elapsed)
        fit = isnothing(result.fit) ?
            archived_intervention_fit(store,event,(;frozen);transitions=state.relations.transitions) : result.fit
        Base.structdiff(result,(;fit=nothing)),fit
    catch ex
        ex isa InterruptException || record_ingestion_failure!(store,event,ticket,ex)
        rethrow()
    end
    current = merge(state,Base.structdiff(settled,(;entry=nothing)))
    work = (;stage=:source_semantics,event=event["event_id"],before=event["before_ref"],
        response=event["response_blob"],ticket,frozen,required_endpoints=fit.required_endpoints,fit,failure=nothing)
    save_intervention_work!(resulting,current,work,commit)
    resume_intervention_semantics!(store,before,resulting,current,work;commit,
        limit=get(config.execution,"required_cognition_seconds",nothing),defer=remaining>0)
    return settled
end

Base.@nospecializeinfer function settle_cognitive_reset!(store,entry,reset_entry,
        @nospecialize(state),@nospecialize(ticket),config,responses;frozen)
    (;effect_comparisons,sequence_events,continuation,goal_pending,program_cursor,contact_pending,
        pending_policy,policy_counterexample,relation_policy_cursor,policy_experiment_after,spatial,spatial_origin,
        measurement,attempts,program_attempts,program_frontier,program_refutations,intervention_memory,visual,relations,
        exploration_frontier,knowledge) = state
    event,obs = reset_entry.event,entry.observation
    ticket.before == entry.event["event_id"] == event["before_ref"] && event["action"]["id"] == 0 ||
        error("Reset settlement lost its public predecessor")
    frozen || close_history_protocols_at_reset!(responses,store,event)
    (;failed,retry) = ticket
    limits = mechanism_limits(config)
    sequence_enabled = !frozen && get(config.learning,"sequences",false)
    isnothing(effect_comparisons) || (effect_comparisons = EffectComparisons())
    register_evidence_obligation!(store,reset_entry;frozen)
    reset_regions = receipt_regions(reset_entry;previous=entry,previous_regions=knowledge.receipt)
    previous_entry = entry
    frozen || activate_trial_domain!(knowledge,reset_entry.observation,limits)
    entry = reset_entry
    sequence_enabled && push!(sequence_events,entry)
    continuation = nothing
    goal_pending = nothing
    program_cursor = nothing
    contact_pending = nothing
    pending_policy = nothing
    policy_counterexample = nothing
    relation_policy_cursor = nothing
    policy_experiment_after = nothing
    program_recoveries = recover_program_steps!(program_frontier,nothing,store,entry,reset_entry)
    policy_recoveries = recover_relation_policy_steps!(relations,store,entry,reset_entry)
    close_program_context!(program_frontier,program_refutations,event["event_id"])
    fresh_binding = failed || reset_entry.observation.levels_completed != obs.levels_completed
    reset_context = relation_context(reset_entry.observation)
    if fresh_binding
        if !isnothing(spatial)
            begin_visual_level!(visual,spatial)
            retain_motion = reset_entry.observation.state == "NOT_FINISHED" && reset_context == spatial_origin
            spatial = rebind_spatial(spatial,last(reset_entry.observation.frames),event["event_id"];retain_motion)
        end
        measurement = MeterContext()
        empty!(attempts)
        empty!(program_attempts)
        rebind_interventions!(intervention_memory)
    else
        isnothing(visual) || begin_visual_attempt!(visual)
        intervention_memory.prior_observation = nothing
    end
    spatial_origin = reset_context
    begin_relation_attempt!(relations,retry;observation=reset_entry.observation)
    isnothing(exploration_frontier) || (exploration_frontier.route = nothing)
    atomic_json(store_path(store,"attempts",event["command_ref"] * ".json"),(;
        event=event["event_id"],prior=event["before_ref"],attempt=relations.attempt,revision=relations.restart,
        previous_level=obs.levels_completed,level=reset_entry.observation.levels_completed,
        confirmed_step_recoveries=(;programs=program_recoveries,policies=policy_recoveries),
        full_reset=reset_entry.observation.full_reset,session=reset_entry.observation.guid,rebound=fresh_binding,
        spatial_role_rebound=fresh_binding && !isnothing(spatial) && !isempty(spatial.role),
        spatial_offset_hypotheses=fresh_binding && !isnothing(spatial) ? length(spatial.offsets) : 0))
    publish_receipt_regions!(knowledge,store,reset_entry,reset_regions;previous=previous_entry)
    history = [0]

    return (;entry,history,effect_comparisons,continuation,goal_pending,program_cursor,contact_pending,pending_policy,
        policy_counterexample,relation_policy_cursor,policy_experiment_after,spatial,spatial_origin,measurement)
end

function restore_online_job(store,name)
    isnothing(name) && return nothing
    occursin(r"^job-[0-9]+\z",name) || error("Unknown cognitive job identifier")
    dir = store_path(store,"learning",name)
    owner = load_learning_input(store,joinpath(dir,"frozen-consumer.json"))
    input = joinpath(dir,"input")
    content_hash(read(joinpath(input,"manifest.json"))) == owner.manifest ||
        error("Pending job input differs from its cognitive owner")
    prepared = hasproperty(owner.input,:input) ? merge(owner.input,(;job=dir,input)) : merge(owner.input,(;job=dir))
    return (;owner.kind,job=dir,prepared)
end

function start_policy_synthesis(source,worker)
    task = Threads.@spawn policy_corpus(source.agenda,source.entries;published=source.known,solver=worker,snapshot=source.snapshot)
    return (;task,source...)
end

function dispatch_measurement_key(tests)
    length(tests)==1 || return nothing
    test=only(tests)
    test.scope in (:bound,:replicated) || return nothing
    isempty(test.fragments) && return nothing
    all(test.fragments) do fragment
        !isnothing(fragment) && fragment.family==:measurement &&
            get(fragment,:token_support,nothing)===nothing &&
            get(fragment,:binding,nothing) isa MeterBinding && hasproperty(fragment,:instance) &&
            strict_integer(get(fragment,:basis,nothing)) && strict_integer(get(fragment,:value,nothing)) &&
            strict_integer(get(fragment,:expected,nothing))
    end || return nothing
    return (test.scope,Tuple((f.instance,meter_identity(f.binding),f.binding.calibrated_at,
        f.basis,f.value,f.expected) for f in test.fragments))
end

function dispatch_proofs(backends,obs,before_ref,factor_role_memo)
    proofs=IdDict{Any,Any}()
    measurements=Dict{Tuple,NamedTuple}()
    factor=get(backends,"factor_kernel",nothing)
    solver=get(backends,"solver_python",nothing)
    function check(proposal)
        get!(proofs,proposal) do
            # Several candidate commands may read the same calibrated meter on
            # this frozen frame. Only their mathematical proofs are shared.
            live=(isnothing(factor) || factor.available) && (isnothing(solver) || solver.available)
            key=live && (!isnothing(factor) || !isnothing(solver)) ? dispatch_measurement_key(proposal.tests) : nothing
            if !isnothing(key)
                cached=get(measurements,key,nothing)
                isnothing(cached) || return cached
            end
            role=isnothing(factor) ? nothing : role_factor_proof!(factor,proposal,obs,before_ref;memo=factor_role_memo)
            resource=isnothing(solver) ? nothing : resource_constraint_proof!(solver,proposal,before_ref)
            complete_role=isnothing(role) || compute_has_value(role)
            admitted=complete_role && (isnothing(role) || get(role.value,"entailed",false)===true) &&
                (isnothing(resource) || resource.status==:proven)
            result=(;role,resource,admitted)
            if !isnothing(key) && complete_role &&
                    (isnothing(resource) || resource.status in (:proven,:refuted,:empty_premise))
                measurements[key]=result
            end
            return result
        end
    end
    return check
end

function raw_cognitive_experiment(rec,entry,state,coordinates,ready_at)
    isempty(state.intervention_closure.unfinished) && return nothing
    obs=entry.observation
    obs.state=="NOT_FINISHED" && !isempty(obs.available_actions) || return nothing
    started=time_ns()
    view=public_action_candidates(obs,coordinates)
    function independent_action(a)
        binding=cognitive_click_binding(obs,a;groups=view.groups)
        return all(w->independent_of_endpoint_fit(w,a,binding),values(state.intervention_closure.unfinished))
    end
    independent=filter(independent_action,view.actions)
    isempty(independent) && return nothing
    action=argmin(a->(get(state.attempts,action_key(a),0),a==obs.action,action_key(a)),independent)
    item=(;action,chosen=nothing,reason="uncovered",forecasts=NamedTuple[],unvisited=true,experiment=nothing)
    offer=(;round=state.experiments.round,cursor=state.experiments.cursor,action,independent=true)
    ar=task_arbitration(item,nothing,nothing,nothing,offer;program=false,continuing_contact=false,conditional=false,
        object_probes=false,service=state.service)
    before=entry.event["event_id"]
    contracts=freeze_question_contracts(ar,item,before,NamedTuple[],nothing)
    predicted_values=Dict("question-"*c.question=>c for c in contracts)
    prediction=(;before_ref=before,payload=Dict{String,Any}("model_version"=>"public-question","binding"=>[],
        "action"=>action,"guard_truth"=>"unknown","query_scope"=>sort!(collect(keys(predicted_values))),
        "predicted_values"=>predicted_values,"event_reads"=>[before],"enumeration_complete"=>false,
        "assumptions"=>["verify_public_parameter_in_isolated_cognitive_scope"]))
    id=command_id(rec.next_sequence)
    finished=time_ns()
    record=Dict{String,Any}("command_id"=>id,"before_ref"=>before,"action"=>action,"reason"=>ar.choice.reason,
        "decision_seconds"=>(finished-started)/1e9,"confirmed_to_decision_seconds"=>(finished-ready_at)/1e9,
        "timing_seconds"=>(observation=(finished-started)/1e9,),
        "task_arbitration"=>(;ar.choice,ar.baseline,ar.candidates,ar.round,ar.ready,ar.served,ar.blocked,
            ar.endpoint_blocked,ar.service_index),
        "question_contracts"=>contracts,"pending_before"=>sort!(collect(keys(state.service.pending))),
        "adopted_proofs"=>[],"grounding_read"=>(event=before,response_blob=entry.event["response_blob"]))
    bytes=JSON.json(Vector{UInt8},record)
    push!(bytes,0x0a)
    receipt=receipt_dispatch_inputs(record,content_hash(bytes),before,prediction,ar.choice)
    cognitive_independence=independent_action_scope(entry,state.intervention_closure,record,receipt,ar.choice,contracts)
    isnothing(cognitive_independence) && return nothing
    atomic_write(store_path(rec.store,"decisions",id * ".json"),bytes)
    omitted=(;(name=>nothing for name in (:program_attempt,:relation_policy,:certified_repeat,
        :comparison,:intervention,:spatial_choice,:visual_ticket,:relation_proposal,:policy_gap,:projected,
        :projection_choice,:program_note,:program_forecast,:contact_domain,:plan,:policy_note,:goal_cursor,
        :policy_task,:conditional_response,:effect_history,:task))...)
    ticket=(;kind=:action,before,item=receipt_action_item(item),program_selected=false,omitted...,
        receipt.decision_record,receipt.decision_sha256,receipt.read_events,receipt.fit_format,experiment=ar.experiment_offer,
        confirmation=state.confirmations.pending,
        comparison_context=relation_context(obs),decision=(;view.groups,ranked=[(;action)]),
        arbitration=(;receipt.choice,ar.round,ar.ready,ar.served,ar.blocked,ar.endpoint_blocked,contracts),
        cognitive_independence)
    return (;ticket,prediction)
end

function dispatch_cognitive_action!(rec,entry,state,ticket,prediction,config,responses,backends;
                                    frozen,commit)
    action=ticket.item.action
    args=action["id"]==6 ? (x=action["x"],y=action["y"]) : (;)
    start=time_ns()
    command=submit_action!(rec,action["id"];args...,prediction)
    elapsed=(time_ns()-start)/1e9
    if command["completion"]!="confirmed"
        persist_effect_confirmation!(rec.store,interrupt_effect_confirmation!(state.confirmations,
            command["completion"];command=command["command_id"],status=:blocked))
        return nothing
    end
    event=read_json(store_path(rec.store,"events",rec.before_ref * ".json"))
    resulting=(;event,observation=rec.observation)
    return settle_confirmed_intervention!(rec.store,entry,resulting,state,ticket,config,responses,backends;
        frozen,remaining=remaining_public_actions(rec),elapsed,commit)
end

function run_online!(rec, entry, config, repo_root; knowledge=OnlineKnowledge(), frozen=false,
                     visual_state=nothing, backends=Dict{String,ComputeWorker}(),restored=nothing)
    capture = OperationReceipts(rec,ReentrantLock(),Dict(),Set())
    return Base.ScopedValues.with(OPERATION_RECEIPTS=>capture) do
        with_library_writer(rec.store) do
            run_online_recorded!(rec,entry,config,repo_root;knowledge,frozen,visual_state,backends,restored)
        end
    end
end

function run_online_recorded!(rec, entry, config, repo_root; knowledge=OnlineKnowledge(), frozen=false,
                     visual_state=nothing, backends=Dict{String,ComputeWorker}(),restored=nothing)
    attempts = Dict{Tuple{Int,Int,Int},Int}()
    history = [0]
    pairs = []
    experiments = ExperimentSchedule()
    service = ServiceRound()
    intervention_closure = InterventionClosure()
    intervention_memory = InterventionMemory()
    relations = RelationAgenda()
    relations.transitions.dependencies=knowledge.dependencies
    confirmations = isnothing(restored) ? start_effect_confirmations!(rec.store) : restored.state.confirmations
    effect_comparisons = frozen ? nothing : EffectComparisons()
    history_widths = get(something(config.search,Dict()),"history_lengths",[1,2,4])
    exploration_frontier = PublicFrontier(history_widths)
    responses = ResponseLearning()
    factor_role_memo = Dict{Tuple,NamedTuple}()
    role_backend = isnothing(config.learning) ? :native : Symbol(get(config.learning,"competing_role_backend","native"))
    publications = String[]
    count = 0
    continuation = nothing
    goal_pending = nothing
    contact_pending = nothing
    program_cursor = nothing
    program_attempts = Set{Tuple{String,String,String}}()
    program_frontier = Dict{String,ProgramCursor}()
    program_refutations = Dict{String,NamedTuple}()
    inflight = nothing
    sequence_enabled = !frozen && get(config.learning,"sequences",false)
    sequence_events = sequence_enabled ? Any[entry] : Any[]
    measurement = MeterContext()
    program_jobs = Dict{String,Any}[]
    submitted_programs = Set{String}()
    completed_cohorts = Set{String}()
    submitted_policies = Set{String}()
    policy_needs_review = false
    policy_refutations = Dict{String,String}()
    pending_policy = nothing
    policy_counterexample = nothing
    relation_policy_cursor = nothing
    attempted_relation_policies = Set{Tuple{String,String}}()
    policy_experiment_after = nothing
    last_relation_policy_check = 0
    pending_synthesis = nothing
    last_sequence_check = 0
    last_job = :program
    background = !frozen && get(config.learning,"background_search",false)
    composing = !isnothing(config.planning) && haskey(config.planning,"goal")
    relation_goals = !isnothing(config.planning) && get(config.planning,"relation_goals",false)
    spatial = !isnothing(config.planning) && get(config.planning,"autonomous",false) ? SpatialLearning() : nothing
    spatial_origin = isnothing(spatial) ? nothing : relation_context(rec.observation)
    visual = isnothing(spatial) ? nothing : isnothing(visual_state) ? VisualControl() : visual_state
    relation_tasks = !frozen
    goal = composing && isnothing(restored) ? bind_observed_goal(last(rec.observation.frames),config.planning["goal"]) : nothing
    limits = mechanism_limits(config)
    coordinates = isnothing(config.search) ? 4096 : config.search["max_action_coordinates"]
    consumed_depth = 0
    if isnothing(restored)
        frozen || activate_trial_domain!(knowledge,rec.observation,limits)
        register_evidence_obligation!(rec.store,entry;frozen)
        publish_receipt_regions!(knowledge,rec.store,entry)
    else
        (;knowledge,relations,attempts,history,pairs,experiments,service,intervention_memory,
          confirmations,effect_comparisons,exploration_frontier,intervention_closure,count,continuation,goal_pending,contact_pending,
          program_cursor,program_attempts,program_frontier,program_refutations,sequence_events,measurement,
          policy_needs_review,policy_refutations,pending_policy,policy_counterexample,relation_policy_cursor,
          attempted_relation_policies,policy_experiment_after,spatial,spatial_origin,visual,consumed_depth,goal) = restored.state
        jobs = restored.jobs
        (;publications,submitted_programs,completed_cohorts,submitted_policies,last_sequence_check,
          last_relation_policy_check,last_job,program_jobs) = jobs
        inflight = restore_online_job(rec.store,jobs.inflight)
        if !isnothing(jobs.synthesis_input)
            source = load_learning_input(rec.store,store_path(rec.store,"learning","policy-inputs",jobs.synthesis_input))
            !isnothing(get(backends,"policy_synthesis",nothing)) || error("Missing original policy backend")
            pending_synthesis = start_policy_synthesis(source,backends["policy_synthesis"])
        end
        restore_response_artifacts!(responses,rec.store,relations,get(backends,"circuit_python",nothing);refs=restored.response_refs)
        knowledge.receipt.event == entry.event["event_id"] == rec.before_ref || error("Restored observation watermark mismatch")
    end
    frozen_version = frozen ? frozen_knowledge_digest(knowledge) : nothing
    frozen_publication = frozen ? read_published_stitch(store_path(rec.store,"publication")) : nothing
    build = cognitive_build(rec.store,config)
    current_state() = (;knowledge,relations,attempts,history,pairs,experiments,service,intervention_memory,
        confirmations,effect_comparisons,exploration_frontier,intervention_closure,count,continuation,goal_pending,
        contact_pending,program_cursor,program_attempts,program_frontier,program_refutations,sequence_events,
        measurement,policy_needs_review,policy_refutations,pending_policy,policy_counterexample,
        relation_policy_cursor,attempted_relation_policies,policy_experiment_after,spatial,
        spatial_origin,visual,consumed_depth,goal)
    current_jobs() = (;publications,submitted_programs,completed_cohorts,submitted_policies,
        last_sequence_check,last_relation_policy_check,last_job,program_jobs,
        inflight=isnothing(inflight) ? nothing : basename(inflight.job),
        synthesis_input=isnothing(pending_synthesis) ? nothing : pending_synthesis.snapshot*".json")
    epoch = isnothing(restored) ? CognitiveEpoch() : restored.epoch
    function checkpoint(entry,ticket=nothing;state=current_state(),intervention=nothing)
        checkpoint_cognition!(rec.store,entry.event,(;run=(;state,jobs=current_jobs(),ticket,intervention,
            track_source_prefix=true)),
            build;response_refs=response_artifact_refs(responses),epoch)
    end
    commit_intervention(entry,state,work) = checkpoint(entry;state,intervention=work)
    if isnothing(restored) || !isnothing(restored.ticket)
        checkpoint(entry)
    end
    ready_at = time_ns()
    while public_budget_available(rec) && !rec.frozen
        if !isempty(intervention_closure.unfinished)
            state=current_state()
            probe=raw_cognitive_experiment(rec,entry,state,coordinates,ready_at)
            if isnothing(probe)
                resume_closed_source_fits!(rec.store,entry,state,commit_intervention)
            else
                checkpoint(entry,probe.ticket)
                settled=dispatch_cognitive_action!(rec,entry,state,probe.ticket,probe.prediction,config,responses,backends;
                    frozen,commit=commit_intervention)
                isnothing(settled) && break
                (;entry,count,continuation,goal_pending,contact_pending,program_cursor,policy_needs_review,
                    pending_policy,policy_counterexample,relation_policy_cursor,policy_experiment_after,spatial,
                    spatial_origin,consumed_depth)=settled
                limit=public_budget_available(rec) ? get(config.execution,"required_cognition_seconds",nothing) : nothing
                resume_closed_source_fits!(rec.store,entry,current_state(),commit_intervention;
                    except=entry.event["event_id"],limit,interleave=public_budget_available(rec))
                ready_at=time_ns()
                continue
            end
        end
        if !isnothing(inflight) && isfile(joinpath(inflight.job,"worker-status.json"))
            status = read_json(joinpath(inflight.job,"worker-status.json"))
            collect_online_job!(knowledge,config,rec,inflight,status,publications,program_jobs,completed_cohorts;
                live_agenda=relations)
            inflight = nothing
        end
        if relation_tasks
            sync_support_language!(relations.transitions,knowledge.role_language)
            collect_response_model!(responses,rec.store,relations;service_open=true)
            collect_history_model!(responses,rec.store,relations)
        end
        decision_started = time_ns()
        obs = rec.observation
        confirmation_origin = confirmations.pending
        close_confirmation_boundary!(confirmations,obs,rec.before_ref)
        current_scene = relation_context(obs)
        declared_history=haskey(relations.history_scopes,current_scene)
        effect_history=declared_history || !isnothing(effect_comparisons) ?
            confirmed_history_read(relations,obs,rec.before_ref;context=current_scene) : nothing
        live_history=declared_history ? effect_history : nothing
        confirmation = repeat_confirmation_candidate!(confirmations,obs,rec.before_ref;history_cell=qualified_history_read(live_history))
        persist_pending_confirmation!(rec.store,confirmations,confirmation_origin)
        if !isnothing(confirmation_origin) && isnothing(confirmation) && !isnothing(effect_comparisons)
            effect_comparisons.pending = nothing
        end
        meter_context!(measurement,obs)
        meters = collect(values(measurement.bindings))
        obs.state == "WIN" && break
        failed = obs.state == "GAME_OVER"
        retry = failed && relation_tasks ? failure_retry!(relations;frontier=exploration_frontier) : nothing
        failed && isnothing(retry) && break
        exhausted = !isnothing(visual) && visual_exhaustion_proven(visual,obs)
        if failed || (exhausted && isnothing(confirmation))
            failed || may_retry_visual_attempt!(visual,spatial,obs.levels_completed) || break
            resume_closed_source_fits!(rec.store,entry,current_state(),commit_intervention)
            persist_effect_confirmation!(rec.store,interrupt_effect_confirmation!(confirmations,"public_reset"))
            ticket = (;kind=:reset,before=entry.event["event_id"],failed,retry)
            checkpoint(entry,ticket)
            reset = reset!(rec,obs.game_id)
            reset["completion"] == "confirmed" || break
            event = read_json(store_path(rec.store,"events",rec.before_ref * ".json"))
            reset_entry = (;event,observation=rec.observation)
            settled = settle_cognitive_reset!(rec.store,entry,reset_entry,current_state(),ticket,config,responses;frozen)
            (;entry,history,effect_comparisons,continuation,goal_pending,program_cursor,contact_pending,pending_policy,
        policy_counterexample,relation_policy_cursor,policy_experiment_after,spatial,spatial_origin,measurement) = settled
            checkpoint(entry)
            ready_at = time_ns()
            continue
        end
        if composing && isnothing(goal)
            goal = bind_observed_goal(last(obs.frames),config.planning["goal"])
        end
        isnothing(confirmation) && !isnothing(goal) && goal_truth(goal,last(obs.frames)) == proven && break
        programs_pending = !isempty(knowledge.programs)
        object_probes = !isnothing(visual) && !composing && 6 in obs.available_actions
        knowledge.receipt.event != rec.before_ref &&
            error("Decision would consume a different grounded receipt")
        ranking_started = time_ns()
        competition = (worker=get(backends,"factor_kernel",nothing),memo=factor_role_memo,
            backend=role_backend,snapshot=rec.before_ref)
        guard_source = GuardQueryFrame(rec.before_ref,last(obs.frames))
        suspended = (r.suspended for r in values(program_refutations) if
            hasproperty(r,:suspended) && !isnothing(r.suspended.repair))
        program_continuations = Iterators.flatten((values(program_frontier),suspended))
        decision = ranked_public_actions(knowledge,obs,history,attempts,coordinates;sequence_by_event=rec.sequence_by_event,
            guard_source,state_history=live_history,composing,programs_pending,program_cursor,meters,object_probes,regions=knowledge.receipt,competition,
            program_continuations,include_program_starts=true,
            required_action=isnothing(confirmation) ? nothing : confirmation.action)
        condition_view = relation_tasks ? relation_condition_view(knowledge,rec,history,obs) : nothing
        isnothing(condition_view) || (condition_view = merge(condition_view,(;competition,source=guard_source)))
        program_binding_history=(store=rec.store,cutoff=rec.next_sequence,memo=Dict{String,Any}(),
            role_index=Ref{Union{Nothing,Dict{String,Vector{String}}}}(nothing))
        decision = merge(decision,(;condition_view,program_binding_history))
        click_scene = object_probes ? intervention_scene(last(obs.frames),decision.groups) : NamedTuple[]
        isempty(decision.ranked) && break
        spatial_started = time_ns()
        item = first(decision.ranked)
        policy_note = nothing
        goal_cursor = nothing
        if composing
            selection = choose_observed_goal_step(rec,knowledge,goal,history,decision,goal_pending,coordinates;
                meters,history_agenda=relations)
            item = isnothing(selection.item) ? item : selection.item
            if isnothing(goal)
                request = argmin(candidate->(get(attempts,action_key(candidate.action),0),
                    action_key(candidate.action)),decision.ranked)
                item = merge(request,(reason="observe_goal_binding",))
            end
            goal_cursor = selection.cursor
            policy_note = selection.note
            goal_pending = nothing
        elseif !isnothing(continuation)
            restored = recheck_condition_plan(knowledge,continuation,decision.ranked)
            policy_note = Dict("operation"=>"revalidate_suffix","status"=>restored.status,
                "parent_command"=>continuation.command,"action"=>continuation.target.action)
            if !isnothing(restored.item)
                item = merge(restored.item,(reason="revalidated_policy_step",))
            end
            continuation = nothing
        end
        learned_goal = if relation_goals && !isnothing(visual)
            learned_advancement(visual,obs.action["id"],rec.before_ref)
        end
        selected_policy = isnothing(pending_policy) ? active_policy(knowledge.policies,learned_goal) : nothing
        policy_scope = if !isnothing(selected_policy)
            semantic_hash([selected_policy.policy.definition,selected_policy.policy.publication,
                learned_goal.model,relation_context(obs),last(history,min(length(history),maximum(history_widths))),
                sort!(collect(learned_goal.targets))])
        end
        haskey(policy_refutations,something(policy_scope,"")) && (selected_policy = nothing)
        visual_ticket = if !isnothing(spatial)
            refresh_visual_facts!(visual,spatial,obs,rec.before_ref)
            peek_visual_plan(visual,spatial,obs,decision,rec.before_ref;goal=learned_goal,
                relationship=isnothing(selected_policy) ? nothing : selected_policy.relation,refuted=policy_counterexample)
        end
        spatial_choice = if !isnothing(visual_ticket)
            isnothing(visual_ticket.proposal) ? spatial_experiment(spatial,obs,decision;regions=knowledge.receipt) :
                visual_ticket.proposal
        end
        spatial_baseline = spatial_choice
        baseline_action = isnothing(spatial_choice) ? item.action : Dict("id"=>spatial_choice.id)
        continuing_contact = false
        contact_domain = if relation_goals && !isnothing(spatial)
            contact_goal_domain(visual,spatial,obs)
        end
        shared_goals = relation_tasks ?
            public_preparations(relations,obs,learned_goal,contact_domain) : PublicPreparation[]
        remaining = remaining_public_actions(rec)
        goal_offers = public_goal_offers(shared_goals,relations,knowledge,obs,history,decision,
            coordinates,meters,remaining)
        if composing && !isnothing(get(selection,:distinction,nothing))
            push!(goal_offers,selection.distinction)
        end
        if !isnothing(contact_pending)
            verified_contact = planned_contact_step(contact_domain,contact_pending,obs,rec.before_ref)
            if !isnothing(verified_contact)
                spatial_choice = verified_contact
                continuing_contact = true
            end
            contact_pending = nothing
        end
        programs_started = time_ns()
        program_note = nothing
        program_forecast = nothing
        program_attempt = nothing
        program_offers = NamedTuple[]
        if programs_pending
            goals = isnothing(goal) ? shared_goals : [goal;shared_goals]
            goals_and_needs = [(;goal=g,needs=goal_producer_needs(knowledge,g,obs,history,coordinates,meters;
                state_history=live_history)) for g in goals]
            needs = [n for g in goals_and_needs for n in g.needs]
            state = semantic_hash([obs.levels_completed,frame_key(last(obs.frames)),obs.available_actions,
                last(history,min(length(history),maximum(history_widths)))])
            function offer(cursor,forecast,first_item;experimental=false)
                next = isnothing(forecast) ? first_item : first(forecast.path).item
                scope = program_use_scope(cursor,next,obs,history,maximum(history_widths))
                haskey(program_refutations,scope) && return
                p = cursor.program
                revision = if hasproperty(next,:program_numeric_probe)
                    next.program_numeric_probe.version
                elseif isnothing(next.projection_contract)
                    active_id(program_choice(next).model)
                else
                    next.projection_contract.version
                end
                contract = semantic_hash([p.definition,p.publication,cursor.next_step,scope])
                applied=get(next,:program_application,nothing)
                inherited=get(next,:program_interface,nothing)
                key = (contract,state,revision)
                cursor.next_step == 1 && key in program_attempts && return
                note = Dict{String,Any}("definition"=>p.definition,"publication"=>p.publication,"depth"=>p.depth,
                    "index"=>cursor.next_step,"length"=>length(p.steps),"training_events"=>p.sources,
                    "available_after"=>p.available_after,"ordinary_action"=>first(decision.ranked).action,
                    "baseline_action"=>baseline_action,"use_scope"=>scope,
                    "service_question"=>[p.publication,p.definition,program_execution_ref(cursor),cursor.next_step,
                        isnothing(inherited) ? nothing : inherited.revision.version],
                    "purpose"=>experimental ? "test_program_interface" : "execute_program")
                isnothing(applied) || (note["parameter_binding"]=applied)
                command=get(next,:program_command,nothing)
                role=get(something(command,(;)),:observation,nothing)
                isnothing(role) || (note["command_role_read"]=role)
                if !isnothing(inherited)
                    note["interface_read"]=(;inherited.revision.interface,inherited.revision.version,
                        inherited.domain,inherited.cell,inherited.ready,inherited.qualified,reads=inherited.revision.reads,
                        origin=get(inherited.revision,:origin,nothing))
                end
                if !isnothing(forecast)
                    note["goal"] = goal_program_record(forecast)
                    note["relation_contract"] = program_relation_contract(p,forecast)
                end
                push!(program_offers,(item=next,note=note,cursor=cursor,forecast=forecast,attempt=key))
            end
            cursors = isnothing(program_cursor) ? ProgramCursor[] : [program_cursor]
            for c in values(program_frontier)
                any(==(c),cursors) || push!(cursors,c)
            end
            for prior in values(program_refutations)
                hasproperty(prior,:suspended) || continue
                open = prior.suspended
                isnothing(open.repair) && continue
                any(c->!isnothing(c.repair) && c.repair.scope == open.repair.scope,cursors) ||
                    push!(cursors,open)
            end
            for p in programs_for_relations(knowledge,needs)
                !isnothing(program_cursor) && p === program_cursor.program && continue
                push!(cursors,ProgramCursor(p,1,Any[]))
            end
            for cursor in cursors
                if !isnothing(cursor.binding_gap)
                    get(cursor.binding_gap,:reason,nothing) in
                        (:confirmed_waiting_observation,:historical_step_requires_replan) ||
                        append!(goal_offers,program_binding_offers(cursor,decision))
                    continue
                end
                next=current_program_step(cursor,decision;inspect_interface=true)
                interface=isnothing(next) ? nothing : get(next,:program_interface,nothing)
                repair=isnothing(interface) ? cursor.repair : interface.revision
                if !isnothing(repair)
                    append!(goal_offers,program_repair_offers(cursor,relations,knowledge,obs,history,decision,
                        coordinates,meters,remaining;repair))
                    ready=isnothing(interface) ? program_repair_ready(cursor,last(obs.frames)) : interface.ready
                    if !ready
                        isempty(program_repair_guards(repair)) && append!(goal_offers,program_binding_offers(cursor,decision))
                        continue
                    end
                end
                if isnothing(next)
                    probe = program_interface_probe(cursor,decision,knowledge)
                    if isnothing(probe)
                        append!(goal_offers,program_binding_offers(cursor,decision))
                        for numeric in program_numeric_probes(cursor,decision,knowledge,meters;
                                source=guard_source,transients=knowledge.receipt.transients,
                                components=last(knowledge.receipt.frames))
                            offer(cursor,nothing,numeric;experimental=true)
                        end
                    else
                        offer(cursor,nothing,probe;experimental=true)
                    end
                    continue
                end
                if !isnothing(interface) && !interface.qualified || !isnothing(cursor.repair)
                    offer(cursor,nothing,merge(next,(reason="test_repaired_program_interface",));experimental=true)
                    continue
                end
                previous_count = length(program_offers)
                for target in goals_and_needs
                    facts=projected_goal_relations(target.goal,(;frame=last(obs.frames),history,obs.available_actions,
                        state_history=live_history))
                    all(==(proven),facts) && continue
                    result = program_establishes_goal(knowledge,target.goal,obs,history,cursor,
                        coordinates,meters,remaining,target.needs;state_history=live_history,history_agenda=relations)
                    if !isnothing(result)
                        if target.goal isa PublicPreparation
                            reads = unique([result.regression.reads;target.goal.reads])
                            result = merge(result,(public_goal=target.goal,regression=merge(result.regression,(;reads)),))
                        end
                        offer(cursor,result,next)
                    end
                end
                if !isnothing(contact_domain)
                    baseline = isnothing(spatial_choice) ? nothing : get(spatial_choice,:contact,nothing)
                    result = program_prepares_contact(knowledge,contact_domain,obs,history,cursor,coordinates,
                        meters,remaining,rec.before_ref,baseline;state_history=live_history,history_agenda=relations)
                    isnothing(result) || offer(cursor,result,next)
                end
                if length(program_offers) == previous_count
                    if !isnothing(goal) || !isnothing(spatial_choice)
                        preview = isnothing(visual_ticket) ? nothing : visual_ticket
                        result = goal_program(knowledge,obs,history,cursor,coordinates,meters,goal,spatial,
                            preview,spatial_choice,remaining,goal_cursor;state_history=live_history,history_agenda=relations)
                        if isnothing(result)
                            offer(cursor,nothing,next;experimental=true)
                        else
                            offer(cursor,result,next)
                        end
                    else
                        full = length(cursor.program.steps)-cursor.next_step+1 <= remaining
                        offer(cursor,nothing,next;experimental=!isempty(goals) || !full)
                    end
                end
            end
            if !isnothing(program_cursor) && isnothing(program_cursor.repair) &&
                    !any(p->p.cursor === program_cursor,program_offers)
                p = program_cursor.program
                program_note = Dict{String,Any}("definition"=>p.definition,"publication"=>p.publication,"depth"=>p.depth,
                    "index"=>program_cursor.next_step,"length"=>length(p.steps),"training_events"=>p.sources,
                    "available_after"=>p.available_after,"ordinary_action"=>first(decision.ranked).action,
                    "baseline_action"=>baseline_action,"feedback"=>"withdrawn_before_unproved_step",
                    "observation_obligation"=>"rebind_required_program_inputs",
                    "withdrawn_suffix"=>collect(program_cursor.next_step:length(p.steps)))
                program_cursor = nothing
            end
        end
        tasks_started = time_ns()
        interventions = if object_probes
            intervention_offers(intervention_memory,click_scene,obs,decision.ranked,attempts;
                explore=!frozen,goal_learning=relation_goals,confirmed_count=count,
                agenda=relation_tasks ? relations : nothing,groups=decision.groups,
                meters,condition_view)
        end
        experiment_offers = if frozen
            NamedTuple[]
        else
            offered = object_probes ? mixed_prefix_experiments(experiments,obs.levels_completed,obs.available_actions,history;cell=live_history) : NamedTuple[]
            append!(offered,scheduled_experiments(experiments,decision.ranked,obs.available_actions,rec.before_ref;
                level=obs.levels_completed,history,cell=live_history))
        end
        context = relation_tasks ? relation_context(obs) : nothing
        circuit_designs = relation_tasks && haskey(backends,"circuit_query") ?
            evaluate_circuit_designs(responses,relations,context,decision,backends["circuit_query"];before_ref=rec.before_ref) : Dict()
        circuit_scores = circuit_design_scores(circuit_designs)
        circuit_offers = relation_tasks ? circuit_information_proposals(decision,circuit_scores,responses.scope;designs=circuit_designs) : NamedTuple[]
        relation_scores = comparable_circuit_design_scores(circuit_designs,circuit_scores)
        relation_comparison = isempty(relation_scores) ? nothing : Ref{Any}(nothing)
        relation_offers = if relation_tasks
            proposed = relation_experiments(relations,obs,decision,interventions,context;meters,
                uncertainty=relation_scores,
                circuit_ref=isnothing(relation_comparison) ? nothing : responses.scope,
                circuit_comparison=relation_comparison,
                history_model=history_experiment(responses,relations,context,obs.levels_completed;before_ref=rec.before_ref),
                frontier=exploration_frontier)
            append!(proposed,partition_experiments(relations,click_scene,obs,context,knowledge.receipt))
        end
        relation_policy = if relation_tasks && isnothing(relations.restart)
            relation_policy_choice(knowledge.policies,relation_policy_cursor,attempted_relation_policies,
                relations,obs,decision;meters,relation=relation_offers)
        end
        policy_gap = if !isnothing(relation_policy_cursor) && isnothing(relation_policy)
            prior = relation_policy_cursor
            policy_interface_gap(prior,obs,decision,relations)
        end
        if !isnothing(policy_gap) && isnothing(relations.restart)
            alternatives = filter(p->p !== relation_policy_cursor.policy,knowledge.policies)
            relation_policy = relation_policy_choice(alternatives,nothing,attempted_relation_policies,
                relations,obs,decision;meters,relation=relation_offers)
        end
        frontier = if relation_tasks && !isnothing(exploration_frontier)
            (;search=exploration_frontier,agenda=relations,observation=obs,decision,context)
        end
        policy_yield = !isnothing(policy_experiment_after) && !isnothing(relation_policy) &&
            isnothing(relation_policy_cursor)
        comparison_context = isnothing(effect_comparisons) ? nothing : (isnothing(context) ? relation_context(obs) : context)
        comparison = isnothing(effect_comparisons) ? nothing :
            next_effect_comparison(effect_comparisons,obs,decision.groups;context=comparison_context,confirmation)
        endpoint = relation_tasks ? transition_experiments(relations,obs,decision,context;service,before_ref=rec.before_ref) : NamedTuple[]
        declared_proofs=dispatch_proofs(backends,obs,rec.before_ref,factor_role_memo)
        contrast_rows = filter(row->row.separation>0,decision.ranked)
        open_questions = relation_tasks ? open_effect_questions(decision,knowledge.query_feedback) : ()
        repair_offers=frozen || isempty(knowledge.open_repairs) ? () :
            open_repair_offers(knowledge,decision,obs,history,meters,rec.before_ref)
        spatial_offer=spatial_choice
        arbitration = task_arbitration(item,spatial_choice,interventions,relation_offers,experiment_offers;contrast=contrast_rows,circuit=circuit_offers,qualify=p->declared_proofs(p).admitted,assess_use=declared_proofs,evidence_frame=last(obs.frames),
            program=false,program_offers,goal_offers,continuing_contact,open_questions,repair_offers,
            conditional=!isnothing(goal_cursor) || !isnothing(item.follow) ||
                get(something(policy_note,Dict()),"status",nothing) == "ready",
            object_probes,policy=isnothing(relation_policy) ? nothing : relation_policy.proposal,
            continuing_policy=!isnothing(relation_policy_cursor) && isnothing(policy_gap),policy_yield,frontier,confirmation,comparison,endpoint,service)
        prediction_started = time_ns()
        selected = arbitration.choice
        if !isnothing(comparison) && selected.action != comparison.action
            comparison = nothing
        end
        certified_repeat = !isnothing(confirmation) && selected.action == confirmation.action ? confirmation : nothing
        comparison_task = isnothing(comparison) ? nothing : comparison_record(comparison,obs)
        program_selected = !isnothing(arbitration.program_offer)
        goal_selected = !isnothing(arbitration.goal_offer)
        if goal_selected
            g = arbitration.goal_offer
            item,policy_note,goal_cursor = g.item,g.note,g.cursor
            hasproperty(g,:repair_cursor) && (program_cursor = g.repair_cursor)
        end
        if program_selected
            p = arbitration.program_offer
            item,program_note,program_cursor,program_forecast,program_attempt = p.item,p.note,p.cursor,p.forecast,p.attempt
            if hasproperty(item,:program_numeric_probe)
                program_note["numeric_step"] = program_numeric_contract(item,rec.before_ref)
            end
            if !isnothing(program_forecast)
                hasproperty(program_forecast,:contact_target) && (spatial_choice = nothing)
                if !goal_selected
                    goal_cursor = nothing
                    policy_note = nothing
                end
            end
        end
        relation_choice = selected.source == :frontier ? arbitration.frontier_task : arbitration.relation_offer
        if selected.action != item.action || (!program_selected && !goal_selected && selected.source != :base)
            choice = findfirst(row->row.action == selected.action,decision.ranked)
            if isnothing(choice)
                push!(decision.ranked,decision.evaluate_action(selected.action))
                sort!(decision.ranked;by=row->row.rank,alg=Base.Sort.MergeSort)
                choice = findfirst(row->row.action == selected.action,decision.ranked)
            end
            item = merge(decision.ranked[choice],(reason=selected.reason,))
        end
        if !isnothing(spatial_choice) && selected.action != Dict("id"=>spatial_choice.id)
            spatial_choice = nothing
        end
        if !goal_selected && :base ∉ arbitration.sources
            policy_note = nothing
            goal_cursor = nothing
        end
        experiment = arbitration.experiment_offer
        intervention = arbitration.intervention_offer
        object_probes && (intervention = executed_intervention(intervention,click_scene,item.action))
        intervention_goal = isnothing(intervention) ? nothing : intervention.goal
        (:relation_policy in arbitration.sources) || (relation_policy = nothing)
        circuit_index = findfirst(c->c.action==selected.action,circuit_offers)
        circuit_offer = isnothing(circuit_index) ? nothing : circuit_offers[circuit_index]
        served_circuit = !isnothing(circuit_offer) && any(p->p.source==:circuit && p.action==selected.action &&
            p.question in arbitration.served,arbitration.candidates)
        relation_proposal = if relation_tasks
            if !isnothing(relation_policy)
                relation_policy.proposal
            elseif served_circuit && arbitration.choice.source==:circuit
                circuit_offer
            elseif !isnothing(relation_choice) && relation_choice.action == selected.action
                relation_choice
            else
                tests = isnothing(intervention) ? nothing : get(intervention,:tests,nothing)
                isnothing(tests) && (tests = prepare_relation_tests(relations,context,obs,decision.groups,
                    item.action;meters,condition_view))
                isempty(tests) ? nothing : (action=item.action,intent=:apply_relation,tests,reads=String[],obligation=nothing)
            end
        end
        required_endpoint=selected.source==:public_goal && endpoint_preparation_note(policy_note)
        if relation_tasks
            relation_proposal = bind_transition_trials(relations,relation_proposal,obs,item.action,decision.groups;
                context,before_ref=rec.before_ref,required_endpoint=required_endpoint || :endpoint in arbitration.sources)
        end
        relation_proposal = bind_relation_reads(relations,relation_proposal,obs,item.action)
        checked = isnothing(relation_proposal) ? (role=nothing,resource=nothing) : declared_proofs(relation_proposal)
        role_proof,resource_proof = checked.role,checked.resource
        relation_task = isnothing(relation_proposal) ? nothing : relation_task_record(relation_proposal)
        task = advancement_task(learned_goal,visual,spatial,obs,spatial_choice)
        policy_task = policy_task_record(selected_policy,learned_goal,spatial_choice)
        isnothing(policy_task) || (policy_task = merge(policy_task,(use_scope=policy_scope,)))
        plan_reads = isnothing(goal_cursor) ? String[] : reduce(vcat,
            (recovery_reads(rec,model) for model in knowledge.active if haskey(goal_cursor.node.dependencies,model.rule.id));
            init=String[])
        isnothing(live_history) || append!(plan_reads,live_history.reads)
        for p in arbitration.candidates
            p.source==:relation && p.action==item.action && p.question in arbitration.served || continue
            if p.reason=="distinguish_changed_context"
                union!(plan_reads,last(p.subject).reads)
            elseif p.reason=="prepare_history_response"
                union!(plan_reads,history_preparation_reads(last(p.subject),rec.before_ref))
            end
        end
        isnothing(task) || append!(plan_reads,task.reads)
        isnothing(policy_task) || append!(plan_reads,policy_task.reads)
        isnothing(intervention_goal) || append!(plan_reads,intervention_goal.reads)
        if !isnothing(experiment)
            for d in experiment.duties
                purpose=get(d.proposal,:obligation,nothing)
                isnothing(purpose) || push!(plan_reads,purpose.baseline_event)
            end
        end
        for binding in arbitration.program_binding_offers
            union!(plan_reads,binding.note["event_reads"])
        end
        isnothing(policy_counterexample) || push!(plan_reads,policy_counterexample.event)
        isnothing(policy_note) || append!(plan_reads,get(policy_note,"event_reads",String[]))
        policy_yield && push!(plan_reads,policy_experiment_after)
        if program_selected
            program = program_cursor.program
            append!(plan_reads,program.sources)
            isnothing(program.available_after) || push!(plan_reads,program.available_after)
            application = something(get(item,:program_application,nothing),(;))
            append!(plan_reads,(r.event for r in get(application,:shared_inputs,())))
            role=get(program_note,"command_role_read",nothing)
            isnothing(role) || append!(plan_reads,[role.before,role.event])
            numeric_program_step = get(program_note,"numeric_step",nothing)
            if !isnothing(numeric_program_step)
                append!(plan_reads,numeric_program_step.reads)
            end
            if !isnothing(program_forecast)
                if hasproperty(program_forecast,:regression)
                    append!(plan_reads,program_forecast.regression.reads)
                end
                for step in program_forecast.path
                    append!(plan_reads,recovery_reads(rec,step.item.chosen.model))
                    append!(plan_reads,step.item.projection_contract.reads)
                    append!(plan_reads,step.successor.coverage.reads)
                end
                if !isnothing(program_forecast.continuation)
                    rules = Set(step["rule"] for step in program_forecast.continuation)
                    for model in knowledge.active
                        model.rule.id in rules && append!(plan_reads,recovery_reads(rec,model))
                    end
                end
            end
        end
        projected = item.projection_contract
        projection_choice = item.chosen
        if isnothing(projected) && !isnothing(item.projection_probe)
            projection_choice,projected = item.projection_probe
        elseif isnothing(projected) && !isnothing(projection_choice) &&
                (composing || !isnothing(spatial) || programs_pending)
            projected = projected_contract(knowledge.projections,projection_choice,last(obs.frames),history;action=item.action,public_input=obs)
        end
        if !isnothing(projected)
            append!(plan_reads,[projected.training;projected.reads])
        end
        claims = [q for group in item.forecasts for q in group.claims]
        for claim in claims
            append!(plan_reads,claim.reads)
        end
        prediction = predict_public(rec,item;plan_reads,intervention_goal)
        if program_selected && hasproperty(item,:program_probe)
            prediction = freeze_program_probe(rec,item,plan_reads,prediction)
            if haskey(program_note,"numeric_step")
                prediction.payload["predicted_values"]["program-numeric-step"] = program_note["numeric_step"]
                push!(prediction.payload["query_scope"],"program-numeric-step")
                sort!(prediction.payload["query_scope"])
            end
        end
        if !isempty(claims)
            if isnothing(prediction)
                prediction = (before_ref=rec.before_ref,payload=Dict{String,Any}(
                    "model_version"=>"competing-effects-" * content_hash(JSON.json(sort!(unique(q.definition for q in claims)))),
                    "binding"=>[],"action"=>item.action,"guard_truth"=>"unknown","query_scope"=>String[],
                    "predicted_values"=>Dict{String,Any}(),"event_reads"=>unique([rec.before_ref;plan_reads]),
                    "enumeration_complete"=>false,"assumptions"=>["unverified_competing_effects"]))
            end
            freeze_effect_values!(prediction.payload["predicted_values"],item.forecasts)
            prediction.payload["query_scope"] = sort!(collect(keys(prediction.payload["predicted_values"])))
        end
        isnothing(relation_task) || (prediction = relation_prediction(rec,item,prediction,relation_task;role_proof,resource_proof))
        conditional_response = isnothing(effect_comparisons) ? nothing :
            controlled_response(effect_comparisons,obs,item.action;state_history=effect_history)
        isnothing(conditional_response) || (prediction = add_response_prediction(rec,item,prediction,"controlled-response",conditional_response))
        isnothing(comparison_task) || (prediction = add_response_prediction(rec,item,prediction,"repeat-response",comparison_task))
        if !isnothing(spatial_choice)
            reads = unique([rec.before_ref;spatial_choice.reads])
            spatial_version = "spatial-" * content_hash(JSON.json(spatial_choice))
            if isnothing(prediction)
                prediction = (before_ref=rec.before_ref,payload=Dict{String,Any}(
                    "model_version"=>spatial_version,
                    "binding"=>[], "action"=>item.action,"guard_truth"=>"unknown",
                    "query_scope"=>String[],"predicted_values"=>Dict{String,Any}(),
                    "event_reads"=>reads,"enumeration_complete"=>false,
                    "assumptions"=>[item.reason]))
            else
                prediction.payload["event_reads"] = unique([prediction.payload["event_reads"];reads])
            end
            prediction.payload["spatial_experiment"] = spatial_choice
            prediction.payload["spatial_model_version"] = spatial_version
            if !isnothing(get(spatial_choice,:expected,nothing))
                prediction.payload["predicted_values"]["visual_signal"] = spatial_choice.expected
                prediction.payload["query_scope"] = sort!(collect(keys(prediction.payload["predicted_values"])))
            end
        end
        id = command_id(rec.next_sequence)
        plan = selected.source == :repeat_confirmation || !isnothing(comparison) || composing || required_endpoint || program_selected ||
            isnothing(config.planning) || isnothing(item.follow) ? nothing :
            propose_condition_plan(item,id)
        if !isnothing(plan)
            policy_note = Dict("operation"=>"freeze_projected_policy","status"=>"ready",
                "goal"=>"observed_condition_then_bound_effect","first"=>item.action,
                "next"=>plan.target.action,"dependencies"=>plan.policy.dependencies)
        end
        finished_decision = time_ns()
        timing_seconds = (observation=(ranking_started-decision_started)/1e9,
            action_ranking=(spatial_started-ranking_started)/1e9,
            goal_and_spatial_planning=(programs_started-spatial_started)/1e9,
            program_selection=(tasks_started-programs_started)/1e9,
            task_arbitration=(prediction_started-tasks_started)/1e9,
            action_binding_and_prediction=(finished_decision-prediction_started)/1e9)
        decision_record = Dict("command_id"=>id,"before_ref"=>rec.before_ref,"action"=>item.action,
            "reason"=>item.reason,"tried_after_previous"=>get(attempts,action_key(item.action),0),
            "decision_seconds"=>(finished_decision-decision_started)/1e9,
            "confirmed_to_decision_seconds"=>(finished_decision-ready_at)/1e9,
            "timing_seconds"=>timing_seconds,
            "candidates"=>[Dict("action"=>x.action,"reason"=>x.reason,"rank"=>x.rank,
                "relation_reads"=>x.relation_reads,"projection_conflicts"=>x.projection_conflicts) for x in decision.ranked],
            "coordinate_domain"=>Dict("visible_candidates"=>decision.click_count,
                "protocol_points"=>6 in obs.available_actions ? 4096 : 0,
                "attempted"=>sum(key[1] == 6 for key in keys(attempts);init=0)))
        if relation_tasks
            decision_record["context_coverage"] = frozen_context_coverage(exploration_frontier,relations,obs)
            history_prediction = freeze_history_prediction(responses,relations,context,item.action,rec.before_ref,id;
                selected_ticket=history_dispatch_ticket(arbitration))
            isnothing(history_prediction) || (decision_record["history_prediction"] = history_prediction)
        end
        if relation_tasks && haskey(backends,"circuit_query")
            circuit_prediction = freeze_circuit_prediction(responses,relations,context,decision,item,
                backends["circuit_query"],rec.before_ref,id,circuit_designs)
            isnothing(circuit_prediction) || (decision_record["circuit_prediction"] = circuit_prediction)
        end
        if !isempty(shared_goals)
            alternatives=NamedTuple[]
            for offered in goal_offers
                goal_info=get(offered.note,"goal",nothing)
                goal_info isa AbstractDict && get(goal_info,"relation",nothing)=="public_advancement" || continue
                push!(alternatives,(;definition=goal_info["definition"],kind=:atom,action=offered.item.action,
                    operation=offered.note["operation"],reads=get(offered.note,"event_reads",String[])))
            end
            for offered in program_offers
                goal_info=get(something(offered.forecast,(;)),:public_goal,nothing)
                isnothing(goal_info) && continue
                push!(alternatives,(;definition=goal_info.definition,kind=:program,action=offered.item.action,
                    operation=offered.forecast.contract,program=offered.cursor.program.definition,reads=offered.forecast.regression.reads))
            end
            decision_record["goal_producers"]=(;before_ref=rec.before_ref,goals=goal_query_record.(shared_goals),alternatives)
        end
        if !isnothing(live_history)
            decision_record["state_definition"] = live_history
        end
        decision_record["adopted_proofs"] = adopted_control_proofs(selected,item,rec.before_ref,policy_note,relation_task)
        if !isempty(decision_record["adopted_proofs"])
            isnothing(prediction) && error("Adopted control has no frozen prediction")
            for proof in decision_record["adopted_proofs"]
                prediction.payload["predicted_values"]["control-proof-" * proof.query_ref] = proof
            end
            prediction.payload["query_scope"] = sort!(collect(keys(prediction.payload["predicted_values"])))
        end
        spatial_probe=isnothing(spatial_offer) || item.action!=Dict("id"=>spatial_offer.id) ? nothing :
            spatial_probe_contract(spatial,spatial_offer,obs,rec.before_ref)
        prefix_queries=freeze_prefix_responses(rec.store,relations,experiment,item,obs,rec.before_ref;cell=live_history)
        contracts = freeze_question_contracts(arbitration,item,rec.before_ref,decision_record["adopted_proofs"],relation_task;
            circuit=get(decision_record,"circuit_prediction",nothing),history=get(decision_record,"history_prediction",nothing),
            program_numeric=isnothing(program_note) ? nothing : get(program_note,"numeric_step",nothing),spatial_probe,prefix_queries)
        if !isempty(contracts)
            if isnothing(prediction)
                prediction = (before_ref=rec.before_ref,payload=Dict{String,Any}("model_version"=>"public-question",
                    "binding"=>[],"action"=>item.action,"guard_truth"=>"unknown","query_scope"=>String[],
                    "predicted_values"=>Dict{String,Any}(),"event_reads"=>unique([rec.before_ref;plan_reads]),
                    "enumeration_complete"=>false,"assumptions"=>["open_public_question"]))
            end
            for key in ("circuit_prediction","history_prediction")
                haskey(decision_record,key) || continue
                prediction.payload["predicted_values"][key] = decision_record[key].digest
            end
            for c in contracts
                prediction.payload["predicted_values"]["question-" * c.question] = c
                if hasproperty(c,:repair_probe)
                    r=c.repair_probe.request
                    union!(prediction.payload["event_reads"],[r.event,r.before])
                    for port in c.repair_probe.ports
                        union!(prediction.payload["event_reads"],port.reads)
                    end
                end
                hasproperty(c,:evidence) && union!(prediction.payload["event_reads"],c.evidence.reads)
                hasproperty(c,:spatial_probe) && union!(prediction.payload["event_reads"],c.spatial_probe.reads)
                public_query=get(c,:public_query,nothing)
                if !isnothing(public_query) && public_query.kind==:delayed_response
                    public_query.prefix==rec.before_ref || error("Follow-up question changed its original prefix")
                    union!(prediction.payload["event_reads"],[public_query.prefix_before,public_query.prefix])
                elseif !isnothing(public_query) && public_query.kind in (:rebound_response,:prefix_contrast_response)
                    public_query.before==rec.before_ref || error("Paired question changed its original binding")
                    union!(prediction.payload["event_reads"],public_query.reads)
                end
                if hasproperty(c,:observation) && hasproperty(c.observation,:readings)
                    union!(prediction.payload["event_reads"],c.observation.reads)
                    for m in item.meter_predictions
                        haskey(c.observation.readings,m.id) || continue
                        prediction.payload["predicted_values"]["meter-"*m.id]=m
                    end
                end
            end
            prediction.payload["query_scope"] = sort!(collect(keys(prediction.payload["predicted_values"])))
        end
        decision_record["question_contracts"] = contracts
        decision_record["pending_before"] = sort!(collect(keys(service.pending)))
        if !isempty(item.forecasts)
            decision_record["effect_declarations"] = claims
        end
        comparisons = [(;row.action,row.role_comparisons) for row in decision.ranked if !isempty(row.role_comparisons)]
        isempty(comparisons) || (decision_record["competing_bindings"] = comparisons)
        isnothing(certified_repeat) || (decision_record["repeat_confirmation"] = certified_repeat)
        isnothing(conditional_response) || (decision_record["controlled_response"] = conditional_response)
        if !isnothing(comparison_task)
            decision_record["effect_comparison"] = merge(comparison_task,(;baseline=arbitration.without_comparison.action))
        end
        isnothing(policy_note) || (decision_record["policy"] = policy_note)
        isnothing(task) || (decision_record["relation_task"] = task)
        if relation_tasks
            decision_record["grounding_read"] = (event=knowledge.receipt.event,
                response_blob=entry.event["response_blob"])
            if served_circuit
                decision_record["circuit_experiment"] = (;circuit_offer.action,circuit_offer.information,circuit_offer.obligation,
                    without_circuit=arbitration.without_circuit.action,
                    comparison=circuit_comparison_receipt(arbitration,circuit_designs))
            end
            if !isnothing(relation_comparison) && !isnothing(relation_comparison[])
                decision_record["circuit_relation_order"]=(;relation_comparison[]...,
                    designs=[circuit_designs[action_key(row.action)] for row in relation_comparison[].rows])
            end
            decision_record["task_arbitration"] = (;arbitration.choice,arbitration.baseline,arbitration.candidates,arbitration.round,
                arbitration.ready,arbitration.served,arbitration.blocked,arbitration.endpoint_blocked,arbitration.control_blocked,arbitration.repair_blocked,arbitration.repair_questions,
                arbitration.history_continuations,arbitration.history_starts,arbitration.shared_context_questions,
                program_binding_questions=[b.question for b in arbitration.program_binding_offers],arbitration.service_index)
            isnothing(relation_task) || (decision_record["public_relation_task"] = relation_task)
            isnothing(role_proof) || (decision_record["factor_role_proof"] = role_proof)
            isnothing(resource_proof) || (decision_record["resource_constraint_proof"] = resource_proof)
            isnothing(policy_gap) || (decision_record["relation_policy_gap"] = policy_gap)
            policy_yield && (decision_record["exploration_after_policy"] = policy_experiment_after)
        end
        if !isnothing(relation_policy)
            policy = relation_policy.cursor.policy
            decision_record["relation_policy"] = (;definition=policy.definition,
                definitions=policy.body["definitions"],policy.publication,policy.available_after,
                policy.training,structure=policy.body["structure"],branches=relation_policy.branches,
                purpose=relation_policy.cursor.purpose,
                baseline_action=arbitration.baseline.action,changed_action=item.action != arbitration.baseline.action)
        end
        isnothing(policy_task) || (decision_record["learned_policy"] = policy_task)
        isnothing(intervention) || (decision_record["intervention"] = intervention_record(intervention,rec.before_ref))
        isnothing(spatial_choice) || (decision_record["spatial_experiment"] = spatial_choice)
        if !isnothing(spatial_baseline) && spatial_baseline != spatial_choice
            decision_record["spatial_baseline"] = spatial_baseline
        end
        isnothing(item.experiment) || (decision_record["experiment"] = item.experiment)
        if !isnothing(experiment)
            decision_record["experiment_obligation"] = merge(Base.structdiff(experiment,(;preview=nothing,duties=nothing)),
                (;duties=[(;d.question,obligation=get(d.proposal,:obligation,nothing)) for d in experiment.duties]))
        end
        isnothing(visual) || (decision_record["site_surveys"] = take_site_surveys!(visual))
        isnothing(program_note) || (decision_record["program"] = program_note)
        if !isnothing(projected)
            decision_record["projection"] = projection_record(projected,last(obs.frames))
        end
        isnothing(inflight) || (decision_record["pending_learning_job"] = basename(inflight.job))
        if !isnothing(item.chosen)
            model = item.chosen.model
            decision_record["mechanism_version"] = active_id(model)
            decision_record["binding_views"] = binding_view.(model.rule.effects)
            decision_record["condition_atoms"] = predicate_record.(model.condition.atoms)
            decision_record["relations"] = [predicate_record(p) for term in model.condition.atoms for p in guard_leaves(term) if inner_predicate(p) isa RelationPredicate]
            relation_macros = [ref for term in model.condition.atoms for p in guard_leaves(term) if inner_predicate(p) isa RelationPredicate for ref in inner_predicate(p).macro_refs]
            decision_record["definition_refs"] = unique([model.rule.references;relation_macros])
        end
        if program_selected
            decision_record["definition_refs"] = unique([get(decision_record,"definition_refs",String[]);program_cursor.program.definition])
        end
        if !isnothing(policy_task)
            decision_record["definition_refs"] = unique([get(decision_record,"definition_refs",String[]);
                policy_task.definition])
        end
        if !isnothing(relation_policy)
            decision_record["definition_refs"] = unique([get(decision_record,"definition_refs",String[]);
                relation_policy.cursor.policy.body["definitions"]])
        end
        if !isnothing(policy_counterexample)
            decision_record["policy_counterexample"] = policy_counterexample
            policy_counterexample = nothing
        end
        decision_digest = atomic_json(store_path(rec.store,"decisions",id * ".json"),decision_record;digest=true)
        state = current_state()
        receipt = receipt_dispatch_inputs(decision_record,decision_digest,rec.before_ref,prediction,arbitration.choice)
        cognitive_independence=independent_action_scope(entry,intervention_closure,decision_record,receipt,arbitration.choice,contracts)
        if isnothing(cognitive_independence) && !isempty(intervention_closure.unfinished)
            resume_closed_source_fits!(rec.store,entry,state,commit_intervention)
        end
        decision_input = (;groups=decision.groups,ranked=[(;p.action) for p in decision.ranked])
        service_ticket = (;receipt.choice,arbitration.round,arbitration.ready,arbitration.served,arbitration.blocked,
            arbitration.endpoint_blocked,arbitration.control_blocked,arbitration.repair_blocked,arbitration.repair_bindings,arbitration.program_binding_offers,contracts)
        ticket = (;kind=:action,before=rec.before_ref,item=receipt_action_item(item),program_selected,program_attempt,relation_policy,
        receipt.decision_record,receipt.decision_sha256,receipt.fit_format,confirmation,
        certified_repeat,comparison,experiment,intervention,spatial_choice,visual_ticket,
        relation_proposal,policy_gap,projected,projection_choice,program_note,program_forecast,
        contact_domain,plan,policy_note,goal_cursor,policy_task,comparison_context,
        conditional_response,effect_history,receipt.read_events,task,decision=decision_input,
            arbitration=service_ticket,cognitive_independence)
        checkpoint(entry,ticket)
        settled = dispatch_cognitive_action!(rec,entry,state,ticket,prediction,config,responses,backends;
            frozen,commit=commit_intervention)
        isnothing(settled) && break
        (;entry,count,continuation,goal_pending,contact_pending,program_cursor,policy_needs_review,
        pending_policy,policy_counterexample,relation_policy_cursor,policy_experiment_after,spatial,
        spatial_origin,consumed_depth) = settled
        resume_closed_source_fits!(rec.store,entry,current_state(),commit_intervention;except=entry.event["event_id"])
        ready_at = time_ns()
        if !frozen && isnothing(inflight)
            count_for_batch = config.learning["batch_confirmed_events"]
            prepared = nothing
            if !isnothing(pending_synthesis) && istaskdone(pending_synthesis.task)
                proposal = fetch(pending_synthesis.task)
                if !isnothing(proposal)
                    prepared = prepare_policy_learning!(knowledge,config,rec.store,repo_root,
                        pending_synthesis.agenda;entries=pending_synthesis.entries,
                        completed=submitted_policies,proposal,live_agenda=relations)
                end
                pending_synthesis = nothing
            end
            if isnothing(prepared) && isnothing(pending_synthesis) && sequence_enabled &&
                    relation_tasks && last_job != :policy && count-last_relation_policy_check >= count_for_batch
                if haskey(backends,"policy_synthesis")
                    worker = backends["policy_synthesis"]
                    known = Set{String}(policy.body["scope"] for policy in knowledge.policies
                        if haskey(policy.body,"tree"))
                    inputs = freeze_policy_inputs(relations,sequence_events)
                    snapshot = rec.before_ref
                    source = (;inputs...,known,snapshot)
                    save_learning_input(rec.store,store_path(rec.store,"learning","policy-inputs",snapshot*".json"),source)
                    pending_synthesis = start_policy_synthesis(source,worker)
                else
                    prepared = prepare_policy_learning!(knowledge,config,rec.store,repo_root,relations;
                        entries=sequence_events,completed=submitted_policies)
                end
                last_relation_policy_check = count
            end
            if isnothing(prepared) && sequence_enabled && relation_goals && !isnothing(visual) && policy_needs_review
                prepared = prepare_policy_learning!(knowledge,config,rec.store,repo_root,visual;
                    completed=submitted_policies)
                policy_needs_review = false
            end
            if !isnothing(prepared)
                push!(submitted_policies,prepared.key)
                last_job = :policy
            end
            if isnothing(prepared) && sequence_enabled && last_job == :effect &&
                    count-last_sequence_check >= count_for_batch
                closed = compile_sequence_corpus([sequence_events];observations=knowledge.observations,
                    close_revisits=true)
                last_sequence_check = count
                corpus = next_program_corpus(closed,sequence_events,knowledge.observations,submitted_programs,completed_cohorts)
                if !isnothing(corpus) && !isempty(corpus.programs) && program_corpus_key(corpus) ∉ submitted_programs
                    prepared = prepare_program_learning!(knowledge,config,rec.store,repo_root,corpus)
                    push!(submitted_programs,prepared.key)
                    last_job = :program
                end
            end
            if isnothing(prepared) && last_job != :relation
                prepared = prepare_relation_learning!(knowledge,config,rec.store,repo_root)
                isnothing(prepared) || (last_job = :relation)
            end
            if isnothing(prepared) && length(pairs) >= count_for_batch
                batch = pairs[1:count_for_batch]
                deleteat!(pairs,1:count_for_batch)
                prepared = prepare_effect_learning!(knowledge,config,rec.store,batch,repo_root)
                last_job = :effect
            end
            if !isnothing(prepared)
                job = (; kind=last_job, job=prepared.job, prepared)
                if background
                    save_learning_input(rec.store,joinpath(job.job,"frozen-consumer.json"),
                        (;job.kind,manifest=content_hash(read(joinpath(job.job,"input","manifest.json"))),
                        input=Base.structdiff(prepared,(;job=nothing))))
                    inflight = job
                else
                    status = wait_worker(job.job,store_path(rec.store))
                    collect_online_job!(knowledge,config,rec,job,status,publications,program_jobs,completed_cohorts;
                        live_agenda=relations)
                end
            end
        end
    end
    resume_closed_source_fits!(rec.store,entry,current_state(),commit_intervention)
    checkpoint(entry)
    stop_reason = rec.frozen ? "session_quarantined" : !public_budget_available(rec) ? "public_action_limit" : "online_loop_stopped"
    persist_effect_confirmation!(rec.store,interrupt_effect_confirmation!(confirmations,stop_reason;status=:blocked))
    if !isnothing(spatial) && !rec.frozen && !isnothing(rec.card_id)
        close_scorecard!(rec)
    end
    implicit_terminal_defer = !haskey(config.learning,"background_search") && isnothing(rec.limit) &&
        rec.observation.state in ("WIN","GAME_OVER")
    defer_tail = !frozen && (background || rec.frozen || implicit_terminal_defer)
    if !rec.frozen && !isnothing(inflight) &&
            (!defer_tail || isfile(joinpath(inflight.job,"worker-status.json")))
        status = wait_worker(inflight.job,store_path(rec.store))
        collect_online_job!(knowledge,config,rec,inflight,status,publications,program_jobs,completed_cohorts;
            live_agenda=relations)
        inflight = nothing
    end
    final = defer_tail ? (;publications=String[],pending=summarize_learning!(rec.store)) :
        finalize_learning!(knowledge,config,rec.store,pairs,repo_root;frozen)
    append!(publications,final.publications)
    sequence = nothing
    if sequence_enabled && !rec.frozen
        episodes = [sequence_events]
        corpus = compile_sequence_corpus(episodes;observations=knowledge.observations,close_revisits=true)
        artifact = store_path(rec.store,"learning","sequence-corpus.json")
        compiled = persist_sequence_corpus(episodes,artifact;corpus)
        tail = defer_tail ? nothing : next_program_corpus(corpus,sequence_events,knowledge.observations,submitted_programs,completed_cohorts)
        if !isnothing(tail) && !isempty(tail.programs) && program_corpus_key(tail) ∉ submitted_programs
            searched = train_program_corpus!(knowledge,config,rec.store,repo_root,tail;available_after=rec.before_ref)
            push!(program_jobs,searched)
            haskey(searched,"publication") && push!(publications,searched["publication"])
        end
        discovery_pending = defer_tail && !isempty(corpus.scopes)
        cohorts = discovery_pending ? Dict("discovery"=>"deferred","cutoff"=>rec.before_ref,
            "source_events"=>[item.event["event_id"] for item in sequence_events],"unsubmitted"=>nothing) :
            program_cohort_ledger(rec.store,corpus)
        atomic_json(store_path(rec.store,"learning","program-cohorts.json"),cohorts)
        sequence = merge(compiled,(search=isempty(program_jobs) ? nothing : last(program_jobs),jobs=program_jobs,
            pending_cohort_discovery=discovery_pending,unsubmitted_cohorts=cohorts["unsubmitted"]))
    end
    if defer_tail
        # Recovery can rebuild pending cohorts from the confirmed receipt ledger.
        if !isnothing(pending_synthesis)
            save_learning_input(rec.store,store_path(rec.store,"learning","deferred-policy-input.json"),
                (;pending_synthesis.agenda,pending_synthesis.entries,submitted=copy(submitted_policies)))
        end
        atomic_json(store_path(rec.store,"learning","deferred-tail.json"),(;
            status="deferred",reason=stop_reason,event=rec.before_ref,public_state=rec.observation.state,
            quarantined=rec.frozen,pending_events=final.pending,jobs=pending_learning_work(rec.store),
            pending_policy=!isnothing(pending_synthesis),
            pending_cohort_discovery=!isnothing(sequence) && sequence.pending_cohort_discovery,
            unsubmitted_cohorts=isnothing(sequence) ? 0 : sequence.unsubmitted_cohorts,
            sequence_sources=sequence_enabled ? [item.event["event_id"] for item in sequence_events] : String[]))
    end
    after_version = frozen ? frozen_knowledge_digest(knowledge) : nothing
    after_version == frozen_version || error("Frozen evaluation changed the mechanism")
    if frozen
        current = read_published_stitch(store_path(rec.store,"publication"))
        (isnothing(current) ? nothing : current.publication) ==
            (isnothing(frozen_publication) ? nothing : frozen_publication.publication) ||
            error("Frozen evaluation changed the publication")
    end
    projection_scopes = frozen ? length(knowledge.projections.scopes) :
        persist_projection_scopes!(rec.store,knowledge.projections)
    checkpoint(entry)
    outcome = (; actions=count, publications, state=rec.observation.state, models=length(knowledge.active),
        levels_completed=rec.observation.levels_completed, win_levels=rec.observation.win_levels,
        frozen_before=frozen_version, frozen_after=after_version, consumed_definition_depth=consumed_depth,
        pending_learning_events=final.pending,pending_program_jobs=pending_program_jobs(rec.store),
        projection_scopes,sequence,effect_confirmations=(groups=length(confirmations.groups),
            completed=Base.count(g->g.status == :completed,values(confirmations.groups)),
            unfinished=Base.count(g->g.status != :completed,values(confirmations.groups))))
    composing || return outcome
    truth = isnothing(goal) ? unknown_truth : goal_truth(goal,last(rec.observation.frames))
    return merge(outcome,(goal=truth == proven ? "observed" : truth == disproven ? "not_reached" : "unknown",))
end

function recover_learning!(store, config, repo_root)
    config.learning === nothing && error("The run does not have a learning policy")
    session = read_json(store_path(store,"learning","session.json"))
    sources = recover_run(store)
    restored = recover_cognitive_watermarks!(store,sources,config;frozen=session["frozen"])
    recover_effect_confirmations!(store,sources)
    prior = prior_trials(config)
    if isnothing(restored)
        knowledge = OnlineKnowledge()
        append!(knowledge.trials,prior.trials)
        merge!(knowledge.observations,prior.observations)
        replay_effects!(knowledge.observations,[sources])
        pairs = copy(prior.pairs)
        previous = nothing
        history = Int[]
        view = nothing
        limits = mechanism_limits(config)
        for item in sources
            register_evidence_obligation!(store,item; frozen=session["frozen"])
            action = item.observation.action
            current_view = if action["id"] == 0 && isnothing(item.event["before_ref"])
                receipt_regions(item)
            else
                receipt_regions(item;previous,previous_regions=view)
            end
            if action["id"] == 0
                empty!(history)
            elseif !session["frozen"]
                !isnothing(previous) && item.event["before_ref"] == previous.event["event_id"] ||
                    error("Recovered action lacks its observed preconditions")
                push!(pairs,(previous,item))
                from,to = trial_domain(previous.observation),trial_domain(item.observation)
                trial = PublicTrial(motion_example(previous,item;history,previous_regions=view),action,
                    knowledge.observations[item.event["event_id"]])
                destination = from == to ? knowledge.trials :
                    get!(Vector{PublicTrial},knowledge.trial_archive,(:transition,from,to))
                push!(destination,trial)
            end
            activate_trial_domain!(knowledge,item.observation,limits)
            view = current_view
            push!(history,action["id"])
            previous = item
        end
    else
        knowledge = restored.state.knowledge
        pairs = copy(prior.pairs)
        append!(pairs,[(a,b) for (a,b) in zip(sources,Iterators.drop(sources,1)) if b.observation.action["id"] != 0])
    end
    jobs = learning_jobs(store)
    knowledge.learning_jobs = isempty(jobs) ? 0 : parse(Int,split(basename(last(jobs)),'-')[2])
    records = Dict(item.event["event_id"]=>item for item in sources)
    for (before,after) in prior.pairs
        records[before.event["event_id"]] = before
        records[after.event["event_id"]] = after
    end
    cutoff = isempty(sources) ? nothing : last(sources).event["event_id"]
    if session["frozen"] && isfile(store_path(store,"learning","evaluation-boundary.json"))
        recover_program_jobs!(knowledge,config,store,repo_root,records,cutoff;published_only=true)
        return (;pending=summarize_learning!(store),programs=pending_program_jobs(store),
            cognition=isnothing(restored) ? nothing : restored.report)
    end
    isnothing(restored) && replay_projection_feedback!(knowledge.projections,store_path(store),sources,
        knowledge.observations,mechanism_limits(config).history_lengths)
    persist_projection_scopes!(store,knowledge.projections)
    by_event = Dict(pair[2].event["event_id"]=>pair for pair in pairs)
    attempted = Set{String}()
    for job in jobs
        batch_path = joinpath(job,"batch.json")
        isfile(batch_path) && isnothing(visible_assessment(job)) || continue
        batch = read_json(batch_path)
        input = joinpath(job,"input")
        if isdir(input) && !isfile(joinpath(input,"manifest.json"))
            learning_assessment!(job,batch,"input_interrupted")
            continue
        end
        ids = [row[2] for row in batch["inputs"]]
        online_learn!(knowledge,config,store,[by_event[id] for id in ids],repo_root; existing_job=job)
        union!(attempted,ids)
    end
    dispositions = learning_dispositions(store)
    outstanding = [pair for pair in pairs if let ref = pair[2].event["event_id"]
        ref ∉ attempted && !get(get(dispositions,ref,Dict()),"complete",false)
    end]
    for group in Iterators.partition(outstanding,config.learning["batch_confirmed_events"])
        online_learn!(knowledge,config,store,group,repo_root)
    end
    recover_program_jobs!(knowledge,config,store,repo_root,records,cutoff)
    deferred = store_path(store,"learning","deferred-tail.json")
    if isfile(deferred) && !session["frozen"]
        saved = read_json(deferred)
        saved["event"] == cutoff || error("Deferred learning cutoff differs from raw receipts")
        for work in get(saved,"jobs",[])
            name = work["job"]
            occursin(r"^job-[0-9]{6,}$",name) || error("Invalid deferred job identity")
            job = store_path(store,"learning",name)
            manifest = joinpath(job,"input","manifest.json")
            content_hash(read(manifest)) == work["manifest"] || error("Deferred search manifest changed")
            input = joinpath(job,"frozen-consumer.json")
            isfile(input) && isnothing(visible_assessment(job)) || continue
            frozen = load_learning_input(store,input)
            prepared = merge(frozen.input,(;job))
            prepared.snapshot == work["source"] || error("Deferred consumer changed evidence")
            status = wait_worker(job,store_path(store))
            if frozen.kind == :relation
                collect_relation_learning!(knowledge,store,prepared,status)
            elseif frozen.kind == :policy
                collect_policy_learning!(knowledge,store,prepared,status;available_after=cutoff,
                    live_agenda=isnothing(restored) ? nothing : restored.state.relations)
            else
                error("Unknown deferred consumer type")
            end
        end
        policy = store_path(store,"learning","deferred-policy-input.json")
        if get(saved,"pending_policy",false) && isfile(policy)
            input = load_learning_input(store,policy)
            prepared = prepare_policy_learning!(knowledge,config,store,repo_root,input.agenda;
                entries=input.entries,completed=input.submitted,live_agenda=isnothing(restored) ? input.agenda : restored.state.relations)
            if !isnothing(prepared)
                status = wait_worker(prepared.job,store_path(store))
                collect_policy_learning!(knowledge,store,prepared,status;available_after=cutoff,
                    live_agenda=isnothing(restored) ? input.agenda : restored.state.relations)
            end
            saved["pending_policy"] = false
        end
        refs = saved["sequence_sources"]
        if !isempty(refs)
            allunique(refs) && last(refs) == cutoff || error("Deferred sequence scope differs from raw receipts")
            events = [records[ref] for ref in refs]
            issorted([item.event["sequence"] for item in events]) ||
                error("Deferred sequence events are out of order")
            corpus = compile_sequence_corpus([events];observations=knowledge.observations,close_revisits=true)
            persist_sequence_corpus([events],store_path(store,"learning","sequence-corpus.json");corpus)
            submitted = Set{String}(keys(program_jobs_by_snapshot(store)))
            learned = Set{String}()
            while true
                tail = next_program_corpus(corpus,events,knowledge.observations,submitted,learned)
                (isnothing(tail) || isempty(tail.programs)) && break
                key = program_corpus_key(tail)
                key in submitted && break
                push!(submitted,key)
                result = train_program_corpus!(knowledge,config,store,repo_root,tail;available_after=cutoff)
                if !isnothing(result) && haskey(result,"cohort") && result["search_complete"] && !isempty(get(result,"programs",[]))
                    push!(learned,result["cohort"])
                end
            end
            cohorts = program_cohort_ledger(store,corpus)
            atomic_json(store_path(store,"learning","program-cohorts.json"),cohorts)
            saved["unsubmitted_cohorts"] = cohorts["unsubmitted"]
            saved["pending_cohort_discovery"] = false
        end
        saved["pending_events"] = summarize_learning!(store)
        saved["jobs"] = pending_learning_work(store)
        saved["status"] = isempty(saved["pending_events"]) && isempty(saved["jobs"]) &&
            isempty(pending_program_jobs(store)) && get(saved,"unsubmitted_cohorts",0)==0 ? "settled" : "deferred"
        atomic_json(deferred,saved)
    end
    if !isnothing(restored)
        checkpoint_cognition!(store,last(sources).event,(;run=(;state=restored.state,jobs=restored.jobs,ticket=restored.ticket,
            restored.track_source_prefix)),
            restored.build;response_refs=restored.response_refs,epoch=restored.epoch)
    end
    return (;pending=summarize_learning!(store),programs=pending_program_jobs(store),
            cognition=isnothing(restored) ? nothing : restored.report)
end


