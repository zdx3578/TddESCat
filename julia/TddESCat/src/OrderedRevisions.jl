# An independently reproved generator can retain a failed key and bind a
# new operand. The ordinary concrete repair is hidden until *after* the
# search. Only paid observations before the obstruction constrain its cut.
order_store()=(;witnesses=NamedTuple[],requests=Dict{String,NamedTuple}(),
    active=Dict{String,NamedTuple}(),supported=Dict{Tuple{String,Int},NamedTuple}(),
    tried=Set{NTuple{3,String}}(),used_sources=Set{Tuple{String,String}}(),closed=Set{String}())
order_receipt()=(;results=NamedTuple[],requests=NamedTuple[],derived=NamedTuple[],
    authorized=NamedTuple[],withdrawn=String[])
ordered_revision_constraints(d)=(;d.purpose,d.definition,d.roots,d.question,d.guard,d.value,
    d.operands,d.supported,d.failed,d.actual)

function order_generator(a,b)
    a.purpose!==b.purpose || return nothing
    prior=discover_revision_method(a,b)
    prior.status===:generated && haskey(prior.body,:discovery) || return nothing
    rule=prior.body.discovery
    rule.keep==0 && length(rule.steps)==1 || return nothing
    # Moving the old key into the retained prefix also moves the second
    # occurrence of its original source. Maintain that shared reference.
    keep=length(a.ports)
    step=only(rule.steps)
    tests=Int[abs(t)==1 ? t : sign(t)*(keep+2) for t in step.tests]
    discovery=(;keep,steps=[merge(step,(;tests))])
    (;parent=prior.definition,discovery,source=:last_argument,
        condition=:separate_by_order,operation=:restricted_projection)
end

# A generator sees neither the new output port nor the orientation of the
# new inequality. It must bind both from a masked, already paid obstruction.
function apply_order_generator(body,d)
    body.operation===:restricted_projection && body.source===:last_argument &&
        body.condition===:separate_by_order && d.definition==body.parent || return nothing
    selection=bind_revision_ports(body.discovery,d.question)
    isnothing(selection) && return nothing
    port=last(selection.ports)
    failed=last(d.question.rows)
    2<=port<length(failed)-1 && port!=d.guard && d.failed!=d.actual &&
        failed[port+1]==d.failed && failed[d.guard+1]==d.value || return nothing
    length(d.supported)==length(d.operands)>=3 && length(unique(d.supported))>=2 &&
        all(r[d.guard+1]==d.value && r[port+1]==v for (r,v) in zip(d.operands,d.supported)) || return nothing
    # Extremal principal up-set/down-set containing the successes. Do not
    # invent an interpolated threshold or round a future answer to the cut.
    lo,hi=extrema(d.supported)
    lo<=d.failed<=hi && return nothing
    up=d.failed<lo
    boundary=up ? lo : hi
    check_visible_factor([(;row,observed=y) for (row,y) in zip(d.operands,d.supported)],port)
    (;body,port,up,boundary,d.guard,d.value,selection)
end

function derive_order(a,b,d)
    allunique((a.purpose,b.purpose,d.purpose)) &&
        isdisjoint(d.roots,revision_roots_for(a)) && isdisjoint(d.roots,revision_roots_for(b)) || return nothing
    body=order_generator(a,b)
    isnothing(body) ? nothing : apply_order_generator(body,d)
end

function ordered_revision_value(program,row)
    row[program.guard+1]==program.value || return nothing
    value=row[program.port+1]
    (program.up ? value>=program.boundary : value<=program.boundary) ? value : nothing
end

function register_order_request!(index,store,d)
    job="order-request/"*response_digest(d)
    register_consumer!(index,job,(;kind=:order_request,d);reads=[d.roots;d.parent])
    store.requests[job]=d
    job
end

function restore_order_sources!(store,history,parent)
    # Reuse the exact earlier evidence. Captures with no unresolved
    # joint refutation need no second bank of teaching demonstrations.
    prior=Set(w.scope for w in store.witnesses)
    function retain(w)
        w.scope in prior && return
        isnothing(w.failure) && length(w.ports)==1 || return
        push!(store.witnesses,w)
        push!(prior,w.scope)
    end
    for p in parent.proofs
        retain(p.a)
        retain(p.b)
    end
    id=response_digest((;parent=nothing,arity=1))
    foreach(retain,get(history.waiting,id,()))
    sort!(store.witnesses;by=w->w.settled)
end

