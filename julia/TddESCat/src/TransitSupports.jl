# A command can move several equally coloured supports in different
# directions. Read the same connected form at every origin and recover
# the ordering from a separating coordinate on the measured transfers.
struct TransitShape
    frame::RebindPoint
    pigments::Vector{UInt8}
    form::Vector{RebindCell}
    ground::UInt8
    axis::Int
    starts::Vector{RebindPoint}
end

include("TransitPanels.jl")

mutable struct RebindTransit
    panels::TransitPanels
    shape::TransitShape
    evidence::Vector{RebindEvent}
    accepted::Vector{RebindEvent}
    disputed::Dict{Command,RebindEvent}
    moves::Dict{Command,Dict{Int,RebindPoint}}
    entered::Dict{Vector{UInt8},RebindEvent}
    blocked::Dict{Vector{UInt8},RebindEvent}
    substrate::Dict{RebindPoint,Vector{UInt8}}
    unstable::Dict{RebindPoint,RebindEvent}
    domain::BitSet
    common::BitSet
    loss::Dict{UInt8,Int}
    resets::Dict{UInt8,RebindEvent}
    coupled::Union{Nothing,RebindEvent}
end

function transit_groups(frame,pigments)
    visited=falses(size(frame))
    stack=RebindPoint[]
    bodies=Tuple{RebindPoint,Vector{RebindCell}}[]
    for i in CartesianIndices(frame)
        visited[i] && continue
        frame[i] in pigments || continue
        visited[i]=true
        push!(stack,(i[2],i[1]))
        cells=RebindCell[]
        while !isempty(stack)
            x,y=pop!(stack)
            push!(cells,(x-1,y-1,frame[y,x]))
            for (u,v) in ((x-1,y),(x+1,y),(x,y-1),(x,y+1))
                checkbounds(Bool,frame,v,u) && !visited[v,u] && frame[v,u] in pigments || continue
                visited[v,u]=true
                push!(stack,(u,v))
            end
        end
        u,v=minimum(first,cells),minimum(c->c[2],cells)
        for k in eachindex(cells)
            x,y,c=cells[k]
            cells[k]=(x-u,y-v,c)
        end
        push!(bodies,((u,v),sort!(cells)))
    end
    bodies
end

function transit_positions(groups,form,axis)
    places=RebindPoint[p for (p,f) in groups if f==form]
    sort!(places;by=p->p[axis])
    width=1+maximum(c->c[axis],form)
    for i in 2:length(places)
        places[i][axis]-places[i-1][axis]>=width || return nothing
    end
    places
end

function transit_read(shape,frame)
    size(frame)==shape.frame || return nothing
    places=transit_positions(transit_groups(frame,shape.pigments),shape.form,shape.axis)
    isnothing(places) || length(places)!=length(shape.starts) ? nothing : places
end

function transit_texture(form,origin,frame)
    u,v=origin
    values=UInt8[]
    for (x,y,_) in form
        checkbounds(Bool,frame,v+y+1,u+x+1) || return nothing
        push!(values,frame[v+y+1,u+x+1])
    end
    values
end

# Exchange counts discard unrelated one-way changes before looking for
# a complete, unrotated transport. A stationary identical copy makes
# the initial assignment ambiguous.
function transit_discover(row)
    changes=Dict{Tuple{UInt8,UInt8},Int}()
    for i in eachindex(row.before)
        a,b=row.before[i],row.after[i]
        a==b && continue
        changes[(a,b)]=get(changes,(a,b),0)+1
    end
    candidates=Dict{UInt8,Vector{UInt8}}()
    for ((ink,base),n) in changes
        get(changes,(base,ink),0)==n || continue
        push!(get!(Vector{UInt8},candidates,base),ink)
    end
    result=nothing
    for (ground,pigments) in candidates
        n=sum(v->changes[(v,ground)],pigments)
        n>1 || continue
        sort!(pigments)
        old=transit_groups(row.before,pigments)
        erased=filter(old) do (p,form)
            u,v=p
            all(c->row.after[v+c[2]+1,u+c[1]+1]==ground,form)
        end
        isempty(erased) && continue
        form=last(first(erased))
        length(form)*length(erased)==n && all(r->last(r)==form,erased) || continue
        # An enclosed interior can discriminate members even when its
        # own colour did not change. Leave such shells to contact discovery.
        width=1+maximum(first,form)
        height=1+maximum(c->c[2],form)
        isempty(contact_holes((;form,width,height)).core) || continue
        new=transit_groups(row.after,pigments)
        for axis in (1,2)
            a=transit_positions(old,form,axis)
            b=transit_positions(new,form,axis)
            (isnothing(a) || isnothing(b)) && continue
            length(a)==length(b)==length(erased) || continue
            all(b) do p
                u,v=p
                all(c->row.before[v+c[2]+1,u+c[1]+1]==ground,form)
            end || continue
            distances=[sum(abs2,q .- p) for (p,q) in zip(a,b)]
            all(i->all(j->i==j || distances[i]<sum(abs2,b[j] .- a[i]),eachindex(b)),eachindex(a)) || continue
            isnothing(result) || return nothing
            result=TransitShape(size(row.before),pigments,form,ground,axis,a)
            break
        end
    end
    result
