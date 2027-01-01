"""Test an inverse operation on a second complete command, on one marker only."""
module TransportReversal
import ..FiniteTransports as F

# The two commands are fitted on disjoint events. To reuse a finite
# carrier in reverse every prior effect of the candidate command must
# agree on *each* carrier retained for the original action.
function inverse(a::F.Family,b::F.Family,other::Vector{F.Trial},programs)
    a.status==:finite && !isempty(a.carriers) || return nothing
    b.status==:plain || return nothing
    b.command!=a.command && b.mark==a.mark && b.shape==a.shape &&
        isdisjoint(a.sources,b.sources) || throw(ArgumentError("Mixed inverse scope"))
    carriers=[F.Carrier(c.axis,c.size,c.size-c.step,c.first,c.last) for c in a.carriers]
    rev=F.Family(a.shape,b.command,a.mark,vcat(a.sources,b.sources),:finite,nothing,carriers,0,0)
    for t in other
        status,answer=F.advance(rev,t.source,programs)
        status==:defined && answer==t.target || return nothing
    end
    rev
end

function shifted(shape,source,d)
    out=sort(F.Point[p.+d for p in source])
    all(p->0<=p[1]<shape[2] && 0<=p[2]<shape[1],out) ? out : nothing
end

function hop(f,ps,programs)
    status,q=F.advance(f,ps,programs)
    status==:defined ? q : nothing
end

function ask(past::Vector{F.Trial},cmd::F.Command,menu,origin::Vector{F.Point};
             invalid=Set{String}(),programs=Dict{Int,F.Normalizer}())
    isempty(past) && throw(ArgumentError("Empty history"))
    a=first(past)
    allunique(t.id for t in past) && all(t->t.mark==a.mark && t.shape==a.shape,past) ||
        throw(ArgumentError("Mixed reversal history"))
    allunique(origin) && all(p->0<=p[1]<a.shape[2] && 0<=p[2]<a.shape[1],origin) ||
        throw(ArgumentError("Invalid origin"))
    last(past).target==sort(origin) &&
        all(past[j-1].target==past[j].source for j in 2:length(past)) ||
        throw(ArgumentError("Broken support chain"))
    questions=NamedTuple[]
    # Do not silently fit a different model on an amputated history.
    any(t->t.id in invalid,past) && return (;status=:withdrawn,questions)
    isempty(origin) && return (;status=:empty,questions)
    cmd[1] in menu || return (;status=:unavailable,questions)
    main=filter(t->t.command==cmd,past)
    isempty(main) && return (;status=:unknown,questions)
    f=F.fit(main)
    f.status==:finite || return (;status=:inapplicable,questions)
    forward=hop(f,origin,programs)
    isnothing(forward) && return (;status=:ambiguous,questions)
    for c in sort!(unique(t.command for t in past if t.command!=cmd && t.command[1] in menu))
        other=filter(t->t.command==c,past)
        b=F.fit(other)
        b.status==:plain || continue
        direct=shifted(f.shape,origin,b.plain)
        rev=inverse(f,b,other,programs)
        witness=nothing
        if !isnothing(rev)
            reverse=hop(rev,origin,programs)
            returned=hop(rev,forward,programs)
            if !isnothing(reverse) && !isnothing(returned)
                restored=hop(f,reverse,programs)
                if !isnothing(restored)
                    restored==returned==sort(origin) || error("Failed two-sided inverse")
                    witness=(;reverse,returned,restored,ordinary=shifted(f.shape,forward,b.plain))
                end
            end
        end
        isnothing(direct) && isnothing(witness) && continue
        push!(questions,(;command=c,delta=b.plain,direct,forward,witness,teachers=b.sources))
    end
    (;status=:defined,questions)
end
end
