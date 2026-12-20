"""An effect port names one role in the same joint binding as the predicted effect."""
struct EffectPortPredicate <: MotionPredicate
    port::Int
    predicate::MotionPredicate
end

predicate_record(p::EffectPortPredicate) = Dict("kind"=>"effect_port","port"=>p.port,
    "predicate"=>predicate_record(p.predicate))
inner_predicate(p::EffectPortPredicate) = p.predicate
inner_predicate(p::MotionPredicate) = p

relation_guard_binding(predicate,role) = haskey(predicate.certificate,"count_domain") ?
    get(role,:relation_binding,nothing) : role.binding

function effect_role(part)
    if !isnothing(part) && part.family in (:translation,:selection,:pigment)
        binding=MotionBinding(part.basis,anchor(part.basis))
        return (;binding,relation_binding=binding,
            delta=part.family == :translation ? part.expected : (0,0))
    end
    if !isnothing(part) && part.family in (:count,:measurement) && hasproperty(part,:operand)
        operand = part.operand
        cells = reduce(vcat,operand.members;init=ColorCell[])
        binding = isempty(cells) ? nothing : MotionBinding(sort!(cells),anchor(cells))
        relation_binding = part.family == :count ? CountRelationBinding(operand.instance,operand.members,cells) : binding
        return (;binding,relation_binding,delta=(0,0),operand)
    end
    return (;binding=nothing,relation_binding=nothing,delta=(0,0))
end

function effect_role_query(family,role)
    if hasproperty(role,:operand)
        operand = role.operand
        support = isnothing(role.binding) ? ColorCell[] : role.binding.support
        input = family == :count ?
            (instance=operand.instance,count=operand.value,support=support) :
            (instance=operand.instance,value=operand.value)
        match = operand.instance
    else
        isnothing(role.binding) && return nothing
        input = role.binding.support
        match = anchor(input)
    end
    return (channel=effect_channel(family,match),binding=semantic_hash(input))
end

# The implicit mover is a port in the trained definition. A shorter, partial
# binding cannot select another mover just because it is visible now.
default_effect_port(parts) = any(isnothing,parts) ? nothing : findfirst(p->p.family==:translation,parts)

function slice_matches_port(rule,slot,effect)
    model = rule.effects[slot]
    effect.family == model.family && effect.values == model.values || return false
    if model.family == :measurement
        return !isnothing(model.measurement) && meter_identity(model.measurement)==effect.context.instance
    elseif model.family == :count
        return effect.context.prototype==model.template &&
            count_domain_ref(effect.context.domain,model.template)==count_domain_ref(model.count_domain,model.template)
    end
    shape_template(effect.before)==model.template || return false
    if model.family == :translation
        mover = count(e->e.family==:translation,@view rule.effects[1:slot])
        return checkbounds(Bool,rule.anchors,mover) && anchor(effect.before)==rule.anchors[mover]
    end
    return model.family != :pigment || model.position==anchor(effect.before)
end

"""Recover a uniquely bound source query with a separately witnessed, noninterfering write."""
function independent_effect_slice(rule,slot,record,source_frame)
    isnothing(record) && return nothing
    record.event_id==rule.training_event && record.action["id"]==rule.action_id || return nothing
    indices = findall(e->slice_matches_port(rule,slot,e),record.effects)
    length(indices)==1 || return nothing
    index = only(indices)
    effect = record.effects[index]
    isnothing(local_query_observation(record,effect)) && return nothing
    footprint = union(effect_points(effect.before),effect_points(effect.after),effect.changed)
    isempty(footprint) && return nothing
    for (i,other) in enumerate(record.effects)
        i==index && continue
        coupled = !isdisjoint(other.changed,footprint) ||
            !isdisjoint(effect.changed,union(effect_points(other.before),effect_points(other.after)))
        if effect.family==:count
            coupled |= any(s->!isempty(s) && shape_template(s)==effect.context.prototype,(other.before,other.after))
        end
        coupled && return nothing
    end
    entry = if effect.family==:translation
        isnothing(source_frame) && return nothing
        binding = MotionBinding(effect.before,anchor(effect.before))
        colors = destination_entry(source_frame,binding,Tuple(effect.values))
        isnothing(colors) && return nothing
        sort!(collect(colors))
    end
    return (;event=record.event_id,before=record.before_id,query=local_effect_key(effect),phase=record.frame_after,
        entry,reads=String[get(effect.context,:reads,String[])...])
