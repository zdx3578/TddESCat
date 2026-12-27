# Find moving masks from balanced exchanges. A vacated pixel can reveal
# evidence for its background even when other pixels of the body have
# not changed. Recover those by flood filling from the vacated and filled
# sites on their respective screens, never from a future destination.
const ResponseCell=NTuple{3,Int}
const ResponsePose=Vector{ResponseCell}
const RESPONSE_NEIGHBOURS=((0,1),(1,0),(0,-1),(-1,0))

function response_at(frame,p)
    x,y=p
    0<=x<size(frame,2) && 0<=y<size(frame,1) || return -1
    return Int(frame[y+1,x+1])
end

function moving_region(frame,seeds,background)
    sites=Set(seeds)
    todo=collect(sites)
    for pt in todo,delta in RESPONSE_NEIGHBOURS
        p=pt.+delta
        p in sites && continue
        response_at(frame,p) in (-1,background) && continue
        push!(sites,p)
        push!(todo,p)
    end
    return sites
end

function normalize_pose(cells)
    x=minimum(first,cells)
    y=minimum(c->c[2],cells)
    return (x,y),sort!(ResponseCell[(u-x,v-y,c) for (u,v,c) in cells])
end

function response_poses(shape)
    poses=ResponsePose[shape]
    for _ in 1:3
        _,next=normalize_pose([(-y,x,c) for (x,y,c) in last(poses)])
        next==shape && break
        push!(poses,next)
    end
    return poses
end

function rigid_sources(before,after,edits)
    out=Dict{Int,Vector{Pixel}}()
    into=Dict{Int,Vector{Pixel}}()
    for (x,y,c,d) in edits
        push!(get!(Vector{Pixel},out,c),(x,y))
        push!(get!(Vector{Pixel},into,d),(x,y))
    end
    rules=NamedTuple[]
    for b in sort!(collect(intersect(keys(out),keys(into))))
        old,new=into[b],out[b]
        length(old)==length(new)>0 || continue
        # A stationary witness of the putative background avoids filling
        # the ocean when the template colour is itself tried as backing.
        any(p->any(d->response_at(before,p.+d)==response_at(after,p.+d)==b,
            RESPONSE_NEIGHBOURS),old) || continue
        a=moving_region(before,old,b)
        z=moving_region(after,new,b)
        length(a)==length(z) || continue
        all(p->p in z || response_at(after,p)==b,a) || continue
        all(p->p in a || response_at(before,p)==b,z) || continue
        p,body=normalize_pose([(q...,response_at(before,q)) for q in a])
        t,target=normalize_pose([(q...,response_at(after,q)) for q in z])
        p==t && continue
        # Uniform solid rectangles already have a more expressive
        # translation program with a record of the entire prior underlay.
        length(body)==(maximum(first,body)+1)*(maximum(c->c[2],body)+1) &&
            all(c->c[3]==first(body)[3],body) && continue
        poses=response_poses(body)
        target in poses || continue
        push!(rules,(;background=b,poses,target,shift=t.-p))
    end
    return rules
end

function response_positions(frame)
    bycolor=Dict{Int,Vector{Pixel}}()
    for x in axes(frame,2),y in axes(frame,1)
        push!(get!(Vector{Pixel},bycolor,Int(frame[y,x])),(x-1,y-1))
    end
    return bycolor
end

# Each vertex and each directed incidence is an occurrence at its own
# origin. Relative endpoints are part of the role, not an undirected count.
function rigid_ports(pose)
    cells=Dict((x,y)=>c for (x,y,c) in pose)
    length(cells)==length(pose) || throw(ArgumentError("Repeated composite member"))
    A=AdjacentEffects
    out=A.RegisteredReading[]
    for (x,y,c) in pose
        origin=(x,y)
        push!(out,A.RegisteredReading((1,0,0),origin,c))
        for d in RESPONSE_NEIGHBOURS
            target=origin.+d
            haskey(cells,target) || continue
            push!(out,A.RegisteredReading((2,d...),origin,cells[target]))
        end
    end
    out
end

function rigid_correspondence(left,right,diagram)
    isempty(left) && return false
    proof=AdjacentEffects.registered_section(left,right,diagram)
    count_work!("rigid_diagram_blocks",proof.blocks)
    count_work!("rigid_matched_ports",length(proof.equal))
    isempty(proof.lost) && isempty(proof.entered) && isempty(proof.residual) &&
        length(proof.equal)==length(left)==length(right)
end

