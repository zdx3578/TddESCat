# An otherwise unchanged reply may repeatedly mark a region in its
# intermediate frames. Recover the region from the actual reads, without
# picking a colour, position or a particular number of animation frames.
function pulse_bounds(pattern)
    x0=y0=typemax(Int)
    x1=y1=-1
    for w in pattern.windows
        raw=w.edits
        for i in 1:4:length(raw)
            x,y=Int(raw[i]),Int(raw[i+1])
            x0,y0=min(x0,x),min(y0,y)
            x1,y1=max(x1,x),max(y1,y)
        end
    end
    return x1<0 ? nothing : (x0,y0,x1,y1)
end

inside_pulse(box,x,y)=box[1]<x<box[3] && box[2]<y<box[4]

function pulse_experiment(rows,frame)
    group=[r for r in rows if r.command[1]==6 && r.before==frame]
    length(group)>=2 && any(r->r.command!=first(group).command,group) || return nothing
    all(r->r.after==frame && !isnothing(r.pattern),group) || return nothing
    last_pattern=last(group).pattern
    length(last_pattern.windows)>1 || return nothing
    bounds=pulse_bounds(last_pattern)
    isnothing(bounds) && return nothing
    for r in group
        windows=r.pattern.windows
        length(windows)==length(last_pattern.windows) &&
            all(a.edits==b.edits for (a,b) in zip(windows,last_pattern.windows)) || return nothing
        inside_pulse(bounds,r.command[2],r.command[3]) && return nothing
    end
    return (;bounds,sources=[r.event_id for r in group])
end

pulse_center(b)=(b[1]+(b[3]-1)÷2,b[2]+(b[4]-1)÷2)

function pulse_classes(experiment,boxes)
    bytype=Dict{NTuple{3,Int},Vector{ResponseBox}}()
    for b in boxes
        x,y,w,h,c=b
        inside_pulse(experiment.bounds,x,y) && inside_pulse(experiment.bounds,x+w-1,y+h-1) || continue
        push!(get!(Vector{ResponseBox},bytype,(w,h,c)),b)
    end
    plurality=maximum(length,values(bytype);init=0)
    return [peers for peers in values(bytype) if length(peers)==plurality && plurality>=2]
end

# A transient only identifies a test region. The first nonempty receipt
# inside it must repaint the entire clicked member and leave no residual
# except a separately measured strip. Every subsequent receipt must be
# accounted for before transferring the rule to an untouched member.
function pulse_repaint(rows)
    length(rows)>=3 || return nothing
    for i in 3:length(rows)
        row=rows[i]
        row.command[1]==6 && !isempty(row.edits) && rows[i-1].command[1]==6 && isempty(rows[i-1].edits) || continue
        pattern=rows[i-1].pattern
        !isnothing(pattern) && length(pattern.windows)>1 || continue
        experiment=pulse_experiment(@view(rows[1:i-1]),row.before)
        isnothing(experiment) && continue
        for peers in pulse_classes(experiment,row.left.boxes)
            members=Dict(pulse_center(b)=>b for b in peers)
            hit=get(members,row.command[2:3],nothing)
            isnothing(hit) && continue
            value=response_rect_value(row.after,hit[1:4]...)
            (isnothing(value) || value==hit[5]) && continue
            tick=nothing
            support=String[]
            for r in @view rows[i:end]
                b=r.command[1]==6 ? pop!(members,r.command[2:3],nothing) : nothing
                if isnothing(b)
                    isempty(r.edits) || return nothing
                    continue
                end
                b in r.left.boxes && (b[1:4]...,value) in r.right.boxes || return nothing
                x,y,w,h,_=b
                residual=[e for e in r.edits if !(x<=e[1]<x+w && y<=e[2]<y+h)]
                length(r.edits)-length(residual)==w*h || return nothing
                measured=slot_tick(r,residual)
                (ismissing(measured) || (!isempty(support) && measured!=tick)) && return nothing
                tick=measured
                push!(support,r.event_id)
            end
            isempty(members) && return nothing
            all(b->b in last(rows).right.boxes,values(members)) || return nothing
            return (;experiment,peers,members,tick,transform=(;color=value,sources=support))
        end
    end
    return nothing
end

