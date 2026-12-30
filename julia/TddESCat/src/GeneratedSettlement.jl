# A retired transition may still leave a valid raw observation at the start
# of the contiguous suffix. It cannot then be used *as* a transition.
function observation_anchor(record,p)
    reader=get(record,"generated_reads",nothing)
    isnothing(reader) && return nothing
    origin=reader.anchor
    !isempty(reader.reads) && first(reader.reads)==origin && last(reader.reads)==p.before ||
        error("Unbound generated anchor")
    o=p.offer
    if !isnothing(o)
        origin in o.effect.sources && return nothing
        !isnothing(o.trial) && origin in o.trial.events && return nothing
        !isnothing(o.plan) && origin in o.plan.sources && return nothing
    end
    any(origin in e.sources for r in p.predictions for e in r.effects) ? nothing : origin
end

# At the last effect-free edge a source can have disappeared since
# precommitment. The permission handler compares both finite source sets.
function revision(knowledge,entry,record;include_valid=false)
    p=get(record,"generated_route",nothing)
    isnothing(p) && return nothing
    p.version in (2,3,4,5) && p.before==entry.event["event_id"] && p.selected==action_key(record["action"]) &&
        p.scope==semantic_hash(p.reads) && issorted(p.reads) && allunique(p.reads) ||
        error("Mismatched source scope on generated route")
    isempty(p.reads) && return nothing
    index=knowledge.dependencies
    excluded=intersect(p.reads,index.invalid)
    if !isempty(index.invalid)
        anchor=observation_anchor(record,p)
        for source in p.reads
            source==anchor && continue
            action_object_owner(source) in index.invalid && push!(excluded,source)
        end
        if hasproperty(knowledge,:trials)
            refs=Set(p.reads)
            for t in knowledge.trials
                id=t.sample.event_id
                id!=anchor && id in refs && haskey(index.owners,action_object_owner(id)) &&
                    isnothing(response_source_roots(index,t)) && push!(excluded,id)
            end
        end
        sort!(unique!(excluded))
    end
    isempty(excluded) && !include_valid && return nothing
    current=isempty(excluded) ? p.scope : semantic_hash(setdiff(p.reads,excluded))
    (;reason=:generated_sources,previous=p.scope,current,excluded)
end

function feedback(book,order,checks,event,boundary,available)
    reused=NamedTuple[]
    closed=String[]
    current=Dict(c.key=>c for c in checks)
    for key in sort!(collect(keys(book.pending)))
        old=book.pending[key]
        fresh=get(current,key,nothing)
        used=!isnothing(fresh) && !isnothing(fresh.matched)
        used || boundary || first(old.command) ∉ available || continue
        avoided=0
        if used
            prior=count(!=(old.value),fresh.observed)
            actual=count(!=(fresh.value),fresh.observed)
            avoided=prior-actual
            push!(reused,(;key,opened=old.event,event,old=old.value,current=fresh.value,prior,actual,avoided))
        end
        stat=statistic(book,key)
        book.stats[key]=(;closed=stat.closed+1,used=stat.used+used,avoided=stat.avoided+avoided,
            events=unique([stat.events;old.event;event]))
        delete!(book.pending,key)
        push!(closed,key)
    end
    if !boundary && order.served && order.offer.kind=="experiment"
        trial=order.offer.trial
        c=get(current,trial.key,nothing)
        if !isnothing(c) && !isnothing(c.matched)
            haskey(book.pending,c.key) && error("Repeated unresolved experiment")
            book.pending[c.key]=(;event,command=order.selected,c.value)
        end
    end
    (;reused,closed)
end

function clear!(book)
    book.anchor=""
    book.live=nothing
    for table in (book.pending,book.stats,book.opportunities,book.failed,book.returned,book.attempted,book.paid)
        empty!(table)
    end
end

# This is triggered only by a change in M2's admitted history, not by
# candidate enumeration. An old pending use cannot pay a new opportunity.
function align!(book,anchor)
    isempty(anchor) && error("Missing generated history anchor")
    if !isempty(book.anchor) && book.anchor!=anchor
        clear!(book)
    end
    book.anchor=anchor
end

