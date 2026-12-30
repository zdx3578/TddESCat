# An already issued command can pay several actual readings. Only the
# original owner receives service. These records neither vote nor start
# experiments and disappear with the continuous source suffix.
function account!(book,order,checks,event)
    paid=Dict(c.id=>c for c in checks)
    for r in order.predictions
        r.command==order.selected || continue
        for e in r.effects
            e.phase==0 || continue
            c=get(paid,e.id,nothing)
            isnothing(c) && continue
            key=c.key
            old=pop!(book.opportunities,key,nothing)
            isempty(e.rivals) && continue
            c.id==e.id && length(c.observed)==length(e.members) || error("Incomplete first-use reading")
            actual=count(!=(e.value),c.observed)
            (actual==0)===c.matched || error("Incorrect first-use payment")
            rivals=sort(e.rivals)
            reuse=nothing
            if !isnothing(old)
                old.event!=event || error("Repeated payment for one decision")
                prior=count(!=(old.value),c.observed)
                reuse=(;opened=old.event,event,previous=old.id,same=old.rivals==rivals,
                    first=old.actual,prior,actual,avoided=prior-actual)
            end
            book.opportunities[key]=(;event,e.id,e.value,rivals,actual,reuse)
        end
    end
end

# For a single new labelled occurrence and 0-1 loss per member, compare
# every possible empirical posterior minimiser to the current minimiser.
# Ties and unsupported weights cannot certify that the decision is stable.
function unchanged_decision(t,e)
    w=t.weights
    isnothing(w) && return nothing
    # Each possible singleton changes only its own weight, so the highest
    # challenger after an observation suffices to check the whole family.
    i=argmax(w)
    t.answers[i]==e.value && all(j->i==j || w[j]+1<w[i],eachindex(w)) || return nothing
    fill(e.value,length(t.answers))
end

function repeat_proof(book,p,domain,records)
    t=p.trial
    isnothing(t) && return nothing
    old=get(book.opportunities,t.key,nothing)
    isnothing(old) && return nothing
    u=old.reuse
    e=p.effect
    isnothing(u) && return nothing
    e.phase==0 && e.id==old.id==u.previous && u.same && old.rivals==sort(e.rivals) &&
        u.first==u.prior==u.actual==u.avoided==0 || return nothing
    post=unchanged_decision(t,e)
    isnothing(post) && return nothing
    # The former reading and its first later use must support this exact
    # role now. Every live rival must disagree on a visible antecedent.
    # A rival under the same inputs immediately reopens the experiment.
    yes=only(a.sources for a in e.evidence if a.value==e.value)
    all(ref->ref in domain && ref in yes && haskey(records,ref),(u.opened,u.event)) || return nothing
    guards=Clause[[(q...,e.prior) for q in e.members];sort(e.guards)]
    for ref in (u.opened,u.event)
        row=records[ref]
        row.command==p.command && all(q->visible(row.frame,q),guards) || return nothing
    end
    misses=Tuple{String,Int,Int,Int,Int}[]
    for a in e.evidence
        a.value==e.value && continue
        for ref in a.sources
            ref in domain && haskey(records,ref) || return nothing
            row=records[ref]
            row.command==p.command || return nothing
            index=findfirst(q->!visible(row.frame,q),guards)
            isnothing(index) && return nothing
            x,y,v=guards[index]
            push!(misses,(ref,x,y,v,at(row.frame,x,y)))
        end
    end
    isempty(misses) && return nothing
    # Forecast support can omit evidence through another history variable.
    # Even such a counterexample reopens this exact visible question.
    for row in values(records)
        row.command==p.command && all(q->visible(row.frame,q),guards) || continue
        width=size(row.frame,2)
        for (x,y) in e.members
            token=get(row.writes,x+1+y*width,0)
            (token==0 ? e.prior : token%256)==e.value || return nothing
        end
    end
    (;t.key,p.command,program=e.id,p.scope,u.opened,u.event,u.first,u.prior,u.actual,u.avoided,
        t.answers,t.weights,post,misses=sort!(misses))
end

# The original question remains a possible use of the same projection.
# Collect its first-use evidence without changing service or eligibility.
function observed_uses(book,offered,domain,observations)
    rested=NamedTuple[]
    (isempty(book.opportunities) || isempty(observations)) && return rested
    any(p->!isnothing(p.trial) && haskey(book.opportunities,p.trial.key),offered) || return rested
    records=Dict(r.event=>r for r in observations)
    for p in offered
        proof=repeat_proof(book,p,domain,records)
        isnothing(proof) || push!(rested,proof)
    end
    sort!(rested;by=x->x.key)
end

# A zero increment concerns one experiment's loss, not the value of
# preparing a different effect, completing a handoff or acquiring control.
# First run ordinary service. Transfer that one opportunity only to another
# unresolved experiment with the same service count and loss domain.
function choose(book,offered,rested)
    isempty(offered) && return nothing
    winner=argmax(p->priority(book,p),offered)
    (isempty(rested) || isnothing(winner.trial)) && return winner
    i=findfirst(x->x.scope==winner.scope,rested)
    (isnothing(i) || something(winner.trial.realised,0.0)<0) && return winner
    proven=Set(x.scope for x in rested)
    count=get(book.attempted,winner.scope,0)
    same(p)=!isnothing(p.trial) && p.scope ∉ proven &&
        p.effect.phase==winner.effect.phase && length(p.effect.members)==length(winner.effect.members) &&
        get(book.attempted,p.scope,0)==count && something(p.trial.realised,0.0)>=0
    alternatives=filter(same,offered)
    isempty(alternatives) && return winner
    proposal=argmax(p->priority(book,p),alternatives)
    rested[i]=merge(rested[i],(;redirect=proposal.scope,attempts=count))
    proposal
end

include("GeneratedValue.jl")
