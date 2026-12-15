"""Extend finite generating answers through a supplied presentation.

A path gives its generator and target input indices and the image of each
generator answer. Each declared factorization i -> j also supplies a total
map of generator answers (indices). Check its composite before identifying
the two representations. Only component counting forgets the direction.
A missing representation is a gap in this presentation, not a proof of
impossibility in the whole problem.
"""
function extend_generators(generators,targets,paths;factorizations=(),withdrawn=(),max_work=10000)
    work=DiscoveryWork(max_work)
    n=length(generators)
    components=[Vector{Int}[] for _ in targets]
    result(status;extra...)=(;status,components,work=work.used,extra...)
    isempty(targets) && return result(:empty_domain)
    domains=Any[generators...,targets...]
    for d in domains
        allunique(d) || throw(ArgumentError("Repeated generator or target answer"))
        any(unresolved_mapping_value,d) && return result(:incomplete)
    end
    live=Int[]
    roots=collect(eachindex(paths))
    tables=NamedTuple[]
    reasons=NamedTuple[]
    function root(i)
        while roots[i]!=i
            roots[i]=roots[roots[i]]
            i=roots[i]
        end
        return i
    end
    for (i,p) in pairs(paths)
        discovery_step!(work) || return result(:work_limit)
        isdisjoint(get(p,:reads,()),withdrawn) || continue
        strict_integer(p.generator) && 1<=p.generator<=n && strict_integer(p.target) &&
            1<=p.target<=length(targets) || throw(ArgumentError("Unknown generator path endpoint"))
        d=generators[p.generator]
        length(p.images)==length(d) || throw(DimensionMismatch("Generator transport is not total"))
        any(unresolved_mapping_value,p.images) && return result(:incomplete)
        push!(live,i)
        push!(tables,(;ports=(p.generator,n+p.target),allowed=collect(zip(d,p.images))))
        push!(reasons,(;kind=:path,index=i))
    end
    for (k,f) in pairs(factorizations)
        discovery_step!(work) || return result(:work_limit)
        all(i->strict_integer(i) && i in eachindex(paths),(f.from,f.to)) ||
            throw(ArgumentError("Unknown factorization path"))
        f.from in live && f.to in live && isdisjoint(get(f,:reads,()),withdrawn) || continue
        a,b=paths[f.from],paths[f.to]
        length(f.mapping)==length(a.images) || throw(DimensionMismatch("Incomplete factorization"))
        any(unresolved_mapping_value,f.mapping) && return result(:incomplete)
        a.target==b.target && all(j->strict_integer(j) && j in eachindex(b.images),f.mapping) &&
            all(i->isequal(a.images[i],b.images[f.mapping[i]]),eachindex(a.images)) ||
            return result(:invalid_composite;factorization=k)
        roots[root(f.from)]=root(f.to)
        allowed=[(generators[a.generator][i],generators[b.generator][j]) for (i,j) in pairs(f.mapping)]
        push!(tables,(;ports=(a.generator,b.generator),allowed))
        push!(reasons,(;kind=:factorization,index=k))
    end
    groups=Dict{Int,Vector{Int}}()
    for i in live
        component=get!(groups,root(i)) do
            group=Int[]
            push!(components[paths[i].target],group)
            group
        end
        push!(component,i)
    end
    gaps=findall(isempty,components)
    isempty(gaps) || return result(:ungenerated;gaps)
    # Share one answer variable per generator across *all* transported uses.
    # A separate solve for each target could choose incompatible witnesses.
    active=sort!(unique(paths[i].generator for i in live))
    for i in setdiff(1:n,active)
        domains[i]=Any[nothing]
    end
    assignment=section_assignment(domains,tables,work)
    assignment===:work_limit && return result(:work_limit)
    if assignment===:conflict
        failure=section_core(domains,tables,work)
        isnothing(failure) && return result(:work_limit)
        return result(:incompatible;core=reasons[failure.core],failure.deletion)
    end
    all(t->Tuple(assignment[i] for i in t.ports) in t.allowed,tables) ||
        error("Transport failed on its original generator")
    return result(:extended;generators=assignment[1:n],answers=assignment[n+1:end],live)
end
