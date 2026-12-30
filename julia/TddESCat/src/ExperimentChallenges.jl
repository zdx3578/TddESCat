# A competing explanation is a test, never an extra vote or a forecast
# override. The query, observed before-frames and the old decision are
# fixed. Only permissions to use outputs and to register input ports vary.
function challenge_candidate(p,answers,a)
    isnothing(p.final) && return false
    values=isnothing(a.use) ? a.values : (a.use.value,)
    peers=(p.prior,p.reference,p.latest,last(answers))
    any(v->v ∉ peers && any(!=(v),p.final),values)
end

# A witness row j for a current key can use only parameters matching that
# row. If an opposing row survives their whole intersection then no
# supported function on any subset separates the query. A partial table
# restricted to this one fibre suffices in the converse direction.
function local_images(fields,answers,exact,denied,hidden;witness=false)
    n=length(answers)
    live=setdiff(collect(1:n),denied)
    active=Int[]
    for (z,f) in pairs(fields)
        k=first(f.sites)
        if k<0
            # Preserve the original order. A deleted label cannot become
            # a bottom value, or close the gap between two other rows.
            any(i->i-k==n+1 || i-k<=n && i-k ∉ denied,denied) && continue
        elseif k in hidden
            continue
        end
        push!(active,z)
    end
    routes=NamedTuple[]
    rejected=Tuple{Int,Int}[]
    seen=BitSet()
    for j in exact
        (j in denied || answers[j] in seen) && continue
        others=Int[i for i in live if answers[i]!=answers[j]]
        oppose=copy(others)
        used=Int[]
        for z in active
            isempty(oppose) && break
            f=fields[z]
            f.column[j]==f.current || continue
            count=length(oppose)
            filter!(i->f.column[i]==f.current,oppose)
            length(oppose)<count && push!(used,z)
        end
        if !isempty(oppose)
            push!(rejected,(j,first(oppose)))
            continue
        end
        push!(seen,answers[j])
        # Withhold all old permissions. Reconstruct a new partial map even
        # when the original producer used a different family or a spare alias.
        separates(i,z)=fields[z].column[i]!=fields[z].current
        for pos in reverse(eachindex(used))
            all(i->any(t->t!=pos && separates(i,used[t]),eachindex(used)),others) &&
                deleteat!(used,pos)
        end
        inputs=Int[first(fields[z].sites) for z in used]
        deletions=Int[]
        if witness
            for z in used
                i=findfirst(i->all(t->t==z || !separates(i,t),used),others)
                isnothing(i) && error("Redundant challenge premise")
                push!(deletions,others[i])
            end
        end
        push!(routes,(;row=j,value=answers[j],inputs,deletions))
    end
    sort!(routes;by=r->r.value)
    (;values=collect(seen),routes,rejected)
end

# Keep the earliest occurrence of every confirmation class as a stable
# representative. Unknown origins may be studied, but not certified.
function challenge_roots(d,groups)
    firsts=Dict{String,Int}()
    known=true
    roots=Int[]
    for (i,s) in pairs(d.samples)
        origin=T.confirmation_group(groups,s.event)
        known &= !isnothing(origin)
        push!(roots,isnothing(origin) ? i : get!(firsts,origin,i))
    end
    (;roots,known)
end

function intervention_plans(d,ports,q,revisit,sources,roots)
    earlier=isnothing(revisit) ? nothing : findfirst(==(revisit),sources)
    isnothing(revisit) || !isnothing(earlier) || error("Lost previous comparison")
    worlds=NamedTuple[]
    function add(kind,root,rows,hidden)
        push!(worlds,(;kind,root,rows,hidden))
    end
    add("current",0,Int[],Int[])
    isnothing(earlier) && return worlds
    start=q.indices[earlier]
    new_rows=collect(earlier:length(q.indices))
    activations=Dict{Int,Vector{Int}}()
    opened=Int[]
    # The old language retains every still-readable physical alias.
    # A later, independent write can register a port again.
    for k in ports
        iszero(k) && continue
        events=findall(i->haskey(d.samples[i].writes,k),eachindex(d.samples))
        isempty(events) && error("Invisible physical input")
        first(events)>=start && push!(opened,k)
        activations[k]=unique(roots[events])
    end
    add("before",0,new_rows,opened)
    add("without_inputs",0,Int[],opened)
    add("without_outputs",0,new_rows,Int[])
    changes=BitSet(roots[q.indices[new_rows]])
    for k in opened
        union!(changes,activations[k])
    end
    function mask(kind,group,blocked)
        rows=findall(k->roots[k] in blocked,q.indices)
        hidden=Int[k for k in ports if !iszero(k) && all(in(blocked),activations[k])]
        add(kind,group,rows,hidden)
    end
    mask("joint",0,changes)
    for root in changes
        mask("single",root,(root,))
    end
    worlds
