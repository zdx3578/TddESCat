# An advance after an observed input is evidence for a question, not a goal
# label for other scenes. Require a unique next site and a visible cue there.
const PERMUTATION_PLAN_VERSION=2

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
function shortest_slot_path(start,targets,laws;limit=SLOT_SEARCH_LIMIT)
    sites=sort!(unique([start;targets;reduce(vcat,(law.ring for law in laws);init=Pixel[])]))
    labels=Dict(p=>i for (i,p) in pairs(sites))
    moves=map(laws) do law
        permutation=collect(eachindex(sites))
        for (i,p) in pairs(law.ring)
            permutation[labels[p]]=labels[law.ring[mod1(i+law.shift,length(law.ring))]]
        end
        permutation
    end
    occupied=sort!([labels[p] for p in start])
    goal=sort!([labels[p] for p in targets])
    queue=[occupied]
    seen=Set(queue)
    parent=Tuple{Int,Int}[(0,0)]
    path=Int[]
    for (head,state) in enumerate(queue)
        if state==goal
            while head!=1
                head,i=parent[head]
                push!(path,i)
            end
            return (;status="reached",path=reverse!(path),states=length(seen))
        end
        for (i,p) in pairs(moves)
            next=sort!(p[state])
            next in seen && continue
            length(seen)<limit || return (;status="limited",path,states=length(seen))
            push!(seen,next)
            push!(queue,next)
            push!(parent,(head,i))
        end
    end
    return (;status="unreachable",path,states=length(seen))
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
        goal=aligned_goal(source,shape,current.boxes)
        isnothing(goal) && continue
        laws=filter(m->m.shape==shape,motions)
        result=shortest_slot_path(goal.start,goal.targets,laws)
        plan=(;source.proof,source.origin,source.advance,source.cue,source.color,goal...,laws,result...)
        push!(plans,(;plan,source))
    end
    return plans
end

function permutation_probe(plans,candidate,tried)
    command=(6,candidate.point...)
    routes=NamedTuple[]
    hints=NamedTuple[]
    for (;plan,source) in plans
        if !isempty(plan.path)
            push!(routes,plan)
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