end

# A changed relative placement invalidates the joint mechanism. An individual
# displacement can still be tested if both its original write and its new
# input/output footprint are independent of every other role. Re-check role
# uniqueness without using the failed spacing constraint as a selector.
function separated_motion_ports(rule,parts,frame,origin,action)
    n=length(parts)
    allowed=falses(n)
    !isnothing(origin) && !isnothing(action) && action_key(action)==action_key(origin.action) &&
        n>1 && n==length(rule.effects) && all(m->m.family==:translation && isnothing(m.output_relation),rule.effects) &&
        all(p->!isnothing(p) && p.family==:translation && !isnothing(p.expected),parts) || return allowed
    groups=public_components(frame)
    enclosed=[p.target for p in enclosure_pairs(groups)]
    occupied=Dict{Pixel,Int}()
    for (slot,(part,model)) in enumerate(zip(parts,rule.effects))
        candidates=model_candidates(model,groups,enclosed,nothing)
        allowed[slot]=length(candidates)==1 && only(candidates)==part.basis
        for (x,y,_) in part.basis
            for cell in ((x,y),(x,y).+part.expected)
                other=get!(occupied,cell,slot)
                if other!=slot
                    allowed[slot]=allowed[other]=false
                end
            end
        end
    end
    return allowed
end

function partial_effect_witness(part,model,frame,slice)
    (isnothing(part) || isnothing(slice)) && return nothing
    if part.family in (:translation,:pigment,:selection)
        isempty(part.basis) && return nothing
        all(c->checkbounds(Bool,frame,c[2]+1,c[1]+1) && frame[c[2]+1,c[1]+1]==c[3],part.basis) || return nothing
        if part.family == :translation
            haskey(part,:entry_alternatives) && return nothing
            colors = destination_entry(frame,effect_role(part).binding,part.expected)
            (isnothing(colors) || Set(slice.entry)!=colors) && return nothing
        elseif part.family == :pigment
            part.value==first(model.values) || return nothing
        elseif part.value==part.expected
            return nothing
        end
        return semantic_hash([string(part.family),part.basis,part.value])
    elseif part.family == :measurement
        read_meter(frame,part.binding)==part.basis || return nothing
        return semantic_hash([part.instance,part.basis])
    elseif part.family == :count
        (isnothing(part.expected) || part.expected>=0) && visible_support(frame,part.visibility) || return nothing
        return semantic_hash([part.instance,part.basis,part.token_support,part.visibility])
    end
    return nothing
end

"""Require an independently observable receipt for a partially bound joint query."""
function partial_receipt_observes(model,part,output,groups)
    isnothing(output) && return false
    (haskey(output.public_delta,"object_boundary") || haskey(output.public_delta,"levels_completed")) && return false
    # The all-visible query measures the component segmentation itself. Unexplained
    # changes elsewhere do not remove these pixels; model_count still checks visibility.
    part.family==:count && model.count_domain.include_displays && return true
    observed = filter(output.effects) do effect
        effect.family==part.family || return false
        part.family==:measurement && return effect.context.instance==part.instance
        part.family==:count && return effect.context.prototype==model.template &&
            count_domain_ref(effect.context.domain,model.template)==part.instance
        part.family==:selection && return effect.after==part.basis
        return effect.before==part.basis
    end
    if !isempty(observed)
        return length(observed)==1 && !isnothing(local_query_observation(output,only(observed)))
    end
    # A stationary endpoint needs an identified visible binding as well as a
    # complete interpretation of the queried area. Missing observations abstain.
    output.complete && isempty(output.alternatives) || return false
    if part.family==:measurement
        part.instance in output.uncertain_meters && return false
        any(b->meter_identity(b)==part.instance,output.live_meters) || return false
        box=part.binding.face.box
        return all(p->!(box.x-1<=p[1]<=box.x+box.width && box.y-1<=p[2]<=box.y+box.height),output.residual)
    elseif part.family==:count
        return isempty(output.residual)
    end
    part.basis in groups || return false
    required=effect_points(part.basis)
    if part.family==:translation
        dx,dy=part.expected
        shifted=Set((x+dx,y+dy) for (x,y) in required)
        return isdisjoint(union(required,shifted),output.residual)
    end
    return isdisjoint(required,output.residual)
