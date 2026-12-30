# This independent dispatch root is bound to the original ballot and M2's
# contiguous read domain. A generated experiment does not grant control.
using ..TddESCat: JSON, content_hash

route_seal(x)=content_hash(JSON.json(x))
route_image(obs)=semantic_hash((size(last(obs.frames)),content_hash(vec(last(obs.frames)))))
route_probe(c)=hasproperty(c,:generated_probe)
route_error()=error("Incomplete or inconsistent generated route obligation")

function selected_effects(order)
    index=findfirst(r->r.command==order.selected,order.predictions)
    isnothing(index) ? () : order.predictions[index].effects
end

function route_readers(order,reads)
    (isnothing(reads) || isempty(reads) || last(reads)!=order.before) && return false
    isempty(order.reads) && return order.rebind==(;status="withdrawn")
    length(order.reads)==length(reads) &&
        allunique(reads) && issorted(order.reads) && allunique(order.reads) &&
        order.scope==semantic_hash(order.reads) && issetequal(order.reads,reads)
end

function route_service(order,ar,contracts)
    probes=[c for c in contracts if route_probe(c)]
    p=order.offer
    if isnothing(p)
        return isempty(probes) && !order.served && !order.companion && isnothing(order.question)
    end
    probe=offer_for(order.before,p).probe
    order.question==probe.question && count(==(probe.question),ar.served)==length(probes)==Int(order.served) ||
        return false
    !order.companion || (order.served && p.kind=="experiment" &&
        order.without==order.selected && !order.changed) || return false
    if order.served
        c=only(probes)
        c.generated_probe==probe && c.question==probe.question && c.source==:effect_discrimination &&
            p.command==order.selected || return false
    end
    true
end

# Distinct output readings have a diagonal zero loss and otherwise pay
# once per member. The minimum before observing is the mass outside a
# largest class. No second CAP request or square matrix is needed here.
function route_experiment(p,book,domain)
    trial=p.trial
    e=p.effect
    evidence=sort(e.evidence;by=a->a.value)
    counts=Int[length(a.sources) for a in evidence]
    total=sum(counts)
    weights=total==length(e.sources) ? counts : nothing
    loss=isnothing(weights) ? nothing : (total-maximum(counts))*length(e.members)/total
    (trial.answers==[a.value for a in evidence] && trial.weights==weights &&
        trial.risk.groups==length(counts) && trial.risk.changes &&
        trial.risk.before==loss && trial.risk.after==(isnothing(loss) ? nothing : 0.0) &&
        trial.risk.gain==loss && issubset(trial.events,domain)) || route_error()
    isnothing(book) && return
    stat=statistic(book,trial.key)
    chance=stat.closed==0 ? nothing : stat.used/stat.closed
    expected=isnothing(loss) || isnothing(chance) ? nothing : chance*loss
    realised=stat.used==0 ? nothing : stat.avoided/stat.used
    (!haskey(book.pending,trial.key) && trial.closed==stat.closed && trial.used==stat.used &&
        trial.events==stat.events && trial.chance==chance && trial.expected==expected &&
        trial.realised==realised) || route_error()
end

function route_proposal(p,order,frame,domain,book,needs)
    isempty(intersect(p.effect.sources,domain)) && route_error()
    prototype=proposal(p.kind,p.command,p.effect;plan=p.plan,trial=p.trial,opened=p.opened)
    p.scope==prototype.scope && p.proof==prototype.proof || route_error()
    row=only(r for r in order.predictions if r.command==p.command)
    if p.kind=="experiment"
        t=p.trial
        (isnothing(p.plan) && isnothing(p.opened) && !isnothing(t) && p.effect in row.effects &&
            t.command==p.command && t.id==p.effect.id && t.key==decision(p.command,p.effect) &&
            !isempty(p.effect.rivals)) || route_error()
        route_experiment(p,book,domain)
        return
    end
    plan=p.plan
    (!isnothing(plan) && isnothing(p.trial) && !isempty(plan.wanted) &&
        issubset(plan.sources,domain) && p.effect.phase==0) || route_error()
    if hasproperty(plan,:protected)
        plan.protected==filter(c->c[1:2] ∉ p.effect.members,plan.holds) &&
            issubset(plan.universal,plan.covered) && issubset(plan.negative,plan.covered) &&
            isdisjoint(plan.unknown,plan.universal) && isdisjoint(plan.blocked,plan.candidates) ||
            route_error()
    end
    if p.kind=="prepare"
        validate(p.effect,frame,domain;need=true)
        if !isnothing(needs)
            count(r->r.command==plan.caller && r.before==order.before && issetequal(r.reads,domain) &&
                p.effect in r.effects,needs)==1 || route_error()
        end
        d=antecedent(frame,plan.caller,p.effect)
        (isnothing(p.opened) && d.wanted==plan.wanted && d.holds==plan.holds &&
            p.command in plan.candidates && p.command ∉ plan.blocked &&
            issubset(p.effect.sources,plan.sources)) || route_error()
        evidence=witnesses(only(support_index([row]).by_point),plan.wanted,plan.holds)
        (!evidence.damage && issubset(evidence.sources,plan.sources) &&
            any(r->all(r[j]==last(c) for (j,c) in pairs(plan.wanted)),evidence.rows)) || route_error()
    elseif p.kind=="continue"
        (order.rebind.status=="natural" && p.opened==order.before==order.rebind.event &&
            p.command==plan.caller && p.effect in row.effects &&
            all(c->visible(frame,c),[plan.wanted;plan.holds])) || route_error()
        if !isnothing(book)
            live=book.live
            (!isnothing(live) && live.event==p.opened && live.plan==plan && issubset(live.sources,domain) &&
                live.effect.id==p.effect.id && live.effect.value==p.effect.value &&
                live.effect.prior==p.effect.prior && live.effect.phase==p.effect.phase &&
                issetequal(live.effect.members,p.effect.members)) || route_error()
        end
    else
        route_error()
    end
