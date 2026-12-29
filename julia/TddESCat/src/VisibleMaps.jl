# Learn a projection of a *visible* count. A constant total, a retained
# command and a typed domain size are not alternative output labels. There
# is no mapping from a task name, colour or command to a preferred slot.
visible_store()=(;rows=Dict{Tuple,Vector{NamedTuple}}(),
    rules=Dict{Tuple,Dict{NTuple{3,Int},NamedTuple}}())
visible_roots(row)=(row.event,row.before,row.group)
visible_stale(rows,invalid)=!isempty(invalid) && any(s->!isdisjoint(visible_roots(s),invalid),rows)

function visible_count_view(frame,command,previous,profile,issued)
    isnothing(profile) && return nothing
    fibres=revision_fibres(issued)
    row=client_input(frame,1,command,previous,:aggregate,length(frame);profile)
    limits=[revision_interval(fibres,(n,)) for n in 1:profile.binding[2]]
    (;key=profile.binding,row,limits,fibres)
end

# Search only guards which can exclude a known contradiction. Store just
# the occupied cells. Each partition must have different observed answers.
function visible_projections(rows)
    result=Dict{NTuple{3,Int},NamedTuple}()
    length(rows)>=2 || return result
    width=length(first(rows).row)
    function retain(key,cases,negative)
        length(cases)>1 && any(r->r.observed!=first(cases).observed,cases) || return
        result[key]=(;cases,negative)
    end
    for p in 2:width-2
        splits=Set{Tuple{Int,Int}}()
        matches=NamedTuple[]
        negative=nothing
        for r in rows
            if r.row[p+1]==r.observed
                push!(matches,r)
            else
                isnothing(negative) && (negative=r)
                for g in 1:width-1
                    g==p || push!(splits,(g,r.row[g+1]))
                end
            end
        end
        length(matches)>1 || continue
        if isnothing(negative)
            retain((0,first(rows).row[1],p),matches,nothing)
            continue
        end
        parts=Dict{Tuple{Int,Int},Vector{NamedTuple}}()
        for r in matches,g in 1:width-1
            v=r.row[g+1]
            g==p || v==-1 || (g,v) in splits || push!(get!(Vector{NamedTuple},parts,(g,v)),r)
        end
        for ((g,v),cases) in parts
            retain((g,v,p),cases,negative)
        end
    end
    result
end

function check_visible_factor(rows,p)
    labels=Int[r.row[p+1] for r in rows]
    actual=Int[r.observed for r in rows]
    labels==actual && length(unique(labels))>=2 || error("Missing varying projection")
    if !isnothing(NativeActionCategory.CHANNEL[])
        key=NativeActionCategory.labels(labels)
        observed=NativeActionCategory.labels(actual)
        image=NativeActionCategory.projection(key,observed,observed)
        image.blocks==image.classes==length(unique(labels)) && image.conflicts==0 ||
            error("Changed finite projection")
    else
        isnothing(LIVE_AUTHORITY[]) || error("Missing native projection authority")
    end
    true
end

# The extra reader replaces at most one answer per port. A joint
# contradiction removes the implicated alternatives, then rechecks the
# restored older answers. Shadow readers retain their own revocation bills.
function visible_compose!(choices,plan,fibres)
    isempty(choices) && return
    prior=Dict{Int,Int}(n=>c.expected for c in plan.calls if c.purpose===:aggregate for n in c.members)
    for c in plan.challenges
        isnothing(c.answer.expected) || (prior[only(c.members)]=c.answer.expected)
    end
    while !isempty(choices)
        selected=copy(prior)
        for c in choices
            selected[c.member]=c.expected
        end
        rejected=revision_joint(fibres,selected)
        isnothing(rejected) && break
        attempted=length(choices)
        filter!(c->c.member ∉ rejected.subset,choices)
        length(choices)<attempted || error("Inconsistent earlier totals")
    end
end

function visible_propose(store,view,plan,invalid)
    offer=(;plan.sequence,probes=NamedTuple[],choices=NamedTuple[],reads=String[])
    isnothing(view) && return offer
    q=view.row
    for (n,(lo,hi)) in pairs(view.limits)
        lo==hi && continue
        domain=(view.key,q[1],n)
        haskey(store.rules,domain) && !visible_stale(store.rows[domain],invalid) || continue
        rules=store.rules[domain]
        support=0
        picked=nothing
        tie=false
        for key in sort!(collect(keys(rules)))
            guard,value,port=key
            q[guard+1]==value || continue
            t=rules[key]
            t.id ∉ invalid && t.trial ∉ invalid || continue
            item=(;t.id,member=n,expected=q[port+1],guard,port)
            if !t.published
                push!(offer.probes,item)
                push!(offer.reads,t.id)
            elseif lo<=item.expected<=hi
                if t.size>support
                    picked=item
                    support=t.size
                    tie=false
                elseif t.size==support && item.expected!=picked.expected
                    tie=true
                end
            end
        end
        if !tie && !isnothing(picked)
            fresh=all(r->r.observed!=picked.expected,store.rows[domain])
            push!(offer.choices,(;picked...,support,fresh))
            push!(offer.reads,picked.id)
        end
    end
    sort!(unique!(offer.reads))
    visible_compose!(offer.choices,plan,view.fibres)
    offer
