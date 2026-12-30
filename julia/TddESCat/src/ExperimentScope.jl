# A missing origin in the segment cannot be ignored. Ask a different,
# terminal-only question. Construct its roles from the assigned events
# alone, then require that returning the other observations changes
# neither membership nor any port. No process/trajectory right follows.
function scope_basis(d,groups)
    origins=[T.confirmation_group(groups,s.event) for s in d.samples]
    dropped=findall(isnothing,origins)
    isempty(dropped) && return nothing
    result(status)=(;status,origins,dropped)
    length(dropped)==length(origins) && return result("absent")
    for i in dropped
        s=d.samples[i]
        after=i==length(d.samples) ? d.frame : d.samples[i+1].frame
        isempty(s.writes) && s.frame==after || return result("unverified")
    end
    # The sparse incidence lists omit zero entries. An unchanged column
    # in the terminal quotient cannot separate two sites. Keep the old
    # ordinals, including the holes, in the independence witness.
    history=Dict{Int,Vector{Tuple{Int,Int}}}()
    for (i,s) in pairs(d.samples)
        isnothing(origins[i]) && continue
        for (k,value) in s.writes
            push!(get!(Vector{Tuple{Int,Int}},history,k),(i,value))
        end
    end
    blocks=Dict{Vector{Tuple{Int,Int}},Vector{Int}}()
    for k in sort!(collect(keys(history)))
        push!(get!(Vector{Int},blocks,history[k]),k)
    end
    rebuilt=sort!(collect(values(blocks));by=first)
    expected=sort!([b.sites for b in d.groups if any(!iszero,b.answers)];by=first)
    rebuilt==expected || return result("unverified")
    result("reconstructed")
end

function scoped_trial!(basis,pool,c,ports,q,p,components,challenge,mode,remaining)
    (isnothing(basis) || basis.status!="reconstructed") && return nothing
    d=pool.d
    spec=components.definitions[p.index]
    exact=spec.exact
    unavailable(status)=(;status,spent=0)
    isempty(exact) && return unavailable("no_command")
    # Do not discard an unassigned negative example for the same command.
    any(i->isnothing(p.origins[i]),exact) && return unavailable("missing")
    n=length(q.answers)
    cost=(n+1)*(length(ports)+n)
    cost>remaining[] && return unavailable("incomplete")
    remaining[]-=cost
    k=first(p.sites)
    indices=Int[]
    answers=Int[]
    for (i,s) in pairs(d.samples)
        isnothing(basis.origins[i]) && continue
        first(s.command)==first(c) && D.ink(s.frame,k)==p.prior || continue
        push!(indices,i)
        push!(answers,D.paint(get(s.writes,k,0),p.prior))
    end
    local_rows=findall(i->d.samples[i].command==c,indices)
    indices[local_rows]==q.indices[exact] && answers[local_rows]==q.answers[exact] ||
        error("Changed exact command under restriction")
    if indices!=q.indices || answers!=q.answers
        # A broader fit failed. The only question left here is whether
        # previously coincident readings diverge on the complete command.
        role=answers[local_rows]
        (mode=="no_opportunity" || !allequal(role)) && return (;status="changed",spent=cost)
        data=recipe_inputs(d,c,ports,indices[local_rows])
        constant=first(role)
        copies=[(ports[i],data.current[i]) for i in eachindex(ports) if data.columns[i]==role]
        values=sort!(unique(Int[constant;last.(copies)]))
        length(values)>1 || return (;status="changed",spent=cost)
        return (;status="outside",spent=cost,exact,constant,copies,values,control=false)
    end
    # The complete fit, including all opposing rows and temporal order,
    # is identical. Build a fresh one-key program. A cold split is a
    # test of the alternatives, never a selection after the outcome.
    if !isnothing(challenge) && challenge.status=="checked"
        current=first(challenge.cases)
        programs=challenge.programs
    else
        data=components.inputs[indices].data
        fields=NamedTuple[(;column=data.columns[i],current=data.current[i],sites=[v]) for (i,v) in pairs(ports)]
        append!(fields,earlier_parameters(components.geometry[n],answers,n-1))
        current=local_images(fields,answers,exact,BitSet(),BitSet();witness=true)
        programs=prove_challenges!(current,fields,answers,exact)
    end
    isempty(programs) && return (;status="unsupported",spent=cost)
    (;status="tested",spent=cost,exact,current.values,current.routes,programs,control=false)
end

function scope_separation(basis,order,groups,ref,boundary,related)
    (isnothing(basis) || basis.status!="reconstructed") && return nothing
    events=order.reads[2:end]
    basis.origins==[T.confirmation_group(groups,id) for id in events] &&
        basis.dropped==findall(isnothing,basis.origins) || error("Changed scoped origins")
    boundary=="continuous" || return nothing
    training=events[findall(!isnothing,basis.origins)]
    related ? "overlap" : string(T.assess_source_independence(groups,ref,training).status)
end

function observe_scope(scope,actual,separation,mode)
    (isnothing(scope) || scope.status ∉ ("tested","outside")) && return nothing
    errors=isempty(actual) ? Int[] : Int[count(!=(v),actual) for v in scope.values]
    independent=!isempty(actual) && separation=="separate" && mode!="shadow"
    survivor=independent ? findfirst(iszero,errors) : nothing
    verdict=!independent ? "unknown" : isnothing(survivor) ? (allequal(actual) ? "neither" : "mixed") :
        scope.status=="outside" ? "distinguished" : "supported"
    (;separation,errors,verdict,survivor,credit=false)
end
