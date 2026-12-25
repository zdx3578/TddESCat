# Learn one-dimensional motion from a recurring multicolour displacement.
# Retain the whole measured footprint, the approach to each position and
# only the exposed parts of the background. Unknown cells stay unknown.
struct RouteFootprint
    axial::Int
    fixed::Int
    width::Int
    height::Int
    stride::Int
    pigments::BitSet
    core::Vector{RebindCell}
    center::UnitRange{Int}
end

struct RouteVisit
    row::RebindEvent
    start::Int
    stop::Int
end

mutable struct RebindRoute
    shape::RouteFootprint
    visits::Vector{RouteVisit}
    ground::Matrix{Int}
    surfaces::Dict{Int,Matrix{UInt8}}
    moves::Dict{Int,Int}
    guide::Vector{Tuple{Int,Int}}
    opposed::Union{Nothing,RebindEvent}
end

route_pos(shape,x,y)=shape.axial==1 ? (x,shape.fixed+y) : (shape.fixed+y,x)
route_axes(axis,p)=axis==1 ? p : reverse(p)
route_read(frame,p)=frame[p[2]+1,p[1]+1]

function route_discover(row)
    first(row.command)==6 && return nothing
    groups=alignment_parts(row)
    length(groups)==1 || return nothing
    members=only(groups)
    colors=BitSet(route_read(row.before,p) for p in members)
    length(colors)>1 || return nothing
    offsets=Dict{RebindPoint,BitSet}()
    for value in colors
        old=RebindPoint[]
        new=RebindPoint[]
        for k in CartesianIndices(row.before)
            row.before[k]==value && push!(old,(k[2]-1,k[1]-1))
            row.after[k]==value && push!(new,(k[2]-1,k[1]-1))
        end
        length(old)>1 && length(old)==length(new) || continue
        delta=widget_shift(old,new)
        isnothing(delta) && continue
        count(iszero,delta)==1 || continue
        push!(get!(BitSet,offsets,delta),value)
    end
    filter!(p->length(last(p))>1,offsets)
    length(offsets)==1 || return nothing
    offset,pigments=only(offsets)
    axis=offset[1]==0 ? 2 : 1
    delta=offset[axis]
    low,high=extrema(p->p[axis],members)
    top,bottom=extrema(p->p[3-axis],members)
    width=high-low+1-abs(delta)
    height=bottom-top+1
    width>1 && height>1 || return nothing
    start=low-min(delta,0)
    core=RebindCell[]
    for k in CartesianIndices(row.before)
        c=row.before[k]
        c in pigments || continue
        u,v=route_axes(axis,(k[2]-1,k[1]-1))
        0<=u-start<width && 0<=v-top<height || return nothing
        push!(core,(u-start,v-top,c))
    end
    a,b=extrema(first,core)
    center=fld(a+b,2):cld(a+b,2)
    footprint=RouteFootprint(axis,top,width,height,abs(delta),pigments,core,center)
    ground=fill(-1,size(row.before,3-axis),height)
    RebindRoute(footprint,RouteVisit[],ground,Dict(),Dict(),Tuple{Int,Int}[],nothing)
end

function route_position(model,frame)
    shape=model.shape
    size(frame,3-shape.axial)==size(model.ground,1) &&
        size(frame,shape.axial)>=shape.fixed+shape.height || return nothing
    start=nothing
    n=0
    for k in CartesianIndices(frame)
        c=frame[k]
        c in shape.pigments || continue
        n+=1
        n<=length(shape.core) || return nothing
        x,y=route_axes(shape.axial,(k[2]-1,k[1]-1))
        a,b,v=shape.core[n]
        isnothing(start) && (start=x-a)
        x==start+a && y==shape.fixed+b && v==c || return nothing
    end
    n==length(shape.core) && 0<=start && start+shape.width<=size(model.ground,1) ? start : nothing
end

function route_background!(model,start,frame)
    shape=model.shape
    layer=get(model.surfaces,start,nothing)
    observed=!isnothing(layer)
    observed || (layer=Matrix{UInt8}(undef,shape.width,shape.height))
    for i in CartesianIndices(model.ground)
        x,y=i[1]-1,i[2]-1
        value=route_read(frame,route_pos(shape,x,y))
        if start<=x<start+shape.width
            u=x-start+1
            observed && layer[u,y+1]!=value && return false
            layer[u,y+1]=value
        else
            prior=model.ground[i]
            model.ground[i]=prior==-1 || prior==value ? Int(value) : -2
        end
    end
    observed || (model.surfaces[start]=layer)
    true
