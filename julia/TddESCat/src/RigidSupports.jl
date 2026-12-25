# Retain the full support of a verified moving object when later readings
# show only part of it. Selection can recolour any subset of its members.
# The two modes share geometry. A missing palette is not a colour guess.
struct RebindPlate
    x::Int
    y::Int
    w::Int
    h::Int
    on::Vector{RebindCell}
    off::Vector{RebindCell}
end
struct RebindPoseReceipt
    event::String
    action::Command
    kind::Symbol
    outside::Vector{Int}
end
struct RebindBasis
    domain::BitMatrix
    ground::UInt8
    shapes::Vector{RebindPlate}
    rejected::Dict{Command,String}
    motions::Dict{Command,RebindMotion}
    receipts::Vector{RebindPoseReceipt}
    retained::Dict{Tuple{Int,Int,Int,Int,Int,UInt8},String}
end

mutable struct RebindLayer
    inherited::Vector{RebindPoseReceipt}
    invariants::Set{Tuple{Int,Int,Int,UInt8,Symbol,Int}}
    parts::Vector{RebindPlate}
    active::Int
    marker::Int
    ground::UInt8
    scene::Matrix{UInt8}
    domain::BitMatrix
    preferred::Dict{Tuple{Int,Int},Int}
    overlap::Dict{Tuple{UInt8,UInt8},UInt8}
    motions::Dict{Command,RebindMotion}
    select::Dict{Tuple{Command,Int},Int}
    receipts::Vector{RebindPoseReceipt}
    retained::Dict{Tuple{Int,Int,Int,Int,Int,UInt8},String}
    disputed::Dict{Tuple{Command,Int},String}
    translated_clip::Bool
    issued_turn::Bool
end

# Only complete cells can be rebound. Derive a common pixel pitch from
# runs of one measured colour, separately on each axis.
function rebind_pitch(body,swap)
    cells=sort!(RebindCell[(swap ? (x,y,k) : (y,x,k)) for (x,y,k) in body.form])
    pitch=length(cells)
    run=0
    u,v,z=first(cells)
    for (i,j,k) in cells
        if i!=u || j!=v+1 || k!=z
            pitch=gcd(pitch,run)
            run=0
        end
        run+=1
        u,v,z=i,j,k
    end
    gcd(pitch,run)
end

function rebind_domain(body,before,ground)
    h,w=size(before)
    dx,dy=rebind_pitch(body,false),rebind_pitch(body,true)
    x,y=mod(body.column,dx),mod(body.row,dy)
    visible=falses(h,w)
    visible[y+1:h-mod(h-y,dy),x+1:w-mod(w-x,dx)].=true
    for transpose_axis in (true,false)
        frame,mask=transpose_axis ? (transpose(before),transpose(visible)) : (before,visible)
        for j in (1,size(frame,2))
            hue=frame[1,j]
            hue!=ground && all(==(hue),view(frame,:,j)) && fill!(view(mask,:,j),false)
        end
    end
    visible
end

function rebind_plate(body,selected)
    RebindPlate(body.column,body.row,body.width,body.height,selected ? body.form : RebindCell[],
        selected ? RebindCell[] : body.form)
end

function rebind_step(part,motion)
    turn,dx,dy=motion
    w,h=part.w,part.h
    rotate(form)=turn==0 ? form : sort!(RebindCell[turn==1 ? (h-y-1,x,k) :
        turn==2 ? (w-x-1,h-y-1,k) : (y,w-x-1,k) for (x,y,k) in form])
    RebindPlate(part.x+dx,part.y+dy,isodd(turn) ? h : w,isodd(turn) ? w : h,
        rotate(part.on),rotate(part.off))
end

include("ReboundSupports.jl")
include("ForegroundSupports.jl")

function rebind_transform(part,targets)
    isempty(part.on) && return nothing
    counts=zeros(Int,256)
    for (_,_,k) in part.on
        counts[k+1]+=1
    end
    color=UInt8(argmax(counts)-1)
    body=RebindBody(part.x,part.y,part.w,part.h,part.on,true,color,UInt8[])
    motion=rebind_moved(body,targets)
    isnothing(motion) && return nothing
    placed=rebind_place(body,motion)
    isnothing(placed) && return nothing
    (motion[1],placed.x-part.x,placed.y-part.y)