end

function route_domain(order,obs,remaining,reads;lookup=nothing,book=nothing,needs=nothing)
    frame=last(obs.frames)
    (order.version in (2,3,4,5) && remaining>0 && obs.state=="NOT_FINISHED" &&
        admissible(order.selected,obs) && route_readers(order,reads) &&
        (!order.changed || (!isnothing(order.without) && order.selected!=order.without))) || route_error()
    p=order.offer
    if isempty(order.reads)
        (isnothing(p) && isempty(order.reads) && isempty(order.predictions) && !order.changed) || route_error()
        return
    end
    ids=Command[order.selected]
    isnothing(order.without) || first(order.without)==7 || push!(ids,order.without)
    isnothing(p) || push!(ids,p.command)
    unique!(ids)
    domain=Set(order.reads)
    (length(order.predictions)==length(ids) && issetequal(ids,[r.command for r in order.predictions])) || route_error()
    for r in order.predictions
        (r.before==order.before && admissible(r.command,obs) && allunique(e.id for e in r.effects)) || route_error()
        for e in r.effects
            validate(e,frame,domain)
        end
    end
    if !isnothing(lookup)
        refreshed=lookup(ids)
        length(refreshed)==length(ids) && allunique(r.command for r in refreshed) || route_error()
        for r in refreshed
            (r.command in ids && r.before==order.before && issetequal(r.reads,domain)) || route_error()
            frozen=only(a for a in order.predictions if a.command==r.command)
            frozen.effects==r.effects || route_error()
        end
    end
    if !isnothing(p)
        (p.kind=="continue" || remaining>1) || route_error()
        route_proposal(p,order,frame,domain,book,needs)
    end
end

function route_contract(route,order,ar,contracts,obs,remaining;reads,lookup=nothing,book=nothing,needs=nothing)
    (order!==nothing && route!==nothing && order==freeze(route,ar;lookup) &&
        order.selected==action_key(ar.choice.action) && route_service(order,ar,contracts)) || route_error()
    route_domain(order,obs,remaining,reads;lookup,book,needs)
    order.version==5 && (!isdefined(@__MODULE__,:check_valuation) || !check_valuation(book,order)) && route_error()
    offered=order.offer
    ranked=!isnothing(offered) && order.question in ar.ranking_ready
    voted=order.served && ranked && !order.companion
    order.served==(voted || order.companion) || route_error()
    effects=selected_effects(order)
    kind=isnothing(offered) ? "none" : offered.kind
    feedback=route_pending(book,order,effects)
    body=(;version=1,order.before,order.selected,remaining,source=order.scope,initial=route_image(obs),
          plan=route_seal(order),kind,order.served,order.companion,order.changed,ranked,voted,
          direct=voted && order.changed,authority=false,rows=length(effects),
          members=sum(length(e.members) for e in effects;init=0),feedback)
    merge(body,(;seal=semantic_hash(body)))
end

function route_binding(order,claim,obs)
    (!isnothing(claim) && claim.version==1 && !claim.authority &&
        claim.before==order.before && claim.selected==order.selected &&
        claim.initial==route_image(obs) && claim.source==order.scope && claim.plan==route_seal(order) &&
        claim.seal==semantic_hash(Base.structdiff(claim,(;seal=nothing)))) || route_error()
    true