end

# An observed return must exactly undo a displacement on the affected
# region. Discover an internal guiding strip only if the support of this
# path is distinct from its predominant exposed surroundings.
function route_guide!(model,visit)
    a,b=visit.start,visit.stop
    a==b && return
    shape=model.shape
    span=min(a,b):max(a,b)+shape.width-1
    reversed=any(model.visits) do prior
        prior.start==b && prior.stop==a || return false
        for x in span, y in 0:shape.height-1
            p=route_pos(shape,x,y)
            route_read(prior.row.before,p)==route_read(visit.row.after,p) &&
                route_read(prior.row.after,p)==route_read(visit.row.before,p) || return false
        end
        true
    end
    reversed || return
    lines=Tuple{Int,Int}[]
    histogram=Dict{Int,Int}()
    for y in 0:shape.height-1
        hue=model.ground[a+first(shape.center)+1,y+1]
        hue>=0 || continue
        all(model.ground[t+x+1,y+1]==hue for x in shape.center for t in (a,b)) || continue
        push!(lines,(y,hue))
        histogram[hue]=get(histogram,hue,0)+1
    end
    length(histogram)>1 || return
    n=maximum(values(histogram))
    count(==(n),values(histogram))==1 || return
    floor=argmax(histogram)
    support=filter(p->last(p)!=floor,lines)
    all(p->0<first(p)<shape.height-1,support) || return
    model.guide=support
end

function route_allows(model,start)
    shape=model.shape
    0<=start && start+shape.width<=size(model.ground,1) || return false
    for c in shape.center, (y,v) in model.guide
        value=model.ground[start+c+1,y+1]
        value>=0 || return nothing
        value==v || return false
    end
    true
end

function route_check(model)
    for r in model.visits
        step=get(model.moves,first(r.row.command),0)
        step==0 && continue
        can=route_allows(model,r.start+step)
        isnothing(can) && continue
        (can ? step : 0)==r.stop-r.start || return r.row
    end
    nothing
end

function route_observe!(model,row)
    isnothing(model.opposed) || return
    start=route_position(model,row.before)
    stop=route_position(model,row.after)
    function reject()
        model.opposed=row
        nothing
    end
    (isnothing(start) || isnothing(stop)) && return reject()
    shape=model.shape
    family=first(row.command)
    delta=stop-start
    if delta!=0
        family!=6 && abs(delta)==shape.stride || return reject()
        get!(model.moves,family,delta)==delta || return reject()
    end
    route_background!(model,start,row.before) && route_background!(model,stop,row.after) ||
        return reject()
    visit=RouteVisit(row,start,stop)
    isempty(model.guide) && route_guide!(model,visit)
    push!(model.visits,visit)
    isempty(model.guide) || (model.opposed=route_check(model))
    nothing
end

function route_remember!(mem,row)
    if !isnothing(mem.route)
        route_observe!(mem.route,row)
        return
    end
    model=route_discover(row)
    isnothing(model) && return
    for prior in mem.records
        route_observe!(model,prior)
        isnothing(model.opposed) || return
    end
    mem.route=model
    nothing
end

# Infer a foreground value only from places at which the stationary
# background was exposed on another visit. A same-colour background can
# hide a member. Fill such a gap only between two agreeing visible ends.
function route_bridge(visible,u,v)
    alternatives=BitSet()
    function endpoint(dx,dy)
        x,y=u+dx,v+dy
        while checkbounds(Bool,visible,x,y)
            visible[x,y]>=0 && return visible[x,y]
            x+=dx
            y+=dy
        end
        -1
    end
    for (dx,dy) in ((0,1),(1,0))
        a,b=endpoint(dx,dy),endpoint(-dx,-dy)
        a>=0 && a==b && push!(alternatives,a)
    end
    length(alternatives)==1 ? only(alternatives) : -1
end

