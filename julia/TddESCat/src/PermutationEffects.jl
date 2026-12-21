# A site can participate in several permutations. Fit the support of one
# command, including sites whose colour did not change, from aligned evidence.
function slot_contour(points,moved)
    length(moved)>=2 || return Pixel[]
    x0,x1=extrema(first,moved)
    y0,y1=extrema(last,moved)
    if x0==x1 || y0==y1
        axis=x0==x1 ? 2 : 1
        line=sort!(Pixel[p for p in points if p[3-axis]==first(moved)[3-axis]])
        length(line)>=3 || return Pixel[]
        gaps=diff([p[axis] for p in line])
        # No invisible wrap boundary may be inserted through a constant run.
        all(==(first(gaps)),gaps) || return Pixel[]
        return line
    end
    # Intersect the changes with the boundary of their rectangle. Other
    # lines may extend through its corners or its interior.
    all(p->p[1] in (x0,x1) || p[2] in (y0,y1),moved) || return Pixel[]
    ring=sort!(Pixel[p for p in points if p[2]==y0 && x0<=p[1]<x1])
    append!(ring,sort!(Pixel[p for p in points if p[1]==x1 && y0<=p[2]<y1]))
    append!(ring,sort!(Pixel[p for p in points if p[2]==y1 && x0<p[1]<=x1];rev=true))
    append!(ring,sort!(Pixel[p for p in points if p[1]==x0 && y0<p[2]<=y1];rev=true))
    all(p->p in points,((x0,y0),(x1,y0),(x1,y1),(x0,y1))) || return Pixel[]
    pitch=Dict{Int,Int}()
    for i in eachindex(ring)
        u,v=ring[i],ring[mod1(i+1,length(ring))]
        axis=u[1]==v[1] ? 2 : 1
        step=abs(u[axis]-v[axis])
        get!(pitch,axis,step)==step || return Pixel[]
    end
    return ring
end

# A clipped corner can still be inferred when an intervening pair
# exchanged identical values. Intersect the four pairs of supporting
# lines, then recover the equally spaced boundary from ALL stable sites.
# A changed interior site or a skipped lattice step invalidates the fit.
function lattice_contour(points,moved)
    length(moved)>=3 || return Pixel[]
    xs=extrema(first,moved)
    ys=extrema(last,moved)
    xs[1]<xs[2] && ys[1]<ys[2] || return Pixel[]
    normals=((0,-1),(1,-1),(1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1))
    dot2(d,p)=d[1]*p[1]+d[2]*p[2]
    bounds=map(d->maximum(p->dot2(d,p),moved),normals)
    interior=Pixel[p for p in points if xs[1]<=p[1]<=xs[2] && ys[1]<=p[2]<=ys[2] &&
        all(i->dot2(normals[i],p)<=bounds[i],eachindex(normals))]
    ring=Pixel[]
    for (d,b) in zip(normals,bounds)
        side=filter(p->dot2(d,p)==b,interior)
        sort!(side;by=p->d[1]*p[2]-d[2]*p[1])
        append!(ring,side)
    end
    unique!(ring)
    length(ring)>=3 && issubset(moved,ring) || return Pixel[]
    pitch=0
    area=0
    for i in eachindex(ring)
        (a,b),(x,y)=ring[i],ring[mod1(i+1,length(ring))]
        dx,dy=abs(a-x),abs(b-y)
        iszero(pitch) && (pitch=max(dx,dy))
        dx in (0,pitch) && dy in (0,pitch) || return Pixel[]
        area+=a*y-b*x
    end
    return area>0 ? ring : Pixel[]
end

# An open chain can wrap its last value into the first site. Build
# adjacency from all stable sites at this scale. A branch, gap, cycle
# or second component leaves no single unambiguous traversal.
function slot_chain(points,moved)
    length(moved)>=3 || return Pixel[]
    xs=sort!(unique(first.(points)))
    ys=sort!(unique(last.(points)))
    min(length(xs),length(ys))>=2 || return Pixel[]
    pitch=min(minimum(diff(xs)),minimum(diff(ys)))
    offsets=((pitch,0),(0,pitch),(-pitch,0),(0,-pitch))
    sites=Set(points)
    ends=Pixel[]
    for p in sites
        n=count(d->p.+d in sites,offsets)
        n in (1,2) || return Pixel[]
        n==1 && push!(ends,p)
    end
    length(ends)==2 || return Pixel[]
    path=Pixel[minimum(ends)]
    delete!(sites,first(path))
    while !isempty(sites)
        next=findfirst(d->last(path).+d in sites,offsets)
        isnothing(next) && return Pixel[]
        push!(path,last(path).+offsets[next])
        delete!(sites,last(path))
    end
    return path
