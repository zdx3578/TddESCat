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

function count_branch_plan!(demand,p,model,a,digest,guards,condition,probe)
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
    evaluated=map(g->only(probe(g)),guards)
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
