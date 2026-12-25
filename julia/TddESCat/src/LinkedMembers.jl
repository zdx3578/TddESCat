# Displaced supports can share a coordinate system. Use a changed support
# and a stationary one as a basis. Infer other members and the observed
# connections independently. An omitted connection is never drawn.
const RebindPoint=Tuple{Int,Int}
const RebindPose=Tuple{RebindPoint,RebindPoint,Bool}
struct RebindAnchor
    point::RebindPoint
    stamp::Vector{RebindCell}
    extent::NTuple{4,Int}
end
struct RebindEdge
    source::Int
    target::Int
    ink::UInt8
    threshold::Rational{Int}
    include_equal::Bool
end
struct RebindLinkCase
    event::String
    pose::RebindPose
    action::Command
    effect::Symbol
    outside::Vector{Int}
end
RebindLinkCase(event,pose,command,mode)=RebindLinkCase(event,pose,command,mode,Int[])
mutable struct RebindLink
    nodes::Vector{RebindAnchor}
    ratios::Vector{RebindPoint}
    edges::Vector{RebindEdge}
    ground::UInt8
    open::BitMatrix
    blocked::BitMatrix
    above::BitMatrix
    pose::Union{RebindPose,Nothing}
    held::Dict{Tuple{Symbol,Int,Int,Int,UInt8},String}
    support::Vector{RebindLinkCase}
    conflict::Vector{RebindLinkCase}
end

function rebind_anchor(body,frame)
    w,h=body.width,body.height
    u,v=(w-1)÷2,(h-1)÷2
    x,y=body.column+u,body.row+v
    stamp=RebindCell[(dx-u,dy-v,k) for (dx,dy,k) in body.form]
    # Retain embedded readings enclosed on all sides by this support.
    if w>2 && h>2
        cells=Set(body.form)
        for i in 1:w-2, j in 1:h-2
            (i,j,body.primary) in cells && continue
            all(d->(i+d[1],j+d[2],body.primary) in cells,((0,1),(1,0),(0,-1),(-1,0))) ||
                continue
            push!(stamp,(i-u,j-v,frame[body.row+j+1,body.column+i+1]))
        end
    end
    RebindAnchor((x,y),stamp,(-u,w-u-1,-v,h-v-1))
end

rebind_gap(a,b)=max(abs(b[1]-a[1]),abs(b[2]-a[2]))
rebind_between(a,b,r)=ntuple(i->a[i]+fld((b[i]-a[i])*r[1],r[2]),2)

function rebind_ratio(a,b,c,d,e)
    # Simplest fraction jointly supported across axes and public endpoints.
    n=max(rebind_gap(a,b),rebind_gap(d,b))
    n>0 || return nothing
    x=rebind_gap(a,b)==n ? a : d
    y=x==a ? c : e
    i=abs(b[1]-x[1])==n ? 1 : 2
    for q in 2:n
        p=b[i]>x[i] ? cld((y[i]-x[i])*q,n) : fld((x[i]-y[i])*q,n)
        0<p<q || continue
        r=(p,q)
        rebind_between(a,b,r)==c && rebind_between(d,b,r)==e && return r
    end
    nothing
end

