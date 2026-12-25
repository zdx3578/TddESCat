# A repeated shell may carry a discriminating interior. Bind both to a
# common support, then measure edge changes conditional on neighbours.
struct ContactShape
    shell::Vector{RebindPoint}
    core::Vector{RebindPoint}
    mask::Vector{RebindPoint}
    rim::Set{RebindPoint}
    turns::Vector{Int}
    extent::RebindPoint
    pigment::UInt8
    signal::UInt8
    copies::Int
end

struct ContactPose
    active::RebindPoint
    others::Dict{RebindPoint,UInt8}
    edge::Vector{RebindPoint}
end

struct ContactRead
    row::RebindEvent
    before::ContactPose
    after::ContactPose
end

# Maintain the response of each relative contact configuration and
# the visible surfaces entered or rejected by each learned displacement.
struct ContactLaw
    edges::Dict{Vector{RebindPoint},Union{Nothing,Vector{RebindPoint}}}
    motions::Dict{Command,RebindPoint}
    entered::Dict{Command,Set{UInt8}}
    blocked::Dict{Command,Set{Set{UInt8}}}
    disputed::Dict{Command,RebindEvent}
    residual::Set{RebindPoint}
    touched::Set{RebindPoint}
    unstable::Set{RebindPoint}
end
ContactLaw()=ContactLaw(Dict(),Dict(),Dict(),Dict(),Dict(),Set(),Set(),Set())

struct RebindContacts
    law::ContactLaw
    shape::ContactShape
    samples::Vector{ContactRead}
    terrain::Matrix{UInt8}
    unknown::Set{RebindPoint}
end

contact_get(frame,p)=frame[p[2]+1,p[1]+1]
contact_in(frame,p)=checkbounds(Bool,frame,p[2]+1,p[1]+1)
contact_turn((x,y),k)=k==0 ? (x,y) : k==1 ? (-y,x) : k==2 ? (-x,-y) : (y,-x)
function contact_rotate(cells,k,extent)
    u,v=contact_turn(extent,k)
    offset=(min(0,u),min(0,v))
    sort!(RebindPoint[contact_turn(p,k).-offset for p in cells])
end

function contact_holes(body)
    shell=RebindPoint[p[1:2] for p in body.form]
    inside=trues(body.height+2,body.width+2)
    for (x,y) in shell
        inside[y+2,x+2]=false
    end
    frontier=RebindPoint[(1,1)]
    inside[1,1]=false
    while !isempty(frontier)
        x,y=pop!(frontier)
        for (i,j) in ((x+1,y),(x-1,y),(x,y+1),(x,y-1))
            checkbounds(Bool,inside,j,i) && inside[j,i] || continue
            inside[j,i]=false
            push!(frontier,(i,j))
        end
    end
    core=RebindPoint[(i[2]-2,i[1]-2) for i in findall(inside)]
    (;shell,core)
end

function contact_shape(body,count,signal,shell,core)
    extent=(body.width-1,body.height-1)
    turns=Int[k for k in 0:3 if contact_rotate(shell,k,extent)==shell &&
        contact_rotate(core,k,extent)==core]
    mask=vcat(shell,core)
    rim=Set{RebindPoint}()
    for (x,y) in mask
        union!(rim,((x+1,y),(x-1,y),(x,y+1),(x,y-1)))
    end
    setdiff!(rim,mask)
    ContactShape(shell,core,mask,rim,turns,extent,body.primary,signal,count)
end

contact_origins(pose)=Iterators.flatten(((pose.active,),keys(pose.others)))

function contact_members(shape,pose)
    points=Set{RebindPoint}()
    for origin in contact_origins(pose), p in shape.mask
        push!(points,origin.+p)
    end
    points
end

function contact_read(frame,shape)
    others=Dict{RebindPoint,UInt8}()
    candidates=Tuple{RebindPoint,Vector{RebindPoint}}[]
    visible=0
    for x in axes(frame,2), y in axes(frame,1)
        value=frame[y,x]
        value==shape.pigment && (visible+=1)
        value in (shape.signal,shape.pigment) || continue
        origin=(x-1,y-1).-(value==shape.signal ? first(shape.core) : first(shape.shell))
        contact_in(frame,origin) && contact_in(frame,origin.+shape.extent) || continue
        payload=contact_get(frame,origin.+first(shape.core))
        payload!=shape.pigment && all(p->contact_get(frame,origin.+p)==payload,shape.core) || continue
        if value==shape.signal
            all(p->contact_get(frame,origin.+p) in (shape.signal,shape.pigment),shape.shell) || continue
            marked=filter(p->contact_get(frame,origin.+p)==shape.signal,shape.shell)
            length(marked)==length(shape.shell) && continue
            push!(candidates,(origin,marked))
        else
            payload!=shape.signal && all(p->contact_get(frame,origin.+p)==shape.pigment,shape.shell) || continue
            others[origin]=payload
        end
    end
    length(others)+1==shape.copies || return nothing
    answer=nothing
    for (active,edge) in candidates
        visible+length(edge)==length(shape.shell)*shape.copies || continue
        pose=ContactPose(active,others,edge)
        length(contact_members(shape,pose))==length(shape.mask)*shape.copies || continue
        isnothing(answer) || return nothing
        answer=pose
    end
    answer