end

function effect_condition_value(atom::CompetingGuards,roles,default,frame,history,parts,transients,source;available=nothing)
    answers = map(atom.alternatives) do terms
        values = [effect_condition_value(p,roles,default,frame,history,parts,transients,source;available) for p in terms]
        return disproven in values ? disproven : unknown_truth in values ? unknown_truth : proven
    end
    return guard_consensus(answers)
end

function effect_condition_value(atom,roles,default,frame,history,parts,transients,source;available=nothing)
    port = atom isa EffectPortPredicate ? atom.port : default
    if atom isa EffectPortPredicate && (!checkbounds(Bool,roles,port) || !isnothing(available) && !available[port])
        return unknown_truth
    end
    role = isnothing(port) || !checkbounds(Bool,roles,port) ? effect_role(nothing) : roles[port]
    predicate = inner_predicate(atom)
    if predicate isa RelationPredicate
        return evaluate_relation_predicate(predicate,frame,relation_guard_binding(predicate,role),source)
    end
    return evaluate_predicate(predicate,frame,role.binding,role.delta,history,parts,transients)
end

"""Enumerate conjunctions of typed guard interpretations on one joint role binding."""
function effect_guard_predictions(atoms,fragments,frame,history;transients=nothing,source=nothing,parts=nothing,
                                  default=default_effect_port(fragments))
    roles = effect_role.(fragments)
    available = .!isnothing.(fragments)
    options = map(atoms) do atom
        expression = inner_predicate(atom)
        if expression isa RelationPredicate
            slot = atom isa EffectPortPredicate ? atom.port : default
            binding = isnothing(slot) || !checkbounds(Bool,roles,slot) ? nothing : relation_guard_binding(expression,roles[slot])
            answers = relation_predictions(expression,frame,binding,source)
            function read(id)
                row = (;port=slot,definition=id,certificate=expression.certificate_sha,
                    truth=string(answers[id].verdict),support=isnothing(binding) ? nothing : binding.support)
                record=expression.certificate["candidates"][findfirst(==(id),expression.candidates)]
                application=get(record,"construction_method",nothing)
                if !isnothing(application)
                    row=merge(row,(methods=sort!(construction_method_calls(application["term"])),
                        method_reads=application["reads"]))
                    if haskey(application,"generation")
                        row=merge(row,(method_generation=application["generation"],))
                        if application["generation"]["kind"]=="first_generation"
                            generation=expression.certificate["guard_generation"]
                            origin=(scope=generation["scope"],operators=application["term"]["operators"])
                            ordering_reads=guard_ordering_reads(generation,application["generation"]["order"])
                            isempty(ordering_reads) || (origin=merge(origin,(;ordering_reads)))
                            row=merge(row,(method_origin=origin,))
                        end
                    end
                end
                hasproperty(answers[id],:count_reads) && (row=merge(row,(count_reads=answers[id].count_reads,)))
                hasproperty(answers[id],:join_reads) && (row=merge(row,(join_reads=answers[id].join_reads,)))
                hasproperty(answers[id],:guard_program) && (row=merge(row,(guard_program=answers[id].guard_program,)))
                if binding isa MotionBinding && !isnothing(binding.grouping)
                    return merge(row,(;binding.grouping))
                end
                return binding isa CountRelationBinding ? merge(row,(count_domain=binding.instance,members=binding.members)) : row
            end
            return [(;tree=(;port=slot,definition=id),truth=answers[id].verdict,
                read=read(id)) for id in sort!(collect(keys(answers)))]
        end
        return [(;tree=predicate_record(atom),
            truth=effect_condition_value(atom,roles,default,frame,history,parts,transients,source;available))]
    end
    return ((;guard=[r.tree for r in binding],relations=[r.read for r in binding if hasproperty(r,:read)],
        truth=any(r->r.truth==disproven,binding) ? disproven :
            any(r->r.truth==unknown_truth,binding) ? unknown_truth : proven)
        for binding in Iterators.product(options...))
