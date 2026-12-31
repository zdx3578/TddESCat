# A nonempty selected support has a first and last point on each axis.
# Both extreme labels must belong to the selection, even when one occurs
# on only one side. Intersect the two necessary differences before
# joining the axes. Coordinates here and in the reply are (x,y).
function axis_steps(left,right,alphabet,axis)
    lower(cells,c)=haskey(cells,c) ? minimum(p->p[axis],cells[c]) : typemax(Int)
    upper(cells,c)=haskey(cells,c) ? maximum(p->p[axis],cells[c]) : typemin(Int)
    lo=[lower(left,c) for c in alphabet]
    hi=[upper(left,c) for c in alphabet]
    next_lo=[lower(right,c) for c in alphabet]
    next_hi=[upper(right,c) for c in alphabet]
    a,b=Set{Int}(),Set{Int}()
    for i in eachindex(lo)
        lo[i]==typemax(Int) && continue
        for j in eachindex(lo)
            next_lo[j]==typemax(Int) && continue
            lo[i]<=lo[j] && next_lo[j]<=next_lo[i] && push!(a,next_lo[j]-lo[i])
            hi[i]>=hi[j] && next_hi[j]>=next_hi[i] && push!(b,next_hi[j]-hi[i])
        end
    end
    sort!(collect(intersect!(a,b)))
end

# Compare the union of source and pulled-back target domains. A zero
# occurrence is the exterior, never a value read from a pixel. Compress
# symmetric and repeated equations only after recording an original pair
# of sites and its multiplicity. Full frames remain bound to the event.
function alignment(a,b,h,w,step,width)
    dx,dy=step
    count=zeros(Int,width,width)
    witness=Matrix{Point}(undef,width,width)
    function emit(i,j)
        x=i==0 ? width : a[i]
        y=j==0 ? width : b[j]
        u,v=minmax(x,y)
        count[u,v]==0 && (witness[u,v]=(i,j))
        count[u,v]+=1
    end
    for y in 0:h-1, x in 0:w-1
        j=0<=x+dx<w && 0<=y+dy<h ? D.site(w,x+dx,y+dy) : 0
        emit(D.site(w,x,y),j)
    end
    for y in 0:h-1, x in 0:w-1
        0<=x-dx<w && 0<=y-dy<h && continue
        emit(0,D.site(w,x,y))
    end
    pairs=Point[]
    occurrences=NTuple{3,Int}[]
    for u in 1:width, v in u:width
        count[u,v]==0 && continue
        push!(pairs,(u,v))
        push!(occurrences,(witness[u,v]...,count[u,v]))
    end
    sum(last,occurrences)==2h*w-(w-abs(dx))*(h-abs(dy)) || error("Lost aligned occurrence")
    (;step,request=(;width,pairs,excluded=[width]),occurrences)
end

function equation_scope()
    w=N.CHANNEL[]
    isnothing(w) ? "reference" : w.identity["program"]
end

function member_equations(before,after;left=layers(before),right=layers(after),
        event="",cache=Dict{String,N.MemberProof}())
    size(before)==size(after) && !isempty(before) || throw(DimensionMismatch("Invalid alignment"))
    h,w=size(before)
    alphabet=sort!(union(collect(keys(left)),collect(keys(right))))
    dx,dy=(axis_steps(left,right,alphabet,i) for i in 1:2)
    steps=Point[(x,y) for x in dx for y in dy if (x,y)!=ZERO]
    stats=(;x=length(dx),y=length(dy),examined=length(steps))
    isempty(steps) && return (;records=NamedTuple[],stats=merge(stats,(;submitted=0,hits=0)))
    codes=Dict(c=>i for (i,c) in pairs(alphabet))
    a=Int[codes[D.ink(before,i)] for i in 1:length(before)]
    b=Int[codes[D.ink(after,i)] for i in 1:length(after)]
    width=length(alphabet)+1
    origin=T.semantic_hash((event,(h,w),T.content_hash(Vector{UInt8}(vec(permutedims(before)))),
        T.content_hash(Vector{UInt8}(vec(permutedims(after)))),alphabet))
    aligned=[alignment(a,b,h,w,s,width) for s in steps]
    keys_by_row=String[]
    pending=N.MemberRequest[]
    unseen=Dict{String,Int}()
    scope=equation_scope()
    for r in aligned
        key=T.semantic_hash((scope,r.request))
        push!(keys_by_row,key)
        if haskey(cache,key)
            cache[key]==N.member_reference(r.request) || error("Changed cached member proof")
        elseif !haskey(unseen,key)
            push!(pending,r.request)
            unseen[key]=length(pending)
        end
    end
    answers=N.member_quotients!(N.CHANNEL[],pending)
    for (k,i) in unseen
        cache[k]=answers[i]
    end
    records=NamedTuple[]
    for (r,key) in zip(aligned,keys_by_row)
        q=cache[key]
        classes=[alphabet[findall(==(code),q.projection)] for code in q.allowed]
        ref=T.semantic_hash((origin,r.step,r.request.pairs,r.occurrences,q))
        push!(records,(;r.step,alphabet,r.request,r.occurrences,proof=q,classes,ref))
    end
    (;records,stats=merge(stats,(;submitted=length(pending),hits=length(steps)-length(pending))))
end

# Grant a role to exactly the selected fibres of an already aligned
# record. Cardinality alone admits repeated labels and can mistake a
# freely chosen union for a necessary one. Never infer joint control.
function member_issuer(r)
    alphabet=r.alphabet
    request=r.request
    outer=length(alphabet)+1
    issorted(alphabet) && allunique(alphabet) && request.width==outer &&
        request.excluded==[outer] && length(request.pairs)==length(r.occurrences) ||
        error("Invalid membership alphabet")
    # Recheck once per productive alignment, not once per union. The
    # returned closure is local to this record and has no lasting rights.
    q=N.member_reference(request)
    r.proof==q || error("Detached member proof")
    fibres=[Int[] for _ in 1:maximum(q.projection)]
    for (i,c) in pairs(alphabet)
        push!(fibres[q.projection[i]],c)
    end
    [fibres[j] for j in q.allowed]==r.classes || error("Changed member classes")
    classof=Dict(c=>q.projection[i] for (i,c) in pairs(alphabet))
    function issue(method,colors)
        !isempty(colors) && allunique(colors) &&
            all(c->c isa Integer && !(c isa Bool) && haskey(classof,c),colors) ||
            error("Missing or repeated member")
        classes=sort!(unique(Int[classof[c] for c in colors]))
        all(j->j in q.allowed,classes) && sum(j->length(fibres[j]),classes)==length(colors) ||
            error("Excluded or partial member class")
        single=length(colors)==1
        role=single ? "anchor" : length(classes)==1 ? "minimal" :
            length(classes)==length(colors) ? "parallel" : nothing
        !isnothing(role) && method==role || error("Unproved member role")
        tree=NTuple{4,Int}[]
        for row in q.forest
            x,y=request.pairs[row]
            q.projection[x] in classes || continue
            a,b,n=r.occurrences[row]
            a>0 && b>0 && n>0 || error("Missing member occurrence")
            push!(tree,(row,a,b,n))
        end
        length(tree)==length(colors)-length(classes) || error("Missing membership evidence")
        (;method,r.step,r.ref,classes,tree)
    end
end

member_origin(r,method,colors)=member_issuer(r)(method,colors)