end

function check_route_permission(index,record,arbitration,obs,before,action,claim;
        required=true,reads=nothing,remaining=nothing)
    present=haskey(record,"generated_route")
    if !required
        (!present && isnothing(claim) && !any(route_probe,arbitration.contracts)) || route_error()
        return true
    end
    (present && !isnothing(claim) && !isnothing(obs) && get(record,"action",nothing)==action &&
        before==claim.before && action_key(action)==claim.selected && first(claim.selected)!=7 &&
        (isnothing(remaining) || claim.remaining==remaining)) || route_error()
    order=record["generated_route"]
    (route_binding(order,claim,obs) && route_readers(order,reads) &&
        (!isempty(order.reads) || !isdisjoint(reads,index.invalid)) &&
        isdisjoint(order.reads,index.invalid) && route_service(order,arbitration,arbitration.contracts)) ||
        route_error()
    true
end

# Only a previous experiment on a presently supplied port can be used here.
# Keep those old scalar predictions by slot. Summarize all other waiting
# questions by menu button. A closed menu can retire an entire such class.
function route_groups(waiting)
    grouped=Dict{Int,Vector{String}}()
    for (key,row) in waiting
        push!(get!(Vector{String},grouped,first(row.command)),key)
    end
    [(;button,count=length(grouped[button]),root=semantic_hash(
        [(k,waiting[k].event,waiting[k].command,waiting[k].value) for k in sort!(grouped[button])]))
        for button in sort!(collect(keys(grouped)))]
end

function route_pending(book,order,effects)
    isnothing(book) && return nothing
    current=book.pending
    due=NamedTuple[]
    if !isempty(current)
        for (slot,e) in pairs(effects)
            old=get(current,decision(order.selected,e),nothing)
            isnothing(old) && continue
            (old.command==order.selected && old.event in order.reads) || route_error()
            push!(due,(;slot,old.event,old.value))
        end
    end
    (;due,groups=route_groups(current),root=semantic_hash(sort!(collect(keys(current)))))
end

function route_feedback(order,claim,generated,book,boundary,available)
    event=generated.event
    trial=order.served && order.offer.kind=="experiment" ? order.offer.trial : nothing
    readings=Dict(c.key=>c for c in generated.checks)
    length(readings)==length(generated.checks) || route_error()
    fresh=isnothing(trial) ? nothing : get(readings,trial.key,nothing)
    started=!boundary && !isnothing(fresh) && !isnothing(fresh.matched)
    review=(;started,pending=generated.pending,closed=length(generated.closed),reused=length(generated.reused),
             avoided=sum(r.avoided for r in generated.reused;init=0))
    prior=claim.feedback
    isnothing(prior) && return review
    (!isnothing(book) && book.last==event && length(book.pending)==generated.pending &&
        issorted(generated.closed) && allunique(generated.closed)) || route_error()
    remaining=copy(book.pending)
    if started
        opening=pop!(remaining,trial.key,nothing)
        opening==(;event,command=order.selected,value=fresh.value) || route_error()
    end
    original=sort!([collect(keys(remaining));generated.closed])
    (allunique(original) && semantic_hash(original)==prior.root) || route_error()
    live(button)=!boundary && button in available
    expected=NamedTuple[]
    if !boundary
        for due in prior.due
            c=generated.checks[due.slot]
            isnothing(c.matched) && continue
            c.key in generated.closed && due.event!=event || route_error()
            older=count(!=(due.value),c.observed)
            actual=count(!=(c.value),c.observed)
            push!(expected,(;key=c.key,opened=due.event,event,old=due.value,current=c.value,prior=older,
                             actual,avoided=older-actual))
            if live(first(order.selected))
                remaining[c.key]=(;event=due.event,command=order.selected,value=due.value)
            end
        end
    end
    (sort!(expected;by=r->r.key)==generated.reused &&
        route_groups(remaining)==[g for g in prior.groups if live(g.button)]) || route_error()
    review
end