end

function slot_shifts(before,after)
    length(before)==length(after)>=3 || return Int[]
    positions=Dict{Int,Vector{Int}}()
    for (i,c) in pairs(after)
        push!(get!(Vector{Int},positions,c),i)
    end
    all(c->haskey(positions,c),before) || return Int[]
    anchor=argmin(i->length(positions[before[i]]),eachindex(before))
    shifts=Int[]
    for target in positions[before[anchor]]
        step=mod(target-anchor,length(before))
        iszero(step) && continue
        all(i->before[i]==after[mod1(i+step,length(after))],eachindex(before)) && push!(shifts,step)
    end
    return sort!(shifts)
end

# Fit a shrinking strip only when it explains exactly the residual of the
# observed action. A coincident clock is not a claim of physical causality.
function slot_tick(r,residual)
    isempty(residual) && return nothing
    matches=NamedTuple[]
    for (;b,k,n,value) in eroded_strips(r.left.boxes,r.right.boxes,r.after)
        writes=ResponseWrite[]
        response_box_writes!(writes,r.before,strip_box(b,k,n),value)
        writes==residual && push!(matches,(;face=response_face(b,k),n,value))
    end
    return length(matches)==1 ? only(matches) : missing
end

# Multiple complete lines can move in one action. Include unchanged
# positions and gaps between groups. Compare concatenation (end feeds the
# next line) with synchronous rotation (end feeds its own line). The latter
# uses an interleaving and a stride divisible by the number of lines.
function parallel_slot_motions(r,points,moved)
    options=Tuple{Vector{Pixel},Int}[]
    length(moved)>=4 || return options
    for axis in 1:2
        other=3-axis
        counts=Dict{Int,Int}()
        for p in moved
            counts[p[other]]=get(counts,p[other],0)+1
        end
        n=length(counts)
        n>=2 && minimum(values(counts))>=2 || continue
        sites=filter(p->haskey(counts,p[other]),points)
        cols=length(sites)÷n
        cols>=3 && cols*n==length(sites) || continue
        sort!(sites;by=p->(p[other],p[axis]))
        all(i->sites[i][other]==sites[(i-1)÷cols*cols+1][other] &&
            sites[i][axis]==sites[mod1(i,cols)][axis],eachindex(sites)) || continue
        # A single ordered ring implements both families of transformations.
        for (ring,stride) in ((sites,1),(vec(permutedims(reshape(sites,cols,n))),n))
            before=[response_at(r.before,p) for p in ring]
            after=[response_at(r.after,p) for p in ring]
            for k in slot_shifts(before,after)
                iszero(k%stride) && push!(options,(ring,k))
            end
        end
    end
    return unique!(options)
end

function fit_permutation(r)
    length(r.edits)>=2 || return nothing
    fixed=Set(b[1:4] for b in r.right.boxes)
    bysize=Dict{Pixel,Vector{Pixel}}()
    for b in r.left.boxes
        b[1:4] in fixed || continue
        push!(get!(Vector{Pixel},bysize,b[3:4]),b[1:2])
    end
    found=nothing
    for (shape,points) in bysize
        length(points)>=3 || continue
        moved=[p for p in points if response_at(r.before,p)!=response_at(r.after,p)]
        ring=slot_contour(points,moved)
        isempty(ring) && (ring=lattice_contour(points,moved))
        motions=Tuple{Vector{Pixel},Int}[]
        if !isempty(ring)
            before=[response_at(r.before,p) for p in ring]
            after=[response_at(r.after,p) for p in ring]
            append!(motions,((ring,k) for k in slot_shifts(before,after)))
        end
        isempty(motions) && (motions=parallel_slot_motions(r,points,moved))
        if isempty(motions)
            chain=slot_chain(points,moved)
            isempty(chain) && continue
            before=[response_at(r.before,p) for p in chain]
            after=[response_at(r.after,p) for p in chain]
            append!(motions,((chain,k) for k in slot_shifts(before,after)))
        end
        isempty(motions) && continue
        covered=Set((x+dx,y+dy) for (x,y) in moved for dx in 0:shape[1]-1 for dy in 0:shape[2]-1)
        residual=[w for w in r.edits if w[1:2] ∉ covered]
        tick=slot_tick(r,residual)
        ismissing(tick) && continue
        isnothing(found) || return nothing
        found=(;shape,motions,tick)
    end
    return found
end

same_tick(a,b)=isnothing(a) || isnothing(b) ? a===b : a.face==b.face && a.value==b.value

