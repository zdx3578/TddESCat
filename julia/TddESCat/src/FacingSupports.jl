# A displacement can depend on the orientation of a coloured stencil.
# Learn both from complete transfers, retaining turns at a blocked frontier.
struct FacingShape
    frame::RebindPoint
    substrate::UInt8
    pigments::Vector{UInt8}
    orbit::Vector{Vector{RebindCell}}
end

struct FacingPose
    origin::RebindPoint
    scale::Int
    turn::Int
end

include("OcclusionSupports.jl")

struct RebindFacing
    overlay::RebindOcclusion
    shape::FacingShape
    evidence::Vector{RebindEvent}
    examples::Vector{RebindEvent}
    turns::Dict{Command,Int}
    motions::Dict{Command,RebindPoint}
    stationary::Vector{RebindEvent}
    disputed::Dict{Command,RebindEvent}
    coverage::BitSet
    fixed::Dict{Tuple{Int,Int,Int,UInt8},RebindEvent}
end

function facing_rotate(delta,turn)
    x,y=delta
    for _ in 1:mod(turn,4)
        x,y=-y,x
    end
    (x,y)
end

# Measure the greatest common spacing of all observed colour boundaries,
# including holes. This identifies a repeat unit without assuming a size.
function facing_unit(cells)
    a,b=minimum(first,cells),minimum(c->c[2],cells)
    members=Dict((x-a,y-b)=>color for (x,y,color) in cells)
    scale=0
    for ((x,y),value) in members
        get(members,(x+1,y),nothing)==value || (scale=gcd(scale,x+1))
        get(members,(x-1,y),nothing)==value || (scale=gcd(scale,x))
        get(members,(x,y+1),nothing)==value || (scale=gcd(scale,y+1))
        get(members,(x,y-1),nothing)==value || (scale=gcd(scale,y))
        scale==1 && break
    end
    form=sort!(unique!(RebindCell[(div(x,scale),div(y,scale),v) for ((x,y),v) in members]))
    ((a,b),scale,form)
end

function facing_orbit(form)
    variants=[form]
    for _ in 1:3
        edge=maximum(c->c[2],form)
        form=sort!(RebindCell[(edge-y,x,v) for (x,y,v) in form])
        form in variants && return nothing
        push!(variants,form)
    end
    variants
end

# Re-read all components of the learned palette from the current image.
# Even identical, well-shaped alternatives are ambiguous.
function facing_read(shape,frame)
    size(frame)==shape.frame || return nothing
    visited=falses(size(frame))
    pending=RebindPoint[]
    members=RebindCell[]
    pose=nothing
    for point in CartesianIndices(frame)
        visited[point] && continue
        frame[point] in shape.pigments || continue
        visited[point]=true
        push!(pending,(point[2],point[1]))
        empty!(members)
        while !isempty(pending)
            x,y=pop!(pending)
            push!(members,(x-1,y-1,frame[y,x]))
            for (u,v) in ((x-1,y),(x+1,y),(x,y-1),(x,y+1))
                checkbounds(Bool,frame,v,u) && !visited[v,u] && frame[v,u] in shape.pigments || continue
                visited[v,u]=true
                push!(pending,(u,v))
            end
        end
        n=length(first(shape.orbit))
        length(members)%n==0 && isqrt(length(members)÷n)^2*n==length(members) || continue
        origin,scale,form=facing_unit(members)
        idx=findfirst(==(form),shape.orbit)
        isnothing(idx) && continue
        isnothing(pose) || return nothing
        pose=FacingPose(origin,scale,idx-1)
    end
    pose
end

