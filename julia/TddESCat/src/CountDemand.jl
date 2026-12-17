# Decision-local only. A negative answer to "needed now?" is not evidence
# against a guard. Never alter the learned guard or the proof of a program.
const COUNT_BRANCH_DEMAND=Base.ScopedValues.ScopedValue(false)

function count_display_scope(a,template)
    isnothing(a) && return nothing
    plan=a.projection
    length(plan.displays)==plan.bindings && plan.rejected==0 || return nothing
    matches=count_exclusions(CountDomain(MeterBinding[d.binding for d in plan.displays]),template)
    length(matches)==1 || return nothing
    reading=get(plan.templates,template,nothing)
    if isnothing(reading)
        # No invented zero for an unchecked or missing target.
        reading=project_meter_template(plan,template;record_rejection=false)
    end
    n,checked=reading
    checked || return nothing
    return (;meter=meter_identity(only(matches)),absent=iszero(n))
end

function count_branch_plan!(demand,p,model,a,digest,guards,condition,probe;work=nothing,frame=nothing)
    scope=count_display_scope(a,model.template)
    demand[]=(;channel=p.channel,scope,forms=length(p.alternatives),guards=length(guards),
        terms=isnothing(model.numeric) ? 0 : length(model.numeric.terms),
        hypotheses=isnothing(model.numeric) ? 0 : length(model.numeric.claims),
        representative=nothing,deferred=String[],separated=nothing)
    # Multiplicity can change the ranking of a contested port. Also retain
    # all original keys on recheck, recovery without a complete feedback
    # index, withdrawal or an ambiguous binding. A calibrated zero with an
    # unrelated lookalike outside the display is not an absent target.
    !isnothing(scope) && scope.absent && a.version==3 && !isnothing(a.digests) &&
        digest ∉ a.digests && get(a.channels,p.channel,0)==1 && p.scoped &&
        isnothing(p.joint_prediction) && isnothing(p.open_owner) && isempty(p.output_reads) &&
        length(guards)>1 && isempty(first(guards)) &&
        all(g->length(g)==1 && inner_predicate(only(g)) isa ComponentColor,Iterators.drop(guards,1)) &&
        !isempty(p.alternatives) && all(o->o.value===0 && option_applicability(o)===proven &&
            o.expression isa ScalarEffectExpression,p.alternatives) || return nothing
    # One probe per branch, even on fallback. A false branch needs two
    # semantics. A missing branch must not inherit a positive decision.
    isnothing(work) || bind_count_frame!(work,frame)
    evaluated=isnothing(work) ? map(g->only(probe(g)),guards) :
        map(g->checked_count_probe!(work,probe,g),guards)
    separated=count(b->b.truth!==proven,evaluated)
    demand[]=merge(demand[],(;separated))
    if iszero(separated) && all(b->isempty(b.relations),evaluated)
        witnesses=guard_witnesses(condition,first(guards))
        if all(g->guard_witnesses(condition,g)==witnesses,guards)
            ids=String[content_hash(JSON.json(Vector{UInt8},b.guard)) for b in evaluated]
            if allunique(ids)
                demand[]=merge(demand[],(;representative=first(ids),deferred=ids[2:end]))
            end
        end
    end
    return evaluated
end

# One cache belongs to one candidate and its immutable public frame. Only
# complete, single-port absolute colour predicates may read it. Never memoize
# answers across frames, relative bindings, evidence paths or relation readers.
const COUNT_GUARD_PLAN=Base.ScopedValues.ScopedValue(false)
mutable struct CountGuardWork
    answers::Dict{Tuple{Int,Pixel,Vector{Pixel},UInt8},NamedTuple}
    requests::Int
    hits::Int
    frame::Union{Nothing,Matrix{UInt8}}
end
CountGuardWork()=CountGuardWork(Dict(),0,0,nothing)

# Snapshot only on the first eligible group. Reusing a workspace on a changed
# public frame (including an in-place edit) must never inherit an earlier truth.
function bind_count_frame!(work,frame)
    isnothing(frame) && throw(ArgumentError("Missing public frame for guard probes"))
    if isnothing(work.frame) || work.frame != frame
        empty!(work.answers)
        work.frame=copy(frame)
    end
end

function checked_count_probe!(work,probe,g)
    isempty(g) && return only(probe(g))
    atom=only(g)
    p=inner_predicate(atom)
    work.requests+=1
    if !(atom isa ComponentColor || (atom isa EffectPortPredicate && atom.port==1)) || !(p isa ComponentColor)
        return only(probe(g))
    end
    key=(atom isa ComponentColor ? 0 : 1,p.at,p.offsets,p.pigment)
    prior=get(work.answers,key,nothing)
    if !isnothing(prior)
        work.hits+=1
        return prior
    end
    answer=only(probe(g))
    isempty(answer.relations) || error("Unexpected provenance on a pure component guard")
    return work.answers[key]=answer
end

# Relation atoms can produce an unknown number of legal guards. Never execute
# their generator to estimate the size of the generator itself.
function guard_obligation(guards,forms)
    for g in guards, atom in g
        inner_predicate(atom) isa RelationPredicate && return nothing
    end
    return Base.checked_mul(2forms,length(guards))
end

function begin_count_plan!(work,demand,p,model,a,digest,guards,condition,probe,frame)
    before=time_ns()
    raw=guard_obligation(guards,length(p.alternatives))
    requests,hits=work.requests,work.hits
    evaluated=count_branch_plan!(demand,p,model,a,digest,guards,condition,probe;work,frame)
    skipped=2length(p.alternatives)*length(demand[].deferred)
    attempted=isnothing(raw) ? nothing : raw-skipped
    actual=work.requests-requests
    forecast=(;raw,attempted,probes=actual,physical=actual-(work.hits-hits))
    return evaluated,merge(forecast,(preparation_ns=time_ns()-before,))
end