end

# Require a previously measured displacement of one whole body before
# treating its interior as a movable marker.
function contact_discover(roles,row)
    row.command[1]==6 && return nothing
    for (body,key) in roles
        (body.mixed || key[3]<=1 || body.width*body.height==length(body.form)) && continue
        any(p->contact_get(row.after,(body.column+p[1],body.row+p[2]))!=p[3],body.form) || continue
        count(==(body.primary),row.before)==length(body.form)*key[3] || continue
        (;shell,core)=contact_holes(body)
        isempty(core) && continue
        origin=(body.column,body.row)
        signal=contact_get(row.before,origin.+first(core))
        basis=contact_shape(body,key[3],signal,shell,core)
        source=contact_read(row.before,basis)
        !isnothing(source) && source.active==origin || continue
        target=contact_read(row.after,basis)
        !isnothing(target) && target.others==source.others && target.active!=origin || continue
        return RebindContacts(ContactLaw(),basis,ContactRead[],copy(row.before),contact_members(basis,source))
    end
    nothing
end

function contact_append!(model,row)
    shape=model.shape
    source=contact_read(row.before,shape)
    target=contact_read(row.after,shape)
    (isnothing(source) || isnothing(target)) && return false
    covered=contact_members(shape,target)
    exposed=setdiff(contact_members(shape,source),covered)
    # Only the freshly exposed cells reveal previously hidden terrain.
    for p in exposed
        if p ∉ model.unknown && contact_get(model.terrain,p)!=contact_get(row.after,p)
            # Refute the static restoration at this site alone.
            push!(model.law.unstable,p)
        end
    end
    for x in axes(row.after,2), y in axes(row.after,1)
        row.before[y,x]==row.after[y,x] && continue
        p=(x-1,y-1)
        p in covered && continue
        p in exposed || push!(model.law.residual,p)
        model.terrain[y,x]=row.after[y,x]
    end
    setdiff!(model.unknown,exposed)
    union!(model.law.touched,covered,exposed)
    isempty(model.samples) && contact_edge!(model,source)
    contact_edge!(model,target)
    sample=ContactRead(row,source,target)
    contact_surface!(model,sample)
    push!(model.samples,sample)
    true
end

function contact_remember!(memory,row,roles)
    model=memory.contacts
    if !isnothing(model) && !row.continuous
        # Replay across a break may retain a motion relation, never an
        # inferred pose. Require the same fully observed starting surface.
        if row.before!=first(model.samples).row.before
            model=nothing
        else
            origin=first(model.samples).before
            model=RebindContacts(model.law,model.shape,model.samples,copy(row.before),contact_members(model.shape,origin))
        end
    end
    if isnothing(model) && row.before!=row.after
        model=contact_discover(roles,row)
    end
    memory.contacts=!isnothing(model) && contact_append!(model,row) ? model : nothing
    nothing
end


function contact_neighbours(shape,origin,others)
    result=RebindPoint[]
    for p in keys(others)
        delta=p.-origin
        any(cell->delta.+cell in shape.rim,shape.mask) && push!(result,delta)
    end
    sort!(result)
end

# Transfer only through symmetries of the measured shell and its interior.
# A relative neighbour configuration has to determine one edge stencil.
function contact_edge!(model,pose)
    shape=model.shape
    edges=model.law.edges
    positions=contact_neighbours(shape,pose.active,pose.others)
    for turn in shape.turns
        query=sort!(RebindPoint[contact_turn(p,turn) for p in positions])
        edge=contact_rotate(pose.edge,turn,shape.extent)
        edges[query]=get(edges,query,edge)==edge ? edge : nothing
    end
end

function contact_pose(model,origin,others)
    query=contact_neighbours(model.shape,origin,others)
    stencil=get(model.law.edges,query,nothing)
    isnothing(stencil) ? nothing : ContactPose(origin,others,stencil)