function freeze_order_failure!(k,history,old,plan,paid,out)
    index=k.dependencies
    store=history.ordered
    visible=history.visible_maps
    active=history.active
    for v in paid.visible.results
        v.status===:refuted || continue
        n=v.member
        for u in Iterators.flatten((paid.uses,paid.challenges))
            u.purpose===:aggregate && n in u.members && u.status===:refuted &&
                u.new_role && u.actual==v.actual && haskey(store.supported,(u.id,n)) || continue
            r=old[u.id]
            r.generation==1 && length(r.ports)==1 && !haskey(r,:sensors) || continue
            j=findfirst(t->!isnothing(t.failure) && n in t.members && t.parent==r.method &&
                t.purpose===r.purpose && t.events==[r.events;paid.event],paid.repairs)
            isnothing(j) && continue
            c=active[paid.repairs[j].id]
            domain=(r.binding,r.rows[1][1],n)
            rows=visible.rows[domain]
            current=last(rows)
            current.event==paid.event && current.observed==v.actual || error("Disjoint count settlements")
            value=current.row[v.guard+1]
            prior=filter(s->s.row[v.guard+1]==value,rows[1:end-1])
            confirmed=store.supported[(u.id,n)]
            source=String[r.events;r.groups;r.dependencies;visible_roots(confirmed)...]
            for s in rows
                append!(source,visible_roots(s))
            end
            sort!(unique!(source))
            isdisjoint(source,index.invalid) && r.method ∉ index.invalid || continue
            question=port_problem([r.rows;[current.row]],[r.target;v.actual],r.ports)
            d=(;r.purpose,r.generation,parent=r.method,r.definition,at=2plan.sequence+1,
                roots=source,question,domain,paid.event,v.guard,value,
                operands=[s.row for s in prior],supported=Int[s.observed for s in prior],
                failed=v.expected,v.actual,reader=r.id,confirmed,denied=haskey(u,:replacement),
                old_expected=u.expected,map=v.id,correction=c.id,supplied=c.ports,original_port=v.port)
            id=register_order_request!(index,store,d)
            restore_order_sources!(store,history,k.constructions.method_tasks[r.method])
            push!(out.requests,(;id,d.reader,d.map,d.parent,d.correction,d.denied,d.at))
        end
    end
end

function order_rule(job,d,a,b,at)
    program=derive_order(a,b,ordered_revision_constraints(d))
    isnothing(program) && return nothing
    program.selection.ports==d.supplied && program.port==d.original_port || return nothing
    method=(;d.parent,sources=[a.scope,b.scope],program.body,at,generation=d.generation+1,trigger=job)
    generator="order-generator/"*response_digest(method)
    claim=(;generator,request=job,program,at)
    trial="order-trial/"*response_digest(claim)
    roots=sort!(unique(String[revision_roots_for(a);revision_roots_for(b);d.roots;d.parent;job;generator;trial]))
    (;id=trial,roots,basis=roots,paid=false,claim,method,trial,proof=nothing)
end

# A lost confirmation can demote a valid trial. A lost ancestor cannot.
function authorized_order(t,invalid)
    t.id ∉ invalid && isdisjoint(t.roots,invalid) && return t
    t.paid && isdisjoint(t.basis,invalid) || return nothing
    merge(t,(;id=t.trial,paid=false,roots=t.basis,proof=nothing))
end

function activate_orders!(index,store,at)
    created=NamedTuple[]
    for job in sort!(collect(keys(store.requests));by=k->(store.requests[k].at,last(store.requests[k].domain),k))
        job in store.closed && continue
        d=store.requests[job]
        if haskey(store.active,job)
            t=authorized_order(store.active[job],index.invalid)
            if !isnothing(t)
                store.active[job]=t
                continue
            end
            delete!(store.active,job)
        end
        at>=d.at && isdisjoint(d.roots,index.invalid) && d.parent ∉ index.invalid && job ∉ index.invalid || continue
        eligible=[w for w in store.witnesses if w.settled<=at && w.purpose!==d.purpose &&
            isdisjoint(revision_roots_for(w),index.invalid) && isdisjoint(revision_roots_for(w),d.roots)]
        all(w->w.purpose===first(eligible).purpose,eligible) && continue
        for i in eachindex(eligible)
            haskey(store.active,job) && break
            for j in i+1:length(eligible)
                a,b=eligible[i],eligible[j]
                a.purpose===b.purpose && continue
                evidence=(job,response_digest(sort!(unique([revision_roots_for(a);revision_roots_for(b)]))))
                evidence in store.used_sources && continue
                k=(job,a.scope,b.scope)
                k in store.tried && continue
                push!(store.tried,k)
                t=order_rule(job,d,a,b,at)
                isnothing(t) && continue
                (;generator)=t.claim
                generator ∉ index.invalid && t.trial ∉ index.invalid || continue
                reads=String[revision_roots_for(a);revision_roots_for(b);job;d.parent]
                register_consumer!(index,generator,(;kind=:order_generator,t.method);reads)
                register_consumer!(index,t.trial,(;kind=:order_trial,t.claim);reads=[job,generator])
                push!(store.used_sources,evidence)
                store.active[job]=t
                push!(created,(;t.id,t.method,t.claim...))
                break
            end
        end
    end
    created