function facing_discover(row)
    erased=Dict{UInt8,Vector{RebindCell}}()
    filled=Dict{UInt8,Vector{RebindCell}}()
    for point in CartesianIndices(row.before)
        a,b=row.before[point],row.after[point]
        a==b && continue
        x,y=point[2]-1,point[1]-1
        push!(get!(Vector{RebindCell},erased,b),(x,y,a))
        push!(get!(Vector{RebindCell},filled,a),(x,y,b))
    end
    result=nothing
    for (ground,src) in erased
        dst=get(filled,ground,nothing)
        isnothing(dst) && continue
        length(src)==length(dst) || continue
        pigments=unique!(UInt8[c[3] for c in src])
        all(c->c[3] in pigments,dst) || continue
        a,k,old=facing_unit(src)
        b,s,new=facing_unit(dst)
        k==s && a!=b && new!=old && all(iszero,rem.(b .- a,k)) || continue
        orbit=facing_orbit(old)
        !isnothing(orbit) && new in orbit || continue
        shape=FacingShape(size(row.before),ground,pigments,orbit)
        before=facing_read(shape,row.before)
        after=facing_read(shape,row.after)
        before==FacingPose(a,s,0) || continue
        after==FacingPose(b,s,findfirst(==(new),orbit)-1) || continue
        isnothing(result) || return nothing
        result=shape
    end
    result
end

function facing_members(shape,pose)
    dst=Dict{RebindPoint,UInt8}()
    a,b=pose.origin
    n=pose.scale
    for (x,y,color) in shape.orbit[pose.turn+1], j in 0:n-1, i in 0:n-1
        dst[(a+x*n+i,b+y*n+j)]=color
    end
    dst
end

function facing_vector(model,command)
    haskey(model.motions,command) && return model.motions[command]
    # Only extrapolate a new bearing after independent measured bearings
    # agree in the object's coordinates and this command has an observed turn.
    observed=Set{Int}()
    reference=nothing
    for (action,step) in model.motions
        haskey(model.disputed,action) && continue
        turn=model.turns[action]
        local_step=facing_rotate(step,-turn)
        isnothing(reference) || reference==local_step || return nothing
        reference=local_step
        push!(observed,turn)
    end
    length(observed)>1 ? facing_rotate(reference,model.turns[command]) : nothing
end

function facing_fits(src,dst,frame,ground)
    all(keys(dst)) do (x,y)
        checkbounds(Bool,frame,y+1,x+1) && (haskey(src,(x,y)) || frame[y+1,x+1]==ground)
    end
end

function facing_projection(model,pose,frame,command)
    haskey(model.turns,command) || return nothing
    step=facing_vector(model,command)
    isnothing(step) && return nothing
    turn=model.turns[command]
    shape=model.shape
    src=facing_members(shape,pose)
    origin=pose.origin .+ pose.scale .* step
    target=FacingPose(origin,pose.scale,turn)
    dst=facing_members(shape,target)
    attempted=keys(dst)
    if !facing_fits(src,dst,frame,shape.substrate)
        isempty(model.stationary) && return nothing
        target=FacingPose(pose.origin,pose.scale,turn)
        dst=facing_members(shape,target)
        facing_fits(src,dst,frame,shape.substrate) || return nothing
    end
    writes=Dict(p=>shape.substrate for p in keys(src))
    merge!(writes,dst)
    (;target,writes,attempted)
end

# Compare held sites in the canonical orientation. Keep the actual scale
# to avoid claiming unobserved pixels at a finer resolution.
function facing_role(shape,pose,point,color)
    x,y=point .- pose.origin
    root=first(shape.orbit)
    w=(maximum(first,root)+1)*pose.scale
    h=(maximum(c->c[2],root)+1)*pose.scale
    u,v=pose.turn==0 ? (x,y) : pose.turn==1 ? (y,h-x-1) :
        pose.turn==2 ? (w-x-1,h-y-1) : (w-y-1,x)
    (u,v,pose.scale,color)
end

