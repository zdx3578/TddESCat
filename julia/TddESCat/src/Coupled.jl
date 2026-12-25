# A joint transition may be the only way to see how two different
# moving supports pass behind or in front of each other. Form the
# shared binding first, then maintain one appearance per triple.
mutable struct CoupledPair
    parts::Vector{RebindBody}
    scene::Matrix{UInt8}
    origin::Vector{RebindPoint}
    heading::Vector{Tuple{Int,Int,Bool}}
    shifts::Dict{Command,Vector{RebindPoint}}
    overlap::Dict{NTuple{3,Int},Int}
    local_overlap::Dict{NTuple{4,Int},Int}
    events::Vector{String}
    rejected::Set{Command}
    blocked::Dict{Command,String}
    supporting::Dict{Command,String}
end

function coupled_seed(row,clock)
    f,g=row.original,row.result
    first(row.command) in 1:5 || return nothing
    # A seed needs two different transported colours. Reject single-colour
    # additions, erasures and area changes before extracting supports.
    balance=zeros(Int,256)
    n=0
    for i in eachindex(f)
        (f[i]==g[i] || i in clock) && continue
        n+=1
        balance[Int(f[i])+1]+=1
        balance[Int(g[i])+1]-=1
    end
    n>2 && all(iszero,balance) || return nothing
    transported=BitSet()
    for i in eachindex(f)
        (f[i]==g[i] || i in clock) && continue
        push!(transported,Int(f[i]))
    end
    length(transported)>=3 || return nothing
    old=rebind_bodies(f)
    changed=filter(t->length(t.form)>1 && any(z->begin
        i,j=t.column+z[1]+1,t.row+z[2]+1
        g[j,i]!=z[3] && !((i-1)*size(f,1)+j in clock)
    end,t.form),old)
    length(changed)>=2 || return nothing
    sort!(changed;by=t->-length(t.form))
    next=rebind_bodies(g)
    parts=RebindBody[]
    covered=BitSet()
    poses=RebindPoint[]
    shifts=RebindPoint[]
    h=size(f,1)
    for t in changed
        a,b=t.column,t.row
        sites=BitSet((a+x)*h+(b+y+1) for (x,y,v) in t.form)
        !isdisjoint(covered,sites) && continue
        targets=filter(n->n.form==t.form,next)
        length(targets)==1 || continue
        u=only(targets)
        delta=(u.column-a,u.row-b)
        (delta[1]==0)!=(delta[2]==0) || continue
        push!(parts,t)
        push!(poses,(a,b))
        push!(shifts,delta)
        union!(covered,sites)
    end
    length(parts)==2 && parts[1].primary!=parts[2].primary || return nothing
    sort(abs.(collect(shifts[1])))==sort(abs.(collect(shifts[2]))) || return nothing
    counts=zeros(Int,256)
    for v in f;counts[Int(v)+1]+=1;end
    bg=UInt8(argmax(counts)-1)
    scene=copy(f)
    for i in covered
        scene[i]=bg
    end
    check=copy(scene)
    for (role,t) in pairs(parts)
        dx,dy=shifts[role]
        for (x,y,v) in t.form
            check[t.row+dy+y+1,t.column+dx+x+1]=v
        end
    end
    all(i->i in clock || check[i]==g[i],eachindex(g)) || return nothing
    heading=[m for m in POSE_MAPS if orient_point(shifts[1]...,m)==shifts[2]]
    isempty(heading) && return nothing
    CoupledPair(parts,scene,poses,heading,Dict(row.command=>shifts),Dict(),Dict(),[row.event],Set(),Dict(),Dict(row.command=>row.event))
end

function coupled_find(t,f)
    h,w=size(f)
    color=t.primary
    points=[z for z in t.form if z[3]==color]
    left,top,_=first(points)
    match=nothing
    for i in eachindex(f)
        f[i]==color || continue
        x,y=divrem(i-1,h)
        x-=left;y-=top
        (0<=x<=w-t.width && 0<=y<=h-t.height) || continue
        all(z->f[y+1+z[2],x+1+z[1]]==color,points) || continue
        isnothing(match) || return nothing
        match=(x,y)
    end
    match
end

function coupled_places(pair,f)
    p,q=map(t->coupled_find(t,f),pair.parts)
    if !isnothing(p) && !isnothing(q)
        return [p,q]
    end
    length(pair.heading)==1 || return nothing
    a,b=pair.origin
    s,t,swap=only(pair.heading)
    if !isnothing(p)
        q=b.+orient_point((p.-a)...,(s,t,swap))
    elseif !isnothing(q)
        m=swap ? (t,s,swap) : (s,t,swap)
        p=a.+orient_point((q.-b)...,m)
    else
        return nothing
    end
    [p,q]
end