function rigid_bind(frame,screen,rule)
    # Cache only on immutable retained frames, scoped to the live index.
    key=(rule.background,first(rule.poses))
    return get!(screen.bindings,key) do
        positions=get!(screen.spatial,:colors) do
            response_positions(frame)
        end
        colors=unique(last.(first(rule.poses)))
        all(c->haskey(positions,c),colors) || return nothing
        rare=argmin(c->(length(positions[c]),c),colors)
        result=nothing
        worker=NativeActionCategory.CHANNEL[]
        isnothing(worker) && !isnothing(LIVE_AUTHORITY[]) && error("Missing composite correspondence")
        diagram=nothing
        for pose in rule.poses
            anchor=first(c for c in pose if last(c)==rare)[1:2]
            sites=Set(c[1:2] for c in pose)
            source=nothing
            for cell in positions[rare]
                p=cell.-anchor
                if isnothing(worker)
                    all(c->response_at(frame,p.+c[1:2])==c[3],pose) || continue
                    all(q->all(d->q.+d in sites || response_at(frame,p.+q.+d) in (-1,rule.background),
                        RESPONSE_NEIGHBOURS),sites) || continue
                else
                    # Reject impossible placements before materializing a diagram.
                    # Re-read the actual support independently of the proposed links.
                    all(c->response_at(frame,p.+c[1:2])==c[3],(first(pose),last(pose))) || continue
                    all(q->all(d->q.+d in sites || response_at(frame,p.+q.+d) in (-1,rule.background),
                        RESPONSE_NEIGHBOURS),sites) || continue
                    target=ResponseCell[(x,y,response_at(frame,p.+(x,y))) for (x,y,_) in pose]
                    any(c->c[3] in (-1,rule.background),target) && continue
                    isnothing(diagram) && (diagram=NativeActionCategory.SectionMemo())
                    isnothing(source) && (source=rigid_ports(pose))
                    rigid_correspondence(source,rigid_ports(target),diagram) || continue
                end
                isnothing(result) || return nothing
                result=(;origin=p,pose)
            end
        end
        return result
    end
end

function rigid_transition(frame,match,rule)
    footprint=Dict((match.origin.+c[1:2])=>rule.background for c in match.pose)
    contact=Int[]
    for (x,y,c) in rule.target
        p=match.origin.+rule.shift.+(x,y)
        haskey(footprint,p) || push!(contact,response_at(frame,p))
        footprint[p]=c
    end
    return (;footprint,contact)
end

function rigid_prediction(rows,frame,screen,rule)
    match=rigid_bind(frame,screen,rule)
    isnothing(match) && return nothing
    now=rigid_transition(frame,match,rule)
    modes=Set{String}()
    support=String[]
    stopped=String[]
    unknown=String[]
    for r in rows
        old=rigid_bind(r.before,r.left,rule)
        if isnothing(old)
            push!(unknown,r.event_id)
            continue
        end
        delta=rigid_transition(r.before,old,rule)
        mode=if all(==(rule.background),delta.contact) &&
                all(response_at(r.after,p)==c for (p,c) in delta.footprint)
            push!(support,r.event_id)
            "move"
        elseif all(response_at(r.before,p)==response_at(r.after,p) for p in keys(delta.footprint))
            push!(stopped,r.event_id)
            "hold"
        else
            push!(unknown,r.event_id)
            "unknown"
        end
        delta.contact==now.contact && push!(modes,mode)
    end
    isempty(support) && return nothing
    # Offsets for overlapping masks can differ after rotation. An empty
    # target on a new orientation remains a hypothesis until contradicted.
    mode=length(modes)==1 ? only(modes) :
        isempty(modes) && isempty(stopped) && isempty(unknown) &&
        all(==(rule.background),now.contact) ? "move" : "unknown"
    writes=ResponseWrite[]
    if mode=="move"
        for (p,color) in now.footprint
            old=response_at(frame,p)
            color==old || push!(writes,(p...,old,color))
        end
        sort!(writes)
    end
    return (;kind="rigid",mode,match.origin,match.pose,rule.background,rule.target,rule.shift,
        support,stopped,unknown,writes)
end

# A geometrically enclosed rectangle need not be an equivalent prediction.
# Compare the whole old and new support, including explicitly unchanged cells.
function rigid_member_relation(frame,part,p,whole)
    part.mode=="unknown" && return "unresolved"
    p.mode=="unknown" && return "unread_member"
    all(t->get(whole,t[1:2],nothing)==t[4],p.writes) || return "competing"
    x,y,w,h,c=p.box
    dx,dy=p.mode=="move" ? p.shift : (0,0)
    for u in x+dx:x+dx+w-1,v in y+dy:y+dy+h-1
        get(whole,(u,v),response_at(frame,(u,v)))==c || return "competing"
    end
    return "covered"