function permutation_law(rows,current)
    # Use all same-command receipts, including prior contradictions. A new
    # preimage can disambiguate shifts that had agreed on repeated colours.
    model=nothing
    motions=Tuple{Vector{Pixel},Int}[]
    for r in rows
        law=get!(r.inferred,:permutation) do
            fit_permutation(r)
        end
        isnothing(law) && return nothing
        if isnothing(model)
            model=law
            motions=copy(law.motions)
        else
            law.shape==model.shape || return nothing
            if !isnothing(law.tick)
                !isnothing(model.tick) && !same_tick(law.tick,model.tick) && return nothing
                model=law
            end
            intersect!(motions,law.motions)
            isempty(motions) && return nothing
        end
    end
    length(motions)==1 || return nothing
    ring,shift=only(motions)
    all(p->any(b->b[1:4]==(p...,model.shape...),current.boxes),ring) || return nothing
    # A zero residual may be a hold only on the same observable face.
    if !isnothing(model.tick)
        for r in rows
            k=model.tick.face
            isnothing(r.inferred[:permutation].tick) || continue
            haskey(r.left.faces,k) && get(r.right.faces,k,nothing)==r.left.faces[k] || return nothing
        end
    end
    tick=isnothing(model.tick) ? nothing : (face=model.tick.face,value=model.tick.value)
    return (;model.shape,ring,shift,tick)
end

function translated_actuator(r,frame,command)
    from=r.command[2:3]
    offset=command[2:3].-from
    support=point_component(public_components(r.before),from)
    isnothing(support) && return false
    expected=point_component(public_components(frame),command[2:3])
    isnothing(expected) && return false
    length(support)==length(expected) &&
        Set((x+offset[1],y+offset[2],c) for (x,y,c) in support)==Set(expected)
end

function slot_histories(rows)
    groups=Dict{NTuple{3,Int},Vector{NamedTuple}}()
    for row in rows
        row.command[1]==6 || continue
        push!(get!(Vector{NamedTuple},groups,row.command),row)
    end
    return [(k,groups[k]) for k in sort!(collect(keys(groups))) if any(r->!isempty(r.edits),groups[k])]
end

# Two congruent actuators can lie at repeated stations of the SAME
# multi-line support. Require the translation to preserve a measured edge
# incident to their lines. A repeated glyph alone is not sufficient.
function parallel_actuator(law,key,command)
    (;ring,shift,shape)=law
    offset=command[2:3].-key[2:3]
    for axis in 1:2
        other=3-axis
        issorted(ring;by=p->(p[other],p[axis])) || continue
        n=length(unique(p[other] for p in ring))
        n>=2 && length(ring)>=3n || continue
        order=Dict(p=>i for (i,p) in pairs(ring))
        for (i,p) in pairs(ring)
            0<=key[other+1]-p[other]<shape[other] || continue
            t=get(order,p.+offset,0)
            iszero(t) && continue
            ring[mod1(i+shift,length(ring))].+offset==ring[mod1(t+shift,length(ring))] && return true
        end
    end
    return false
end

function propose_permutation(rows,frame,command,index;transfer=true)
    command[1]==6 || return nothing
    current=response_index!(index,frame)
    exact=filter(r->r.command==command,rows)
    if !isempty(exact)
        rule=permutation_law(exact,current)
        return isnothing(rule) ? nothing : (;rule...,sources=[r.event_id for r in exact],binding="exact")
    end
    transfer || return nothing
    candidates=NamedTuple[]
    for (key,previous) in slot_histories(rows)
        law=permutation_law(previous,current)
        isnothing(law) && continue
        offset=command[2:3].-key[2:3]
        shifted=Pixel[p.+offset for p in law.ring]
        translated=all(p->any(b->b[1:4]==(p...,law.shape...),current.boxes),shifted)
        translated || parallel_actuator(law,key,command) || continue
        all(r->translated_actuator(r,frame,command),previous) || continue
        rule=translated ? merge(law,(ring=shifted,)) : law
        push!(candidates,(;rule,previous,translated))
    end
    isempty(candidates) && return nothing
    rule=first(candidates).rule
    all(c->c.rule==rule,candidates) || return nothing
    sources=[r.event_id for c in candidates for r in c.previous]
    binding=all(c->c.translated,candidates) ? "translated" : "parallel_station"
    return (;rule...,sources,binding)
end