function coupled_render(pair,places;sample=nothing)
    image=copy(pair.scene)
    h,w=size(image)
    layers=Dict{Int,NTuple{2,Int}}()
    for (idx,(t,(x,y))) in enumerate(zip(pair.parts,places))
        (0<=x<=w-t.width && 0<=y<=h-t.height) || return nothing
        for (dx,dy,v) in t.form
            index=(x+dx)*h+y+dy+1
            layers[index]=Base.setindex(get(layers,index,(-1,-1)),Int(v),idx)
        end
    end
    for (index,(u,v)) in layers
        bg=Int(image[index])
        key=(bg,u,v)
        if isnothing(sample)
            answer=get(pair.overlap,key,v>=0 ? v : u)
            if answer<0
                answer=get(pair.local_overlap,(index,key...),v>=0 ? v : u)
            end
            image[index]=answer<0 ? bg : answer
        else
            p=Int(sample[index])
            p in key || continue
            existing=get(pair.overlap,key,p)
            pair.overlap[key]=existing==p ? p : -1
            localkey=(index,key...)
            pair.local_overlap[localkey]=get(pair.local_overlap,localkey,p)==p ? p : -1
        end
    end
    image
end

function coupled_observe!(pair,r)
    a=coupled_places(pair,r.original)
    b=coupled_places(pair,r.result)
    if isnothing(a) || isnothing(b)
        return
    end
    if a!=b
        step=[b[k].-a[k] for k in eachindex(a)]
        if !haskey(pair.shifts,r.command)
            pair.shifts[r.command]=step
            pair.supporting[r.command]=r.event
        elseif pair.shifts[r.command]!=step
            push!(pair.rejected,r.command)
        end
        p=filter(m->orient_point(step[1]...,m)==step[2],pair.heading)
        if isempty(p)
            push!(pair.rejected,r.command)
        else
            pair.heading=p
        end
        push!(pair.events,r.event)
    elseif r.original==r.result
        pair.blocked[r.command]=r.event
    end
    coupled_render(pair,a;sample=r.original)
    coupled_render(pair,b;sample=r.result)
end
mutable struct CoupledBank
    mask::BitSet
    through::Int
    pair::Union{Nothing,CoupledPair}
end
CoupledBank()=CoupledBank(BitSet(),0,nothing)

function coupled_effect(state,hist,frame,c,values,base;equalize=local_equalizer)
    first(c) in 1:5 && !isempty(values) || return base,nothing
    mask=BitSet(i for (i,v) in values if v>=0)
    isempty(mask) && return base,nothing
    if mask!=state.mask || state.through>length(hist)
        state.mask=mask
        state.through=0
        state.pair=nothing
    end
    for k in state.through+1:length(hist)
        r=hist[k]
        if isnothing(state.pair)
            state.pair=coupled_seed(r,mask)
        else
            coupled_observe!(state.pair,r)
        end
    end
    state.through=length(hist)
    pair=state.pair
    isnothing(pair) && return base,nothing
    haskey(pair.shifts,c) && c ∉ pair.rejected || return base,nothing
    length(pair.heading)==1 || return base,nothing
    a=coupled_places(pair,frame)
    isnothing(a) && return base,nothing
    predicted=coupled_render(pair,a)
    isnothing(predicted) && return base,nothing
    # Confirm the common frame of reference even if only one support
    # was visible. Do not use a stale scene to erase unrelated changes.
    direction=only(pair.heading)
    orient_point((a[1].-pair.origin[1])...,direction)==a[2].-pair.origin[2] || return base,nothing
    touched=BitSet((x+dx)*size(frame,1)+y+dy+1 for (t,(x,y)) in zip(pair.parts,a) for (dx,dy,v) in t.form)
    shared=equalize(Tuple{Int,Int}[(frame[i],predicted[i]) for i in touched])
    length(shared)==length(touched) || error("incomplete coupled equalizer")
    all(shared) || return base,nothing
    shift=pair.shifts[c]
    b=[p.+d for (p,d) in zip(a,shift)]
    inside=all(z->begin
        t,(x,y)=z
        0<=x<=size(frame,2)-t.width && 0<=y<=size(frame,1)-t.height &&
            !any(((x+u)*size(frame,1)+y+v+1 in mask) for (u,v,_) in t.form)
    end,zip(pair.parts,b))
    pause=inside ? nothing : get(pair.blocked,c,nothing)
    # Freeze only the union needed to replay a displacement. Exposed
    # substrate and both paint layers may occupy the same coordinate.
    h=size(frame,1)
    if inside
        for (t,(x,y)) in zip(pair.parts,b), (dx,dy,v) in t.form
            push!(touched,(x+dx)*h+y+dy+1)
        end
    end
    g=inside ? coupled_render(pair,b) : nothing
    inside && isnothing(g) && return base,nothing
    layers=[(div(i-1,h),rem(i-1,h),pair.scene[i],inside ? g[i] : frame[i]) for i in touched]
    proof=(;layers,source=pair.supporting[c],support=copy(pair.events),origins=pair.origin,
            before=a,positions=b,direction,shift,pause,
            mode=inside ? :step : :held,forms=[t.form for t in pair.parts])
    inside || return Edit[],proof
    concrete=Edit[(div(i-1,h),rem(i-1,h),frame[i],g[i]) for i in touched if frame[i]!=g[i]]
    concrete,proof
end