end

function verify_visible_permission(index,plan)
    t=plan.visible
    t.sequence==plan.sequence && issorted(t.reads) && allunique(t.reads) && allunique(c.member for c in t.choices) &&
        all(id->id ∉ index.invalid && haskey(index.owners,id) &&
            index.owners[id].origin.kind in (:visible_trial,:visible_map),t.reads) ||
        error("Withdrawn or repeated visible map")
    for (name,entries) in ((:visible_trial,t.probes),(:visible_map,t.choices)), c in entries
        insorted(c.id,t.reads) && index.owners[c.id].origin.kind===name || error("Unauthorized count projection")
        trial=name===:visible_trial ? c.id : index.owners[c.id].origin.proof.trial
        trial ∉ index.invalid && haskey(index.owners,trial) || error("Missing count evidence")
        draft=index.owners[trial].origin.draft
        c.member==last(draft.domain) && c.port==draft.port && c.guard==draft.guard ||
            error("Different projected input")
    end
    true
end

function visible_sources(cases,negative)
    ids=String[]
    for r in cases
        append!(ids,visible_roots(r))
    end
    isnothing(negative) || append!(ids,visible_roots(negative))
    sort!(unique!(ids))
end

function visible_trial(domain,key,cases,negative,at)
    guard,value,port=key
    draft=(;domain,guard,value,port,negative=isnothing(negative) ? nothing : negative.event,
        events=String[r.event for r in cases],at)
    trial="visible-trial/"*response_digest(draft)
    (;trial,draft)
end

function visible_release(trial,member,s)
    proof=(;trial,member,s.event,s.group,s.before,s.at)
    id="visible-map/"*response_digest(proof)
    (;id,proof)
end

function reset_visible_rules!(index,rules)
    roots=String[t.trial for t in values(rules) if t.trial ∉ index.invalid]
    isempty(roots) || invalidate_dependents!(index,roots)
    empty!(rules)
end

function advance_visible!(index,domain,previous,records,s,probes,out)
    valid=visible_projections(records)
    n=last(domain)
    for key in sort!(collect(keys(previous)))
        haskey(valid,key) && continue
        guard,value,port=key
        s.row[guard+1]==value && s.row[port+1]!=s.observed || error("Unsubstantiated guard change")
        t=pop!(previous,key)
        push!(out.withdrawn,(;t.id,member=n,expected=s.row[port+1],actual=s.observed,t.published))
        invalidate_dependents!(index,(t.trial,))
    end
    for key in sort!(collect(keys(valid)))
        guard,value,port=key
        (;cases,negative)=valid[key]
        if !haskey(previous,key)
            (;trial,draft)=visible_trial(domain,key,cases,negative,s.at)
            trial in index.invalid && continue
            reads=visible_sources(cases,negative)
            register_consumer!(index,trial,(;kind=:visible_trial,draft);reads)
            push!(out.proposed,(;draft...,id=trial))
            previous[key]=(;id=trial,trial,draft,size=length(cases),published=false,proof=nothing)
        else
            t=previous[key]
            if !t.published && haskey(probes,t.id)
                probes[t.id].expected==s.observed && s.row[guard+1]==value &&
                    s.row[port+1]==s.observed || error("Unwitnessed count projection")
                check_visible_factor(cases,port)
                (;id,proof)=visible_release(t.trial,n,s)
                reads=String[t.trial;visible_roots(s)...]
                register_consumer!(index,id,(;kind=:visible_map,proof);reads)
                push!(out.published,(;proof...,id))
                t=merge(t,(;id,proof,published=true))
            end
            previous[key]=merge(t,(;size=length(cases)))
        end
    end
end