end

function rebind_surface(layer,parts,active;observe=nothing,scene=layer.scene)
    paint=Dict{RebindPoint,UInt8}()
    owner=Dict{RebindPoint,Int}()
    uncertain=Set{RebindPoint}()
    preferred=isnothing(observe) ? layer.preferred : copy(layer.preferred)
    overlap=isnothing(observe) ? layer.overlap : copy(layer.overlap)
    for (i,part) in pairs(parts)
        form=i==active ? part.on : part.off
        isempty(form) && return nothing
        for (x,y,color) in form
            u,v=part.x+x,part.y+y
            checkbounds(Bool,layer.domain,v+1,u+1) && layer.domain[v+1,u+1] || continue
            p=(u,v)
            j=get(owner,p,0)
            low=get(paint,p,scene[v+1,u+1])
            if j!=0 || low!=layer.ground
                if !isnothing(observe)
                    result=observe[v+1,u+1]
                    if low==color || (result!=low && result!=color)
                        key=(low,color)
                        haskey(overlap,key) && overlap[key]!=result && return nothing
                        overlap[key]=result
                    elseif low!=color
                        winner=result==color ? i : j
                        key=(j,i)
                        haskey(preferred,key) && preferred[key]!=winner && return nothing
                        preferred[key]=winner
                    end
                end
                if haskey(overlap,(low,color))
                    color=overlap[(low,color)]
                elseif low!=color
                    choice=get(preferred,(j,i),-1)
                    choice<0 && push!(uncertain,p)
                    choice==j && continue
                else
                    push!(uncertain,p)
                end
            end
            paint[p]=color
            owner[p]=i
        end
    end
    (;paint,owner,uncertain,preferred,overlap)
end

function rebind_fits_surface(frame,surface)
    !isnothing(surface) && all(p->p in surface.uncertain || frame[p[2]+1,p[1]+1]==surface.paint[p],
        keys(surface.paint))
end

function rebind_surface_matches(layer,old,new,after)
    rebind_fits_surface(after,new) &&
        all(p->haskey(new.paint,p) || after[p[2]+1,p[1]+1]==layer.scene[p[2]+1,p[1]+1],keys(old.paint))
end

function rebind_preserved(roles,parts,old,new,p)
    i=get(old.owner,p,0)
    i>0 && get(new.owner,p,0)==i || return nothing
    old.paint[p]==new.paint[p] || return nothing
    source,target=roles[i],parts[i]
    # A hold can be a same-colour replacement. Cite an actual unchanged
    # pixel with this pair of relative reads in the old and new support.
    (i,p[1]-source.x,p[2]-source.y,p[1]-target.x,p[2]-target.y,old.paint[p])
end

function rebind_pose_evidence!(layer,old,new,before,after,parts,active,command,kind,event)
    for p in keys(old.paint)
        (p in old.uncertain || p in new.uncertain) && continue
        key=rebind_preserved(layer.parts,parts,old,new,p)
        isnothing(key) && continue
        before[p[2]+1,p[1]+1]==after[p[2]+1,p[1]+1]==old.paint[p] || continue
        layer.retained[key]=event
        kind in (:motion,:blocked) && push!(layer.invariants,rebound_invariant(key,kind,command))
    end
    outside=Int[]
    h=size(after,1)
    for i in eachindex(after)
        before[i]==after[i] && continue
        p=(div(i-1,h),mod(i-1,h))
        haskey(old.paint,p) || haskey(new.paint,p) || push!(outside,i)
    end
    for i in outside
        layer.scene[i]=after[i]
    end
    layer.parts=parts
    layer.active=active
    layer.preferred=new.preferred
    layer.overlap=new.overlap
    push!(layer.receipts,RebindPoseReceipt(event,command,kind,outside))
    layer
end

# A single displacement with a changed facing does not establish a free
# rotation. Qualify this model through a measured in-place turn or switch.
rebind_pivot(motion)=motion[1]!=0 && motion[2]==motion[3]==0

