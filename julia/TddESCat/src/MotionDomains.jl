# Sites are one-based row-major ports. Coordinates are public zero-based
# (x,y) pairs. In particular a negative horizontal coordinate cannot wrap
# around into the preceding row.
inside(frame,(x,y))=0<=x<size(frame,2) && 0<=y<size(frame,1)
index(frame,p)=D.site(size(frame,2),p...)
point(frame,i)=D.point(size(frame,2),i)
ink(frame,(x,y))=Int(frame[y+1,x+1])
ordered(p)=(p[2],p[1])

function layers(frame)
    cells=Dict{Int,Vector{Point}}()
    for y in 0:size(frame,1)-1, x in 0:size(frame,2)-1
        push!(get!(Vector{Point},cells,Int(frame[y+1,x+1])),(x,y))
    end
    cells
end

function footprint(frame,cells,colors)
    all(c->haskey(cells,c),colors) || return nothing
    points=length(colors)==1 ? cells[only(colors)] :
        sort!(Point[p for c in colors for p in cells[c]];by=ordered)
    origin=(minimum(first,points),minimum(last,points))
    offsets=Point[p.-origin for p in points]
    paint=Int[ink(frame,p) for p in points]
    (;origin,offsets,paint)
end

function components(points,diagonal=false)
    steps=diagonal ? T.EIGHT_NEIGHBORS : T.FOUR_NEIGHBORS
    remaining=Set{Point}(points)
    groups=Vector{Point}[]
    for p in points
        p in remaining || continue
        delete!(remaining,p)
        part=Point[p]
        for origin in part, delta in steps
            q=origin.+delta
            q in remaining || continue
            delete!(remaining,q)
            push!(part,q)
        end
        push!(groups,sort!(part;by=ordered))
    end
    groups
end

function moved_component(before,after,step)
    matched=Point[]
    for y in 0:size(before,1)-1,x in 0:size(before,2)-1
        p=(x,y)
        q=p.+step
        if inside(after,q) && ink(before,p)!=ink(after,p) &&
            ink(before,p)==ink(after,q) && ink(before,q)!=ink(after,q)
            push!(matched,p)
        end
    end
    components(matched)
end

# There is no distinguished pigment, action, speed or direction. Grow from
# a witnessed displacement. A union is a separate, reversible hypothesis:
# it can survive a permutation that disproves identical member movement.
function discover(before,after;left=layers(before),right=layers(after))
    size(before)==size(after) || throw(DimensionMismatch("Changed frame domain"))
    buckets=Dict{Point,Vector{Int}}()
    for color in sort!(collect(keys(left)))
        a=left[color]
        b=get(right,color,nothing)
        (isnothing(b) || length(a)!=length(b)) && continue
        step=first(b).-first(a)
        step==ZERO && continue
        all(p.+step==q for (p,q) in zip(a,b)) || continue
        push!(get!(Vector{Int},buckets,step),color)
    end
    seeds=NamedTuple[]
    for step in sort!(collect(keys(buckets)))
        colors=buckets[step]
        parts=moved_component(before,after,step)
        memberships=Dict(p=>j for (j,part) in pairs(parts) for p in part)
        for color in colors
            support=left[color]
            j=get(memberships,first(support),0)
            j>0 && all(p->get(memberships,p,0)==j,support) || continue
            marker=footprint(before,left,[color])
            offsets=Point[p.-marker.origin for p in parts[j]]
            paint=Int[ink(before,p) for p in parts[j]]
            push!(seeds,(;kind="anchor",colors=[color],marker=marker.offsets,offsets,paint))
        end
        # Pair only inside equal-displacement fibres. A maximal joint
        # support is checked as well, without enumerating its powerset.
        function joint(group)
            source=footprint(before,left,group)
            push!(seeds,(;kind="union",colors=group,marker=Point[],source.offsets,source.paint))
        end
        for i in eachindex(colors), j in i+1:length(colors)
            joint([colors[i],colors[j]])
        end
        length(colors)>2 && joint(colors)
    end
    seeds
end

function bind(seed,frame,cells)
    part=footprint(frame,cells,seed.colors)
    isnothing(part) && return nothing
    if seed.kind=="union"
        part.offsets==seed.offsets || return nothing
        return part
    end
    seed.kind=="anchor" && part.offsets==seed.marker || return nothing
    for (offset,c) in zip(seed.offsets,seed.paint)
        p=part.origin.+offset
        inside(frame,p) && ink(frame,p)==c || return nothing
    end
    (;part.origin,seed.offsets,seed.paint)
end

# Separate target, newly entered cells, missing cells and prior coverage.
# The out-of-frame mask has no paint. Never convert an unobserved colour
# into evidence for a blocked move.
function transfer(frame,body,step)
    origin=body.origin
    source=Point[p.+origin for p in body.offsets]
    length(source)==length(body.paint) && allunique(source) &&
        all(i->inside(frame,source[i]) && ink(frame,source[i])==body.paint[i],eachindex(source)) ||
        throw(ArgumentError("Unbound support or member assignment"))
    target=Point[p.+step for p in source]
    occupied=Set(source)
    outside=findall(p->!inside(frame,p),target)
    entering=findall(p->p ∉ occupied && inside(frame,p),target)
    leaving=findall(p->p.-step ∉ occupied,source)
    (;source,target,entering,leaving,outside)
end

# Recover temporary unions from the ordered frames, including the exact
# return of each participating component. Adjacent end frames alone cannot
# carry this evidence.
function bridges(before,frames)
    observations=NamedTuple[]
    length(frames)>=2 || return observations
    all(f->size(before)==size(f),frames) || throw(DimensionMismatch("Changed window"))
    final=last(frames)
    colors=BitSet()
    restored=BitSet()
    for i in eachindex(before)
        before[i]==final[i] || continue
        for phase in 1:length(frames)-1
            c=Int(frames[phase][i])
            before[i]==c && continue
            push!(restored,Int(before[i]))
            push!(colors,c)
        end
    end
    union!(colors,restored)
    isempty(colors) && return observations
    left=layers(before)
    right=layers(final)
    for color in colors, arity in (4,8)
        haskey(left,color) && haskey(right,color) || continue
        diagonal=arity==8
        original=components(left[color],diagonal)
        length(original)>=2 || continue
        surviving=intersect(original,components(right[color],diagonal))
        length(surviving)>=2 || continue
        for phase in 1:length(frames)-1
            middle=frames[phase]
            points=Point[point(middle,i) for i in 1:length(middle) if D.ink(middle,i)==color]
            joined=components(points,diagonal)
            part=Dict(p=>j for (j,v) in pairs(joined) for p in v)
            overlap=Dict{Int,Vector{Int}}()
            for (i,group) in pairs(surviving)
                j=get(part,first(group),0)
                j!=0 && all(p->get(part,p,0)==j,group) || continue
                push!(get!(Vector{Int},overlap,j),i)
            end
            for j in sort!(collect(keys(overlap)))
                legs=overlap[j]
                length(legs)>1 || continue
                groups=[Int[index(before,p) for p in surviving[i]] for i in legs]
                used=BitSet(Iterators.flatten(groups))
                added=Int[index(before,p) for p in joined[j] if index(before,p) ∉ used]
                fresh=filter(i->D.ink(before,i)!=color,added)
                push!(observations,(;color,arity,phase,groups,added,fresh,restored=color in restored))
            end
        end
    end
    observations
end