end

function contact_click(model,pose,command)
    site=command[2:3]
    site.-pose.active in model.shape.mask && return :active
    for p in keys(pose.others)
        site.-p in model.shape.mask && return p
    end
    :outside
end

function contact_switch(model,pose,command)
    target=contact_click(model,pose,command)
    release=nothing
    stationary=false
    for sample in model.samples
        sample.row.command[1]==6 || continue
        a,b=sample.before,sample.after
        p=contact_click(model,a,sample.row.command)
        if target isa Symbol
            p===target || continue
            a.active==b.active && a.others==b.others && a.edge==b.edge || return nothing
            stationary=true
        elseif !(p isa Symbol)
            p==b.active && haskey(b.others,a.active) || return nothing
            pigment=b.others[a.active]
            !isnothing(release) && release!=pigment && return nothing
            kept=copy(a.others)
            delete!(kept,p)
            kept[a.active]=pigment
            kept==b.others || return nothing
            release=pigment
        end
    end
    stationary && return pose
    isnothing(release) && return nothing
    others=copy(pose.others)
    delete!(others,target)
    others[pose.active]=release
    contact_pose(model,target,others)
end

function contact_profile(shape,frame,pose,delta)
    origin=pose.active.+delta
    contact_in(frame,origin) && contact_in(frame,origin.+shape.extent) || return nothing
    occupied=contact_members(shape,pose)
    entering=Set{UInt8}()
    for cell in shape.mask
        p=origin.+cell
        if p in occupied
            cell.+delta in shape.mask || return nothing
            continue
        end
        push!(entering,contact_get(frame,p))
    end
    entering
end

# Repeated responses may displace the contacted body while the marked
# support stays put. Infer a stopping surface only from observed launches.
function contact_ray(shape,frame,pose,step,free)
    origin=pose.active.+step
    haskey(pose.others,origin) || return nothing
    occupied=contact_members(shape,pose)
    distance=0
    while true
        origin=origin.+step
        contact_in(frame,origin) && contact_in(frame,origin.+shape.extent) || return nothing
        any(p->p.+origin in occupied,shape.mask) && return nothing
        surface=Set(contact_get(frame,p.+origin) for p in shape.mask)
        issubset(surface,free) || return (;distance,surface)
        distance+=1
    end
end

function contact_impulse(model,frame,current,step,motions,free)
    ray=contact_ray(model.shape,frame,current,step,free)
    !isnothing(ray) && ray.distance>0 || return nothing
    matched=false
    for sample in model.samples
        a,b=sample.before,sample.after
        a.active==b.active && haskey(motions,sample.row.command) || continue
        d=motions[sample.row.command]
        passive=a.active.+d
        haskey(a.others,passive) || continue
        prior=contact_ray(model.shape,sample.row.before,a,d,free)
        !isnothing(prior) && prior.surface==ray.surface || continue
        moved=copy(a.others)
        moved[passive.+prior.distance.*d]=pop!(moved,passive)
        moved==b.others || return nothing
        prior.distance>0 && (matched=true)
    end
    matched || return nothing
    passive=current.active.+step
    next=copy(current.others)
    next[passive.+ray.distance.*step]=pop!(next,passive)
    contact_pose(model,current.active,next)
end

function contact_record_block!(model,sample,step)
    a,b=sample.before,sample.after
    a.active==b.active && a.others==b.others || return
    attempted=contact_profile(model.shape,sample.row.before,a,step)
    isnothing(attempted) || push!(model.law.blocked[sample.row.command],attempted)
end

function contact_surface!(model,sample)
    law=model.law
    action=sample.row.command
    (action[1]==6 || haskey(law.disputed,action)) && return
    a,b=sample.before,sample.after
    if a.active==b.active
        haskey(law.motions,action) && contact_record_block!(model,sample,law.motions[action])
        return
    end
    delta=b.active.-a.active
    entering=contact_profile(model.shape,sample.row.before,a,delta)
    if a.others!=b.others || get(law.motions,action,delta)!=delta || isnothing(entering)
        law.disputed[action]=sample.row
        delete!(law.motions,action)
        return
    end
    if !haskey(law.motions,action)
        law.motions[action]=delta
        law.entered[action]=Set{UInt8}()
        law.blocked[action]=Set{Set{UInt8}}()
        for r in model.samples
            r.row.command==action && contact_record_block!(model,r,delta)
        end
    end
    union!(law.entered[action],entering)