end

function effect_condition_truth(atoms,fragments,frame,history;transients=nothing,source=nothing,
                                components=nothing,default=default_effect_port(fragments))
    isempty(atoms) && return proven
    roles = effect_role.(fragments)
    available = .!isnothing.(fragments)
    return bound_effect_condition_truth(atoms,roles,default,frame,history;transients,source,components,available)
end

function bound_effect_condition_truth(atoms,roles,default,frame,history;transients,source,components,available)
    uncertain = false
    for atom in atoms
        truth = effect_condition_value(atom,roles,default,frame,history,components,transients,source;available)
        truth == disproven && return disproven
        uncertain |= truth == unknown_truth
    end
    return uncertain ? unknown_truth : proven
end

# An audit may suppress this candidate family or a set of dimension
# names. Other literal generators and search budgets are unchanged.
function contrast_ablation(limits)
    omitted=get(limits,:contrast_ablation,nothing)
    isnothing(omitted) || omitted===:all || omitted isa AbstractSet{String} ||
        throw(ArgumentError("Expected :all or a set of contrast definition names"))
    return omitted
end

function effect_predicate_pool(rule,rows,chosen,support,limits;components=nothing,guard_keys=GuardKeys(),actions=nothing)
    slots = findall(e->e.family in (:translation,:selection,:pigment,:count,:measurement),rule.effects)
    # Frame and history predicates still apply if all ports are numeric.
    isempty(slots) && push!(slots,1)
    default = findfirst(e->e.family == :translation,rule.effects)
    pool = Dict{String,MotionPredicate}()
    origins = Dict{String,Vector{NamedTuple}}()
    complete = true
    for slot in slots
        bindings = [trial.roles[slot].binding for trial in chosen]
        effect=rule.effects[slot]
        delta = effect.family == :translation ? Tuple(effect.values) : (0,0)
        observed_deltas=effect.family==:translation && !isnothing(effect.output_relation) ?
            [trial.roles[slot].delta for trial in chosen] : nothing
        generated = predicate_pool(rows,effect.template,delta;bindings,relative_support=support,observed_deltas,components,guard_keys,
            context_radii=get(limits,:context_radii,(1,2,4)),allow_full_frame=get(limits,:allow_full_frame,true),
            history_lengths=get(limits,:history_lengths,(1,)))
        if !isnothing(actions) && !isempty(support) && any(r->r.verdict==disproven,chosen) &&
                contrast_ablation(limits)!==:all
            discover_contrasts!(rule,rows,chosen,actions,slot,limits) do p,proof
                candidate=slot==default || p.op==:command_count ? p : EffectPortPredicate(slot,p)
                key=guard_keys(candidate)
                pool[key]=candidate
                remember_contrast!(origins,key,proof,"joint")
            end
        end
        complete &= generated.complete
        for atom in generated.pool
            candidate = slot != default && atom isa Union{RelativeComponentColor,DestinationColor} ?
                EffectPortPredicate(slot,atom) : atom
            pool[guard_keys(candidate)] = candidate
        end
    end
    return (;pool=collect(values(pool)),complete,default,origins)
end