function rebind_displacement(part,after)
    # A unique member colour can still be tracked when an edge of the
    # whole support touches a neighbour or leaves the visible frame.
    counts=zeros(Int,256)
    for (_,_,k) in part.on
        counts[Int(k)+1]+=1
    end
    for (x,y,k) in part.on
        counts[Int(k)+1]==1 || continue
        i=findfirst(==(k),vec(after))
        isnothing(i) && continue
        i==findlast(==(k),vec(after)) || continue
        row,col=Tuple(CartesianIndices(after)[i])
        dx,dy=col-1-x-part.x,row-1-y-part.y
        iszero(dx) && iszero(dy) && continue
        return (0,dx,dy)
    end
    nothing
end

function rebind_initial_layer(roles,targets,before,after,command,event)
    command[1]==6 && return nothing
    for (body,key) in roles
        body.mixed && key[3]==1 || continue
        any(p->after[body.row+p[2]+1,body.column+p[1]+1]!=p[3],body.form) || continue
        part=rebind_plate(body,true)
        motion=rebind_transform(part,targets)
        isnothing(motion) && (motion=rebind_displacement(part,after))
        isnothing(motion) && continue
        transform=rebind_step(part,motion)
        src=Set((part.x+x,part.y+y) for (x,y,_) in part.on)
        dst=Set((transform.x+x,transform.y+y) for (x,y,_) in transform.on)
        revealed=Set(after[y+1,x+1] for (x,y) in src if !((x,y) in dst))
        length(revealed)==1 || continue
        all(p->checkbounds(Bool,before,p[2]+1,p[1]+1),dst) || continue
        ground=only(revealed)
        all(p->p in src || before[p[2]+1,p[1]+1]==ground,dst) || continue
        terrain=Matrix{UInt8}(before)
        for (x,y) in src
            terrain[y+1,x+1]=ground
        end
        domain=rebind_domain(body,before,ground)
        all(p->domain[p[2]+1,p[1]+1],src) || continue
        layer=RebindLayer(RebindPoseReceipt[],Set(),[part],1,-1,ground,terrain,domain,Dict(),Dict(),
            Dict(command=>motion),Dict(),RebindPoseReceipt[],Dict(),Dict(),false,rebind_pivot(motion))
        old=rebind_surface(layer,layer.parts,1)
        new=rebind_surface(layer,[transform],1)
        rebind_surface_matches(layer,old,new,after) || continue
        rebind_pose_evidence!(layer,old,new,before,after,[transform],1,command,:motion,event)
        # A simultaneous second moving region needs its own account.
        outside=only(layer.receipts).outside
        h=size(before,1)
        residual=Set(outside)
        any(i->i+h in residual || (i%h!=0 && i+1 in residual),outside) && continue
        return layer
    end
    # The first receipt can be a switch rather than a motion. Only one
    # existing pigment class may change in the source. Require its former
    # pigment to appear on a distinct body in the same receipt.
    counts=zeros(Int,256)
    for (body,key) in roles
        body.mixed && key[3]==1 || continue
        k=findfirst(t->after[body.row+t[2]+1,body.column+t[1]+1]!=t[3],body.form)
        isnothing(k) && continue
        x,y,marker=body.form[k]
        passive=after[body.row+y+1,body.column+x+1]
        any(t->t[3]==passive,body.form) || continue
        all(t->after[body.row+t[2]+1,body.column+t[1]+1]==(t[3]==marker ? passive : t[3]),
            body.form) || continue
        any(i->before[i]!=after[i]==marker,eachindex(after)) || continue
        fill!(counts,0)
        for value in before
            counts[Int(value)+1]+=1
        end
        ground=UInt8(argmax(counts)-1)
        passive!=ground && marker!=ground || continue
        domain=rebind_domain(body,before,ground)
        all(t->domain[body.row+t[2]+1,body.column+t[1]+1],body.form) || continue
        terrain=Matrix{UInt8}(before)
        for (x,y,_) in body.form
            terrain[body.row+y+1,body.column+x+1]=ground
        end
        layer=RebindLayer(RebindPoseReceipt[],Set(),[rebind_plate(body,true)],1,-1,ground,terrain,domain,Dict(),Dict(),
            Dict(),Dict(),RebindPoseReceipt[],Dict(),Dict(),false,false)
        old=rebind_surface(layer,layer.parts,1)
        status=rebind_selector_update(layer,roles,old,before,after,command)
        isnothing(status) && continue
        (;parts,target,terrain,marker,new)=status
        target>0 || continue
        layer.scene=terrain
        layer.marker=marker
        layer.select[(command,1)]=target
        rebind_pose_evidence!(layer,old,new,before,after,parts,target,command,:select,event)
        return layer
    end
    nothing
