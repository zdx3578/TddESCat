# After a disproof, ask which other visible pigment has a stable area on
# prior successes and excludes every observed failure of the same rule.
# This proposes a conditional prediction, never a new permission.
member_area_key(ref)="member-area/"*ref

function member_areas(parts)
    counts=Dict{Int,Int}()
    for cells in parts.groups
        ink=Int(first(cells)[3])
        counts[ink]=get(counts,ink,0)+length(cells)
    end
    return counts
end

function remember_member_areas!(index,parts,prior,ref,groups;seal=false)
    counts=member_areas(parts)
    proof=[get(groups,prior,nothing),get(groups,ref,nothing)]
    origin=(;kind=:member_area,before=prior,event=ref,counts,groups=proof)
    if seal
        # A previously eliminated column must remain eliminated by the
        # very same observations, including their independence groups.
        palette=Tuple((k,counts[k]) for k in sort!(collect(keys(counts))))
        origin=merge(origin,(;palette,pair=Tuple(proof)))
    end
    register_consumer!(index,member_area_key(ref),origin;reads=[prior,ref])
end

function member_area_sample(index,r)
    key=member_area_key(r.event)
    a=get(index.owners,key,nothing)
    if isnothing(a) || key in index.invalid || !isdisjoint(a.reads,index.invalid)
        return nothing
    end
    origin=a.origin
    origin.kind==:member_area && origin.before==r.before && origin.event==r.event ||
        error("Unbound member area")
    if hasproperty(origin,:palette)
        length(origin.counts)==length(origin.palette) &&
            all(p->get(origin.counts,p[1],nothing)==p[2],origin.palette) &&
            Tuple(origin.groups)==origin.pair || error("Changed member area evidence")
    end
    hasproperty(r,:groups) && r.groups!=origin.groups && error("Conflicting member groups")
    source=(;r.id,r.before,r.event,origin.groups)
    return (;source,origin.counts)
end

function member_revision(index,positive,negative,areas;omit=(),reuse=false)
    # A missing disproof must never make an otherwise blocked rule usable.
    support=NamedTuple[]
    veto=NamedTuple[]
    for r in positive
        sample=member_area_sample(index,r)
        isnothing(sample) && return nothing
        nothing in sample.source.groups || push!(support,sample)
    end
    for r in negative
        sample=member_area_sample(index,r)
        isnothing(sample) && return nothing
        push!(veto,sample)
    end
    isempty(support) && return nothing
    sort!(support;by=s->s.source.id)
    sort!(veto;by=s->s.source.id)
    model=first(positive).model
    sources=[r.source for r in support]
    failures=[r.source for r in veto]
    columns=NamedTuple[]
    distinct=length(unique(last(p.groups) for p in sources))
    method=reuse && isempty(omit) && distinct>=2 ?
        member_method(index,first(positive).definition,sources,failures) : nothing
    if distinct>=2
        palette=isnothing(method) ? first(support).counts : ((c.ink,c.area) for c in method.columns)
        for (ink,area) in palette
            (ink==model.ink || ink==model.target || ink in omit) && continue
            all(s->get(s.counts,ink,0)==area,support) || continue
            all(s->get(s.counts,ink,0)!=area,veto) || continue
            push!(columns,(;ink,area,actual=get(areas,ink,0)))
        end
        sort!(columns;by=c->c.ink)
    end
    # All equally adequate alternatives must agree on this public input.
    status=distinct<2 ? "insufficient_groups" : isempty(columns) ? "inseparable" :
        all(c->c.actual==c.area,columns) ? "reopened" :
        all(c->c.actual!=c.area,columns) ? "excluded" : "ambiguous"
    result=(;first(positive).definition,sources,failures,distinct,columns,status)
    isnothing(method) && return result
    # Do not silently apply a survivor after the old evidence is withdrawn.
    # The old may have been issued on another member of the same definition.
    width=count(k->k!=model.ink && k!=model.target,keys(first(support).counts))
    return merge(result,(;reuse=(;method=method.id,method.reader,method.event,method.example,
        method.revision,eligible=width,checked=length(method.columns))))
end

function member_revisions(index,space,command,areas;omit=(),reuse=false)
    rows=get(index.watches,(:interest,space,1,command),())
    valid(id)=id ∉ index.invalid && isdisjoint(index.owners[id].reads,index.invalid)
    failures=Dict{String,Vector{NamedTuple}}()
    for id in rows
        owner=index.owners[id]
        owner.origin.kind==:member_retirement && valid(id) || continue
        r=owner.origin.fact
        push!(get!(Vector{NamedTuple},failures,r.definition),r)
    end
    studies=NamedTuple[]
    revised=NamedTuple[]
    isempty(failures) && return (;studies,revised)
    successful=Dict{String,Vector{NamedTuple}}()
    for id in rows
        owner=index.owners[id]
        owner.origin.kind==:member_example && valid(id) || continue
        r=owner.origin.fact
        haskey(failures,r.definition) || continue
        push!(get!(Vector{NamedTuple},successful,r.definition),r)
    end
    isempty(successful) && return (;studies,revised)
    current=areas()
    for k in sort!(collect(keys(successful)))
        positive=successful[k]
        revision=member_revision(index,positive,failures[k],current;omit,reuse)
        isnothing(revision) && continue
        push!(studies,revision)
        revision.status=="reopened" || continue
        proof=argmin(r->(length(unique(r.groups))<2,r.sequence,r.id),filter(r->nothing ∉ r.groups,positive))
        push!(revised,merge(proof,(;revision=semantic_hash(revision))))
    end
    return (;studies,revised)
end

function member_proof(r)
    p=(;r.id,r.definition,r.before,r.event,r.groups)
    return hasproperty(r,:revision) ? merge(p,(;r.revision)) : p
end

function member_revision_independence(forecast,p,groups,before,event)
    hasproperty(p,:revision) || return member_independence(p,groups,before,event)
    test=only(s for s in forecast.reopenings if s.definition==p.definition)
    test.status=="reopened" && semantic_hash(test)==p.revision || error("Changed member condition")
    current=(get(groups,before,nothing),get(groups,event,nothing))
    training=Set(g for pair in (test.sources,test.failures) for r in pair for g in r.groups)
    (nothing in current || nothing in training) && return "missing_group"
    allunique(current) && isdisjoint(current,training) || return "shared_group"
    return "outside_revision"
end
