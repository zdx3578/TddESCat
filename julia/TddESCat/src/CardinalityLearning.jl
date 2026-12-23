# Scalar comparison samples are separate from the paid member samples.
# They share the two transaction seals, the source index and the rollback
# boundary. At most one sample is retained per command.
const CARDINALITY_GATE_VERSION=1

function cardinality_journal(;gates=0)
    b=(;version=CARDINALITY_REQUEST_VERSION,history=NamedTuple[],pending=NamedTuple[])
    gates===0 && return b
    gates===CARDINALITY_GATE_VERSION || error("Unknown count gate protocol")
    return (;b...,gate_version=gates,refusals=NamedTuple[])
end

cardinality_gate_version(j)=haskey(j,:cardinality) ? get(j.cardinality,:gate_version,0) : 0

function clear_cardinality_trials!(journal)
    haskey(journal,:cardinality) || return
    b=journal.cardinality
    empty!(b.pending)
    haskey(b,:refusals) && empty!(b.refusals)
    return nothing
end

cardinality_version(j)=haskey(j,:cardinality) ? j.cardinality.version : 0
cardinality_stage(branch)=("discover","verify","use")[length(branch.history)+1]
cardinality_parents(branch)=Tuple(r.seal for r in branch.history)
cardinality_roots(sample)=(r.event for r in sample.roots)

function cardinality_window(j)
    haskey(j,:cardinality) || return (;)
    b=j.cardinality
    one=isempty(b.pending) ? nothing : only(b.pending)
    fields=(;b.version,parents=cardinality_parents(b),sample=one)
    if haskey(b,:refusals)
        fields=(;fields...,b.gate_version,refusals=copy(b.refusals))
    end
    return (;cardinality=fields)
end

function check_cardinality_window(j,active)
    current=get(cardinality_window(j),:cardinality,nothing)
    early=get(active,:cardinality,nothing)
    late=haskey(active,:review) ? get(active.review,:cardinality,nothing) : early
    late==current || error("Different count sample at settlement")
    if isnothing(current)
        isnothing(early) || error("Undeclared count sample")
        return
    end
    !isnothing(early) && current.version===early.version===CARDINALITY_REQUEST_VERSION &&
        current.parents==early.parents || error("Changed count method")
    check_cardinality_refusals(j,active,early,late)
    if early!=late
        active.review.ordinary && !active.review.replayed && isnothing(early.sample) ||
            error("Count sample appeared outside receipt review")
    end
    if !isnothing(current.sample)
        s=current.sample
        s.stage==cardinality_stage(j.cardinality) && s.order==active.sequence &&
            s.parents==current.parents && s.window==(isnothing(early.sample) ? "review" : "dispatch") ||
            error("Reordered scalar comparison")
    end
end

function cardinality_retraction(service,sample)
    host=service.learning
    for r in sample.roots
        get(host.journal.frames,r.event,0)==r.order && r.order<sample.order ||
            error("Moved scalar root")
        for ref in (r.event,r.group)
            ref in host.invalid && return (;reason="invalid",ref)
        end
        if confirmation_group(service.groups,r.event)!=r.group
            return (;reason="group",ref=r.event)
        end
    end
    for input in (sample.pair.source,sample.pair.anchor)
        for ref in input.closure
            ref in host.invalid && return (;reason="invalid",ref)
        end
        for p in input.rows.proofs, ref in p.roots
            ref in host.invalid && return (;reason="invalid",ref)
        end
    end
    return nothing
end

current_cardinality_source(service,sample)=isnothing(cardinality_retraction(service,sample))

function cardinality_independent(prior,roots)
    isempty(prior) && return true
    after=last(prior).sample.order
    all(r->r.order>after,roots) || return false
    return all(entry->all(o->all(r->o.event!=r.event && o.group!=r.group,roots),entry.sample.roots),prior)
end