end

function rebind_color_change(form,part,frame,old,idx)
    changed=Set{Tuple{UInt8,UInt8}}()
    for (x,y,k) in form
        u,v=part.x+x,part.y+y
        get(old.owner,(u,v),0)==idx && old.paint[(u,v)]==k || continue
        value=frame[v+1,u+1]
        k==value || push!(changed,(k,value))
    end
    length(changed)==1 ? only(changed) : nothing
end

function rebind_recolor(form,old,new)
    RebindCell[(x,y,v==old ? new : v) for (x,y,v) in form]
end

function rebind_reference(body,parts,marker)
    body.mixed || return false
    aux=Set(k for (_,_,k) in body.form if k!=body.primary)
    any(parts) do p
        count(t->t[3]==marker,p.on)*2>length(p.on) &&
            Set(k for (_,_,k) in p.on if k!=marker)==aux
    end
end

function rebind_selector_update(layer,roles,old,before,after,command)
    from=layer.active
    parts=copy(layer.parts)
    marker=layer.marker
    if from!=0
        p=parts[from]
        pair=rebind_color_change(p.on,p,after,old,from)
        if isnothing(pair)
            marker>=0 && !isempty(p.off) || return nothing
            # An occluded source can stop showing a selected member. Only
            # accept a new switch when the activation is visible elsewhere.
            any(i->before[i]!=after[i]==marker,eachindex(after)) || return nothing
        else
            a,b=pair
            marker<0 || marker==a || return nothing
            b==layer.ground && return nothing
            marker=Int(a)
            off=rebind_recolor(p.on,a,b)
            isempty(p.off) || p.off==off || return nothing
            parts[from]=RebindPlate(p.x,p.y,p.w,p.h,p.on,off)
        end
    end
    marker<0 && return nothing
    recolored=RebindPoint[]
    for i in eachindex(before)
        before[i]!=after[i] && after[i]==marker || continue
        point=(div(i-1,size(before,1)),mod(i-1,size(before,1)))
        get(old.owner,point,-1)==from && continue
        layer.domain[point[2]+1,point[1]+1] && push!(recolored,point)
    end
    target=0
    terrain=layer.scene
    if !isempty(recolored)
        key=first(recolored)
        target=get(old.owner,key,0)
        if target==0
            for (body,_) in sort(roles;by=t->(!rebind_reference(t[1],parts,marker),length(t[1].form)))
                body.primary==layer.ground && continue
                all(t->layer.domain[body.row+t[2]+1,body.column+t[1]+1],body.form) || continue
                all(p->any(t->body.column+t[1]==p[1] && body.row+t[2]==p[2],body.form),recolored) || continue
                part=rebind_plate(body,false)
                terrain=copy(layer.scene)
                for (x,y,_) in part.off
                    terrain[part.y+y+1,part.x+x+1]=layer.ground
                end
                push!(parts,part)
                target=length(parts)
                break
            end
            target>0 || return nothing
        end
        target==from && return nothing
        p=parts[target]
        on=copy(p.off)
        for (i,(x,y,k)) in pairs(on)
            (p.x+x,p.y+y) in recolored || continue
            on[i]=(x,y,UInt8(marker))
        end
        isempty(p.on) || (on=p.on)
        parts[target]=RebindPlate(p.x,p.y,p.w,p.h,on,p.off)
    elseif from==0
        return nothing
    end
    new=rebind_surface(layer,parts,target;observe=after,scene=terrain)
    rebind_surface_matches(layer,old,new,after) || return nothing
    (;parts,target,terrain,marker,new)
end

function rebind_clipped(layer,part)
    any(part.on) do (x,y,_)
        a,b=part.x+x+1,part.y+y+1
        !checkbounds(Bool,layer.domain,b,a) || !layer.domain[b,a]
    end
end