end

# A visible-map choice already owns its port. Leave all previous choices
# untouched and verify the joint constraint against their combined values.
function order_propose(store,view,base,invalid)
    offer=(;probes=NamedTuple[],choices=NamedTuple[])
    isnothing(view) && return offer
    occupied=Set(c.member for c in base.visible.choices)
    for job in sort!(collect(keys(store.active));by=k->(store.requests[k].at,last(store.requests[k].domain),k))
        t=authorized_order(store.active[job],invalid)
        isnothing(t) && continue
        domain=store.requests[job].domain
        n=last(domain)
        (domain[1],domain[2])==(view.key,view.row[1]) && n ∉ occupied || continue
        expected=ordered_revision_value(t.claim.program,view.row)
        lo,hi=view.limits[n]
        !isnothing(expected) && lo<hi && lo<=expected<=hi || continue
        push!(t.paid ? offer.choices : offer.probes,(;t.id,request=job,member=n,expected))
        push!(occupied,n)
    end
    isempty(offer.choices) && return offer
    prior=Dict{Int,Int}(n=>c.expected for c in base.calls if c.purpose===:aggregate for n in c.members)
    for c in base.challenges
        isnothing(c.answer.expected) || (prior[only(c.members)]=c.answer.expected)
    end
    for c in base.visible.choices
        prior[c.member]=c.expected
    end
    calls=[(;purpose=:aggregate,members=[n],expected) for (n,expected) in prior]
    visible_compose!(offer.choices,(;calls,challenges=()),view.fibres)
    offer
end

function check_order_permission(index,plan)
    live=Set{Int}(c.member for c in plan.visible.choices)
    for (rows,kind) in ((plan.ordered.probes,:order_trial),(plan.ordered.choices,:order_reader)),c in rows
        c.id ∉ index.invalid && haskey(index.owners,c.id) &&
            index.owners[c.id].origin.kind===kind && c.member ∉ live || error("Unauthorized refined output")
        trial=kind===:order_trial ? c.id : index.owners[c.id].origin.proof.trial
        trial ∉ index.invalid && haskey(index.owners,trial) &&
            index.owners[trial].origin.claim.request==c.request &&
            c.request ∉ index.invalid && haskey(index.owners,c.request) &&
            c.member==last(index.owners[c.request].origin.d.domain) ||
            error("Changed refined obligation")
        program=index.owners[trial].origin.claim.program
        (program.up ? c.expected>=program.boundary : c.expected<=program.boundary) ||
            error("Order output beyond proved region")
        push!(live,c.member)
    end
    true
end

function order_paid!(index,store,out,choice,actual,before,event,group,at)
    job=choice.request
    t=store.active[job]
    t.id==choice.id || error("Changed order generator")
    status=isnothing(actual) ? :unknown : actual==choice.expected ? :supported : :refuted
    push!(out.results,(;choice...,actual,status,probe=!t.paid))
    if status===:refuted
        push!(out.withdrawn,t.id)
        invalidate_dependents!(index,(t.claim.generator,))
        delete!(store.active,job)
        push!(store.closed,job)
    elseif status===:supported && !t.paid
        proof=(;t.trial,before,event,group,at)
        id="order-reader/"*response_digest(proof)
        reads=String[t.trial;before;event;group]
        register_consumer!(index,id,(;kind=:order_reader,proof);reads)
        roots=sort!(unique(String[t.roots;before;event;group]))
        store.active[job]=merge(t,(;id,paid=true,proof,roots))
        push!(out.authorized,(;proof...,id))
    end
end