function settle!(book,order,before,resulting)
    prev=before.observation
    actual=resulting.observation
    receipt=resulting.event
    event=receipt["event_id"]
    event!=book.last && event!=order.before && order.before==before.event["event_id"]==receipt["before_ref"] &&
        action_key(actual.action)==order.selected && admissible(order.selected,prev) &&
        get(receipt,"action",actual.action)==actual.action &&
        get(receipt,"completion","confirmed")=="confirmed" || error("Unbound generated receipt")
    cut=receipt_query_boundary(prev,actual)
    boundary=cut.history!=:continuous
    p=order.served ? order.offer : nothing
    isnothing(p) || p.command==order.selected && offer_for(order.before,p).probe.question==order.question ||
        error("Unpaid generated question")
    source=last(prev.frames)
    frames=actual.frames
    last_frame=last(frames)
    checks=NamedTuple[]
    damage=NTuple{5,Int}[]
    outside=error_count=nothing
    target=Set{Point}()
    status=nothing
    outcome=nothing
    measure=get(order,:version,2)==4
    valued=get(order,:version,2)==5
    valued==hasproperty(order,:valuation) || error("Changed generated value protocol")
    valued && check_valuation(book,order;obs=prev)
    if !boundary
        predicted=copy(source)
        for r in order.predictions
            r.command==order.selected || continue
            for e in r.effects
                j=e.phase==0 ? length(frames) : e.phase
                values=j<=length(frames) ? Int[at(frames[j],q...) for q in e.members] : Int[]
                matched=isempty(values) ? nothing : all(==(e.value),values)
                if e.phase==0
                    for (x,y) in e.members
                        predicted[y+1,x+1]=e.value
                    end
                end
                push!(checks,(;key=decision(order.selected,e),e.id,e.members,e.phase,e.value,observed=values,matched))
            end
        end
        error_count=length(A.edits(predicted,last_frame))
        if !isnothing(p)
            if p.kind=="prepare"
                union!(target,[c[1:2] for c in p.plan.wanted])
                for (i,f) in pairs(frames),(x,y,v) in p.plan.holds
                    actual_value=at(f,x,y)
                    v==actual_value || push!(damage,(i,x,y,v,actual_value))
                end
            else
                union!(target,p.effect.members)
                if p.kind=="continue"
                    for (i,f) in pairs(frames),(x,y,v) in get(p.plan,:protected,())
                        actual_value=at(f,x,y)
                        v==actual_value || push!(damage,(i,x,y,v,actual_value))
                    end
                end
            end
            outside=count(edit->edit[1:2] ∉ target,A.edits(source,last_frame))
        end
    end
    live=book.live
    opened=isnothing(live) ? nothing : live.event
    book.live=nothing
    if !isnothing(opened)
        status=boundary ? "boundary" : "expired"
    end
    if !isnothing(p)
        book.attempted[p.scope]=get(book.attempted,p.scope,0)+1
        book.paid[p.kind]=get(book.paid,p.kind,0)+1
        if p.kind=="prepare"
            status=boundary ? "boundary" : !isempty(damage) ? "violated" :
                all(c->visible(last_frame,c),p.plan.wanted) ? "ready" : "refuted"
            if status=="ready"
                leg=Dict(e.members=>(;e.id,e.prior,e.value) for e in matched(order,checks))
                book.live=(;event,p.command,p.effect,p.plan,leg,sources=sort!(unique([event;p.plan.sources])))
                if measure
                    hits(frame)=count(q->at(frame,q...)==p.effect.value,p.effect.members)
                    baseline=(;order.before,prior=hits(source),ready=hits(last_frame))
                    book.live=merge(book.live,(;measure=baseline))
                end
            end
        elseif p.kind=="continue"
            opened==p.opened==order.before || error("Continuation outlived its antecedent")
            status=boundary ? "boundary" : !isempty(damage) ? "violated" :
                any(c->c.id==p.effect.id && c.matched===true,checks) ?
                "executed" : "refuted"
            if status=="executed"
                finish!(book,live,order,checks,event)
                if measure
                    outcome=assess_handoff!(book,live,p,event,last_frame,
                        actual.levels_completed-prev.levels_completed)
                end
            end
        end
    end
    withdrawn=!isnothing(p) && status in ("violated","refuted") ? p.proof : nothing
    isnothing(withdrawn) || (book.failed[withdrawn]=event)
    boundary || get(order,:version,2)<3 || account!(book,order,checks,event)
    uses=feedback(book,order,checks,event,boundary,actual.available_actions)
    handoff=measure ? (;status,opened,outcome) : (;status,opened)
    receipt=(;event,order.before,order.selected,order.served,order.question,checks,handoff,
        damage,outside,error=error_count,progress=actual.levels_completed-prev.levels_completed,
        boundary=string(cut.history),withdrawn,uses.reused,uses.closed,pending=length(book.pending))
    if valued
        valuation=settle_value!(book,order,receipt,prev,actual,live)
        receipt=merge(receipt,(;valuation,))
    end
    book.last=event
    boundary && clear!(book)
    receipt
end