# Resolve the visible output on the full fiber of contributors.
# An unknown order below a known covering member does not affect the
# colour of the result. Equal colours alone never witness an identity.
function rebind_nodes(nodes,ratios,pose,above;observe=nothing)
    a,b,swap=pose
    points=RebindPoint[rebind_between(a,b,r) for r in ratios]
    dots=Dict{RebindPoint,UInt8}()
    owner=Dict{RebindPoint,Int}()
    unknown=Set{RebindPoint}()
    layers=Dict{RebindPoint,Vector{Tuple{Int,UInt8}}}()
    for (i,(x,y)) in pairs(points)
        node=nodes[swap && i<=2 ? 3-i : i]
        for (dx,dy,v) in node.stamp
            p=(x+dx,y+dy)
            if haskey(dots,p)
                group=get!(layers,p) do
                    Tuple{Int,UInt8}[(owner[p],dots[p])]
                end
                push!(group,(i,v))
            end
            dots[p]=v
            owner[p]=i
        end
    end
    if !isnothing(observe)
        for ((x,y),group) in layers
            checkbounds(Bool,observe,y+1,x+1) || continue
            value=observe[y+1,x+1]
            visible=[i for (i,v) in group if value==v]
            length(visible)==1 || continue
            for (j,v) in group
                v!=value && (above[only(visible),j]=true)
            end
        end
    end
    for (p,group) in layers
        maxima=filter(group) do (i,_)
            !any(above[j,i] && !above[i,j] for (j,_) in group)
        end
        if isempty(maxima) || any(r->last(r)!=last(first(maxima)),maxima)
            push!(unknown,p)
        else
            dots[p]=last(first(maxima))
            owner[p]=length(maxima)==1 ? first(only(maxima)) : 0
        end
    end
    (;points,dots,owner,unknown)
end