# Reconstruct a separate exposure sequence for the residual strip. Rows
# with no image change have no demonstrated permutation. Stop at the first
# unexplained edit and keep the board law even if timing is unresolved.
function permutation_clock(rows,frame,screen,tick;rank_duration=true)
    k=first(tick.face)
    axis=k<=2 ? 3 : 4
    box=get(screen.faces,tick.face,nothing)
    isnothing(box) && return nothing
    current=box
    loss=Int[]
    sources=String[]
    for row in Iterators.reverse(rows)
        get(row.right.faces,tick.face,nothing)==current || break
        isempty(row.edits) && continue
        law=get!(row.inferred,:permutation) do
            fit_permutation(row)
        end
        isnothing(law) && break
        left=get(row.left.faces,tick.face,nothing)
        isnothing(left) && break
        if isnothing(law.tick)
            left==current || break
            push!(loss,0)
        else
            same_tick(law.tick,tick) && left[axis]-current[axis]==law.tick.n || break
            push!(loss,law.tick.n)
        end
        push!(sources,row.event_id)
        current=left
    end
    extent=current[axis]==size(frame,k<=2 ? 2 : 1) ? current[axis] : nothing
    (;signal,stroke)=stroke_prediction(reverse!(loss),extent;rank_duration)
    n=length(loss)==1 ? only(loss) : isnothing(signal) ? nothing : signal.next
    !isnothing(n) && n>box[axis] && (n=nothing)
    writes=ResponseWrite[]
    if !isnothing(n) && n>0
        response_box_writes!(writes,frame,strip_box(box,k,n),tick.value)
    end
    mode=isnothing(n) ? "unknown" : iszero(n) ? "hold" : "advance"
    return (;kind="strip",box,edge=k,size=n,color=tick.value,mode,writes,
        exposure=(;sources=reverse!(sources),loss,signal,stroke))
end

# A particular command can have shown only holds on a strip which
# advances on other permutations. Reconstruct the contiguous suffix of
# the same slot shape. A partial repeat is an explicit competing forecast,
# with its prior (no strip change) retained for subsequent adjudication.
function shared_permutation_clock(rows,frame,screen,law;rank_duration=true)
    law.binding=="exact" && length(rows)>=3 || return nothing
    tick=nothing
    domain=NamedTuple[]
    for r in Iterators.reverse(rows)
        isempty(r.edits) && continue
        first(r.command)==6 || break
        effect=get!(r.inferred,:permutation) do
            fit_permutation(r)
        end
        (isnothing(effect) || effect.shape!=law.shape) && break
        if !isnothing(effect.tick)
            !isnothing(tick) && !same_tick(effect.tick,tick) && break
            tick=effect.tick
        end
        push!(domain,r)
    end
    (isnothing(tick) || length(domain)<3) && return nothing
    bound=permutation_clock(reverse!(domain),frame,screen,tick;rank_duration)
    isnothing(bound) && return nothing
    (;sources,loss)=bound.exposure
    length(loss)>=3 && all(in(sources),law.sources) && any(iszero,loss) && any(>(0),loss) || return nothing
    period=tick_period(loss;complete=false)
    isnothing(period) && return nothing
    n=loss[end+1-period]
    n>0 && (isnothing(bound.size) || bound.size==n) && n<=bound.box[bound.edge<=2 ? 3 : 4] || return nothing
    writes=ResponseWrite[]
    response_box_writes!(writes,frame,strip_box(bound.box,bound.edge,n),tick.value)
    shared=(;period,prior=0,next=n,complete=2period<=length(loss))
    return merge(bound,(;mode="advance",size=n,writes,exposure=merge(bound.exposure,(;shared))))
end

function permutation_response!(parts,rows,frame,command,index;rank_duration=true,shared_clock=true)
    command[1]==6 && !isempty(rows) || return nothing
    # Preserve the existing read-order comparison on isolated rings.
    any(p->p.kind=="cycle" && p.mode=="copy",parts) && return nothing
    law=propose_permutation(rows,frame,command,index)
    isnothing(law) && return nothing
    (;shape,ring,shift,tick,sources,binding)=law
    colors=[response_at(frame,ring[mod1(i-shift,length(ring))]) for i in eachindex(ring)]
    writes=ResponseWrite[]
    for (p,c) in zip(ring,colors)
        response_box_writes!(writes,frame,(p...,shape...),c)
    end
    next=NamedTuple[(;kind="permutation",mode="copy",shape,ring,shift,colors,sources,binding,writes)]
    if !isnothing(tick)
        clock=permutation_clock(rows,frame,response_index!(index,frame),tick;rank_duration)
        isnothing(clock) && return nothing
        push!(next,clock)
    elseif shared_clock
        clock=shared_permutation_clock(rows,frame,response_index!(index,frame),law;rank_duration)
        isnothing(clock) || push!(next,clock)
    end
    empty!(parts)
    append!(parts,next)
    return sources
end
