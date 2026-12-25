# A moving body may acquire or shed a repeated set of members transverse
# to its motion. Recover their common coordinate system from a carried
# displacement and an independent observation of the same set appearing
# or disappearing while the body stays still.
struct ExtensionShape
    frame::RebindPoint
    body::Vector{UInt8}
    sockets::Vector{Vector{Int}}
    substrate::Vector{Vector{UInt8}}
    sites::Matrix{Vector{Int}}
    bare::UInt8
    sample::Vector{UInt8}
    cargo::Dict{UInt8,BitSet}
    fringe::BitSet
    rim::BitSet
end

struct ExtensionPose
    at::RebindPoint
    occupants::Dict{RebindPoint,UInt8}
end

struct ExtensionCase
    row::RebindEvent
    before::ExtensionPose
    after::ExtensionPose
end

struct RebindExtension
    shape::ExtensionShape
    examples::Vector{ExtensionCase}
    motions::Dict{Command,RebindPoint}
    disputed::Dict{Command,RebindEvent}
    responses::Dict{Tuple{Int,Symbol},Dict{Symbol,RebindEvent}}
end

function extension_field(sites,image,x,y,color)
    image[sites[y,x]]==color || return nothing
    queue=RebindPoint[(x,y)]
    seen=falses(size(sites))
    seen[y,x]=true
    left=right=x
    top=bottom=y
    while !isempty(queue)
        a,b=pop!(queue)
        left=min(left,a)
        right=max(right,a)
        top=min(top,b)
        bottom=max(bottom,b)
        for (u,v) in ((a+1,b),(a-1,b),(a,b+1),(a,b-1))
            checkbounds(Bool,sites,v,u) && !seen[v,u] && image[sites[v,u]]==color || continue
            seen[v,u]=true
            push!(queue,(u,v))
        end
    end
    (;left,right,top,bottom)
end

function extension_read(shape,frame)
    size(frame)==shape.frame && all(i->frame[i]!=shape.bare,shape.rim) || return nothing
    position=0
    for (i,socket) in pairs(shape.sockets)
        if all(k->frame[socket[k]]==shape.body[k],eachindex(socket))
            position==0 || return nothing
            position=i
        elseif !all(k->frame[socket[k]]==shape.substrate[i][k],eachindex(socket))
            return nothing
        end
    end
    position>0 || return nothing
    span=0
    occupants=Dict{RebindPoint,UInt8}()
    for j in axes(shape.sites,2), i in axes(shape.sites,1)
        sites=shape.sites[i,j]
        value=nothing
        extended=false
        for k in eachindex(sites)
            v=frame[sites[k]]
            if haskey(shape.cargo,v)
                !isnothing(value) && value!=v && return nothing
                value=v
            elseif v!=shape.bare
                v==shape.sample[k] || return nothing
                extended=true
            end
        end
        if extended
            i==position && j==span+1 || return nothing
            span=j
        end
        for k in eachindex(sites)
            v=extended ? shape.sample[k] : shape.bare
            !isnothing(value) && k in shape.cargo[value] && (v=value)
            frame[sites[k]]==v || return nothing
        end
        isnothing(value) || (occupants[(i,j)]=value)
    end
    ExtensionPose((position,span),occupants)
end

