# An advance after an observed input is evidence for a question, not a goal
# label for other scenes. Require a unique next site and a visible cue there.
const PERMUTATION_PLAN_VERSION=5

function slot_corners(boxes,point,shape,color)
    x,y=point
    w,h=shape
    results=Pixel[]
    for (u,v,a,b,c) in boxes
        c==color && a<w && b<h && u+a==x && v+b==y || continue
        all((i,j,a,b,c) in boxes for i in (u,x+w) for j in (v,y+h)) && push!(results,(a,b))
    end
    length(results)==1 ? only(results) : nothing
end

function advancement_cue(proof,a,frame)
    possible=findall(f->f.sources==[a.column],proof.fields)
    length(possible)==1 || return nothing
    target=proof.fields[only(possible)].box
    extent=box_size(target)
    extent==box_size(a.to) || return nothing
    point=(target[1],target[2])
    boxes=response_rectangles(frame)
    marker=slot_corners(boxes,point,extent,a.color)
    isnothing(marker) && return nothing
    all(f->f.box==target || slot_corners(boxes,(f.box[1],f.box[2]),extent,a.color)!=marker,proof.fields) ||
        return nothing
    return (;point,marker)
end

# Quotient by permutations of the indistinguishable marked pieces. Other
# pigments have no role in this reachability question. Do not store their
# Cartesian product. Bound very large orbits and distinguish a paused search
# from a proof that the objective is unreachable under the current operators.
const SLOT_SEARCH_LIMIT=65536
function shortest_slot_path(start,targets,laws;limit=SLOT_SEARCH_LIMIT,classes=nothing,
                            measured=false,context=nothing)
    length(start)==length(targets) && allunique(start) && allunique(targets) ||
        throw(ArgumentError("A site cannot bind two marked pieces"))
    # Only sites within one witnessed pigment class are interchangeable.
    # Keep occupied positions packed; never materialize the product space.
    sizes=isnothing(classes) ? [length(start)] : [length(c.start) for c in classes]
    if !isnothing(classes)
        all(c->length(c.start)==length(c.targets)>0,classes) &&
            [p for c in classes for p in c.start]==start &&
            [p for c in classes for p in c.targets]==targets &&
            allunique(c.color for c in classes) || throw(ArgumentError("Invalid slot classes"))
    end
    ends=cumsum(sizes)
    segments=[(ends[i]-sizes[i]+1):ends[i] for i in eachindex(sizes) if sizes[i]>1]
    function canonicalize!(positions)
        for segment in segments
            sort!(view(positions,segment))
        end
        return positions
    end
    members(law)=hasproperty(law,:move) ? law.sites : law.ring
    sites=sort!(unique([start;targets;reduce(vcat,(members(law) for law in laws);init=Pixel[])]))
    labels=Dict(p=>i for (i,p) in pairs(sites))
    moves=map(laws) do law
        permutation=collect(eachindex(sites))
        if hasproperty(law,:move)
            length(law.sites)==length(law.move) && allunique(law.sites) && isperm(law.move) ||
                throw(ArgumentError("incomplete or inconsistent shared action"))
            for (i,p) in pairs(law.sites)
                permutation[labels[p]]=labels[law.sites[law.move[i]]]
            end
        else
            for (i,p) in pairs(law.ring)
                permutation[labels[p]]=labels[law.ring[mod1(i+law.shift,length(law.ring))]]
            end
        end
        permutation
    end
    occupied=canonicalize!([labels[p] for p in start])
    goal=canonicalize!([labels[p] for p in targets])
    marked=length(occupied)
    isnothing(context) || append!(occupied,context.initial)
    queue=[occupied]
    seen=Dict(occupied=>1)
    parent=Tuple{Int,Int}[(0,0)]
    depth=Int[0]
    other=Dict{Int,Vector{Tuple{Int,Int}}}()
    path=Int[]
    expanded=generated=blocked=0
    function finish(status,stop=0)
        result=(;status,path,states=length(seen))
        measured || return result
        paths=Vector{Int}[]
        # Only retain predecessors on a shortest chain. One witness per
        # first command suffices; no enumeration of every path permutation.
        if stop>1
            next_step=Dict{Int,Tuple{Int,Int}}()
            work=Int[stop]
            first_steps=Dict{Int,Int}()
            for at in work
                for (prev,key) in Iterators.flatten(((parent[at],),get(other,at,())))
                    if prev==1
                        first_steps[key]=at
                    elseif !haskey(next_step,prev)
                        next_step[prev]=(at,key)
                        push!(work,prev)
                    end
                end
            end
            for key in sort!(collect(keys(first_steps)))
                cursor=first_steps[key]
                steps=[key]
                while cursor!=stop
                    cursor,k=next_step[cursor]
                    push!(steps,k)
                end
                push!(paths,steps)
            end
        end
        merge(result,(;expanded,generated,blocked,paths,
            state_bytes=length(occupied)*length(seen)*sizeof(Int)))
    end
    for (head,state) in enumerate(queue)
        if isnothing(context) ? state==goal : view(state,1:marked)==goal
            stop=head
            while head!=1
                head,i=parent[head]
                push!(path,i)
            end
            reverse!(path)
            return finish("reached",stop)
        end
        expanded+=1
        for (i,p) in pairs(moves)
            if isnothing(context)
                next=canonicalize!(p[state])
            else
                carried=context.advance(i,view(state,marked+1:length(state)))
                if isnothing(carried)
                    blocked+=1
                    continue
                end
                next=canonicalize!(p[view(state,1:marked)])
                append!(next,carried)
            end
            generated+=1
            prior=get(seen,next,0)
            if prior!=0
                if measured && depth[prior]==depth[head]+1
                    push!(get!(Vector{Tuple{Int,Int}},other,prior),(head,i))
                end
                continue
            end
            length(seen)<limit || return finish("limited")
            push!(queue,next)
            seen[next]=length(queue)
            push!(parent,(head,i))
            push!(depth,depth[head]+1)
        end
    end
    finish(blocked==0 ? "unreachable" : "guard_pending")
