# Substitute generators of the same *observed* occurrence. A different
# position with the same generator is an alias and is deliberately excluded.
# This is a decision procedure for a finite meet-generated interface.
function substitute(a::Interface,i::Int;allowed=Returns(true))
    c=a.closure
    check(i in eachindex(c.paths),"Unknown source state")
    i in a.strict || return nothing
    path=c.paths[i]
    target=c.states[i]&a.keep
    letters=c.domain.letters
    relevant=[k for k in eachindex(letters) if (letters[k]&target)==target && allowed(k)]
    # Every different irredundant expression omits an original generator.
    # For that omission the meet of *all* remaining supersets is the most
    # restrictive possible image. A residual bit excludes every subset.
    suffix=Vector{BigInt}(undef,length(relevant)+1)
    for banned in path
        suffix[end]=a.keep
        for j in reverse(eachindex(relevant))
            k=relevant[j]
            suffix[j]=k==banned ? suffix[j+1] : suffix[j+1]&letters[k]
        end
        first(suffix)==target || continue
        prefix=a.keep
        other=Int[]
        for (j,k) in pairs(relevant)
            (k==banned || (prefix&suffix[j+1])==target) && continue
            push!(other,k)
            prefix&=letters[k]
        end
        check(prefix==target && !isempty(other),"Incomplete replacement")
        return other
    end
    nothing
end

# All observations of a parent depend on a child's retained class. certify()
# establishes descent in both slots. A changed raw witness must never be
# transported silently to another observation such as counting or identity.
function exchange(a::Interface,i::Int,indices)
    c=a.closure
    check(i in a.strict && !isempty(indices) && allunique(indices) &&
          all(k->k in eachindex(c.domain.letters),indices),"Invalid replacement")
    original=c.paths[i]
    check(!issubset(original,indices),"Only a reordered or extended source")
    new=expand(c,indices)
    j=c.ids[new]
    check(a.labels[j]==a.labels[i],"Changed interface")
    # Exactly the members of an irredundant replacement have a private
    # witness on deletion. Use prefix/suffix products to certify all at once.
    suffix=Vector{BigInt}(undef,length(indices)+1)
    suffix[end]=a.keep
    for k in reverse(eachindex(indices))
        suffix[k]=suffix[k+1]&c.domain.letters[indices[k]]
    end
    prefix=a.keep
    witnesses=Int[]
    contexts=Vector{Int}[]
    for (k,generator) in pairs(indices)
        extra=(prefix&suffix[k+1])⊻suffix[1]
        check(!iszero(extra),"Redundant member in replacement")
        key=trailing_zeros(extra)+1
        push!(witnesses,c.domain.keys[key])
        if a.use==:exists
            # Every retained key is maximal. Generators containing it give
            # an isolating continuation, making the omission observable.
            mark=bit(key)
            isolator=findall(x->!iszero(x&mark),c.domain.letters)
            (expand(c,isolator)&a.keep)==mark || error("Unseparated private witness")
            push!(contexts,[first(c.domain.sites[t]) for t in isolator])
        end
        prefix&=c.domain.letters[generator]
    end
    sites=Int[first(c.domain.sites[k]) for k in indices]
    (;sites,witnesses,contexts,raw_equal=c.states[i]==new,output=values_at(c.domain,new))
end


# Scope is the *source* occurrence and selected observation. The external
# command is unchanged. An alternative is paid separately on the same receipt
# and never adds a second independent source.
function substitutions(d,s,column,a,inputs,bound)
    rows=NamedTuple[]
    # Seek a transferable binding before falling back to a source-only
    # certificate. Original occurrences stay available for other queries.
    choices=Dict{Int,Int}()
    function findsite(k)
        get!(choices,k) do
            sites=a.closure.domain.sites[k]
            hit=findfirst(p->D.ink(s.frame,p)==D.ink(d.frame,p),sites)
            isnothing(hit) ? 0 : sites[hit]
        end
    end
    for (position,i) in pairs(inputs)
        path=substitute(a,i;allowed=k->!iszero(findsite(k)))
        available=!isnothing(path)
        available || (path=substitute(a,i))
        isnothing(path) && continue
        proof=exchange(a,i,path)
        sites=available ? findsite.(path) : proof.sites
        p=merge(proof,(;position,sites))
        at=only(guard(s.frame,[p.sites]))
        active=at==only(guard(d.frame,[p.sites]))
        active==available || error("Stale domain of substitution")
        only(readings(d,s,column,[p.sites]))==p.output || error("Detached substitute")
        paths=copy(bound)
        paths[p.position]=p.sites
        program=wiring(s.event,paths)
        inputs_at_sites=[tokens(d,s,column,q) for q in program.sites]
        isempty(evaluate(program.term,inputs_at_sites)) || error("Changed parent")
        span=incidence(s.event,s.before,[p.sites],p.output)
        push!(rows,(;p...,prior=at,active,program.slots,span))
    end
    rows
end

# A valid factorization of a source does not certify that the two
# decompositions will continue to agree. Check paid bindings before use.
function failed_exchanges(d,winner,proof)
    failures=NamedTuple[]
    length(winner.indices)>1 && !isempty(proof.substitutions) || return failures
    signatures(paths,s)=begin
        left,right=readings(d,s,winner.column,paths)
        [!isempty(left),!isempty(right),!isdisjoint(left,right)]
    end
    for candidate in proof.substitutions
        candidate.active || continue
        paths=copy(winner.paths)
        paths[candidate.position]=candidate.sites
        for slot in @view winner.indices[2:end]
            s=d.samples[slot]
            guard(s.frame,winner.paths)==winner.prior || continue
            only(guard(s.frame,[candidate.sites]))==candidate.prior || continue
            original=signatures(winner.paths,s)
            replacement=signatures(paths,s)
            original==replacement && continue
            push!(failures,(;candidate.position,s.event,original,replacement))
            break
        end
    end
    failures
end

function substituted(trial,before,frames,valid,separation,supports)
    outcomes=NamedTuple[]
    for proposal in trial.proof.substitutions
        (;position,sites,prior,active)=proposal
        active==(prior==only(guard(before,[sites]))) || error("Moved substitute")
        paths=copy(trial.paths)
        paths[position]=sites
        withdrawn=any(x->x.position==position,trial.exchange_failures)
        views=active && valid && !withdrawn ? observed(before,frames,trial.column,paths) : Vector{Int}[]
        status=!active ? "outside" : withdrawn ? "withdrawn" : !valid || separation!="separate" ? "unknown" :
            map(!isempty,views)==map(!isempty,supports) ? "agrees" : "differs"
        push!(outcomes,(;position,status,views))
    end
    outcomes
end