# A new scene need not repeat the transient which located the first
# object. Generalize across actual contacts only when the whole class
# can be followed from its original image. Keep directions separate.
function repeated_repaint(rows,current,point,parts;lookup=nothing)
    length(rows)>=2 || return nothing
    original=first(rows).left.boxes
    i=findfirst(b->pulse_center(b)==point,original)
    isnothing(i) && return nothing
    shape=original[i][3:5]
    members=Dict(pulse_center(b)=>b for b in original if b[3:5]==shape)
    length(members)>=2 || return nothing
    # A witnessed successor is a partial function of the old pigment.
    # No inverse, last-to-first edge or order from a visible legend is implied.
    successor=Dict{Int,Int}()
    tick=nothing
    # The same surface operation can accompany a clock with both
    # advancing and stationary exposures. Test the existing forecast
    # against every residual, never fit its next value to this click.
    clocks=filter(p->p.kind=="clock" && p.start==first(rows).event_id && length(p.loss)==length(rows),parts)
    variable=false
    touched=Set{Pixel}()
    support=String[]
    mapping=Dict{Int,Vector{String}}()
    for (i,r) in pairs(rows)
        pt=r.command[2:3]
        b=r.command[1]==6 ? get(members,pt,nothing) : nothing
        if isnothing(b)
            isempty(r.edits) || return nothing
            filter!(p->iszero(p.loss[i]),clocks)
            continue
        end
        x,y,w,h,from=b
        length(r.edits)>=w*h && b in r.left.boxes || return nothing
        color=response_rect_value(r.after,x,y,w,h)
        (isnothing(color) || color==from) && return nothing
        get!(successor,from,color)==color || return nothing
        next=(x,y,w,h,color)
        next in r.right.boxes || return nothing
        residual=[e for e in r.edits if !(x<=e[1]<x+w && y<=e[2]<y+h)]
        length(r.edits)==length(residual)+w*h || return nothing
        measured=slot_tick(r,residual)
        ismissing(measured) && return nothing
        variable |= !isempty(support) && measured!=tick
        filter!(clocks) do p
            isnothing(measured) ? iszero(p.loss[i]) :
                measured.face==response_face(p.box,p.edge) && measured.value==p.color && measured.n==p.loss[i]
        end
        variable && isempty(clocks) && return nothing
        tick=measured
        members[pt]=next
        push!(touched,pt)
        push!(support,r.event_id)
        push!(get!(Vector{String},mapping,from),r.event_id)
    end
    box=members[point]
    # Two different losses alone do not confirm an intermittent clock.
    if variable
        length(clocks)==1 && any(iszero,only(clocks).loss) || return nothing
    end
    length(touched)>=2 && all(in(Set(current.boxes)),values(members)) || return nothing
    clock=variable ? only(clocks) : nothing
    if !haskey(mapping,box[5])
        point in touched && shape[3]!=box[5] || return nothing
        precedent=transfer_repaint(lookup,shape[3],box,values(members),current.boxes)
        isnothing(precedent) && return nothing
        return (;box,precedent.color,sources=[precedent.advance],scope=support,tick,clock,precedent)
    end
    return (;box,color=successor[box[5]],sources=mapping[box[5]],scope=support,tick,clock)
end

function repaint_response!(parts,rows,frame,command,index;fresh=true,lookup=nothing)
    command[1]==6 && length(rows)>=2 && all(p->p.kind in ("clock","strip","same_image"),parts) || return nothing
    current=response_index!(index,frame)
    law=fresh ? pulse_repaint(rows) : nothing
    point=command[2:3]
    clock=precedent=nothing
    if !isnothing(law) && haskey(law.members,point)
        box=law.members[point]
        box in current.boxes || return nothing
        (;color,sources)=law.transform
        tick=law.tick
        scope=[law.experiment.sources;sources]
    else
        rule=repeated_repaint(rows,current,point,parts;lookup)
        isnothing(rule) && return nothing
        (;box,color,sources,scope,tick,clock)=rule
        precedent=get(rule,:precedent,nothing)
    end
    writes=ResponseWrite[]
    response_box_writes!(writes,frame,box[1:4],color)
    proposal=NamedTuple[(;kind="recolor",mode="replace",box,color,writes,sources)]
    isnothing(precedent) || (proposal[1]=(;first(proposal)...,precedent))
    if !isnothing(clock)
        push!(proposal,clock)
    elseif !isnothing(tick)
        (;face,n,value)=tick
        edge=first(face)
        b=get(current.faces,face,nothing)
        (isnothing(b) || n>b[edge<=2 ? 3 : 4]) && return nothing
        stripe=ResponseWrite[]
        response_box_writes!(stripe,frame,strip_box(b,edge,n),value)
        push!(proposal,(;kind="strip",mode="advance",box=b,edge,size=n,color=value,writes=stripe))
    end
    empty!(parts)
    append!(parts,proposal)
    return scope
end

# Hold out the pulse region. A gap in its regular lattice can carry a
# smaller image indexed by the same slots. Infer orientation and palette
# from disjoint visible examples before proposing any contact.
function orient_slot(pt,shape,symmetry)
    swap,left,up=symmetry
    i,j=swap==1 ? reverse(pt) : pt
    return (left==1 ? shape[1]-1-i : i,up==1 ? shape[2]-1-j : j)
end