# Along the axis of larger displacement compare the two adjacent integer
# readings at each fractional coordinate. Learn the side and the threshold
# from the colours actually present, including how exact ties were sampled.
function rebind_samples(a,b)
    x,y=a
    dx,dy=b[1]-x,b[2]-y
    vertical=abs(dy)>abs(dx)
    n=max(abs(dx),abs(dy))
    m=min(abs(dx),abs(dy))
    sample=Tuple{RebindPoint,RebindPoint,Rational{Int}}[]
    for t in 1:n-1
        z,r=divrem(t*m,n)
        p=(x+sign(dx)*(vertical ? z : t),y+sign(dy)*(vertical ? t : z))
        q=iszero(r) ? p : (p[1]+(vertical ? sign(dx) : 0),p[2]+(vertical ? 0 : sign(dy)))
        push!(sample,(p,q,r//n))
    end
    sample
end

function rebind_edge(i,j,old,new,before,after,ground)
    readings=Tuple{Int,Int,Rational{Int}}[]
    inks=Set{UInt8}()
    for (layer,frame) in ((old,before),(new,after))
        for (p,q,r) in rebind_samples(layer.points[i],layer.points[j])
            x=haskey(layer.dots,p) ? -1 : Int(frame[p[2]+1,p[1]+1])
            y=haskey(layer.dots,q) ? -1 : Int(frame[q[2]+1,q[1]+1])
            x<0 && y<0 && continue
            push!(readings,(x,y,r))
            x>=0 && x!=ground && push!(inks,UInt8(x))
            y>=0 && y!=ground && push!(inks,UInt8(y))
        end
    end
    edge=nothing
    for ink in inks
        lower,upper=0//1,1//1
        for (x,y,r) in readings
            low=x<0 || x==ink
            high=y<0 || y==ink
            low || (upper=min(upper,r))
            high || (lower=max(lower,r))
            lower<upper || break
        end
        lower<upper || continue
        # Prefer the simplest common cut within all observed inequalities.
        for d in 2:max(denominator(lower),denominator(upper),2)
            num=max(1,cld(numerator(lower)*d,denominator(lower)))
            cut=num//d
            cut<=upper && num<d || continue
            any(t->(t[3]>cut || t[3]==cut==upper ? t[2] : t[1])==ink,readings) || continue
            isnothing(edge) || return nothing
            edge=RebindEdge(i,j,ink,cut,cut==upper)
            break
        end
    end
    edge
end

function rebind_draw(link,pose;above=link.above,observe=nothing)
    layer=rebind_nodes(link.nodes,link.ratios,pose,above;observe)
    for edge in link.edges
        a,b=layer.points[edge.source],layer.points[edge.target]
        for (lo,hi,r) in rebind_samples(a,b)
            p=r>edge.threshold || r==edge.threshold && edge.include_equal ? hi : lo
            get!(layer.dots,p,edge.ink)
        end
    end
    filter!(layer.dots) do entry
        x,y=first(entry)
        checkbounds(Bool,link.open,y+1,x+1) && link.open[y+1,x+1]
    end
    layer
end

rebind_shown(frame,layer)=all(p->p in layer.unknown || frame[p[2]+1,p[1]+1]==layer.dots[p],keys(layer.dots))

function rebind_explains(link,old,new,after)
    rebind_shown(after,new) &&
        all(p->haskey(new.dots,p) || after[p[2]+1,p[1]+1]==link.ground,keys(old.dots))
end

function rebind_retained(layer,p,mode)
    i=get(layer.owner,p,0)
    i==0 && return nothing
    x,y=layer.points[i]
    (mode,i,p[1]-x,p[2]-y,layer.dots[p])
end

function rebind_remember!(link,event,pose,command,old,new,result,mode,before,after)
    for (p,v) in old.dots
        get(new.dots,p,nothing)==v || continue
        (p in old.unknown || p in new.unknown) && continue
        key=rebind_retained(old,p,mode)
        isnothing(key) && continue
        rebind_retained(new,p,mode)==key && (link.held[key]=event)
    end
    # Keep the complement as a separate question. A later counterexample
    # can invalidate exterior stability without revoking the moving members.
    outside=Int[]
    h=size(before,1)
    for i in eachindex(before)
        before[i]==after[i] && continue
        p=((i-1)÷h,(i-1)%h)
        haskey(old.dots,p) || haskey(new.dots,p) || push!(outside,i)
    end
    push!(link.support,RebindLinkCase(event,pose,command,mode,outside))
    link.pose=result
end

function rebind_fit_link(nodes,ratios,prior,before,after,command,event)
    actor,partner=nodes
    origin=(actor.point,partner.point,false)
    result=((command[2],command[3]),partner.point,false)
    n=length(nodes)
    above=falses(n,n)
    old=rebind_nodes(nodes,ratios,origin,above;observe=before)
    new=rebind_nodes(nodes,ratios,result,above;observe=after)
    vacated=zeros(Int,256)
    for p in keys(old.dots)
        haskey(new.dots,p) || (vacated[after[p[2]+1,p[1]+1]+1]+=1)
    end
    any(!iszero,vacated) && count(==(maximum(vacated)),vacated)==1 || return nothing
    k=UInt8(argmax(vacated)-1)
    edges=RebindEdge[]
    for i in 1:n-1, j in i+1:n
        edge=rebind_edge(i,j,old,new,before,after,k)
        isnothing(edge) || push!(edges,edge)
    end
    # Keep the shortest observed connections that join this component.
    sort!(edges;by=e->rebind_gap(old.points[e.source],old.points[e.target]))
    groups=collect(1:n)
    filter!(edges) do e
        x,y=groups[e.source],groups[e.target]
        x==y && return false
        replace!(groups,y=>x)
        true
    end
    allequal(groups) || return nothing
    link=RebindLink(nodes,ratios,edges,k,trues(size(before)),falses(size(before)),
        above,nothing,Dict(),RebindLinkCase[],RebindLinkCase[])
    old=rebind_draw(link,origin)
    rebind_shown(before,old) || return nothing
    palette=Set(values(old.dots))
    link.open.=before.==k
    for (x,y) in keys(old.dots)
        link.open[y+1,x+1]=true
    end
    link.blocked.=map(t->t!=k && t ∉ palette,before)
    # Unrelated, initially uniform border readings can change independently.
    for grid in (false,true)
        ref,visible,mask=grid ? (transpose(prior),transpose(after),transpose(link.open)) :
            (prior,after,link.open)
        for j in (1,size(ref,2))
            hue=ref[1,j]
            hue!=k && all(==(hue),view(ref,:,j)) &&
                any(!=(hue),view(visible,:,j)) && fill!(view(mask,:,j),false)
        end
    end
    new=rebind_draw(link,result)
    rebind_explains(link,old,new,after) || return nothing
    any(p->get(new.owner,p,0)==1 && before[p[2]+1,p[1]+1]!=new.dots[p],keys(new.dots)) || return nothing
    rebind_remember!(link,event,origin,command,old,new,result,:move,before,after)
    link
end

function rebind_discover_link(memory,roles,targets,before,after,command,event)
    changed=RebindAnchor[]
    stable=Dict{NTuple{4,Int},Vector{RebindAnchor}}()
    for (body,_) in roles
        (body.mixed || length(body.form)==1) && continue
        anchor=rebind_anchor(body,before)
        if any(p->after[anchor.point[2]+p[2]+1,anchor.point[1]+p[1]+1]!=p[3],anchor.stamp)
            push!(changed,anchor)
        else
            push!(get!(Vector{RebindAnchor},stable,anchor.extent),anchor)
        end
    end
    isempty(changed) && return nothing
    isempty(stable) && return nothing
    arrivals=Dict{Vector{RebindCell},Vector{RebindPoint}}()
    for body in targets
        (body.mixed || length(body.form)==1) && continue
        anchor=rebind_anchor(body,after)
        push!(get!(Vector{RebindPoint},arrivals,anchor.stamp),anchor.point)
    end
    destination=(command[2],command[3])
    prior=isempty(memory.records) ? before : first(memory.records).before
    size(prior)==size(before) || (prior=before)
    answer=nothing
    for a in changed
        a.point==destination && continue
        haskey(stable,a.extent) || continue
        any(a.stamp) do (dx,dy,v)
            x,y=destination[1]+dx,destination[2]+dy
            checkbounds(Bool,after,y+1,x+1) && after[y+1,x+1]==v && before[y+1,x+1]!=v
        end || continue
        for b in stable[a.extent]
            a.stamp!=b.stamp && length(a.stamp)==length(b.stamp) || continue
            all(i->a.stamp[i][1:2]==b.stamp[i][1:2],eachindex(a.stamp)) || continue
            nodes=RebindAnchor[a,b]
            ratios=RebindPoint[(0,1),(1,1)]
            for c in changed
                c===a && continue
                candidates=get(arrivals,c.stamp,nothing)
                isnothing(candidates) && continue
                length(candidates)==1 || continue
                d=only(candidates)
                c.point==d && continue
                r=rebind_ratio(a.point,b.point,c.point,destination,d)
                isnothing(r) && continue
                push!(nodes,c)
                push!(ratios,r)
            end
            link=rebind_fit_link(nodes,ratios,prior,before,after,command,event)
            isnothing(link) && continue
            isnothing(answer) || return nothing
            answer=link
        end
    end
    answer
end

function rebind_link_context(link,frame,adjacent,roles)
    size(frame)==size(link.open) || return nothing
    if adjacent && !isnothing(link.pose)
        pose=link.pose
        old=rebind_draw(link,pose)
        rebind_shown(frame,old) || return nothing
        return (;pose,old)
    end
    # A broken timeline cannot carry an identity assignment. Reattach only
    # if the public supports and their predicted internal relations agree.
    actor,partner=link.nodes
    matches=RebindPoint[]
    others=RebindPoint[]
    for (body,_) in roles
        (body.mixed || length(body.form)==1) && continue
        node=rebind_anchor(body,frame)
        node.stamp==actor.stamp && push!(matches,node.point)
        node.stamp==partner.stamp && push!(others,node.point)
    end
    length(matches)==length(others)==1 || return nothing
    pose=(only(matches),only(others),false)
    old=rebind_draw(link,pose)
    rebind_shown(frame,old) || return nothing
    (;pose,old)
end

function rebind_click_pose(link,pose,command)
    a,b,swap=pose
    xy=(command[2],command[3])
    l,r,t,d=link.nodes[1].extent
    for (p,second) in ((a,false),(b,true))
        if l<=xy[1]-p[1]<=r && t<=xy[2]-p[2]<=d
            return (a,b,second),swap==second ? :hold : :switch
        end
    end
    for (dx,dy,_) in link.nodes[1].stamp
        x,y=xy[1]+dx,xy[2]+dy
        checkbounds(Bool,link.blocked,y+1,x+1) && link.blocked[y+1,x+1] && return pose,:blocked
    end
    (swap ? (a,xy,true) : (xy,b,false)),:move
end

function rebind_track_link!(mem,roles,targets,before,after,command,event,adjacent)
    link=mem.link
    if isnothing(link)
        before==after && return
        mem.link=rebind_discover_link(mem,roles,targets,before,after,command,event)
        return
    end
    ctx=rebind_link_context(link,before,adjacent,roles)
    link.pose=nothing
    isnothing(ctx) && return
    (;pose,old)=ctx
    predicted,mode=rebind_click_pose(link,pose,command)
    a,b,swap=pose
    xy=(command[2],command[3])
    moved=swap ? (a,xy,true) : (xy,b,false)
    for (result,effect) in ((predicted,mode),(pose,:hold),((a,b,!swap),:switch),(moved,:move))
        above=copy(link.above)
        new=rebind_draw(link,result;above,observe=after)
        if rebind_explains(link,old,new,after)
            link.above=above
            rebind_remember!(link,event,pose,command,old,new,result,effect,before,after)
            result==predicted || push!(link.conflict,RebindLinkCase(event,pose,command,mode))
            return
        end
    end
    push!(link.conflict,RebindLinkCase(event,pose,command,mode))
end

function rebind_link!(taken,mem,frame,command,trace,adjacent,roles,held)
    link=mem.link
    isnothing(link) && return
    ctx=rebind_link_context(link,frame,adjacent,roles)
    isnothing(ctx) && return
    (;pose,old)=ctx
    support,conflict=link.support,link.conflict
    result,mode=rebind_click_pose(link,pose,command)
    if any(t->t.pose==pose && t.action==command,conflict)
        isnothing(trace) || rebind_note!(trace,:linked,:counterexample,mem.records;support,conflict)
        return
    end
    if !any(t->t.effect==mode,support)
        isnothing(trace) || rebind_note!(trace,:linked,:unsupported,mem.records;support,conflict)
        return
    end
    new=rebind_draw(link,result)
    for (x,y) in keys(new.dots)
        if !haskey(old.dots,(x,y)) && frame[y+1,x+1]!=link.ground
            isnothing(trace) || rebind_note!(trace,:linked,:blocked,mem.records;support,conflict)
            return
        end
    end
    dst=copy(new.dots)
    for p in keys(old.dots)
        get!(dst,p,link.ground)
    end
    filter!(dst) do pair
        p,v=pair
        (p in old.unknown || p in new.unknown) && return false
        frame[p[2]+1,p[1]+1]!=v && return true
        key=rebind_retained(old,p,mode)
        !isnothing(key) && haskey(link.held,key) && rebind_retained(new,p,mode)==key
    end
    isempty(dst) || rebind_commit!(taken,dst,trace,:linked,frame,mem.records;support,conflict,held)
end

function link_exterior(memory,frame,command,values,bindings)
    link=memory.link
    isnothing(link) && return nothing
    any(b->b.kind==:linked && b.status==:issued,bindings) || return nothing
    adjacent=frame==memory.observed
    roles=adjacent ? memory.roles : rebind_roles(rebind_bodies(frame))
    ctx=rebind_link_context(link,frame,adjacent,roles)
    isnothing(ctx) && return nothing
    _,mode=rebind_click_pose(link,ctx.pose,command)
    any(c->c.effect==mode,link.conflict) && return nothing
    cases=[c for c in link.support if c.effect==mode]
    length(cases)>=2 || return nothing
    all(c->all(i->get(values,i,-1)>=0,c.outside),cases) || return nothing
    (;mode,sources=[c.event for c in cases])
end