function rebind_learn_layer!(memory,roles,targets,before,after,command,event)
    layer=memory.layer
    if isnothing(layer)
        memory.layer=rebind_initial_layer(roles,targets,before,after,command,event)
        rebound_bind!(memory)
        return
    end
    old=rebind_surface(layer,layer.parts,layer.active)
    if !rebind_fits_surface(before,old)
        memory.layer=nothing
        return
    end
    idx=layer.active
    motion=get(layer.motions,command,nothing)
    if idx!=0 && command[1]!=6
        part=layer.parts[idx]
        isnothing(motion) && (motion=rebind_transform(part,targets))
        isnothing(motion) && !haskey(layer.select,(command,idx)) && (motion=rebind_displacement(part,after))
        if !isnothing(motion)
            parts=copy(layer.parts)
            parts[idx]=rebind_step(part,motion)
            new=rebind_surface(layer,parts,idx;observe=after)
            if rebind_surface_matches(layer,old,new,after)
                layer.motions[command]=motion
                layer.issued_turn|=rebind_pivot(motion)
                layer.translated_clip|=motion[1]==0 && rebind_clipped(layer,parts[idx])
                rebind_pose_evidence!(layer,old,new,before,after,parts,idx,command,:motion,event)
                return
            end
        end
    end
    if haskey(layer.select,(command,idx))
        target=layer.select[(command,idx)]
        new=rebind_surface(layer,layer.parts,target;observe=after)
        if rebind_surface_matches(layer,old,new,after)
            rebind_pose_evidence!(layer,old,new,before,after,layer.parts,target,command,:select,event)
            return
        end
    end
    status=rebind_selector_update(layer,roles,old,before,after,command)
    if !isnothing(status)
        (;parts,target,terrain,marker,new)=status
        rebound_passive!(layer,memory,parts,before)
        layer.scene=terrain
        layer.marker=marker
        command[1]!=6 && (layer.select[(command,idx)]=target)
        rebind_pose_evidence!(layer,old,new,before,after,parts,target,command,:select,event)
        return
    end
    if rebind_fits_surface(after,old)
        kind=if command[1]==6
            :outside
        elseif idx==0
            :inactive
        elseif !isnothing(motion) && rebind_clipped(layer,rebind_step(layer.parts[idx],motion))
            :blocked
        else
            :stationary
        end
        if kind==:stationary &&
                (haskey(layer.motions,command) || haskey(layer.select,(command,idx)))
            layer.disputed[(command,idx)]=event
            rebound_refute!(memory,layer,command,event)
            kind=:conflict
        end
        rebind_pose_evidence!(layer,old,old,before,after,layer.parts,idx,command,kind,event)
        return
    end
    rebound_refute!(memory,layer,command,event)
    memory.layer=rebind_initial_layer(roles,targets,before,after,command,event)
end

function rebind_future_pose(layer,command,old)
    idx=layer.active
    parts=layer.parts
    if command[1]==6
        any(r->r.action[1]==6 && r.kind==:select,layer.receipts) || return nothing
        target=get(old.owner,(command[2],command[3]),0)
        if target==0
            if !layer.domain[command[3]+1,command[2]+1]
                any(r->r.kind==:outside && r.action[1]==6 &&
                    !layer.domain[r.action[3]+1,r.action[2]+1],layer.receipts) || return nothing
                return (;parts,active=idx,kind=:outside,motion=nothing)
            end
            layer.scene[command[3]+1,command[2]+1]==layer.ground || return nothing
            any(r->r.kind==:outside,layer.receipts) || return nothing
            return (;parts,active=idx,kind=:outside,motion=nothing)
        end
        return (;parts,active=target==idx ? 0 : target,kind=:select,motion=nothing)
    elseif haskey(layer.select,(command,idx))
        return (;parts,active=layer.select[(command,idx)],kind=:select,motion=nothing)
    elseif idx==0
        any(r->r.kind==:inactive && (r.action==command || haskey(layer.motions,command)),
            layer.receipts) || return nothing
        return (;parts,active=idx,kind=:inactive,motion=nothing)
    end
    motion=get(layer.motions,command,nothing)
    isnothing(motion) && return nothing
    candidate=rebind_step(parts[idx],motion)
    if motion[1]==0 && rebind_clipped(layer,candidate)
        center=(candidate.x+(candidate.w-1)÷2,candidate.y+(candidate.h-1)÷2)
        if !layer.translated_clip || !checkbounds(Bool,layer.domain,center[2]+1,center[1]+1)
            any(r->r.kind==:blocked,layer.receipts) ||
                any(r->r.kind==:blocked && r.action==command,layer.inherited) ||
                rebound_boundary(layer,parts[idx],motion) || return nothing
            return (;parts,active=idx,kind=:blocked,motion)
        end
    end
    moved=copy(parts)
    moved[idx]=candidate
    (;parts=moved,active=idx,kind=:motion,motion)