function check_cardinality_sample(branch,s)
    s.stage==cardinality_stage(branch) && s.parents==cardinality_parents(branch) &&
        s.window in ("dispatch","review") && positive_integer(s.order) || error("Invalid count phase")
    !isempty(s.roots) && issorted(s.roots;by=r->r.event) && allunique(cardinality_roots(s)) &&
        all(r->positive_integer(r.order) && r.order<s.order && r.group isa String && !isempty(r.group),s.roots) &&
        cardinality_independent(branch.history,s.roots) || error("Unapproved count ancestry")
    p=s.pair
    cardinality_obligations(p)
    orders=Dict(r.event=>r.order for r in s.roots)
    length(s.operands)==2 && all(refs->refs in s.gate,s.operands) &&
        issorted(s.gate) && allunique(s.gate) && keys(orders)==Set(Iterators.flatten(s.gate)) &&
        all(t->length(t)==2 && orders[first(t)]<orders[last(t)],s.gate) &&
        first.(s.operands)==(p.source.operand.scope[2],p.anchor.operand.scope[2]) ||
        error("Missing count consumer provenance")
    !allequal(p.answers) && allequal(c.lower for c in p.conditions) ||
        error("No disagreement under the original truth contract")
    return true
end

"""Derive where a shared truth is impossible, before seeing a new call.
In the verified interval language a decision can only change at a lower
bound or first excluded count. Coalesce adjacent equal decisions."""
function cardinality_split_regions(binding)
    p=binding.handler.program
    all(!c.numeric for c in p.conditions) || error("A numerical answer is not a truth comparison")
    edges=sort!(unique!([0;[k for c in p.conditions for k in (c.lower,c.past)]]))
    regions=NamedTuple[]
    start=nothing
    for k in edges
        answers=map(c->interpret_handler_decision(p.code,handler_features(c,k,"end")),p.conditions)
        if !allequal(answers)
            isnothing(start) && (start=k)
        elseif !isnothing(start)
            push!(regions,(;lower=start,past=k))
            start=nothing
        end
    end
    isnothing(start) || push!(regions,(;lower=start,past=0))
    return regions
end

function restore_cardinality!(host)
    j=host.journal
    haskey(j,:cardinality) || return
    b=j.cardinality
    b.version===CARDINALITY_REQUEST_VERSION && length(b.history)<=2 && length(b.pending)<=1 &&
        (isempty(b.pending) || !isempty(j.active)) || error("Malformed count journal")
    version=cardinality_gate_version(j)
    (version===0 && !haskey(b,:refusals) ||
        version===CARDINALITY_GATE_VERSION && length(b.refusals)<=2 &&
        (isempty(b.refusals) || !isempty(j.active))) || error("Invalid gate journal")
    prefix=cardinality_journal()
    for r in b.history
        r.seal==semantic_hash(Base.structdiff(r,(;seal=nothing))) || error("Changed count origin")
        s=r.sample
        check_cardinality_sample(prefix,s)
        get(j.settled,r.event,0)==s.order || error("Unsettled cardinality origin")
        all(x->get(j.frames,x.event,0)==x.order,s.roots) || error("Rebound count evidence")
        if isempty(prefix.history)
            fit=propose_cardinality_request(s.pair)
            fit.status==:candidate && r.method==fit.method && isnothing(s.uses) ||
                error("Could not reproduce count method")
            cardinality_split_regions(fit.binding)==r.regions || error("Changed disagreement domain")
            push!(host.cardinality_handlers,fit.binding)
        else
            first(prefix.history).method.definition==r.method && isnothing(r.regions) &&
                s.uses==verify_cardinality_request(only(host.cardinality_handlers),s.pair) ||
                error("Invalid count approval")
        end
        r.cut==check_cardinality_withdrawal(only(host.cardinality_handlers),s.pair.source) ||
            error("Invalid count withdrawal")
        push!(prefix.history,r)
    end
end

# This tally lasts only for the call to construct_relation. Do not copy
# profiles or create obligations on the (usually much larger) common path.
mutable struct CardinalityTally
    different::Int
    same::Int
    split::Int
    blocked::Int
    spent::Int
    denied::Bool
    skipped::Int