function facing_fit!(model,row)
    command=row.command
    command[1]==6 && return
    shape=model.shape
    a=occlusion_pose(model,row.before)
    isnothing(a) && return (model.overlay.active=nothing)
    push!(model.evidence,row)
    !row.continuous && row.before==row.after && return
    haskey(model.disputed,command) && return
    occlusion_learn!(model,row,a) && return
    b=facing_read(shape,row.after)
    forecast=facing_projection(model,a,row.before,command)
    if !isnothing(forecast) && any(row.after[y+1,x+1]!=v for ((x,y),v) in forecast.writes)
        model.disputed[command]=row
        return
    end
    isnothing(b) && return
    src=facing_members(shape,a)
    dst=facing_members(shape,b)
    if a.scale!=b.scale || !facing_fits(src,dst,row.before,shape.substrate) ||
            !facing_fits(dst,src,row.after,shape.substrate)
        model.disputed[command]=row
        return
    end
    if a!=b
        if get!(model.turns,command,b.turn)!=b.turn
            model.disputed[command]=row
            return
        end
        if a.origin==b.origin
            push!(model.stationary,row)
        else
            delta=b.origin .- a.origin
            step=div.(delta,a.scale)
            if step .* a.scale != delta || get!(model.motions,command,step)!=step
                model.disputed[command]=row
                return
            end
        end
    end
    push!(model.examples,row)
    h=size(row.before,1)
    for (x,y) in union(keys(src),keys(dst))
        push!(model.coverage,x*h+y+1)
    end
    for (point,value) in src
        get(dst,point,nothing)==value || continue
        get!(model.fixed,facing_role(shape,a,point,value),row)
    end
    nothing
end

function facing_remember!(mem,row)
    if row.command[1]==6
        if !isnothing(mem.facing) && !isnothing(mem.facing.overlay.active)
            binding=mem.facing.overlay.active
            if !row.continuous || any(row.before[y+1,x+1]!=row.after[y+1,x+1] for (x,y) in keys(binding.contents))
                mem.facing.overlay.active=nothing
            end
        end
        return
    end
    if isnothing(mem.facing)
        row.before==row.after && return
        shape=facing_discover(row)
        isnothing(shape) && return
        model=RebindFacing(RebindOcclusion(),shape,RebindEvent[],RebindEvent[],Dict(),Dict(),RebindEvent[],Dict(),BitSet(),Dict())
        for prior in mem.records
            facing_fit!(model,prior)
        end
        mem.facing=model
    else
        facing_fit!(mem.facing,row)
    end
    nothing
end

function facing_predict!(taken,mem,frame,command,trace,held,requested,clock)
    model=mem.facing
    isnothing(model) && return
    rows=model.evidence
    if haskey(model.disputed,command)
        rebind_note!(trace,:facing,:counterexample,rows;support=(),conflict=(model.disputed[command],))
        return
    end
    if frame==mem.observed && occlusion_predict!(taken,model,frame,command,trace,held,requested,clock)
        return
    end
    pose=facing_read(model.shape,frame)
    isnothing(pose) && return
    if frame!=mem.observed
        pose.origin in model.overlay.covered && return
        # An interruption can leave input inactive. Rebind here only after
        # observing responses at this exact public restart image.
        starts=filter(r->!r.continuous && r.before==frame,rows)
        isempty(starts) && return
        for r in starts
            result=facing_read(model.shape,r.after)
            !isnothing(result) && result!=pose || return
        end
    end
    forecast=facing_projection(model,pose,frame,command)
    isnothing(forecast) && return
    dst=forecast.writes
    retained=Set(keys(dst))
    h=size(frame,1)
    any(haskey(clock,x*h+y+1) for (x,y) in keys(dst)) && return
    # Hold only requested, historically unchanged members. A previously
    # occupied substrate can also rule out a conflicting old displacement.
    filter!(entry->frame[first(entry)[2]+1,first(entry)[1]+1]!=last(entry),dst)
    for (x,y,a,b) in requested
        key=x*h+y+1
        haskey(dst,(x,y)) && continue
        checkbounds(Bool,frame,y+1,x+1) && frame[y+1,x+1]==a && !haskey(clock,key) || continue
        a in model.shape.pigments || b in model.shape.pigments || continue
        point=(x,y)
        point in retained || point in forecast.attempted || key in model.coverage || continue
        fixed=point in retained && haskey(model.fixed,facing_role(model.shape,pose,point,UInt8(a)))
        fixed || any(r->r.before[y+1,x+1]==r.after[y+1,x+1]==a,model.examples) || continue
        dst[(x,y)]=a
    end
    isempty(dst) && return
    motion=forecast.target.origin .- pose.origin
    support=model.examples
    rebind_commit!(taken,dst,trace,:facing,frame,rows;held,motion,support)
end
