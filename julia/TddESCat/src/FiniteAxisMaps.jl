# A request for the failed identity program. The two integer input
# projections can each feed either output. A finite ordinal (colour,
# role, or externally supplied joint label) supports equality only.
const Point=Tuple{Int,Int}
const MapPlan=NamedTuple{(:ports,:step),Tuple{Point,Point}}
const Equation=NamedTuple{(:width,:pairs,:excluded),Tuple{Int,Vector{Point},Vector{Int}}}

function observations(before,after,origin)
    before isa AbstractMatrix && after isa AbstractMatrix && !isempty(before) &&
        axes(before)==axes(after) && all(ax->first(ax)==1,axes(before)) ||
        throw(ArgumentError("Expected two complete aligned finite domains"))
    origin isa String || throw(ArgumentError("Expected occurrence binding"))
    raw=map(f->[number.(collect(row)) for row in eachrow(f)],(before,after))
    input=T.semantic_hash((origin,raw))
    colors=sort!(unique!(vcat(vec(number.(before)),vec(number.(after)))))
    ids=Dict(c=>i for (i,c) in pairs(colors))
    a,b=map(f->map(x->ids[x],f),(before,after))
    h,w=size(a)
    sites=[(x,y) for y in 0:h-1 for x in 0:w-1]
    (;a,b,colors,sites,extent=(w,h),input,origin)
end

# The marginals live on the two *individual* coordinate projections.
# Testing them never forms the Cartesian product of pixel occurrences.
# A Boolean membership function must also make the two existential
# images coincide. Delete a label if it would occupy an empty fibre on
# the opposite side. The reverse implication need not hold.
function marginals(d,::Type{M}) where M
    function per_side(f)
        out=map(n->zeros(M,n),d.extent)
        for p in d.sites
            mark=one(M)<<(f[p[2]+1,p[1]+1]-1)
            for axis in eachindex(p)
                out[axis][p[axis]+1]|=mark
            end
        end
        out
    end
    per_side(d.a),per_side(d.b)
end

function permitted(left,right,offset,universe,work)
    keep=universe
    while !iszero(keep)
        was=keep
        for i in min(1,1-offset):max(length(left),length(right)-offset)
            work.rows+=1
            j=i+offset
            source=(1<=i<=length(left)) ? left[i] & keep : zero(keep)
            target=(1<=j<=length(right)) ? right[j] & keep : zero(keep)
            iszero(source) && (keep &= ~target)
            iszero(target) && (keep &= ~source)
            iszero(keep) && break
        end
        was==keep && break
    end
    keep
end

function proposals(d,::Type{M},work) where M
    old,new=marginals(d,M)
    universe=foldl(|,first(old);init=zero(M)) | foldl(|,first(new);init=zero(M))
    changed=zero(M)
    for (x,y) in d.sites
        l,r=d.a[y+1,x+1],d.b[y+1,x+1]
        l==r || (changed |= one(M)<<(l-1))
    end
    axes=Dict{Point,Vector{Tuple{Int,M}}}()
    for i in eachindex(old), j in eachindex(new)
        viable=Tuple{Int,M}[]
        for k in 1-length(old[i]):length(new[j])-1
            charge!(work)
            mask=permitted(old[i],new[j],k,universe,work)
            iszero(mask & changed) || push!(viable,(k,mask))
        end
        axes[(i,j)]=viable
    end
    singles=work.calls
    plans=MapPlan[]
    for i in eachindex(old), j in eachindex(old)
        # A shared parameter here has an invertible wiring of integer
        # coordinates. One-axis constraints are filters only.
        i==j && continue
        for (x,xs) in axes[(i,1)], (y,ys) in axes[(j,2)]
            charge!(work)
            iszero(xs & ys & changed) && continue
            (i,j)==(1,2) && iszero(x) && iszero(y) && continue
            push!(plans,(;ports=(i,j),step=(x,y)))
        end
    end
    counters=(;raw=2length(d.sites)^2,singles,survived=sum(length,values(axes)),
        joined=work.calls-singles,full=length(plans))
    plans,counters
end

point(plan,p)=ntuple(i->p[plan.ports[i]]+plan.step[i],2)
# Every bijection of the two coordinate roles is its own inverse.
prior(plan,q)=ntuple(i->q[plan.ports[i]]-plan.step[plan.ports[i]],2)
inside(d,p)=0<=p[1]<d.extent[1] && 0<=p[2]<d.extent[2]

# Zero marks the absent occurrence. The original directed endpoints
# remain accessible even though the equation only needs an undirected
# pair of *labels*. The reference positions use row-major ordinals.
function incidence(emit,d,plan)
    w=d.extent[1]
    for (i,p) in pairs(d.sites)
        q=point(plan,p)
        source=d.a[p[2]+1,p[1]+1]
        if inside(d,q)
            emit(source,d.b[q[2]+1,q[1]+1],i,q[2]*w+q[1]+1)
        else
            emit(source,0,i,0)
        end
    end
    for (j,q) in pairs(d.sites)
        inside(d,prior(plan,q)) || emit(0,d.b[q[2]+1,q[1]+1],0,j)
    end
end

function equation(d,plan)
    edges=Set{Point}()
    outside=Set{Int}()
    incidence(d,plan) do a,b,i,j
        if iszero(a) || iszero(b)
            push!(outside,max(a,b))
        else
            push!(edges,minmax(a,b))
        end
    end
    (;width=length(d.colors),pairs=sort!(collect(edges)),excluded=sort!(collect(outside)))
end

function occurrences(before,after,result,ordinal;origin="")
    d=observations(before,after,origin)
    cert=result.certificate
    cert.input==d.input && cert.origin==origin || error("Changed source or occurrence")
    plan=cert.plans[ordinal]
    request=equation(d,plan)
    request==cert.requests[cert.slots[ordinal]] || error("Changed membership equation")
    cert.binding==T.semantic_hash((d.input,cert.plans,cert.slots,cert.requests)) ||
        error("Changed map binding")
    edges=[Tuple{Int,Int,Int,Int}[] for _ in request.pairs]
    excluded=[Tuple{Int,Int,Int,Int}[] for _ in request.excluded]
    incidence(d,plan) do a,b,i,j
        if iszero(a) || iszero(b)
            push!(excluded[searchsortedfirst(request.excluded,max(a,b))],(a,b,i,j))
        else
            push!(edges[searchsortedfirst(request.pairs,minmax(a,b))],(a,b,i,j))
        end
    end
    (;edges,excluded)
end