end

function aligned_goal(source,shape,boxes)
    isnothing(source.cue) && return nothing
    current=filter(b->b[3:4]==shape,boxes)
    start=sort!([b[1:2] for b in current if b[5]==source.color])
    isempty(start) && return nothing
    targets=Pixel[]
    for b in current
        corner=slot_corners(boxes,b[1:2],shape,source.color)
        isnothing(corner) && continue
        corner.*source.extent==shape.*source.cue.marker && push!(targets,b[1:2])
    end
    length(targets)==length(start) || return nothing
    start==sort!(targets) && return nothing
    return (;shape,start,targets)
end

# A corner marker determines an equality between its colour and the
# occupying piece. Apply the same equality to every complete instance
# at this scale, including currently satisfied ones. Omitted colours
# could otherwise be displaced by a putative solution.
function joint_slot_goal(source,shape,boxes)
    isnothing(source.cue) && return nothing
    tiles=[b for b in boxes if b[3:4]==shape]
    pigments=Dict{Int,Vector{Pixel}}()
    for b in tiles
        push!(get!(Vector{Pixel},pigments,b[5]),b[1:2])
    end
    haskey(pigments,source.color) || return nothing
    scale=shape.*source.cue.marker
    all(iszero,scale.%source.extent) || return nothing
    dims=scale.÷source.extent
    all(i->0<dims[i]<shape[i],1:2) || return nothing
    # Join on the one possible upper-left corner before checking the rest.
    bycorner=Dict(b[1:2]=>b[5] for b in boxes if b[3:4]==dims)
    isempty(bycorner) && return nothing
    targets=Dict{Int,Vector{Pixel}}()
    for b in tiles
        p=b[1:2]
        color=get(bycorner,p.-dims,nothing)
        isnothing(color) && continue
        slot_corners(boxes,p,shape,color)==dims || continue
        push!(get!(Vector{Pixel},targets,color),p)
    end
    haskey(targets,source.color) || return nothing
    classes=NamedTuple[]
    for c in sort!(collect(keys(targets)))
        started=get(pigments,c,Pixel[])
        length(started)==length(targets[c]) || return nothing
        push!(classes,(;color=c,start=sort!(started),targets=sort!(targets[c])))
    end
    start=Pixel[p for c in classes for p in c.start]
    goals=Pixel[p for c in classes for p in c.targets]
    start==goals && return nothing
    primary=(;shape,start,targets=goals)
    return length(classes)>1 ? merge(primary,(;classes)) : primary