function settle_visible!(index,store,plan,view,event,group,answers,continuous)
    out=(;results=NamedTuple[],proposed=NamedTuple[],published=NamedTuple[],withdrawn=NamedTuple[])
    offer=plan.visible
    if !continuous
        for rules in values(store.rules)
            reset_visible_rules!(index,rules)
        end
        empty!(store.rows)
        empty!(store.rules)
        for c in offer.choices
            push!(out.results,(;c...,actual=nothing,status=:unknown))
        end
        return out
    end
    isnothing(view) && return out
    # A re-signed item must still reconstruct from the issued operands. A
    # source withdrawn after issue instead makes the frozen item unknown.
    if isdisjoint(offer.reads,index.invalid) && !any(s->visible_stale(s,index.invalid),values(store.rows))
        offer==visible_propose(store,view,plan,index.invalid) || error("Changed count selection")
    end
    probes=Dict(c.id=>c for c in offer.probes)
    choices=Dict(c.member=>c for c in offer.choices)
    q=view.row
    invalid=index.invalid
    for (n,(lo,hi)) in pairs(view.limits)
        lo==hi && continue
        domain=(view.key,q[1],n)
        previous=get!(Dict{NTuple{3,Int},NamedTuple},store.rules,domain)
        records=get!(Vector{NamedTuple},store.rows,domain)
        if visible_stale(records,invalid)
            reset_visible_rules!(index,previous)
            filter!(r->isdisjoint(visible_roots(r),invalid),records)
        elseif !isempty(invalid)
            for (key,t) in collect(previous)
                t.id ∉ invalid && t.trial ∉ invalid && continue
                delete!(previous,key)
                t.trial in invalid || invalidate_dependents!(index,(t.trial,))
            end
        end
        fresh=!isnothing(group) && !isempty(group) && isdisjoint((group,event,plan.before),invalid) &&
            haskey(answers,(:aggregate,q[1],n)) && all(r->group ∉ (r.group,r.event) && event ∉ (r.group,r.event),records)
        actual=fresh ? answers[(:aggregate,q[1],n)] : nothing
        if haskey(choices,n)
            c=choices[n]
            valid=fresh && any(t->t.id==c.id,values(previous))
            status=!valid ? :unknown : c.expected==actual ? :supported : :refuted
            push!(out.results,(;c...,actual=valid ? actual : nothing,status))
        end
        fresh || continue
        lo<=actual<=hi || error("Inconsistent count observation")
        evidence=(;event,plan.before,group,row=q,observed=actual,lo,hi,at=2plan.sequence+1)
        s=(;evidence...,seal=response_digest((;domain,evidence)))
        push!(records,s)
        advance_visible!(index,domain,previous,records,s,probes,out)
    end
    out
end

# Recover both the selected expression and the exact earlier payment that
# authorized it. A later observation cannot stand in for that payment.
function verify_visible_maps(k,history)
    store=history.visible_maps
    index=k.dependencies
    keys(store.rows)==keys(store.rules) || error("Incomplete visible map domains")
    tracked=Set{String}()
    for (domain,records) in store.rows
        binding,area,n=domain
        groups=Set{String}()
        at=0
        for s in records
            evidence=Base.structdiff(s,(;s.seal))
            s.seal==response_digest((;domain,evidence)) && s.row[1]==area &&
                length(s.row)==binding[3]+3 && 1<=n<=binding[2] &&
                at<s.at<=2history.sequence+1 && isodd(s.at) &&
                s.lo<=s.observed<=s.hi && s.lo<s.hi && !isempty(s.group) &&
                s.event ∉ groups && s.group ∉ groups || error("Changed visible count evidence")
            push!(groups,s.event,s.group)
            at=s.at
        end
        valid=visible_projections(records)
        for (key,t) in store.rules[domain]
            push!(tracked,t.id,t.trial)
            haskey(valid,key) && t.size==length(valid[key].cases) || error("Changed projection support")
            source=filter(s->s.at<=t.draft.at,records)
            claim=get(visible_projections(source),key,nothing)
            !isnothing(claim) && last(source).at==t.draft.at || error("Missing projection trial evidence")
            (;trial,draft)=visible_trial(domain,key,claim.cases,claim.negative,t.draft.at)
            reads=visible_sources(claim.cases,claim.negative)
            initial=get(index.owners,trial,nothing)
            trial==t.trial && draft==t.draft && revision_edges(index,trial,initial,reads) &&
                initial.origin==(;kind=:visible_trial,draft) || error("Broken projection lineage")
            additional=filter(s->s.at>draft.at,valid[key].cases)
            if !t.published
                t.id==trial && isnothing(t.proof) && isempty(additional) || error("Invalid provisional map")
                continue
            end
            isempty(additional) && error("Missing later payment")
            support=first(additional)
            check_visible_factor([claim.cases;support],last(key))
            (;id,proof)=visible_release(trial,n,support)
            entry=get(index.owners,id,nothing)
            reads=sort!(unique(String[trial;visible_roots(support)...]))
            t.id==id && t.proof==proof && revision_edges(index,id,entry,reads) &&
                entry.origin==(;kind=:visible_map,proof) || error("Changed projection release")
        end
    end
    for (id,owner) in index.owners
        get(owner.origin,:kind,nothing) in (:visible_map,:visible_trial) || continue
        id in tracked || id in index.invalid || error("Untracked count projection")
    end
    true
end