function route_forecast(order,generated,first_frame,frames,boundary)
    effects=selected_effects(order)
    expected=boundary ? 0 : length(effects)
    length(generated.checks)==expected || route_error()
    predicted=boundary ? nothing : copy(first_frame)
    total=wrong=unknown=0
    failures=NTuple{3,Int}[]
    missing=Int[]
    for (i,e) in pairs(effects)
        n=length(e.members)
        total+=n
        if boundary
            push!(missing,i)
            unknown+=n
            continue
        end
        c=generated.checks[i]
        (c.key==decision(order.selected,e) && c.id==e.id && c.members==e.members &&
            c.phase==e.phase && c.value==e.value) || route_error()
        k=e.phase==0 ? length(frames) : e.phase
        if k>length(frames)
            isempty(c.observed) && isnothing(c.matched) || route_error()
            push!(missing,i)
            unknown+=n
            continue
        end
        length(c.observed)==n || route_error()
        passed=true
        for (j,(x,y)) in pairs(e.members)
            actual=at(frames[k],x,y)
            actual==c.observed[j] || route_error()
            e.phase==0 && (predicted[y+1,x+1]=e.value)
            if actual!=e.value
                passed=false
                wrong+=1
                push!(failures,(i,j,actual))
            end
        end
        c.matched===passed || route_error()
    end
    err=boundary ? nothing : count(i->predicted[i]!=last(frames)[i],eachindex(predicted))
    err===generated.error || route_error()
    (;members=total,correct=total-unknown-wrong,wrong,unknown,failures,missing)
end

function route_deadline(order,generated,source,frames,boundary)
    p=order.served ? order.offer : nothing
    planned=NTuple{3,Int}[]
    losses=NTuple{3,Int}[]
    broken=NTuple{5,Int}[]
    status=isnothing(p) ? "unserved" : "unknown"
    outside=withdrawn=nothing
    if !boundary && !isnothing(p)
        if p.kind=="prepare"
            append!(planned,p.plan.wanted)
            for (i,f) in pairs(frames), (x,y,v) in p.plan.holds
                actual=at(f,x,y)
                actual==v || push!(broken,(i,x,y,v,actual))
            end
        else
            append!(planned,Clause[(q...,p.effect.value) for q in p.effect.members])
            if p.kind=="continue"
                for (i,f) in pairs(frames), (x,y,v) in get(p.plan,:protected,())
                    actual=at(f,x,y)
                    actual==v || push!(broken,(i,x,y,v,actual))
                end
            end
        end
        target=Set(c[1:2] for c in planned)
        outside=count(i->source[i]!=last(frames)[i],eachindex(source))-
            count(q->at(source,q...)!=at(last(frames),q...),target)
        phase=p.kind=="experiment" ? p.effect.phase : 0
        slot=phase==0 ? length(frames) : phase
        if slot<=length(frames)
            for (x,y,v) in planned
                actual=at(frames[slot],x,y)
                actual==v || push!(losses,(x,y,actual))
            end
            status=isempty(broken) && isempty(losses) ? "supported" : "refuted"
        end
        if p.kind=="prepare"
            expected=!isempty(broken) ? "violated" : isempty(losses) ? "ready" : "refuted"
            expected==generated.handoff.status || route_error()
        elseif p.kind=="continue"
            (generated.handoff.opened==p.opened && generated.handoff.status==
                (!isempty(broken) ? "violated" : isempty(losses) ? "executed" : "refuted")) || route_error()
        end
        status=="refuted" && p.kind!="experiment" && (withdrawn=p.proof)
    end
    (broken==generated.damage && outside==generated.outside && withdrawn==generated.withdrawn) || route_error()
    (;status,losses,violations=length(broken),outside)
end

function route_receipt(order,claim,generated,entry,resulting;book=nothing)
    actual=resulting.observation
    previous=entry.observation
    receipt=resulting.event
    event=receipt["event_id"]
    (route_binding(order,claim,previous) && order.before==entry.event["event_id"]==receipt["before_ref"]==
        generated.before && event==generated.event && event!=order.before &&
        receipt["completion"]=="confirmed" && receipt["action"]==actual.action &&
        action_key(actual.action)==order.selected==generated.selected && generated.served==order.served &&
        order.question==generated.question && generated.progress==actual.levels_completed-previous.levels_completed) ||
        route_error()
    history=receipt_query_boundary(previous,actual).history
    generated.boundary==string(history) || route_error()
    boundary=history!=:continuous
    source=last(previous.frames)
    forecast=route_forecast(order,generated,source,actual.frames,boundary)
    forecast.members==claim.members || route_error()
    assessed=route_deadline(order,generated,source,actual.frames,boundary)
    feedback=route_feedback(order,claim,generated,book,boundary,actual.available_actions)
    (;version=1,event,claim.before,claim.seal,claim.kind,claim.served,claim.companion,claim.voted,
      claim.direct,authority=false,forecast,assessed.status,assessed.losses,assessed.violations,
      assessed.outside,generated.boundary,generated.progress,feedback)
end