function extension_shape(row,rule)
    body=rule.body
    dx,dy=rule.step
    swap=dx!=0
    height,width=swap ? (body.width,body.height) : (body.height,body.width)
    displacement=swap ? dx : dy
    height==abs(displacement) || return nothing
    length(rule.cells)>height*width || return nothing
    anchor,along=swap ? (body.row,body.column) : (body.column,body.row)
    exterior=filter(rule.cells) do cell
        u=swap ? cell[2] : cell[1]
        u<0 || u>=width
    end
    length(exterior)==length(rule.cells)-height*width || return nothing
    ground=first(exterior)[4]
    all(c->c[4]==c[5]==ground,exterior) || return nothing
    mirrored=(swap ? first(exterior)[2] : first(exterior)[1])<0
    sites=reshape(collect(1:length(row.before)),size(row.before))
    swap && (sites=permutedims(sites))
    if mirrored
        reverse!(sites;dims=2)
        anchor=size(sites,2)-anchor-width
    end
    face=Vector{UInt8}(undef,height*width)
    strip=Dict{Int,UInt8}()
    released=similar(face)
    entered=similar(face)
    for (x,y,p,q,r) in rule.cells
        u,v=swap ? (y,x) : (x,y)
        mirrored && (u=width-u-1)
        0<=v<height && u>=0 || return nothing
        k=u*height+v+1
        if u<width
            face[k]=p
            released[k]=q
            entered[k]=r
        else
            strip[k-length(face)]=p
        end
    end
    pitch=cld(maximum(keys(strip)),height)
    sample=fill(ground,height*pitch)
    for (k,v) in strip
        sample[k]=v
    end
    edge=anchor+width+1
    # Locate an observed addition or removal of this same transverse set.
    for (offset,under) in ((along,released),(along+displacement,entered))
        checkbounds(Bool,sites,offset+height,edge+pitch-1) && offset>=0 && anchor>=0 || continue
        socket=vec(sites[offset+1:offset+height,anchor+1:anchor+width])
        all(k->row.before[socket[k]]==row.after[socket[k]]==face[k],eachindex(socket)) || continue
        span=vec(sites[offset+1:offset+height,edge:edge+pitch-1])
        seed=minimum(keys(strip))
        empty,filled=row.before[span[seed]]==ground ? (row.before,row.after) : (row.after,row.before)
        all(k->empty[span[k]]==ground && filled[span[k]]==sample[k],eachindex(span)) || continue
        field=extension_field(sites,empty,edge,offset+1,ground)
        !isnothing(field) && field.left==edge || continue
        n,r=divrem(field.bottom-field.top+1,height)
        m,s=divrem(field.right-field.left+1,pitch)
        r==s==0 && rem(offset+1-field.top,height)==0 || continue
        n>1 && m>1 || continue
        sockets=Vector{Int}[]
        substrate=Vector{UInt8}[]
        slots=Matrix{Vector{Int}}(undef,n,m)
        cargo=Dict{UInt8,BitSet}()
        for i in 1:n
            y=field.top+(i-1)*height
            origin=vec(sites[y:y+height-1,anchor+1:anchor+width])
            push!(sockets,origin)
            push!(substrate,y==offset+1 ? under : empty[origin])
            for j in 1:m
                x=field.left+(j-1)*pitch
                members=vec(sites[y:y+height-1,x:x+pitch-1])
                slots[i,j]=members
                visible=BitSet(k for k in eachindex(members) if empty[members[k]]!=ground)
                isempty(visible) && continue
                value=empty[members[first(visible)]]
                value ∉ sample && all(k->empty[members[k]]==value,visible) || return nothing
                get(cargo,value,visible)==visible || return nothing
                # The length still has to be readable under any occupant.
                issubset(keys(strip),visible) && return nothing
                cargo[value]=visible
            end
        end
        # Neighbouring translations immediately beyond the measured
        # substrate are a source of competing, out-of-domain proposals.
        fringe=BitSet()
        for j in max(1,field.top-height):min(size(sites,1),field.bottom+height)
            field.top<=j<=field.bottom && continue
            union!(fringe,@view sites[j,anchor+1:field.right])
        end
        rim=BitSet()
        for j in (field.top-1,field.bottom+1)
            j in axes(sites,1) && union!(rim,@view sites[j,field.left:field.right])
        end
        if field.right<size(sites,2)
            union!(rim,@view sites[field.top:field.bottom,field.right+1])
        end
        return ExtensionShape(size(empty),face,sockets,substrate,slots,ground,sample,cargo,fringe,rim)
    end
    nothing
end

function extension_observe!(model,row)
    a=extension_read(model.shape,row.before)
    b=extension_read(model.shape,row.after)
    (isnothing(a) || isnothing(b)) && return false
    reading=ExtensionCase(row,a,b)
    d=b.at.-a.at
    if d!=(0,0)
        if sum(abs,d)!=1 || get(model.motions,row.command,d)!=d
            model.disputed[row.command]=row
        elseif !haskey(model.motions,row.command)
            model.motions[row.command]=d
            for old in model.examples
                old.row.command==row.command && extension_classify!(model,old,d)
            end
        end
    end
    if haskey(model.motions,row.command) && !haskey(model.disputed,row.command)
        extension_classify!(model,reading,model.motions[row.command])
    end
    push!(model.examples,reading)
    true
