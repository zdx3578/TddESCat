# Retain the substrate of a measured transfer into an occupied region.
# Confirm what reappears on departure before generalising to a new site.
mutable struct OcclusionSurface
    cells::Vector{RebindCell}
    witness::RebindEvent
    restored::Union{Nothing,RebindEvent}
    conflict::Union{Nothing,RebindEvent}
end

struct OcclusionBinding
    surface::OcclusionSurface
    contents::Dict{RebindPoint,UInt8}
    witness::RebindEvent
end

mutable struct RebindOcclusion
    opaque::BitSet
    scale::Int
    panels::Vector{OcclusionSurface}
    covered::Set{RebindPoint}
    active::Union{Nothing,OcclusionBinding}
    edge::Union{Nothing,RebindEvent}
    edge_conflict::Union{Nothing,RebindEvent}
    denied::Dict{Command,RebindEvent}
end
RebindOcclusion()=RebindOcclusion(BitSet(),0,OcclusionSurface[],Set{RebindPoint}(),nothing,nothing,nothing,Dict())

function occlusion_equivalent(a,b)
    length(a)==length(b) || return false
    for swapped in (false,true), sx in (-1,1), sy in (-1,1)
        form=sort!(RebindCell[swapped ? (sx*y,sy*x,c) : (sx*x,sy*y,c) for (x,y,c) in a])
        dx,dy=first(b)[1:2] .- first(form)[1:2]
        all((x+dx,y+dy,c)==b[i] for (i,(x,y,c)) in pairs(form)) && return true
    end
    false
end

function occlusion_surface(model,contents)
    cells=sort!(RebindCell[(x,y,v) for ((x,y),v) in contents])
    idx=findfirst(p->occlusion_equivalent(p.cells,cells),model.overlay.panels)
    isnothing(idx) ? nothing : model.overlay.panels[idx]
end

function occlusion_mask(model,image)
    shape=model.shape
    mask=model.overlay.opaque
    all(i->image[i]!=shape.substrate && !(image[i] in shape.pigments),mask) ? mask : BitSet()
end

function occlusion_bounds(frame,cells)
    all(checkbounds(Bool,frame,y+1,x+1) for (x,y) in keys(cells))
end

function occlusion_visible(cells,mask,h)
    filter(((point,_),)->!(first(point)*h+last(point)+1 in mask),cells)
end

function occlusion_matches(frame,cells)
    all(frame[y+1,x+1]==v for ((x,y),v) in cells)
end

# A clipped instance still needs a unique orientation and origin. Align
# one observed member and verify every visible site in the candidate.
function occlusion_pose(model,frame)
    shape=model.shape
    pose=facing_read(shape,frame)
    !isnothing(pose) && return pose
    size(frame)==shape.frame && !isempty(model.overlay.opaque) || return nothing
    mask=occlusion_mask(model,frame)
    isempty(mask) && return nothing
    members=findall(v->v in shape.pigments,frame)
    isempty(members) && return nothing
    anchor=first(members)
    y,x=Tuple(anchor)
    scale=model.overlay.scale
    for turn in 0:length(shape.orbit)-1
        local_cells=facing_members(shape,FacingPose((0,0),scale,turn))
        for ((u,v),color) in local_cells
            color==frame[anchor] || continue
            candidate=FacingPose((x-1-u,y-1-v),scale,turn)
            cells=facing_members(shape,candidate)
            occlusion_bounds(frame,cells) || continue
            visible=occlusion_visible(cells,mask,size(frame,1))
            length(visible)==length(members) && occlusion_matches(frame,visible) || continue
            isnothing(pose) || return nothing
            pose=candidate
        end
    end
    pose
end

# A complete line can mask a travelling support. Infer such a line only
# when the rest of the object arrives and the missing part remains covered.
function occlusion_mask_sample(shape,row,target)
    missing=RebindPoint[]
    for ((x,y),color) in target
        row.after[y+1,x+1]==color && continue
        row.before[y+1,x+1]==row.after[y+1,x+1] || return nothing
        push!(missing,(x,y))
    end
    0<length(missing)<length(target) || return nothing
    h,w=size(row.before)
    opaque=BitSet()
    outside(i)=all(frame->frame[i]!=shape.substrate && !(frame[i] in shape.pigments),(row.before,row.after))
    for (x,y) in missing
        site=x*h+y+1
        site in opaque && continue
        for line in ((x*h+1):(x*h+h),(y+1):h:(w*h))
            all(outside,line) && union!(opaque,line)
        end
        site in opaque || return nothing
    end
    opaque
end

function occlusion_motion(model,frame,command,pose)
    haskey(model.motions,command) || return nothing
    shape=model.shape
    src=facing_members(shape,pose)
    step=pose.scale .* model.motions[command]
    target=FacingPose(pose.origin .+ step,pose.scale,model.turns[command])
    dst=facing_members(shape,target)
    isdisjoint(keys(src),keys(dst)) || return nothing
    mask=occlusion_mask(model,frame)
    from=occlusion_visible(src,mask,size(frame,1))
    length(from)==count(v->v in shape.pigments,frame) || return nothing
    occlusion_matches(frame,from) || return nothing
    inside=occlusion_bounds(frame,dst)
    to=inside ? occlusion_visible(dst,mask,size(frame,1)) : empty(dst)
    clipped=length(from)!=length(src) || (inside && length(to)!=length(dst))
    (;src,dst,from,to,inside,clipped,target,step)
end