end

function begin_cardinality_batch(contexts,examples,connectivity,incidence,positive,labelled)
    membership_route_live() || return nothing
    service=active_member_service()
    (isnothing(service) || !haskey(service.learning.journal,:cardinality)) && return nothing
    costs=CardinalityTally(0,0,0,0,0,false,0)
    return (;service,contexts,examples,connectivity,incidence,anchor=first(positive),labelled,costs)
end

function finish_cardinality_batch!(b)
    isnothing(b) && return
    t=b.costs
    for (key,n) in (("profile_batches",1),("profile_rejected_gates",Int(t.denied)),
                    ("profile_different_lower",t.different),("profile_same",t.same),
                    ("profile_split",t.split),("profile_blocked",t.blocked),
                    ("profile_skipped_common",t.skipped),("profile_screen_ns",t.spent))
        n>0 && charge_member!(b.service,key,n)
    end
end

function cardinality_candidate(b,i,j,k,n,reader,presence,ordinary)
    (;service,contexts,examples,connectivity)=b
    host=service.learning
    journal=host.journal
    branch=journal.cardinality
    stage=cardinality_stage(branch)
    ids=(i,b.anchor)
    operands=map(ids) do id
        entry=examples[id]
        (entry.sample.before_id,entry.sample.event_id)
    end
    gate=sort!(unique([(examples[h].sample.before_id,examples[h].sample.event_id) for h in b.labelled]))
    all(r->r in gate,operands) || return nothing
    roots=NamedTuple[]
    for ref in sort!(unique(collect(Iterators.flatten(gate))))
        order=get(journal.frames,ref,0)
        group=confirmation_group(service.groups,ref)
        if !(0<order<service.order && valid_member_input(service,ref,group))
            reason=order==0 ? "unseen" : order>=service.order ? "nonpast" :
                isnothing(group) ? "ungrouped" : "invalid"
            return refuse_cardinality!(b,ids,operands,gate,j,k,n,reader,reason,ref)
        end
        push!(roots,(;event=ref,group,order))
    end
    if !cardinality_independent(branch.history,roots)
        iroot=findfirst(r->r.order<=last(branch.history).sample.order,roots)
        if !isnothing(iroot)
            return refuse_cardinality!(b,ids,operands,gate,j,k,n,reader,"prior",roots[iroot].event)
        end
        duplicate=first(r.event for r in roots if any(p->any(x->x.group==r.group || x.event==r.event,
            p.sample.roots),branch.history))
        return refuse_cardinality!(b,ids,operands,gate,j,k,n,reader,"overlap",duplicate)
    end
    for r in branch.history
        current_cardinality_source(service,r.sample) && continue
        return refuse_cardinality!(b,ids,operands,gate,j,k,n,reader,"withdrawn",r.seal)
    end
    requests=map(id->cardinality_operand(contexts[id],connectivity,j-1),ids)
    any(isnothing,requests) && return nothing
    all(x->x[1].scope[2]==x[2][1],zip(requests,operands)) || return nothing
    source=cardinality_support(contexts[i],first(requests))
    anchor=first(requests)===last(requests) ? source : cardinality_support(contexts[b.anchor],last(requests))
    (isnothing(source) || isnothing(anchor)) && return nothing
    cardinality_count(source)==k && cardinality_count(anchor)==n || error("Divergent public count")
    pair=cardinality_pair(source,anchor,reader,(presence,ordinary))
    window=haskey(only(journal.active),:seal) ? "review" : "dispatch"
    data=(;stage,order=service.order,parents=cardinality_parents(branch),window,roots,operands,gate,pair)
    current_cardinality_source(service,data) || return nothing
    check_cardinality_sample(branch,data)
    uses=stage=="discover" ? nothing : verify_cardinality_request(only(host.cardinality_handlers),pair)
    return (;data...,uses)