end

function transit_substrate!(model,row,origin,frame)
    texture=transit_texture(model.shape.form,origin,frame)
    get!(model.substrate,origin,texture)==texture || (model.unstable[origin]=row)
    model.entered[texture]=row
    u,v=origin
    for (x,y,_) in model.shape.form
        push!(model.domain,(u+x)*size(frame,1)+v+y+1)
    end
end

# A recurrent colour consumed outside the body can separate ordinary
# movement from a restart. Learn only after a public exceptional transfer
# back to the original assignment and a visible refill.
function transit_absent(model,frame)
    absent=UInt8[]
    for (v,n) in model.loss
        n>1 && v in model.common && !(v in frame) && push!(absent,v)
    end
    absent
end

function transit_watch!(model,row)
    colors=BitSet()
    depleted=BitSet()
    for i in eachindex(row.before)
        a,b=row.before[i],row.after[i]
        push!(colors,a)
        a==b && continue
        a in model.shape.pigments || b in model.shape.pigments || push!(depleted,a)
    end
    intersect!(model.common,colors)
    for v in depleted
        model.loss[v]=get(model.loss,v,0)+1
    end
end

function transit_fit!(model,row)
    command=row.command
    !isnothing(model.coupled) && return
    shape=model.shape
    before=transit_read(shape,row.before)
    isnothing(before) && return
    push!(model.evidence,row)
    haskey(model.disputed,command) && return
    after=transit_read(shape,row.after)
    # A click that exchanges the selected carrier, or a movement
    # retaining part of its old footprint, needs a different binding.
    if command[1]==6
        before==after || (model.coupled=row)
        return
    end
    if isnothing(after)
        model.disputed[command]=row
        return
    end
    for (p,q) in zip(before,after)
        p==q && continue
        if any(c->c in shape.pigments,transit_texture(shape.form,q,row.before)) ||
                any(c->c in shape.pigments,transit_texture(shape.form,p,row.after))
            model.coupled=row
            return
        end
    end
    steps=get!(Dict{Int,RebindPoint},model.moves,command)
    alarms=transit_absent(model,row.before)
    restart=length(alarms)==1 && after==shape.starts && only(alarms) in row.after
    if restart
        model.resets[only(alarms)]=row
    else
        for (i,(p,q)) in enumerate(zip(before,after))
            if p==q
                haskey(steps,i) || continue
                texture=transit_texture(shape.form,p .+ steps[i],row.before)
                isnothing(texture) && continue
                if haskey(model.entered,texture)
                    model.disputed[command]=row
                    return
                end
                model.blocked[texture]=row
            else
                delta=q .- p
                if get!(steps,i,delta)!=delta
                    model.disputed[command]=row
                    return
                end
            end
        end
        transit_watch!(model,row)
    end
    for (p,q) in zip(before,after)
        p==q && continue
        transit_substrate!(model,row,p,row.after)
        transit_substrate!(model,row,q,row.before)
    end
    push!(model.accepted,row)
    transit_panel_learn!(model,row,before,after,restart)
end

function transit_remember!(mem,row)
    if isnothing(mem.transit)
        row.command[1]==6 && return
        row.before==row.after && return
        shape=transit_discover(row)
        isnothing(shape) && return
        model=RebindTransit(TransitPanels(),shape,RebindEvent[],RebindEvent[],Dict(),Dict(),Dict(),Dict(),Dict(),Dict(),
            BitSet(),BitSet(row.before),Dict(),Dict(),nothing)
        for prior in mem.records
            transit_fit!(model,prior)
        end
        mem.transit=model
    else
        transit_fit!(mem.transit,row)
    end
end

