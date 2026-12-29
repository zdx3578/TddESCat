# This read-only selector is reachable only through the explicit purpose
# comparison. The ordinary proposer and its permission contract stay intact.
conditional_context(groups,holds)=merge(purpose_context(groups,holds),(;conditional=true))

# A sparsified output does not say that all prior inputs were preserved.
# Consult the original joint occurrence, including transient edits, before
# considering such a missing hold. The same complete command and all current
# required input values must agree. A contrary occurrence remains a veto even
# when it has no independent confirmation group.
function conditional_basis(p,table,active,frame,observations,domain,protected)
    plan=p.plan
    p.command in plan.unknown && p.command ∉ plan.possible &&
        p.command ∉ plan.blocked && !isempty(plan.holds) && !isempty(plan.wanted) || return nothing
    witnesses=get(p.effect,:guard_witnesses,())
    members=Set(p.effect.members)
    external=Set(c for c in plan.holds if c[1:2] ∉ members)
    external==Set(w.guard for w in witnesses) || return nothing
    held=sort!(unique([plan.holds;protected]))
    all(c->visible(frame,c),held) && all(c->!visible(frame,c),plan.wanted) || return nothing
    inputs=[plan.wanted;held]
    allunique(c[1:2] for c in inputs) || return nothing
    joint=nothing
    for (x,y,v) in plan.wanted
        refs=Set{String}()
        for row in get(table,(x,y),())
            row.phase==0 || continue
            for answer in row.evidence
                answer.value==v && union!(refs,answer.sources)
            end
        end
        joint=isnothing(joint) ? refs : intersect!(joint,refs)
        isempty(joint) && return nothing
    end
    slot(c)=c[2]*size(frame,2)+c[1]+1
    target=Set(slot(c) for c in members)
    observed=String[]
    supports=String[]
    endpoint=touched=0
    for row in observations
        row.event in domain && row.command==p.command || continue
        size(row.frame)==size(frame) && row.phases>0 || return nothing
        all(at(row.frame,x,y)==at(frame,x,y) for (x,y,_) in inputs) || continue
        any(c->haskey(row.words,slot(c)),held) && return nothing
        for (x,y,v) in plan.wanted
            i=slot((x,y))
            haskey(row.words,i) && get(row.writes,i,0)==256*at(frame,x,y)+v || return nothing
        end
        push!(observed,row.event)
        row.event in joint && push!(supports,row.event)
        endpoint=max(endpoint,count(i->i ∉ target,keys(row.writes)))
        touched=max(touched,count(i->i ∉ target,keys(row.words)))
    end
    isempty(supports) && return nothing
    roles=Tuple{Command,Vector{String}}[(p.command,sort!(supports)),(plan.caller,p.effect.sources)]
    for witness in witnesses
        push!(roles,(plan.caller,[witness.counterexample]))
    end
    refs=purpose_independence(active,roles)
    isnothing(refs) && return nothing
    evidence=(;supports,observed=sort!(observed),endpoint,touched,held)
    (;refs,evidence)
end

function conditional_purpose(book,winner,offered,frame,domain,context,predictions,observations,rested)
    prior,report=repurpose(book,winner,offered,frame,domain,context,predictions,observations,rested)
    (isnothing(report) || report.selection=="advance") && return prior,report
    active=purpose_evidence(context,domain,observations)
    protected=report.protected
    slots=Dict(c=>i for (i,r) in pairs(predictions) for c in r.commands)
    index=nothing
    options=NamedTuple[]
    for p in offered
        p.kind=="prepare" || continue
        p.command in p.plan.unknown && p.command ∉ p.plan.possible || continue
        missing=count(q->at(frame,q...)!=p.effect.value,p.effect.members)
        missing>0 || continue
        any(h->h[1:2] in p.effect.members && h[3]!=p.effect.value,protected) && continue
        isnothing(index) && (index=support_index(predictions))
        table=index.by_point[slots[p.command]]
        protected_inputs(table,protected) || continue
        complete=conditional_basis(p,table,active,frame,observations,domain,protected)
        isnothing(complete) && continue
        push!(options,(;p,missing,complete.refs,complete.evidence))
    end
    isempty(options) && return prior,report
    # No empirical distribution is implied. Keep the original rotation and
    # tie break, while recording exposure to external effects separately.
    selected=argmax(entry->priority(book,entry.p),options)
    next=selected.p
    changed=(;selection="conditional",independent=selected.refs,
        groups=[active.groups[r] for r in selected.refs],options=length(options),
        replacement=next.scope,removed=next.scope==winner.scope ? nothing : winner.scope,
        admitted=0,completion=selected.evidence,missing_terminal=selected.missing,
        previous=report.replacement,previous_kind=report.selection)
    next,merge(report,changed)
end