end

function extension_remember!(memory,row)
    model=memory.extension
    if !isnothing(model)
        extension_observe!(model,row) && return
        memory.extension=nothing
    end
    (row.before==row.after || row.command[1]==6) && return
    selected=nothing
    for bucket in values(memory.transport.cases)
        rule=last(bucket)
        rule.event==row.event && continue
        shape=extension_shape(row,rule)
        isnothing(shape) && continue
        candidate=RebindExtension(shape,ExtensionCase[],Dict(),Dict(),Dict())
        for r in memory.records
            extension_observe!(candidate,r)
        end
        !isempty(candidate.examples) && last(candidate.examples).row===row || continue
        any(c->c.row.event==rule.event,candidate.examples) || continue
        all(i->any(d->d[i]!=0,values(candidate.motions)),1:2) || continue
        if !isnothing(selected)
            selected.shape.sockets==shape.sockets && selected.shape.sites==shape.sites &&
                selected.shape.sample==shape.sample && selected.motions==candidate.motions || return
        end
        selected=candidate
    end
    memory.extension=selected
    nothing
end

extension_on((i,n),place)=place[1]==i && place[2]<=n
extension_same(a,b)=a.at==b.at && a.occupants==b.occupants

# Determine the affected occupants by intersecting their measured masks
# with the changing transverse members. Close under displaced occupancy.
function extension_alternatives(shape,pose,d)
    at=pose.at.+d
    if !(1<=at[1]<=size(shape.sites,1) && 0<=at[2]<=size(shape.sites,2))
        return (:outside,pose,pose)
    end
    plain=ExtensionPose(at,pose.occupants)
    moving=Set{RebindPoint}()
    for (p,v) in pose.occupants
        extension_on(pose.at,p)==extension_on(at,p) && continue
        any(k->shape.sample[k]!=shape.bare,shape.cargo[v]) && push!(moving,p)
    end
    isempty(moving) && return (:free,plain,plain)
    queue=collect(moving)
    while !isempty(queue)
        p=pop!(queue).+d
        checkbounds(Bool,shape.sites,p...) || return (:edge,plain,pose)
        if haskey(pose.occupants,p) && p ∉ moving
            push!(moving,p)
            push!(queue,p)
        end
    end
    cargo=copy(pose.occupants)
    for p in moving
        delete!(cargo,p)
    end
    for p in moving
        cargo[p.+d]=pose.occupants[p]
    end
    (:contact,plain,ExtensionPose(at,cargo))
end

function extension_classify!(model,r,d)
    kind,plain,joint=extension_alternatives(model.shape,r.before,d)
    outcomes=get!(Dict{Symbol,RebindEvent},model.responses,(d[2],kind))
    result=extension_same(r.after,r.before) ? :stationary :
        extension_same(r.after,plain) ? :single : extension_same(r.after,joint) ? :joint : :different
    get!(outcomes,result,r.row)
    nothing
end

function extension_rule(model,orientation,kind)
    responses=get(model.responses,(orientation,kind),nothing)
    isnothing(responses) && return :unknown
    length(responses)==1 ? first(keys(responses)) : :different
end

function extension_response(model,command,current)
    d=model.motions[command]
    kind,plain,joint=extension_alternatives(model.shape,current,d)
    rule=extension_rule(model,d[2],kind)
    if rule==:unknown
        if kind==:outside
            rule=:stationary
        elseif kind==:edge && d[2]==0 && extension_rule(model,0,:contact)==:joint &&
                extension_rule(model,0,:outside)==:stationary
            # A displacement preserving the entire support cannot be
            # realized if one of its co-moving members has no destination.
            rule=:stationary
        elseif kind==:contact && d[2]!=0 && extension_rule(model,0,:contact)==:joint &&
                extension_rule(model,-d[2],:contact)==:joint
            # Both independent displacements have already transported
            # the contacted members. Test their shared rule in this direction.
            rule=:joint
        end
    end
    result=rule==:stationary ? current : rule==:single ? plain : rule==:joint ? joint : nothing
    (;kind,rule,result,plain)