end

function cardinality_equal(b,i,j,k,n,reader)
    direct=k==n
    isnothing(b) && return direct
    t=b.costs
    timer=time_ns()
    try
        if n!=handler_condition().lower
            t.different+=1
            return direct
        end
        present=b.incidence[i,j-1]
        present in (proven,disproven) || error("Missing prior incidence read")
        presence=present==proven
        split=presence!=direct
        split ? (t.split+=1) : (t.same+=1)
        branch=b.service.learning.journal.cardinality
        # The old profile has already paid for k. A fixed partition of
        # the generated program can reject irrelevant cells before proof
        # materialization. The independent equality checks the partition.
        if !isempty(branch.history)
            regions=first(branch.history).regions
            eligible=any(r->r.lower<=k && (iszero(r.past) || k<r.past),regions)
            eligible==split || error("Invalid cardinality decision region")
            eligible || (t.skipped+=1; return direct)
        end
        isempty(branch.pending) && split || return direct
        if t.denied
            t.blocked+=1
            return direct
        end
        trial=@timed cardinality_candidate(b,i,j,k,n,reader,presence,direct)
        charge_member!(b.service,"profile_trial_ns",compression_ns(trial))
        charge_member!(b.service,"profile_trial_bytes",trial.bytes)
        sample=trial.value
        if isnothing(sample)
            t.blocked+=1
            return direct
        end
        push!(branch.pending,sample)
        charge_member!(b.service,"profile_"*sample.stage)
        # Keep the original result as an independent check. The scalar
        # passed back to the relation constructor now comes from the
        # previously admitted program in this one checked trial.
        sample.stage=="use" && return last(sample.uses).truth
        return direct
    finally
        t.spent+=Int(time_ns()-timer)
    end
end

function apply_cardinality_sample!(service,event)
    host=service.learning
    b=host.journal.cardinality
    pending=isempty(b.pending) ? nothing : pop!(b.pending)
    for prior in b.history
        cut=cardinality_retraction(service,prior.sample)
        isnothing(cut) && continue
        empty!(b.history)
        empty!(host.cardinality_handlers)
        return (;status="withdrawn",origin=prior.seal,cut)
    end
    isnothing(pending) && return (;status="empty")
    event["action"]["id"] in 1:6 || return (;status="isolated")
    invalid=cardinality_retraction(service,pending)
    isnothing(invalid) || return (;status="invalid",cut=invalid)
    check_cardinality_sample(b,pending)
    s=pending
    generation=nothing
    if s.stage=="discover"
        isempty(host.cardinality_handlers) && isnothing(s.uses) || error("Duplicated count proposal")
        fit=propose_cardinality_request(s.pair)
        fit.status==:candidate || return (;status="unresolved",reason=String(fit.status))
        push!(host.cardinality_handlers,fit.binding)
        method=fit.method
        generation=(;fit.rejected,fit.failures,fit.cells,fit.states,fit.search)
    else
        s.uses==verify_cardinality_request(only(host.cardinality_handlers),s.pair) ||
            error("Changed count use at settlement")
        method=first(b.history).method.definition
        s.stage=="use" && return (;status="used",method)
    end
    cut=check_cardinality_withdrawal(only(host.cardinality_handlers),s.pair.source)
    regions=s.stage=="discover" ? cardinality_split_regions(only(host.cardinality_handlers)) : nothing
    data=(;sample=s,event=event["event_id"],method,cut,regions)
    entry=(;data...,seal=semantic_hash(data))
    push!(b.history,entry)
    return (;status=s.stage=="discover" ? "candidate" : "approved",entry,generation)
end

function settle_cardinality!(service,event)
    haskey(service.learning.journal,:cardinality) || return (;)
    result=@timed apply_cardinality_sample!(service,event)
    charge_member!(service,"profile_settlement_ns",compression_ns(result))
    charge_member!(service,"profile_settlement_bytes",result.bytes)
    return (;cardinality_update=result.value)
end
