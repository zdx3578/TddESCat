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
    present=filter(c->haskey(cells,c),colors)
    isempty(present) && return nothing
    points=length(present)==1 ? cells[only(present)] :
        sort!(Point[p for c in present for p in cells[c]];by=ordered)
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
function discover(before,after;left=layers(before),right=layers(after),event="",
                  cache=Dict{String,N.MemberProof}(),evidence=NamedTuple[],audit=nothing)
    solution=member_equations(before,after;left,right,event,cache)
    isnothing(audit) || push!(audit,solution)
    seeds=NamedTuple[]
    for r in solution.records
        isempty(r.classes) && continue
        issue=member_issuer(r)
        step=r.step
        # A singleton solution is exactly a colour translating on its
        # own. Reuse it for anchors and same-shift unions. A larger
        # minimal class has no such singleton generation path.
        colors=Int[only(cs) for cs in r.classes if length(cs)==1]
        if !isempty(colors)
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
                push!(evidence,issue("anchor",[color]))
            end
        end
        function joint(group,method)
            source=footprint(before,left,group)
            target=footprint(after,right,group)
            !isnothing(source) && !isnothing(target) && source.offsets==target.offsets &&
                target.origin.-source.origin==step || error("Membership does not translate")
            push!(seeds,(;kind="union",colors=group,marker=Point[],source.offsets,source.paint))
            push!(evidence,issue(method,group))
        end
        for i in eachindex(colors), j in i+1:length(colors)
            joint([colors[i],colors[j]],"parallel")
        end
        length(colors)>2 && joint(colors,"parallel")
        for group in r.classes
            length(group)>1 && joint(group,"minimal")
        end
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
    # A path leaving a surviving component crosses a neighbour of a
    # different colour at BOTH endpoints. The endpoint colours need not
    # equal one another. Keep precisely the possible joining phases.
    phases=Dict{Int,BitSet}()
    for phase in 1:length(frames)-1
        middle=frames[phase]
        for i in eachindex(before)
            c=Int(middle[i])
            (before[i]==c || final[i]==c) && continue
            push!(get!(BitSet,phases,c),phase)
        end
    end
    isempty(phases) && return observations
    colors=sort!(collect(keys(phases)))
    left=layers(before)
    right=layers(final)
    for color in colors, arity in (4,8)
        haskey(left,color) && haskey(right,color) || continue
        diagonal=arity==8
        original=components(left[color],diagonal)
        length(original)>=2 || continue
        surviving=intersect(original,components(right[color],diagonal))
        length(surviving)>=2 || continue
        steps=diagonal ? T.EIGHT_NEIGHBORS : T.FOUR_NEIGHBORS
        # Each participating component must be fully present and acquire
        # at least one exterior neighbour. Flood only such continuations.
        rim=map(surviving) do group
            unique!(Point[p.+delta for p in group for delta in steps
                if inside(before,p.+delta) && ink(before,p.+delta)!=color])
        end
        for phase in phases[color]
            middle=frames[phase]
            active=findall(eachindex(surviving)) do i
                any(p->ink(middle,p)==color,rim[i]) && all(p->ink(middle,p)==color,surviving[i])
            end
            length(active)>1 || continue
            joined=Vector{Point}[]
            part=zeros(Int,size(middle))
            overlap=Vector{Int}[]
            for i in active
                start=first(surviving[i])
                j=part[start[2]+1,start[1]+1]
                if iszero(j)
                    j=length(joined)+1
                    queue=Point[start]
                    part[start[2]+1,start[1]+1]=j
                    for p in queue, delta in steps
                        q=p.+delta
                        inside(middle,q) && ink(middle,q)==color || continue
                        iszero(part[q[2]+1,q[1]+1]) || continue
                        part[q[2]+1,q[1]+1]=j
                        push!(queue,q)
                    end
                    push!(joined,queue)
                    push!(overlap,Int[])
                end
                push!(overlap[j],i)
            end
            for j in sort!(findall(v->length(v)>1,overlap);by=j->minimum(ordered,joined[j]))
                legs=overlap[j]
                groups=[Int[index(before,p) for p in surviving[i]] for i in legs]
                used=BitSet(Iterators.flatten(groups))
                added=sort!(Int[index(before,p) for p in joined[j] if index(before,p) ∉ used])
                fresh=filter(i->D.ink(before,i)!=color,added)
                isempty(fresh) && error("Joined components without a new contact")
                unrestored=filter(i->D.ink(before,i)!=D.ink(final,i),fresh)
                push!(observations,(;color,arity,phase,groups,added,fresh,unrestored,restored=isempty(unrestored)))
            end
        end
    end
    observations
end

# The endpoint groups are unchanged by construction. Replaying the
# middle component, recovering each new position, and recovering the
# entire support are three independent questions. Group equal site
# histories only after the precise set of occurrences has been found.
const BRIDGE_VERSION=2
function bridge_evidence(before,frames,rows)
    episodes=NamedTuple[]
    ids=Dict{Any,Int}()
    for b in rows
        key=(b.arity,b.color,b.groups,b.added)
        slot=get(ids,key,0)
        if slot>0
            prior=episodes[slot]
            b.phase>last(prior.phases) && b.phase in prior.common &&
                b.unrestored==prior.unrestored || error("Inconsistent bridge occurrence")
            push!(prior.phases,b.phase)
            continue
        end
        members=sort!([reduce(vcat,b.groups); b.added])
        allunique(members) && !isempty(b.fresh) || error("Overlapping bridge slots")
        classes=Dict{Any,Int}()
        ports=NamedTuple[]
        common=BitSet(eachindex(frames))
        original=copy(common)
        for i in members
            initial=D.ink(before,i)
            final=D.ink(last(frames),i)
            present=Int[]
            returned=Int[]
            for (t,image) in pairs(frames)
                c=D.ink(image,i)
                c==b.color && push!(present,t)
                c==initial && push!(returned,t)
            end
            k=(initial,final,present,returned)
            j=get(classes,k,0)
            if j==0
                intersect!(common,BitSet(present))
                intersect!(original,BitSet(returned))
                push!(ports,(;sites=[i],initial,final,present,returned))
                classes[k]=length(ports)
            else
                push!(ports[j].sites,i)
            end
        end
        b.phase in common && length(frames) ∉ common ||
            error("Bridge has no joint phase or persists at the endpoint")
        complete=length(frames) in original
        push!(episodes,(;b.color,b.arity,b.groups,b.added,b.fresh,b.unrestored,b.restored,
            phases=[b.phase],ports,common=collect(common),original=collect(original),complete))
        ids[key]=length(episodes)
    end
    (;version=BRIDGE_VERSION,control=false,episodes)
end