function route_layer(model,goal)
    known=get(model.surfaces,goal,nothing)
    isnothing(known) || return known
    shape=model.shape
    visible=fill(-1,shape.width,shape.height)
    masks=Set{Tuple{Int,Int}}()
    paints=Set{Tuple{Int,Int}}()
    for i in CartesianIndices(visible)
        x,y=Tuple(i)
        hidden=BitSet()
        for (start,surface) in model.surfaces
            prior=model.ground[start+x,y]
            prior>=0 || continue
            v=Int(surface[i])
            if v==prior
                push!(hidden,prior)
            else
                visible[i] in (-1,v) || return nothing
                visible[i]=v
                push!(paints,(v,prior))
            end
        end
        if visible[i]>=0
            for prior in hidden
                push!(masks,(visible[i],prior))
            end
        end
    end
    # Opposite precedence evidence cannot justify a global priority rule.
    setdiff!(masks,paints)
    result=Matrix{UInt8}(undef,size(visible))
    for i in CartesianIndices(visible)
        x,y=Tuple(i)
        prior=model.ground[goal+x,y]
        prior>=0 || return nothing
        value=-1
        for (start,surface) in model.surfaces
            model.ground[start+x,y]==prior || continue
            value in (-1,surface[i]) || return nothing
            value=surface[i]
        end
        if value<0
            v=visible[i]
            v<0 && (v=route_bridge(visible,x,y))
            value=v<0 || (v,prior) in masks ? prior : v
        end
        result[i]=value
    end
    result
end

function route_stable(model,x,y,start,value)
    for visit in model.visits
        for u in (x,x-start+visit.start)
            0<=u<size(model.ground,1) || continue
            p=route_pos(model.shape,u,y)
            row=visit.row
            route_read(row.before,p)==value==route_read(row.after,p) && return true
        end
    end
    false
end

function route_hold(model,x,y,start,value)
    route_stable(model,x,y,start,value) && return true
    surface=model.surfaces[start]
    k=x-start+1
    1<=k<=size(surface,1) || return false
    for (a,b) in ((k-1,y+1),(k+1,y+1),(k,y),(k,y+2))
        checkbounds(Bool,surface,a,b) && surface[a,b]==value || continue
        route_stable(model,start+a-1,b-1,start,value) && return true
    end
    false
end

# Two overlapping poses can conceal a gap on every observed visit. In
# this case carry an exposed line across the gap only when both ends
# agree. Contradicted readings (-2) never serve as an interpolation.
function route_under(model,x,y)
    i,j=x+1,y+1
    v=model.ground[i,j]
    v!=-1 && return v
    a,b=i-1,i+1
    while a>0 && model.ground[a,j]==-1
        a-=1
    end
    while b<=size(model.ground,1) && model.ground[b,j]==-1
        b+=1
    end
    a>0 && b<=size(model.ground,1) || return -1
    model.ground[a,j]==model.ground[b,j] ? model.ground[a,j] : -1
end

function route_predict!(taken,mem,frame,command,trace,held,requested,clock)
    model=mem.route
    (isnothing(model) || isempty(model.guide)) && return
    if !isnothing(model.opposed)
        rebind_note!(trace,:route,:counterexample,mem.records;
            support=(first(model.visits).row,),conflict=(model.opposed,))
        return
    end
    shape=model.shape
    start=last(model.visits).stop
    family=first(command)
    delta=get(model.moves,family,0)
    if delta==0
        isempty(requested) && return
        count(v->first(v.row.command)==family,model.visits)>1 || return
    else
        possible=route_allows(model,start+delta)
        isnothing(possible) && return
        possible || (delta=0)
    end
    goal=start+delta
    surface=route_layer(model,goal)
    isnothing(surface) && return
    proposal=Dict{RebindPoint,UInt8}()
    targets=Set{RebindPoint}(r[1:2] for r in requested)
    for x in max(0,start-shape.stride):min(size(model.ground,1)-1,start+shape.stride+shape.width-1)
        for y in 0:shape.height-1
            p=route_pos(shape,x,y)
            prior=route_read(frame,p)
            value=if goal<=x<goal+shape.width
                Int(surface[x-goal+1,y+1])
            elseif start<=x<start+shape.width
                route_under(model,x,y)
            else
                Int(prior)
            end
            value>=0 || return
            if value==prior
                p in targets && route_hold(model,x,y,start,prior) || continue
            end
            haskey(clock,p[1]*size(frame,1)+p[2]+1) && return
            proposal[p]=value
        end
    end
    isempty(proposal) && return
    support=isnothing(trace) ? () : [r.row for r in model.visits]
    rebind_commit!(taken,proposal,trace,:route,frame,mem.records;held,support)
end
