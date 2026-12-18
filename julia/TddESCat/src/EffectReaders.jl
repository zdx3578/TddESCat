"""A public effect query uses zero-based response phases, never elapsed time.
`receipt` means *all supplied response frames*, not any intervening hidden frames.
"""
function effect_requirement(port,kind;reason,lower=nothing,upper=nothing,
                            window=kind==:maintain ? :receipt : :final,phases=())
    strict_integer(port) && port>0 && reason isa AbstractString && !isempty(reason) ||
        throw(ArgumentError("An effect needs a port and a purpose"))
    kind in (:exact,:threshold,:interval,:maintain) || throw(ArgumentError("Unknown effect use"))
    (kind==:exact ? isnothing(lower) && isnothing(upper) :
        strict_integer(lower) && (kind==:threshold ? isnothing(upper) :
        kind==:maintain && isnothing(upper) || strict_integer(upper) && lower<=upper)) ||
        throw(ArgumentError("Invalid effect bounds"))
    (window==:indexed ? !isempty(phases) && (kind==:maintain || length(phases)==1) &&
        all(i->strict_integer(i) && i>=0,phases) && all(diff(collect(phases)).==1) :
        isempty(phases) && window==(kind==:maintain ? :receipt : :final)) ||
        throw(ArgumentError("Expected a contiguous public response window"))
    return (;port,kind,reason,lower,upper,window,phases=Tuple(phases))
end

function effect_predicate(q,v)
    (isnothing(v) || q.kind==:exact) && return v
    strict_integer(v) || throw(ArgumentError("Expected a quantity on this effect port"))
    return v>=q.lower && (isnothing(q.upper) || v<=q.upper)
end

# A covered enclosure is enough for a threshold proof. A failing lower
# bound alone is not a reachable counterexample. Witnesses below come only
# from the invoked branch set or an actual sampled response, never endpoints
# inferred by widening an interval.
function quantity_range_answer(q,lo,hi)
    strict_integer(lo) && strict_integer(hi) && lo<=hi || throw(ArgumentError("Invalid range"))
    q.kind==:exact && return lo==hi ? lo : nothing
    lo>=q.lower && (isnothing(q.upper) || hi<=q.upper) && return true
    (hi<q.lower || !isnothing(q.upper) && lo>q.upper) && return false
    return nothing
end

function effect_port_values(evidence,e)
    joint=evidence.joint
    if joint.complete && !isempty(joint.rows)
        if hasproperty(first(joint.rows),:values)
            return [r.values[e.port] for r in joint.rows]
        end
        # Keep the other ports' indices. Distinct source rows can project
        # to the same observation here while differing at another port.
        start=1
        for i in 1:e.port-1
            start+=evidence.effects[i].family=="translation" ? 2 : 1
        end
        return e.family=="translation" ? [(r.row[start],r.row[start+1]) for r in joint.rows] :
            [r.row[start] for r in joint.rows]
    end
    !isnothing(e.expected) && return [e.expected]
    return [b.value for b in e.branches if b.applicable=="proven" && !isnothing(b.value)]
end

"""Project only after selecting a single compatible invocation. A local
answer does not imply an admissible joint action. A missing sibling does
not invalidate an independent, bound port. indices refer to complete joint
rows where available, otherwise to this port's applicable alternatives.
"""
function project_effect_readers(evidence,requirements)
    has_source=!isnothing(evidence.before_ref) && evidence.before_ref in evidence.reads
    bound=has_source && evidence.truth!="disproven" &&
        evidence.joint.gap ∉ ("duplicate_channel","inconsistent_joint_binding",
            "unresolved_joint_output","unresolved_joint_role_equality")
    values=Dict{Int,Any}()
    answers=map(requirements) do q
        e=evidence.effects[q.port]
        e.port==q.port && e.signature==dimension_material(getproperty(EFFECT_DIMENSIONS,Symbol(e.family))) ||
            throw(ArgumentError("Effect definition changed"))
        numeric=e.family in ("count","measurement")
        numeric || q.kind==:exact || throw(ArgumentError("Expected a quantity dimension"))
        if numeric && !isnothing(e.binding)
            e.binding.unit==e.signature.unit || throw(ArgumentError("Effect unit changed"))
        end
        active=bound && !isnothing(e.binding) && q.window==:final
        xs=active ? get!(() -> effect_port_values(evidence,e),values,q.port) : ()
        complete=active && e.complete && !isempty(xs)
        # Mark which candidate branches disagree with this predicate. It is
        # safe to reject an all-branches guarantee in this finite model but
        # not to infer that the next real observation will fail.
        failing=q.kind==:exact ? Int[] : [i for (i,x) in enumerate(xs) if !effect_predicate(q,x)]
        value=if complete
            if q.kind==:exact
                allequal(xs) ? first(xs) : nothing
            else
                isempty(failing) ? true : length(failing)==length(xs) ? false : nothing
            end
        end
        guarantee=q.kind==:exact || !complete ? nothing : isempty(failing)
        gap=!has_source ? :missing_prefix : isnothing(e.binding) ? :missing_binding :
            !bound ? :incompatible_binding : q.window!=:final ? :requires_phases :
            !complete ? :open_branch : isnothing(value) ? :different_answers : nothing
        (;requirement=q,complete,value,guarantee,failing,gap)
    end
    joint_complete=bound && evidence.joint.complete && !isempty(evidence.joint.rows) &&
        !isempty(answers) && all(a->a.complete,answers)
    return (;answers,joint_complete)
end

"""Settle precisely the requested response samples, preserving gaps. One
visible violation refutes maintenance even with other unread samples.
"""
function read_effect_samples(q,samples)
    n=length(samples)
    phases=q.window==:receipt ? (0:n-1) : q.window==:indexed ? q.phases : (n-1,)
    absent=Int[]
    failing=Int[]
    value=nothing
    for i in phases
        v=0<=i<n ? effect_predicate(q,samples[i+1]) : nothing
        if isnothing(v)
            push!(absent,i)
        elseif q.kind==:maintain
            v || push!(failing,i)
        else
            value=v
        end
    end
    if q.kind==:maintain
        value=!isempty(failing) ? false : !isempty(phases) && isempty(absent) ? true : nothing
    end
    return (;value,absent,failing)
end
