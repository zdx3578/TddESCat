"""An effect port names one role in the same joint binding as the predicted effect."""
struct EffectPortPredicate <: MotionPredicate
    port::Int
    predicate::MotionPredicate
end

predicate_record(p::EffectPortPredicate) = Dict("kind"=>"effect_port","port"=>p.port,
    "predicate"=>predicate_record(p.predicate))
inner_predicate(p::EffectPortPredicate) = p.predicate
inner_predicate(p::MotionPredicate) = p

function effect_role(part)
    if !isnothing(part) && part.family in (:translation,:selection,:pigment)
        return (;binding=MotionBinding(part.basis,anchor(part.basis)),
            delta=part.family == :translation ? part.expected : (0,0))
    end
    return (;binding=nothing,delta=(0,0))
end

function effect_condition_value(atom,roles,default,frame,history,parts,transients,source)
    port = atom isa EffectPortPredicate ? atom.port : default
    role = isnothing(port) || !checkbounds(Bool,roles,port) ? effect_role(nothing) : roles[port]
    predicate = inner_predicate(atom)
    if predicate isa RelationPredicate
        return evaluate_relation_predicate(predicate,frame,role.binding,source)
    end
    return evaluate_predicate(predicate,frame,role.binding,role.delta,history,parts,transients)
end

function effect_condition_truth(atoms,fragments,frame,history;transients=nothing,source=nothing)
    isempty(atoms) && return proven
    roles = effect_role.(fragments)
    default = findfirst(p->!isnothing(p) && p.family == :translation,fragments)
    uncertain = false
    for atom in atoms
        truth = effect_condition_value(atom,roles,default,frame,history,nothing,transients,source)
        truth == disproven && return disproven
        uncertain |= truth == unknown_truth
    end
    return uncertain ? unknown_truth : proven
end

function effect_predicate_pool(rule,rows,chosen,support,limits)
    slots = findall(e->e.family in (:translation,:selection,:pigment),rule.effects)
    # Frame and history predicates still apply if all ports are numeric.
    isempty(slots) && push!(slots,1)
    default = findfirst(e->e.family == :translation,rule.effects)
    pool = Dict{String,MotionPredicate}()
    complete = true
    for slot in slots
        bindings = [trial.roles[slot].binding for trial in chosen]
        delta = rule.effects[slot].family == :translation ? Tuple(rule.effects[slot].values) : (0,0)
        generated = predicate_pool(rows,rule.effects[slot].template,delta;bindings,relative_support=support,
            context_radii=get(limits,:context_radii,(1,2,4)),allow_full_frame=get(limits,:allow_full_frame,true),
            history_lengths=get(limits,:history_lengths,(1,)))
        complete &= generated.complete
        for atom in generated.pool
            candidate = slot != default && atom isa Union{RelativeComponentColor,DestinationColor} ?
                EffectPortPredicate(slot,atom) : atom
            pool[predicate_key(candidate)] = candidate
        end
    end
    return (;pool=collect(values(pool)),complete,default)
end