end

# Can an earlier equal input *already* refute the proposed relative writes?
# Compare the union of old/new sites of both hypotheses. An orientation
# change or any missing environmental pixel prevents this elimination.
function rigid_member_challenge(rows,frame,rule,part,p)
    sources=part.mode=="hold" ? part.stopped : part.support
    x,y,w,h,c=p.box
    dx,dy=p.mode=="move" ? p.shift : (0,0)
    sites=Set(part.origin.+r[1:2] for r in part.pose)
    union!(sites,(part.origin.+part.shift.+r[1:2] for r in part.target))
    for a in x:x+w-1,b in y:y+h-1
        push!(sites,(a,b),(a+dx,b+dy))
    end
    for r in rows
        r.event_id in sources || continue
        old=rigid_bind(r.before,r.left,rule)
        !isnothing(old) && old.pose==part.pose || continue
        offset=old.origin.-part.origin
        all(q->response_at(frame,q)>=0 && response_at(frame,q)==response_at(r.before,q.+offset),sites) || continue
        if any(t->response_at(r.after,t[1:2].+offset)!=t[4],p.writes) ||
                response_rect_value(r.after,x+dx+offset[1],y+dy+offset[2],w,h)!=c
            return r.event_id
        end
    end
    return nothing
end

function rigid_member(sites,part,p)
    x,y,w,h,c=p.box
    all((u,v) in sites for u in x:x+w-1,v in y:y+h-1) && return "body"
    # A backing hole also has an independent postcondition.
    c==part.background && p.shift==part.shift || return nothing
    all((u,y-1) in sites && (u,y+h) in sites for u in x:x+w-1) &&
        all((x-1,v) in sites && (x+w,v) in sites for v in y:y+h-1) || return nothing
    return "hole"
end

function rigid_member_results(part,frame,continuous,whole)
    return map(part.members) do member
        p=member.hypothesis
        if !continuous || p.mode=="unknown"
            return (;status=continuous ? "undecided" : "boundary",correct=nothing,reopen=false)
        end
        x,y,w,h,c=p.box
        dx,dy=p.mode=="hold" ? (0,0) : p.shift
        correct=count(t->response_at(frame,t[1:2])==t[4],p.writes)
        agrees=correct==length(p.writes) && response_rect_value(frame,x+dx,y+dy,w,h)==c
        return (;status=agrees ? "supported" : "refuted",correct,reopen=agrees && whole=="refuted")
    end
end

function rigid_programs!(parts,history,frame,command,index;member_evidence=true)
    1<=command[1]<=5 || return
    rows=filter(r->r.command==command,history)
    isempty(rows) && return
    screen=response_index!(index,frame)
    members=findall(p->p.kind=="translation",parts)
    nested=BitSet()
    live=BitSet()
    seen=Set()
    for r in Iterators.reverse(rows)
        rules=get!(r.inferred,:rigid) do
            rigid_sources(r.before,r.after,r.edits)
        end
        for rule in rules
            key=(rule.background,rule.target,rule.shift)
            key in seen && continue
            push!(seen,key)
            part=rigid_prediction(rows,frame,screen,rule)
            isnothing(part) && continue
            readings=NamedTuple[]
            if !isempty(members)
                sites=Set(part.origin.+c[1:2] for c in part.pose)
                whole=nothing
                for i in members
                    p=parts[i]
                    role=rigid_member(sites,part,p)
                    isnothing(role) && continue
                    if !member_evidence
                        push!(nested,i)
                        continue
                    end
                    isnothing(whole) && (whole=Dict(w[1:2]=>w[4] for w in part.writes))
                    relation=rigid_member_relation(frame,part,p,whole)
                    counterexample=relation=="competing" ? rigid_member_challenge(rows,frame,rule,part,p) : nothing
                    independent=relation=="unresolved" || relation=="competing" && isnothing(counterexample)
                    push!(readings,(;role,relation,hypothesis=p,counterexample,independent))
                    push!(independent ? live : nested,i)
                end
            end
            push!(parts,isempty(readings) ? part : merge(part,(members=readings,)))
        end
    end
    # Make every parent compete against the same original local proposals.
    # A second, undecided parent cannot lose a part to iteration order.
    setdiff!(nested,live)
    isempty(nested) || deleteat!(parts,collect(nested))
    return nothing
end

function rigid_retained(after,p)
    target=p.mode=="hold" ? p.pose : p.target
    start=p.mode=="hold" ? p.origin : p.origin.+p.shift
    return all(response_at(after,start.+c[1:2])==c[3] for c in target)
end