end

function extension_paint(shape,pose)
    dst=Dict{Int,UInt8}()
    for (i,points) in pairs(shape.sockets)
        values=i==pose.at[1] ? shape.body : shape.substrate[i]
        for k in eachindex(points)
            dst[points[k]]=values[k]
        end
    end
    for p in CartesianIndices(shape.sites)
        members=shape.sites[p]
        extended=extension_on(pose.at,Tuple(p))
        for k in eachindex(members)
            dst[members[k]]=extended ? shape.sample[k] : shape.bare
        end
        value=get(pose.occupants,Tuple(p),nothing)
        if !isnothing(value)
            for k in shape.cargo[value]
                dst[members[k]]=value
            end
        end
    end
    dst
end

function extension_witness(model,site,value,current)
    any(r->r.row.before[site]==r.row.after[site]==value,model.examples) && return true
    shape=model.shape
    if haskey(shape.cargo,value)
        for (p,v) in current.occupants
            value==v && site in shape.sites[p...] || continue
            return any(model.examples) do r
                any(kv->last(kv)==v && get(r.after.occupants,first(kv),nothing)==v,r.before.occupants)
            end
        end
    end
    socket=shape.sockets[current.at[1]]
    i=findfirst(==(site),socket)
    if !isnothing(i)
        return any(r->r.before.at[1]==r.after.at[1],model.examples)
    end
    for j in 1:current.at[2]
        k=findfirst(==(site),shape.sites[current.at[1],j])
        isnothing(k) && continue
        for r in model.examples
            a,n=r.before.at
            for b in 1:n
                index=shape.sites[a,b][k]
                r.row.before[index]==r.row.after[index]==value && return true
            end
        end
    end
    false
end

function extension_predict!(taken,memory,frame,command,trace,held,requested,clock)
    model=memory.extension
    isnothing(model) && return
    haskey(model.motions,command) || haskey(model.disputed,command) || return
    rows=RebindEvent[r.row for r in model.examples]
    if haskey(model.disputed,command)
        conflict=(model.disputed[command],)
        isnothing(trace) || rebind_note!(trace,:extension,:counterexample,rows;support=(),conflict)
        return
    end
    # Always bind from this image. No previous pose, phase or sequence
    # position is used, including immediately after a continuity break.
    current=extension_read(model.shape,frame)
    isnothing(current) && return
    (;kind,rule,result,plain)=extension_response(model,command,current)
    if rule==:different
        key=(model.motions[command][2],kind)
        conflict=values(model.responses[key])
        isnothing(trace) || rebind_note!(trace,:extension,:counterexample,rows;support=(),conflict)
        return
    end
    if isnothing(result)
        kind==:edge || return
        # Two still possible outcomes agree only on the retained members.
        paint=extension_paint(model.shape,plain)
        filter!(kv->frame[first(kv)]==last(kv),paint)
    else
        paint=extension_paint(model.shape,result)
    end
    h=size(frame,1)
    dst=Dict{RebindPoint,UInt8}()
    for (i,v) in paint
        frame[i]==v || (dst[(div(i-1,h),rem(i-1,h))]=v)
    end
    if rule==:stationary && model.motions[command][1]!=0
        for i in model.shape.sockets[current.at[1]]
            haskey(clock,i) && continue
            extension_witness(model,i,frame[i],current) || continue
            dst[(div(i-1,h),rem(i-1,h))]=frame[i]
        end
    end
    for (x,y,a,_) in requested
        checkbounds(Bool,frame,y+1,x+1) && frame[y+1,x+1]==a || continue
        i=x*h+y+1
        haskey(clock,i) && continue
        if i in model.shape.fringe
            all(r->r.before[i]==r.after[i]==a,rows) && (dst[(x,y)]=a)
        elseif get(paint,i,nothing)==a
            extension_witness(model,i,a,current) && (dst[(x,y)]=a)
        end
    end
    isempty(dst) || rebind_commit!(taken,dst,trace,:extension,frame,rows;held)
end
