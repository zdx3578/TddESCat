# Read-only, explicitly requested diagnostic. Its result never becomes a
# production issue. Groups come from earlier verified public payments only.
function purpose_context(groups,protected)
    holds=Clause[protected...]
    allunique(c[1:2] for c in holds) || error("Repeated current hold")
    (;groups,holds)
end

# An answer needs an observed witness in an independent confirmation group.
# Use an augmenting path in the sparse support graph. Multiple occurrences
# of one group cannot decide two mutually exclusive hypotheses.
function purpose_groups(roles,groups)
    isempty(roles) && return nothing
    selected=fill("",length(roles))
    owner=Dict{String,Int}()
    function match(i,visited)
        for ref in roles[i]
            key=get(groups,ref,nothing)
            (isnothing(key) || isempty(key) || key in visited) && continue
            push!(visited,key)
            if !haskey(owner,key) || match(owner[key],visited)
                owner[key]=i
                selected[i]=ref
                return true
            end
        end
        false
    end
    for i in eachindex(roles)
        match(i,Set{String}()) || return nothing
    end
    selected
end

function purpose_evidence(context,domain,observations)
    groups=Dict{String,String}()
    commands=Dict{String,Command}()
    for row in observations
        ref=row.event
        ref in domain || continue
        group=get(context.groups,ref,nothing)
        (isnothing(group) || group ∉ domain) && continue
        haskey(groups,ref) && error("Repeated payment")
        groups[ref]=group
        commands[ref]=row.command
    end
    (;groups,commands)
end

function purpose_independence(active,roles)
    valid=[sort!(unique!(String[s for s in refs if get(active.commands,s,nothing)==c])) for (c,refs) in roles]
    purpose_groups(valid,active.groups)
end

# Public holds are promises at this prefix. Unknown, conflicting and
# temporarily damaging projections must not authorize changing a protected cell.
function protected_inputs(table,holds)
    for (x,y,v) in holds
        values=get(table,(x,y),())
        any(e->e.phase==0,values) || return false
        any(e->any(a->a.value!=v,e.evidence),values) && return false
    end
    true
end

function completion_basis(p,table,active)
    plan=p.plan
    p.command in plan.universal || return nothing
    joint=nothing
    for clause in Iterators.flatten((plan.wanted,plan.holds))
        possible=Set{String}()
        for e in get(table,clause[1:2],())
            e.phase==0 || continue
            for answer in e.evidence
                answer.value==last(clause) && union!(possible,answer.sources)
            end
        end
        joint=isnothing(joint) ? possible : intersect!(joint,possible)
        isempty(joint) && return nothing
    end
    roles=Tuple{Command,Vector{String}}[(p.command,sort!(collect(joint))),(plan.caller,p.effect.sources)]
    for witness in get(p.effect,:guard_witnesses,())
        push!(roles,(plan.caller,[witness.counterexample]))
    end
    purpose_independence(active,roles)
end

function experimental_basis(p,active,rested)
    t=p.trial
    (p.effect.phase==0 && t.risk.changes && !isnothing(t.weights) && t.risk.gain>0 &&
        (t.closed==0 || t.used>0) && (isnothing(t.realised) || t.realised>=0) &&
        p.scope ∉ rested && isnothing(unchanged_decision(t,p.effect))) || return nothing
    roles=[(p.command,a.sources) for a in sort(p.effect.evidence;by=a->a.value)]
    purpose_independence(active,roles)
end

function repurpose(book,winner,offered,frame,domain,context,predictions,observations,rested)
    all(c->visible(frame,c),context.holds) || error("Stale protected input")
    # Existing experiments have their own measured usefulness criterion.
    # A consumer that was already prepared must keep its real binding.
    (isnothing(winner) || winner.kind!="prepare") && return winner,nothing
    # Replacement is a conservative intervention on the very same proposal.
    # It may not drop a pre-action reservation of its original predecessor.
    protected=sort!(unique([context.holds;winner.plan.holds]))
    active=purpose_evidence(context,domain,observations)
    idx=support_index(predictions)
    at_command=Dict(c=>i for (i,r) in pairs(predictions) for c in r.commands)
    closed=Set(x.scope for x in rested)
    present(p)=count(q->at(frame,q...)==p.effect.value,p.effect.members)
    have=present(winner)
    missing=length(winner.effect.members)-have
    candidates=NamedTuple[]
    alternatives=NamedTuple[]
    function consider(p)
        if p.kind=="prepare"
            present(p)==length(p.effect.members) && return "restore"
            # A newly required terminal colour cannot spend an older hold.
            any(h->h[1:2] in p.effect.members && h[3]!=p.effect.value,protected) && return "preserve"
        end
        table=idx.by_point[at_command[p.command]]
        protected_inputs(table,protected) || return "preserve"
        if p.kind=="prepare"
            p.command in p.plan.universal || return "conditional"
            refs=completion_basis(p,table,active)
            isnothing(refs) && return "unconfirmed"
            push!(candidates,(;p,refs))
            return "advance"
        end
        refs=experimental_basis(p,active,closed)
        isnothing(refs) && return "uncertain"
        push!(alternatives,(;p,refs))
        "experiment"
    end
    reason=consider(winner)
    if reason!="advance"
        for p in offered
            p.kind=="prepare" && p.scope!=winner.scope && consider(p)
        end
        if isempty(candidates)
            for p in offered
                p.kind=="experiment" && consider(p)
            end
        end
    end
    options=isempty(candidates) ? alternatives : candidates
    selected=isempty(options) ? nothing : argmax(t->priority(book,t.p),options)
    next=isnothing(selected) ? nothing : selected.p
    removed=isnothing(next) || next.scope!=winner.scope ? winner.scope : nothing
    selection=isnothing(next) ? "abstain" : next.kind=="prepare" ? "advance" : "experiment"
    support=isnothing(selected) ? String[] : selected.refs
    data=(;reason,selection,removed,present=have,missing,prior=winner.scope,independent=support,
        groups=[active.groups[ref] for ref in support],protected,admitted=selection!="advance" ? 0 :
            length(next.effect.members)-present(next),options=length(options),
        replacement=isnothing(next) ? nothing : next.scope,control=false)
    next,data
end
