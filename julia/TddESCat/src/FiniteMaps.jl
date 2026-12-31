include("FiniteAxisMaps.jl")

# The owner validates every returned row including excluded endpoints
# and ordered forest indices. The optional offline cross-check must use
# the same requests; a live worker has no substitute.
function checked_quotients(requests,solve)
    native=T.NativeActionCategory
    worker=native.CHANNEL[]
    if isnothing(solve)
        return native.member_quotients!(worker,requests)
    end
    isnothing(worker) || error("Cannot override the live membership kernel")
    results=solve(deepcopy(requests))
    isequal(results,native.member_reference.(requests)) || error("Unverified membership proof")
    results
end

# Each allowed class is a minimal solution of one membership equation.
# An unchanged support cannot repair a failure of the identity. The
# same public map may still admit several other, inequivalent classes.
function class_candidates!(candidates,d,plan,ordinal,answer,binding)
    for k in answer.allowed
        colors=d.colors[findall(==(k),answer.projection)]
        chosen(i)=answer.projection[i]==k
        source=Point[]
        target=Point[]
        same=true
        altered=false
        for p in d.sites
            x,y=p
            a=d.a[y+1,x+1]
            altered |= chosen(a)!=chosen(d.b[y+1,x+1])
            chosen(a) || continue
            q=point(plan,p)
            inside(d,q) || error("Member escaped source")
            b=d.b[q[2]+1,q[1]+1]
            chosen(b) || error("Uncovered member")
            same &= a==b
            push!(source,p)
            push!(target,q)
        end
        count(chosen,d.b)==length(target) || error("Incomplete target")
        altered || continue
        evidence=T.semantic_hash((binding,ordinal,answer,k,colors,source,target))
        push!(candidates,(;colors,plan.ports,plan.step,source,target,shared=length(source)>1,
            copy=same,request=ordinal,evidence))
    end
end

"""Discover minimal visible support hypotheses from a failure of identity.

Points are public zero-based (x,y). The coordinate source ports are
one-based. Candidate classes are alternatives, never a unique prediction.
A live call can only use the native kernel. Cost counts finite search
units, not elapsed time. A budget interruption publishes no hypotheses.
"""
function discover(before,after;origin="",solve=nothing,budget=65536)
    budget isa Int && budget>=0 || throw(ArgumentError("Bad search allowance"))
    d=observations(before,after,origin)
    work=Budget(budget,0,0)
    plans=MapPlan[]
    counts=nothing
    state="unknown"
    if d.a!=d.b
        try
            M=length(d.colors)<=64 ? UInt64 : BigInt
            plans,counts=proposals(d,M,work)
        catch e
            e isa Incomplete || rethrow()
            state="pending"
        end
    end
    requests=Equation[]
    slots=Int[]
    seen=Dict{Equation,Int}()
    for plan in plans
        req=equation(d,plan)
        push!(slots,get!(seen,req) do
            push!(requests,req)
            length(requests)
        end)
    end
    binding=T.semantic_hash((d.input,plans,slots,requests))
    answers=checked_quotients(requests,solve)
    candidates=NamedTuple[]
    for (ordinal,plan) in pairs(plans)
        class_candidates!(candidates,d,plan,ordinal,answers[slots[ordinal]],binding)
    end
    isempty(candidates) || (state="candidates")
    certificate=(;language="finite/projection/equality/v1",d.input,d.colors,origin,plans,slots,requests,
        binding,answers,budget,charged=work.calls,checked=work.rows,counts,distinct=length(requests),
        changed=count(t->t[1]!=t[2],zip(d.a,d.b)),output=T.semantic_hash(candidates))
    (;state,candidates,certificate,authority=false)
end