function transit_reversible(model,steps)
    length(steps)==length(model.shape.starts) || return false
    any(model.moves) do entry
        command,inverse=entry
        !haskey(model.disputed,command) && all(get(inverse,i,nothing)==(0,0) .- steps[i] for i in keys(steps))
    end
end

function transit_gate(model,terrain)
    pass=haskey(model.entered,terrain)
    stop=haskey(model.blocked,terrain)
    pass && stop && return nothing
    pass && return true
    stop && return false
    # A shared majority attribute can distinguish a partly obscured
    # wall when no admitted patch shares that majority.
    for value in unique(terrain)
        majority(t)=2count(==(value),t)>length(t)
        majority(terrain) || continue
        any(majority,keys(model.blocked)) && !any(majority,keys(model.entered)) && return false
        if value==model.shape.ground && count(majority,keys(model.entered))>1 &&
                !any(majority,keys(model.blocked))
            return true
        end
    end
    nothing
end

function transit_forecast(model,frame,command,before)
    shape=model.shape
    steps=get(model.moves,command,nothing)
    isnothing(steps) && return nothing
    transit_reversible(model,steps) || return nothing
    alarms=transit_absent(model,frame)
    isempty(alarms) || length(alarms)==1 && haskey(model.resets,only(alarms)) || return nothing
    after=copy(before)
    attempted=Set{RebindPoint}()
    for (i,p) in pairs(before)
        q=isempty(alarms) ? p .+ steps[i] : shape.starts[i]
        q==p && continue
        terrain=transit_texture(shape.form,q,frame)
        isnothing(terrain) && return nothing
        pass=transit_gate(model,terrain)
        isnothing(pass) && return nothing
        pass && any(c->c in shape.pigments,terrain) && return nothing
        for (x,y,_) in shape.form
            push!(attempted,(q[1]+x,q[2]+y))
        end
        if pass
            after[i]=q
        elseif !isempty(alarms)
            return nothing
        end
    end
    axis=shape.axis
    width=1+maximum(c->c[axis],shape.form)
    all(i->after[i][axis]-after[i-1][axis]>=width,2:length(after)) || return nothing
    dst=Dict{RebindPoint,UInt8}()
    for (p,q) in zip(before,after)
        if p!=q
            terrain=get(model.substrate,p,nothing)
            (isnothing(terrain) || haskey(model.unstable,p)) && return nothing
            for (i,(x,y,_)) in pairs(shape.form)
                dst[(p[1]+x,p[2]+y)]=terrain[i]
            end
        end
        for (x,y,v) in shape.form
            dst[(q[1]+x,q[2]+y)]=v
        end
    end
    (;dst,attempted,after,restart=!isempty(alarms))
end

function transit_predict!(taken,mem,frame,command,trace,held,requested,clock)
    model=mem.transit
    isnothing(model) && return
    rows=model.evidence
    if !isnothing(model.coupled)
        rebind_note!(trace,:transit,:counterexample,rows;support=(),conflict=(model.coupled,))
        return
    end
    if haskey(model.disputed,command)
        rebind_note!(trace,:transit,:counterexample,rows;support=(),conflict=(model.disputed[command],))
        return
    end
    shape=model.shape
    before=transit_read(shape,frame)
    isnothing(before) && return
    forecast=transit_forecast(model,frame,command,before)
    isnothing(forecast) && return
    dst=forecast.dst
    h=size(frame,1)
    any(haskey(clock,x*h+y+1) for (x,y) in keys(dst)) && return
    # A veto of a stale transfer requires a public stationary reading
    # of the relevant member or its previously visited substrate.
    for (x,y,a,b) in requested
        point=(x,y)
        key=x*h+y+1
        haskey(dst,point) && continue
        checkbounds(Bool,frame,y+1,x+1) && frame[y+1,x+1]==a && !haskey(clock,key) || continue
        a in shape.pigments || b in shape.pigments || continue
        key in model.domain || point in forecast.attempted ||
            a==shape.ground && b in shape.pigments || continue
        any(r->r.before[y+1,x+1]==r.after[y+1,x+1]==a,model.accepted) || continue
        dst[point]=a
    end
    motion=[q .- p for (p,q) in zip(before,forecast.after)]
    panel=transit_panel_predict(model,frame,before,forecast,trace,requested,clock)
    kind=:transit
    if !isnothing(panel)
        # Entry and its dependent response share one conflict decision.
        merge!(dst,panel)
        kind=:transit_panel
    end
    rebind_commit!(taken,dst,trace,kind,frame,rows;motion,held,support=model.accepted)
end