function occlusion_restore(model,from)
    active=model.overlay.active
    isnothing(active) && return Dict(p=>model.shape.substrate for p in keys(from))
    keys(active.contents)==keys(from) || return nothing
    active.contents
end

function occlusion_learn!(model,row,pose)
    overlay=model.overlay
    row.continuous || (overlay.active=nothing)
    cmd=row.command
    action=occlusion_motion(model,row.before,cmd,pose)
    if isnothing(action)
        if !isnothing(overlay.active) && !occlusion_matches(row.after,facing_members(model.shape,pose))
            overlay.active=nothing
        end
        return false
    end
    from=action.from
    if !action.inside
        action.target.turn==pose.turn || return action.clipped
        if occlusion_matches(row.after,from)
            isnothing(overlay.edge) && (overlay.edge=row)
            for (p,v) in from
                get!(model.fixed,facing_role(model.shape,pose,p,v),row)
            end
            push!(model.examples,row)
        else
            overlay.edge_conflict=row
            overlay.active=nothing
        end
        return true
    end
    to=action.to
    under=occlusion_restore(model,from)
    if isnothing(under)
        overlay.active=nothing
        return false
    end
    clipped=occlusion_mask_sample(model.shape,row,action.dst)
    if !isnothing(clipped)
        to=occlusion_visible(action.dst,clipped,size(row.before,1))
    end
    reached=!isempty(to) && occlusion_matches(row.after,to) &&
        length(to)==count(v->v in model.shape.pigments,row.after)
    if !reached
        occlusion_matches(row.after,from) || (overlay.active=nothing)
        if action.clipped
            get!(overlay.denied,cmd,row)
            return true
        end
        return false
    end
    contents=Dict(p=>row.before[p[2]+1,p[1]+1] for p in keys(to))
    entered=any(v->v!=model.shape.substrate,values(contents))
    if !entered && !action.clipped && isnothing(clipped) && isnothing(overlay.active)
        return false
    end
    if !occlusion_matches(row.after,under)
        if !isnothing(overlay.active)
            overlay.active.surface.conflict=row
            overlay.active=nothing
        else
            get!(overlay.denied,cmd,row)
        end
        return true
    end
    if !isnothing(overlay.active)
        panel=overlay.active.surface
        isnothing(panel.restored) && (panel.restored=row)
        overlay.active=nothing
    end
    if !isnothing(clipped)
        union!(overlay.opaque,clipped)
        overlay.scale=pose.scale
    end
    if entered
        panel=occlusion_surface(model,contents)
        if isnothing(panel)
            cells=sort!(RebindCell[(x,y,v) for ((x,y),v) in contents])
            panel=OcclusionSurface(cells,row,nothing,nothing)
            push!(overlay.panels,panel)
        end
        push!(overlay.covered,action.target.origin)
        overlay.active=OcclusionBinding(panel,contents,row)
    end
    push!(model.examples,row)
    true
end

function occlusion_predict!(taken,model,frame,command,trace,held,requested,clock)
    overlay=model.overlay
    isempty(overlay.opaque) && isempty(overlay.panels) && isnothing(overlay.edge) && return false
    pose=occlusion_pose(model,frame)
    isnothing(pose) && return false
    action=occlusion_motion(model,frame,command,pose)
    isnothing(action) && return false
    rows=model.evidence
    support=model.examples
    shape=model.shape
    h=size(frame,1)
    if haskey(overlay.denied,command) && (action.clipped || !isnothing(overlay.active))
        rebind_note!(trace,:occlusion,:counterexample,rows;support,conflict=(overlay.denied[command],))
        return true
    end
    if !action.inside
        isnothing(overlay.edge) && return false
        action.target.turn==pose.turn || return false
        if !isnothing(overlay.edge_conflict)
            rebind_note!(trace,:occlusion,:counterexample,rows;support,conflict=(overlay.edge_conflict,))
            return true
        end
        holds=Dict{RebindPoint,UInt8}()
        for (x,y,a,_) in requested
            point=(x,y)
            get(action.from,point,nothing)==a && !haskey(clock,x*h+y+1) || continue
            haskey(model.fixed,facing_role(shape,pose,point,UInt8(a))) || continue
            holds[point]=a
        end
        isempty(holds) && return false
        rebind_commit!(taken,holds,trace,:occlusion,frame,rows;held,support,motion=(0,0))
        return true
    end
    to=action.to
    isempty(to) && return false
    contents=Dict(p=>frame[p[2]+1,p[1]+1] for p in keys(to))
    if isnothing(overlay.active) && pose.origin in overlay.covered
        rebind_note!(trace,:occlusion,:unconfirmed,rows;support)
        return true
    end
    if any(v->v!=shape.substrate,values(contents))
        panel=occlusion_surface(model,contents)
        isnothing(panel) && return !isnothing(overlay.active)
        if !isnothing(panel.conflict)
            rebind_note!(trace,:occlusion,:counterexample,rows;support,conflict=(panel.conflict,))
            return true
        end
        isnothing(panel.restored) && return true
    elseif !action.clipped && isnothing(overlay.active)
        return false
    end
    if !isnothing(overlay.active) && !isnothing(overlay.active.surface.conflict)
        rebind_note!(trace,:occlusion,:counterexample,rows;support,conflict=(overlay.active.surface.conflict,))
        return true
    end
    restore=occlusion_restore(model,action.from)
    isnothing(restore) && return true
    dst=merge(restore,to)
    any(haskey(clock,x*h+y+1) for (x,y) in keys(dst)) && return true
    rebind_commit!(taken,dst,trace,:occlusion,frame,rows;support,held,motion=action.step)
    true
end