end

function rebind_stable_exterior!(dst,frame,layer,old,new,witnesses,requested,clock)
    isempty(requested) && return
    length(witnesses)>=2 || return
    # Retain a requested site only with two prior matching observations.
    # Unexplained exterior changes remain independent of the motion model.
    h=size(frame,1)
    outside=rebound_outside(layer,frame)
    for (x,y,a,b) in requested
        p=(x,y)
        checkbounds(Bool,frame,y+1,x+1) || continue
        pos=x*h+y+1
        (haskey(clock,pos) || haskey(old.paint,p) || haskey(new.paint,p)) && continue
        layer.scene[pos]==frame[pos]==a && b!=a || continue
        # Keep a moving border separate from the interior. An observation
        # outside the object lattice can only veto other exterior claims.
        band=outside[Int(layer.domain[pos])+1]
        (x in band.cols || y in band.rows) && continue
        hits=0
        for r in witnesses
            r.before[pos]==r.after[pos]==a || continue
            hits+=1
            hits>=2 && break
        end
        hits>=2 && (dst[p]=a)
    end
end

function rebind_layer!(taken,memory,frame,command,trace,held,requested,clock)
    layer=memory.layer
    isnothing(layer) && return
    layer.marker>=0 || layer.issued_turn || return
    isempty(layer.motions) && return
    old=rebind_surface(layer,layer.parts,layer.active)
    rebind_fits_surface(frame,old) || return
    rows=@view memory.records[end-length(layer.receipts)+1:end]
    sources=isempty(layer.inherited) ? rows : vcat(layer.inherited,layer.receipts)
    disputed=get(layer.disputed,(command,layer.active),nothing)
    if !isnothing(disputed)
        conflict=filter(c->c.event==disputed,layer.receipts)
        support=vcat(layer.inherited,filter(c->c.kind!=:conflict,layer.receipts))
        rebind_note!(trace,:rigid,:counterexample,sources;support,conflict)
        return
    end
    plan=rebind_future_pose(layer,command,old)
    isnothing(plan) && (plan=rebound_select(layer,memory.roles,frame,command,rows))
    isnothing(plan) && return
    new=rebind_surface(layer,plan.parts,plan.active;scene=get(plan,:terrain,layer.scene))
    isnothing(new) && return
    dst=copy(new.paint)
    for (x,y) in keys(old.paint)
        get!(dst,(x,y),layer.scene[y+1,x+1])
    end
    witnesses=filter(rows) do row
        row.command[1]==command[1]
    end
    filter!(dst) do pair
        p,value=pair
        (p in old.uncertain || p in new.uncertain) && return false
        x,y=p[1]+1,p[2]+1
        frame[y,x]!=value && return true
        any(r->r.before[y,x]==r.after[y,x]==value,rows) && return true
        key=rebind_preserved(layer.parts,plan.parts,old,new,p)
        !isnothing(key) && rebound_preserved(layer,key,plan,command)
    end
    rebind_stable_exterior!(dst,frame,layer,old,new,rows,requested,clock)
    isempty(dst) && return
    support=vcat(layer.inherited,filter(c->c.kind!=:conflict,layer.receipts))
    for row in witnesses
        row.command==command || continue
        row.before==frame || continue
        if any(p->row.after[p[2]+1,p[1]+1]!=dst[p],keys(dst))
            isnothing(trace) || rebind_note!(trace,:rigid,:counterexample,sources;support,conflict=(row,))
            return
        end
    end
    rebind_commit!(taken,dst,trace,:rigid,frame,sources;held,support,motion=plan.motion)
    foreground_begin!(taken,layer,frame,command,trace,held,clock,old,new,plan,rows,sources,support)
end
