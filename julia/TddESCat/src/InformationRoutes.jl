# Direct proposals, indirect relation order and history preference can share
# a model. Crossing them at one vote would leave a stale service round.
const INFORMATION_ROUTE_VERSION=1

function comparable_information(rows,scores)
    return !isempty(rows) && all(rows) do r
        guard_command(r.action["id"]) || return false
        value=get(scores,action_key(r.action),nothing)
        value isa Real && !(value isa Bool) && isfinite(value) && value>=0
    end
end

function relation_preference(order,information,history)
    use=information && order.scored
    row=argmin(order.rows) do r
        (r.priority,history && order.history_active && !r.unseen,use ? -r.information : 0.0,r.rank)
    end
    return row.action
end

# The host binds ordered values to integers, without rounding the score or
# assuming that a rank is scalar. The kernel alone selects the live winners.
function information_orders(order)
    worker=NativeActionCategory.CHANNEL[]
    if isnothing(worker)
        return ntuple(i->relation_preference(order,iseven(i),i>2),4)
    end
    rows=order.rows
    ranks=first(agenda_labels(r.rank for r in rows))
    merits=order.scored ? first(agenda_labels(-r.information for r in rows)) : nothing
    input=IOBuffer()
    println(input,"46 ",length(rows))
    for r in rows
        click,other,visits=r.priority
        print(input,Int(click),' ',Int(other),' ',visits,' ',Int(order.history_active && !r.unseen),' ',
            order.scored ? merits[-r.information] : 1,' ',ranks[r.rank],' ')
    end
    println(input)
    selected=NativeActionCategory.exchange(worker,input,"information_orders")
    length(selected)==4 && all(i->1<=i<=length(rows),selected) || error("Invalid information order")
    return ntuple(i->rows[selected[i]].action,4)
end

function relation_order_record(rows,priority,unseen,scores,prefix,delayed,history_active,scored;
        score=r->scores[action_key(r.action)])
    # For a declared domain, a missing command or a missing member makes
    # this entire ordering unavailable. History remains independently usable.
    material=[(;r.action,r.rank,priority=priority(r),unseen=unseen(r),
        information=scored ? score(r) : nothing) for r in rows]
    order=(;rows=material,prefix,delayed,history_active,scored)
    baseline,circuit,history_only,preferred=information_orders(order)
    return (;order...,baseline,circuit,preferred,history_only)
end

function information_relation(p)
    p.source==:relation && p.reason in ("test_delayed_effect","test_history_response") || return false
    row=last(p.subject)
    return hasproperty(row,:action) && hasproperty(row,:baseline) && hasproperty(row,:prefix) &&
        hasproperty(row,:history) && isnothing(prospective_history_ticket(row.history))
end

# The other suppliers only inspect these alternatives by complete command.
# Their membership, within-command order, tests, proofs and votes do not
# depend on the preferred command. Re-create only the exposed block.
function information_layout(proposals,order)
    slots=findall(information_relation,proposals)
    isnothing(order) && return (;slots=Int[],origin=Int[])
    all(i->begin
        p=proposals[i]
        o=last(p.subject)
        o.prefix==order.prefix && o.baseline==order.baseline && !p.control && p.ready &&
            !hasproperty(p,:planning_service)
    end,slots) || error("Unrelated relation experiment")
    expected=Tuple{PublicActionKey,String}[]
    for r in order.rows
        key=action_key(r.action)
        order.delayed && push!(expected,(key,"test_delayed_effect"))
        r.unseen && push!(expected,(key,"test_history_response"))
    end
    positions=sortperm(expected;by=t->first(t)!=action_key(order.preferred),alg=Base.Sort.MergeSort)
    actual=[(action_key(proposals[i].action),proposals[i].reason) for i in slots]
    !isempty(expected) && expected[positions]==actual || error("Lost relation preference at admission")
    return (;slots,origin=slots[invperm(positions)])
end

function information_permutation(proposals,layout,preferred)
    isnothing(preferred) && return Int[]
    return sort(layout.origin;by=i->proposals[i].action!=preferred,alg=Base.Sort.MergeSort)
end