end

function prove_challenges!(current,fields,answers,exact)
    isempty(current.routes) && return NamedTuple[]
    lookup=Dict(first(f.sites)=>f for f in fields)
    probes=map(current.routes) do r
        inputs=[lookup[k] for k in r.inputs]
        (;columns=Vector{Int}[f.column for f in inputs],query=Int[f.current for f in inputs],answers)
    end
    replies=Native.structure_factors!(Native.CHANNEL[],probes)
    programs=NamedTuple[]
    for (i,r) in pairs(current.routes)
        proof=proved_factor(probes,replies,i,exact)
        r.row in proof.eligible && proof.local_value==r.value && !isnothing(proof.body) ||
            error("Missing supported competing explanation")
        body=proof.body
        T.finite_table(body.domain,body.values)(probes[i].query)==r.value || error("Challenge execution")
        # Use only this verified key. A correct verdict about this key
        # cannot establish a different fibre of a larger fitted table.
        program=image_program("product",r.inputs,
            (;domain=[probes[i].query],values=[r.value],restricted=true))
        push!(programs,(;program,support=proof.eligible))
    end
    programs
end

function competing_images!(pool,ports,q,p,a,components,remaining)
    challenge_candidate(p,q.answers,a) || return nothing
    n=length(q.answers)
    cost=(n+1)*(length(ports)+n)
    cost>remaining[] && return (;status="incomplete",spent=0)
    basis=challenge_roots(pool.d,pool.groups)
    plans=intervention_plans(pool.d,ports,q,a.revisit,p.sources,basis.roots)
    distinct=unique([(s.rows,s.hidden) for s in plans])
    cost*=length(distinct)
    cost>remaining[] && return (;status="incomplete",spent=0)
    remaining[]-=cost
    data=components.inputs[q.indices].data
    fields=NamedTuple[(;column=data.columns[i],current=data.current[i],sites=[k]) for (i,k) in pairs(ports)]
    append!(fields,earlier_parameters(components.geometry[n],q.answers,n-1))
    exact=components.definitions[p.index].exact
    cases=NamedTuple[]
    for (i,(rows,hidden)) in pairs(distinct)
        s=local_images(fields,q.answers,exact,BitSet(rows),BitSet(hidden);witness=i==1)
        push!(cases,(;rows,hidden,s...))
    end
    tests=[(;s.kind,s.root,case=findfirst(==((s.rows,s.hidden)),distinct)) for s in plans]
    current=first(cases)
    values=current.values
    (isnothing(a.use) ? issubset(a.values,values) : a.use.value in values) ||
        error("A supported explanation vanished from the complete local image")
    programs=prove_challenges!(current,fields,q.answers,exact)
    addition=Int[]
    if !isnothing(a.revisit)
        blockers=filter(t->t.kind in ("before","joint"),tests)
        for v in values
            all(t->v ∉ cases[t.case].values,blockers) && push!(addition,v)
        end
    end
    pairs_count=length(values)*(length(values)-1)÷2
    (;status="checked",spent=cost,origins=basis.known,raw="incomparable",
      tests,cases,programs,addition,pairs=pairs_count,control=false)
end

function measure_challenge(p,actual,separation,mode)
    t=p.challenge
    (isnothing(t) || t.status=="incomplete") && return nothing
    values=first(t.cases).values
    errors=isempty(actual) ? Int[] : Int[count(!=(v),actual) for v in values]
    independent=t.origins && separation=="separate" && mode!="shadow" && !isempty(actual)
    survivor=independent ? findfirst(iszero,errors) : nothing
    verdict=!independent ? "unknown" : !isnothing(survivor) ? "supported" :
        allequal(actual) ? "neither" : "mixed"
    (;errors,verdict,survivor,broken=independent ? t.pairs : nothing,control=false)
end