end

# A site outside all measured permutations is fixed by every composition.
# When a complete family of parallel lines misses a required colour change,
# try a perpendicular actuator through that site and the measured support.
function uncovered_slot_projections(plan,axis)
    plan.status=="unreachable" || return Int[]
    aligned=Set{Int}()
    covered=Set{Pixel}()
    for law in plan.laws
        union!(covered,law.ring)
        stations=Set(p[axis] for p in law.ring)
        lines=Set(p[3-axis] for p in law.ring)
        length(stations)>=3 && length(lines)>=2 && length(stations)*length(lines)==length(law.ring) || continue
        union!(aligned,stations)
    end
    isempty(aligned) && return Int[]
    positions=Set{Int}()
    for group in get(plan,:classes,(plan,))
        for p in symdiff(Set(group.start),Set(group.targets))
            p ∉ covered && p[axis] in aligned && push!(positions,p[axis])
        end
    end
    return sort!(collect(positions))
end

function transverse_slot_role(source,role)
    original=source.shape.cells
    length(original)==length(role.cells) || return false
    w,h=maximum(first,original),maximum(last,original)
    return sort!([(h-y,x) for (x,y) in original])==role.cells ||
        sort!([(y,w-x) for (x,y) in original])==role.cells
end

function permutation_plans(sources,rows,frame,index)
    current=response_index!(index,frame)
    motions=NamedTuple[]
    for (command,history) in slot_histories(rows)
        law=permutation_law(history,current)
        isnothing(law) && continue
        all(r->translated_actuator(r,frame,command),history) || continue
        push!(motions,(;command,law.shape,law.ring,law.shift,sources=[r.event_id for r in history]))
    end
    plans=NamedTuple[]
    for shape in sort!(unique(m.shape for m in motions)),source in sort(sources;by=s->s.proof)
        goal=joint_slot_goal(source,shape,current.boxes)
        isnothing(goal) && continue
        laws=filter(m->m.shape==shape,motions)
        result=shortest_slot_path(goal.start,goal.targets,laws;classes=get(goal,:classes,nothing))
        plan=(;source.proof,source.origin,source.advance,source.cue,source.color,goal...,laws,result...)
        push!(plans,(;plan,source,gaps=uncovered_slot_projections(plan,source.axis)))
    end
    return plans
end

function permutation_probe(plans,candidate,tried)
    command=(6,candidate.point...)
    routes=NamedTuple[]
    hints=NamedTuple[]
    tests=NamedTuple[]
    for item in plans
        (;plan,source)=item
        if !isempty(plan.path)
            push!(routes,plan)
        elseif command ∉ tried && !isempty(item.gaps)
            axis=source.axis
            any(x->x<=candidate.point[axis]<x+plan.shape[axis],item.gaps) || continue
            role=slot_silhouette(candidate.support)
            plan.shape.*source.shape.unit==reverse(source.extent).*role.unit || continue
            transverse_slot_role(source,role) && push!(tests,plan)
        elseif command ∉ tried && Int(first(candidate.support)[3])==source.shape.color
            role=slot_silhouette(candidate.support)
            role.cells==source.shape.cells && plan.shape.*source.shape.unit==source.extent.*role.unit || continue
            axis=3-source.axis
            any(p->p[axis]<=candidate.point[axis]<p[axis]+plan.shape[axis],plan.targets) || continue
            push!(hints,plan)
        end
    end
    if !isempty(routes)
        # An ambiguous first intervention needs another distinction.
        all(p->p.laws[first(p.path)].command==command,routes) || return nothing
        return (;purpose="test_composition",plans=routes)
    end
    isempty(tests) || return (;purpose="seek_uncovered_site",plans=tests)
    isempty(hints) ? nothing : (;purpose="seek_missing_permutation",plans=hints)
end

function bind_permutation_plans!(offers,sources,rows,frame,index,tried)
    any(s->!isnothing(s.cue),sources) || return
    plans=permutation_plans(sources,rows,frame,index)
    isempty(plans) && return
    for (i,offer) in pairs(offers)
        offer.reason=="probe_visible_object" || continue
        probe=permutation_probe(plans,offer.candidate,tried)
        isnothing(probe) || (offers[i]=merge(offer,(permutation_probe=probe,)))
    end
end