end

function contact_motion(model,frame,current,command)
    law=model.law
    motions=law.motions
    haskey(motions,command) || return nothing
    free=Set{UInt8}()
    for action in keys(motions)
        union!(free,law.entered[action])
    end
    step=motions[command]
    required=contact_profile(model.shape,frame,current,step)
    isnothing(required) && return contact_impulse(model,frame,current,step,motions,free)
    rejected=any(action->required in law.blocked[action],keys(motions))
    allowed=issubset(required,free)
    allowed==rejected && return nothing
    rejected ? current : contact_pose(model,current.active.+step,current.others)
end

function contact_paint(model,pose)
    shape=model.shape
    dst=Dict{RebindPoint,UInt8}()
    for origin in contact_origins(pose)
        for p in shape.shell
            dst[origin.+p]=origin==pose.active && p in pose.edge ? shape.signal : shape.pigment
        end
        for p in shape.core
            dst[origin.+p]=origin==pose.active ? shape.signal : pose.others[origin]
        end
    end
    length(dst)==length(shape.mask)*shape.copies ? dst : nothing
end

# When the initial surface was occluded, require both a measured
# restoration from a corresponding member and matching exposed flanks.
function contact_reveal(model,origin,offset)
    seen=Set{UInt8}()
    for sample in model.samples
        a=sample.before.active
        a==sample.after.active && continue
        a.+offset in contact_members(model.shape,sample.after) && continue
        push!(seen,contact_get(sample.row.after,a.+offset))
    end
    possible=Set{UInt8}()
    for d in ((1,0),(0,1))
        left=right=offset
        while left in model.shape.mask
            left=left.-d
        end
        while right in model.shape.mask
            right=right.+d
        end
        a,b=left.+origin,right.+origin
        contact_in(model.terrain,a) && contact_in(model.terrain,b) || continue
        a ∉ model.unknown && b ∉ model.unknown || continue
        v=contact_get(model.terrain,a)
        v==contact_get(model.terrain,b) && v in seen && push!(possible,v)
    end
    length(possible)==1 ? only(possible) : nothing
end

function contact_predict!(taken,memory,frame,command,trace,held,requested,clock)
    model=memory.contacts
    isnothing(model) && return
    rows=@view memory.records[end-length(model.samples)+1:end]
    if haskey(model.law.disputed,command)
        conflict=(model.law.disputed[command],)
        isnothing(trace) || rebind_note!(trace,:contact,:counterexample,rows;support=(),conflict)
        return
    end
    current=last(model.samples).after
    result=command[1]==6 ? contact_switch(model,current,command) :
        contact_motion(model,frame,current,command)
    isnothing(result) && return
    dst=contact_paint(model,result)
    isnothing(dst) && return
    sites=contact_members(model.shape,current)
    for p in sites
        haskey(dst,p) && continue
        p in model.law.unstable && return
        if p in model.unknown
            origin=only(o for o in contact_origins(current) if p.-o in model.shape.mask)
            restored=contact_reveal(model,origin,p.-origin)
            isnothing(restored) && return
            dst[p]=restored
        else
            dst[p]=contact_get(model.terrain,p)
        end
    end
    witnessed(p,v)=any(r->contact_get(r.before,p)==contact_get(r.after,p)==v,rows)
    filter!(dst) do kv
        p,v=kv
        (contact_get(frame,p)!=v || witnessed(p,v)) && return true
        offset=p.-current.active
        current.active==result.active && offset in model.shape.mask || return false
        any(model.samples) do sample
            a=sample.before.active
            a==sample.after.active && contact_get(sample.row.before,a.+offset)==
                contact_get(sample.row.after,a.+offset)==v
        end
    end
    residual=model.law.residual
    xs=Set(p[1] for p in residual)
    ys=Set(p[2] for p in residual)
    horizontal=length(xs)>1 && length(ys)==1
    vertical=length(xs)==1 && length(ys)>1
    h=size(frame,1)
    for (x,y,a,_) in requested
        p=(x,y)
        contact_in(frame,p) && contact_get(frame,p)==a || continue
        (haskey(dst,p) || haskey(clock,x*h+y+1) || p in sites) && continue
        ((!horizontal && x in xs) || (!vertical && y in ys)) && continue
        if p ∉ model.law.touched
            any(step->p.-step in sites,values(model.law.motions)) || continue
        end
        witnessed(p,a) && (dst[p]=a)
    end
    isempty(dst) || rebind_commit!(taken,dst,trace,:contact,frame,rows;held)
end