function settle_orders!(k,history,old,plan,paid,continuous)
    index=k.dependencies
    store=history.ordered
    out=order_receipt()
    offer=plan.ordered
    if !continuous
        for (items,probe) in ((offer.probes,true),(offer.choices,false)),c in items
            push!(out.results,(;c...,actual=nothing,status=:unknown,probe))
        end
        roots=String[job for job in keys(store.requests) if job ∉ index.invalid]
        isempty(roots) || invalidate_dependents!(index,roots)
        foreach(empty!,values(store))
        return out
    end
    at=2plan.sequence+1
    for c in Iterators.flatten((offer.probes,offer.choices))
        job=c.request
        t=store.active[job]
        role=authorized_order(t,index.invalid)
        if c.id!=t.id
            !isnothing(role) && role.id==c.id || error("Unrelated trial replacement")
            store.active[job]=t=role
        end
        d=store.requests[job]
        rows=get(history.visible_maps.rows,d.domain,())
        eligible=!isempty(rows) && last(rows).event==paid.event && last(rows).at==at &&
            isdisjoint((paid.event,paid.group),t.roots) && t.id ∉ index.invalid
        actual=eligible ? last(rows).observed : nothing
        order_paid!(index,store,out,c,actual,plan.before,paid.event,paid.group,at)
    end
    freeze_order_failure!(k,history,old,plan,paid,out)
    append!(out.derived,activate_orders!(index,store,at))
    filter!(entry->haskey(history.active,first(first(entry))),store.supported)
    out
end

function verify_orders(k,store,at)
    index=k.dependencies
    # The graph must agree in both directions. Removing every reference
    # from the runtime store cannot silently erase a live obligation.
    for (id,entry) in index.owners
        startswith(id,"order-") && id ∉ index.invalid || continue
        if startswith(id,"order-request/")
            haskey(store.requests,id) || error("Missing order obstruction")
        elseif startswith(id,"order-trial/")
            t=get(store.active,entry.origin.claim.request,nothing)
            !isnothing(t) && t.trial==id || error("Missing active order trial")
        elseif startswith(id,"order-reader/")
            trial=get(index.owners,entry.origin.proof.trial,nothing)
            isnothing(trial) && error("Missing approval source")
            t=get(store.active,trial.origin.claim.request,nothing)
            !isnothing(t) && t.paid && t.id==id || error("Missing active order projection")
        end
    end
    for (job,d) in store.requests
        entry=get(index.owners,job,nothing)
        parent=get(k.constructions.method_tasks,d.parent,nothing)
        !isnothing(parent) && parent.kind===:revision_method && parent.definition==d.definition &&
            parent.article.body.version==d.generation && d.event in d.roots &&
            job=="order-request/"*response_digest(d) && d.at<=at &&
            revision_edges(index,job,entry,sort!(unique([d.roots;d.parent]))) &&
            entry.origin==(;kind=:order_request,d) || error("Changed order obstruction")
    end
    for (job,t) in store.active
        d=store.requests[job]
        sources=t.method.sources
        length(sources)==2 && d.at<=t.method.at<=at && job ∉ store.closed || error("Missing order sources")
        examples=map(sources) do source
            i=findfirst(w->w.scope==source,store.witnesses)
            !isnothing(i) && store.witnesses[i].settled<=t.method.at || error("Postdated order source")
            store.witnesses[i]
        end
        a,b=examples
        prior=order_rule(job,d,a,b,t.method.at)
        !isnothing(prior) && t.method==prior.method && t.basis==prior.basis &&
            (job,response_digest(sort!(unique([revision_roots_for(a);revision_roots_for(b)])))) in store.used_sources &&
            t.claim==prior.claim && t.trial==prior.trial ||
            error("Changed derived order predicate")
        generator=t.claim.generator
        method=get(index.owners,generator,nothing)
        trial=get(index.owners,t.trial,nothing)
        reads=sort!(unique(String[revision_roots_for(a);revision_roots_for(b);job;d.parent]))
        revision_edges(index,generator,method,reads) && method.origin==(;kind=:order_generator,t.method) &&
            revision_edges(index,t.trial,trial,sort([job,generator])) &&
            trial.origin==(;kind=:order_trial,t.claim) || error("Broken order dependencies")
        if t.paid
            p=t.proof
            id="order-reader/"*response_digest(p)
            authorized=get(index.owners,id,nothing)
            reads=sort!(unique(String[t.trial;visible_roots(p)...]))
            t.id==id && t.trial==p.trial && t.method.at<p.at<=at &&
                isdisjoint((p.event,p.group),prior.roots) &&
                sort!(unique(String[prior.roots;visible_roots(p)...]))==t.roots &&
                revision_edges(index,id,authorized,reads) && authorized.origin==(;kind=:order_reader,proof=p) ||
                error("Unpaid order projection")
        else
            t==prior || error("Incorrect order trial")
        end
    end
    true
end