function information_variant(proposals,layout,positions,direct)
    # Keep all other ties in their original order, including unready offers.
    inputs=NamedTuple[]
    next=1
    for i in eachindex(proposals)
        p=if next<=length(positions) && i==layout.slots[next]
            j=positions[next]
            next+=1
            proposals[j]
        else
            proposals[i]
        end
        (direct || p.source!=:circuit) && p.ready && push!(inputs,p)
    end
    return inputs
end

function information_routes(proposals,order,service,domain,context_for,original,primary)
    direct_slots=findall(p->p.source==:circuit,proposals)
    isempty(direct_slots) && isnothing(order) && return nothing
    all(i->begin
        p=proposals[i]
        !p.control && !hasproperty(p,:scientific_question) && !hasproperty(p,:planning_service)
    end,direct_slots) || error("Coupled circuit proposal")
    layout=information_layout(proposals,order)
    function state(d,trace)
        return (;round=service.number+d.fresh,independent=sort!(collect(d.round_ready)),
            history=sort!(collect(d.history_starts)),branches=sort!(collect(d.branch_continuations)),trace)
    end
    cases=NamedTuple[]
    outcomes=NamedTuple[]
    # Explicit references make identical inputs visible without replaying
    # the same expensive selection up to eight times or copying its ledger.
    index=Dict{Tuple{Bool,Vector{Int}},Int}()
    for direct in (true,false), indirect in (true,false), history in (true,false)
        preferred=isnothing(order) ? nothing : history ? (indirect ? order.preferred : order.history_only) :
            (indirect ? order.circuit : order.baseline)
        positions=information_permutation(proposals,layout,preferred)
        key=(direct && !isempty(direct_slots),positions)
        id=get!(index,key) do
            if isempty(outcomes)
                positions==layout.slots && !isnothing(original.trace) || error("Unsealed information baseline")
                push!(outcomes,(;positions,result=state(primary,original.trace),cost=nothing))
            else
                trial=@timed begin
                    inputs=information_variant(proposals,layout,positions,direct)
                    adjusted=domain(inputs)
                    next=decide_experiment_round(inputs,adjusted.round_ready,context_for(adjusted);record=true)
                    state(adjusted,next.trace)
                end
                push!(outcomes,(;positions,result=trial.value,cost=(elapsed_ns=compression_ns(trial),allocated=trial.bytes)))
            end
            return length(outcomes)
        end
        trace=outcomes[id].result.trace
        push!(cases,(;direct,indirect,history,preferred,id,changed_candidates=trace.eligible!=original.trace.eligible,
            changed_question=trace.choice.question!=original.trace.choice.question,
            changed_command=trace.choice.action!=original.trace.choice.action))
    end
    # The fourth winner is already bound in cases. Preserve the public order schema.
    public_order=isnothing(order) ? nothing : Base.structdiff(order,(;history_only=nothing))
    return (;version=INFORMATION_ROUTE_VERSION,direct_slots,relation_slots=layout.slots,order=public_order,cases,outcomes)
end

function comparable_information_scores(designs,scores)
    isempty(scores) && return scores
    keys(designs)==keys(scores) || return empty(scores)
    common=nothing
    for (key,d) in designs
        isempty(d.unresolved) && d.value==scores[key] && d.qualification=="model_domain_estimate" &&
            d.unit=="nats" && !isnothing(d.comparison_domain) && d.metric=="structure_and_parameter_information" &&
            action_key(d.action)==key && !isempty(d.covered_members) || return empty(scores)
        id=(d.before_ref,d.model_ref,d.schema_digest,d.weight_version,d.comparison_domain,d.question_scope)
        isnothing(common) || common==id || return empty(scores)
        common=id
    end
    return scores
end

# Keep the arguments to the posterior integral for unserved commands too.
# The posterior draws and the fitted artifact are read by reference.
function information_design(d)
    weights=[(m.id,m.log_weight,m.weight_status) for m in d.members]
    return (;d.information_route_version,weights,d.action,d.before_ref,d.scope,d.model_ref,d.schema_digest,d.weight_version,d.weight_events,
        d.question_scope,d.comparison_domain,d.covered_members,d.unresolved,d.metric,d.unit,
        d.qualification,d.posterior_contract,d.conditions,d.random,d.structure_information,
        d.parameter_information,d.declared_model_information,d.value)
end