function pulse_projection(frame,boxes,peers,bounds)
    xs=sort!(unique(first.(peers)))
    ys=sort!(unique(getindex.(peers,2)))
    nx,ny=length(xs),length(ys)
    nx>=2 && ny>=2 && nx*ny==length(peers)+1 || return nothing
    w,h=first(peers)[3:4]
    dx,dy=xs[2]-xs[1],ys[2]-ys[1]
    dx>=w && dy>=h && iszero(w%nx) && iszero(h%ny) || return nothing
    all(==(dx),diff(xs)) && all(==(dy),diff(ys)) && all(p->p[3:4]==(w,h),peers) || return nothing
    slots=[((x-xs[1])÷dx,(y-ys[1])÷dy) for (x,y) in peers]
    position=Dict(pt=>i for (i,pt) in enumerate(slots))
    length(position)==length(peers) || return nothing
    hole=only((i,j) for i in 0:nx-1 for j in 0:ny-1 if !haskey(position,(i,j)))
    sx,sy=w÷nx,h÷ny
    function read_guide(x,y)
        signal=Int[]
        for (i,j) in slots
            value=response_rect_value(frame,x+dx*hole[1]+i*sx,y+dy*hole[2]+j*sy,sx,sy)
            isnothing(value) && return nothing
            push!(signal,value)
        end
        return allequal(signal) ? nothing : signal
    end
    guide=read_guide(xs[1],ys[1])
    isnothing(guide) && return nothing
    tiles=Dict((x,y)=>ink for (x,y,bw,bh,ink) in boxes if (bw,bh)==(w,h))
    width,height=dx*(nx-1)+w,dy*(ny-1)+h
    examples=NTuple{2,Int}[]
    data=Tuple{Vector{Int},Vector{Int}}[]
    for (u,v) in keys(tiles)
        x,y=u-dx*slots[1][1],v-dy*slots[1][2]
        (x+width<=bounds[1] || y+height<=bounds[2] || x>bounds[3] || y>bounds[4]) || continue
        colors=Int[]
        for (i,j) in slots
            color=get(tiles,(x+i*dx,y+j*dy),nothing)
            isnothing(color) && break
            push!(colors,color)
        end
        (length(colors)!=length(slots) || allequal(colors)) && continue
        signal=read_guide(x,y)
        isnothing(signal) && continue
        any(p->abs(x-p[1])<width && abs(y-p[2])<height,examples) && return nothing
        push!(examples,(x,y))
        push!(data,(signal,colors))
    end
    length(data)>=2 || return nothing
    for value in unique(guide)
        length(unique(g for (g,_) in data if value in g))>=2 || return nothing
    end
    answer=nothing
    symmetries=NTuple{3,Int}[]
    for swap in 0:1, left in 0:1, up in 0:1
        swap==1 && nx!=ny && continue
        symmetry=(swap,left,up)
        orient_slot(hole,(nx,ny),symmetry)==hole || continue
        take=[position[orient_slot(pt,(nx,ny),symmetry)] for pt in slots]
        palette=Dict{Int,Int}()
        all(get!(palette,g[src],result[k])==result[k]
            for (g,result) in data for (k,src) in enumerate(take)) || continue
        proposed=[palette[guide[src]] for src in take]
        !isnothing(answer) && answer!=proposed && return nothing
        answer=proposed
        push!(symmetries,(swap,left,up))
    end
    isnothing(answer) && return nothing
    return (;version=1,shape=(nx,ny),pitch=(dx,dy),hole,examples=sort!(examples),guide,symmetries,colors=answer)
end

function guided_pulse(probe,projection)
    isnothing(projection) && return probe
    color=projection.colors[findfirst(==(probe.target),probe.peers)]
    color==probe.target[5] && return nothing
    hasproperty(probe,:transform) && probe.transform.color!=color && return nothing
    return (;probe...,projection)
end

function bind_pulse_probes!(offers,obs,trials,before,index)
    6 in obs.available_actions && obs.state=="NOT_FINISHED" || return
    isempty(offers) && return
    prefix=response_sources(trials,before,(6,-1,-1);all_commands=true)
    length(prefix)>=2 || return
    rows=response_timeline(trials,prefix,index)
    frame=last(obs.frames)
    law=pulse_repaint(rows)
    if !isnothing(law)
        projection=pulse_projection(frame,response_index!(index,frame).boxes,law.peers,law.experiment.bounds)
        for (i,p) in pairs(offers)
            p.reason=="probe_visible_object" && isnothing(p.goal) || continue
            target=get(law.members,p.candidate.point,nothing)
            isnothing(target) && continue
            probe=guided_pulse((;law.experiment...,law.peers,target,law.transform),projection)
            isnothing(probe) || (offers[i]=merge(p,(;pulse_probe=probe)))
        end
        return
    end
    ref=last(rows)
    (!isnothing(ref.pattern) && length(ref.pattern.windows)>1 && isempty(ref.edits)) || return
    experiment=pulse_experiment(rows,frame)
    isnothing(experiment) && return
    boxes=response_index!(index,frame).boxes
    classes=[(peers,pulse_projection(frame,boxes,peers,experiment.bounds)) for peers in pulse_classes(experiment,boxes)]
    for (i,p) in pairs(offers)
        p.reason=="probe_visible_object" && isnothing(p.goal) || continue
        for (peers,projection) in classes
            j=findfirst(b->pulse_center(b)==p.candidate.point,peers)
            isnothing(j) && continue
            probe=guided_pulse((;experiment...,peers,target=peers[j]),projection)
            isnothing(probe) || (offers[i]=merge(p,(;pulse_probe=probe)))
            break
        end
    end
end
