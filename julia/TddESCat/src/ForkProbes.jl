# A new trace can invalidate the straight sweep on first contact. Test an
# alignment only if both observed continuations independently prescribe the
# same displacement. The suggested landing has to be observed separately.
function sweep_replacement(window,ink,cells)
    raw=window.edits
    n=0
    color=nothing
    for i in 1:4:length(raw)
        (Int(raw[i]),Int(raw[i+1])) in cells || continue
        raw[i+2]==ink || return nothing
        isnothing(color) || color==raw[i+3] || return nothing
        color=Int(raw[i+3])
        n+=1
    end
    return n==length(cells) ? color : nothing
end

function sweep_openings(r,track,axis)
    shape=track.patch[3:4]
    cross=3-axis
    result=NamedTuple[]
    for group in color_components(r.before).groups
        ink=Int(first(group)[3])
        ink==track.ink && continue
        a,b=extrema(first,group)
        c,d=extrema(p->p[2],group)
        w,h=b-a+1,d-c+1
        w*h-length(group)==prod(shape) || continue
        cells=Set{Pixel}((x,y) for (x,y,_) in group)
        hole=minimum((x,y) for y in c:d for x in a:b if (x,y) ∉ cells)
        box=(a,c,w,h,ink)
        edge=box[axis]+(track.stride[axis]>0 ? 0 : box[axis+2]-shape[axis])
        hole[axis]==edge && box[cross]<hole[cross] &&
            hole[cross]+shape[cross]<box[cross]+box[cross+2] || continue
        response_rect_value(r.before,hole...,shape...)==track.ink || continue
        @views r.before[c+1:d+1,a+1:b+1]==r.after[c+1:d+1,a+1:b+1] || continue
        for phase in 2:length(r.pattern.windows)
            flash=sweep_replacement(r.pattern.windows[phase],ink,cells)
            isnothing(flash) && continue
            push!(result,(;box,hole,phase,flash))
            break
        end
    end
    return result
end

function painted_patch(r,track,point,phase)
    1<phase<length(r.pattern.windows) || return false
    w,h=track.patch[3:4]
    raw=r.pattern.windows[phase].edits
    length(raw)>=4*w*h || return false
    response_rect_value(r.before,point...,w,h)==response_rect_value(r.after,point...,w,h)==track.ink ||
        return false
    x,y=point
    n=0
    for i in 1:4:length(raw)
        x<=raw[i]<x+w && y<=raw[i+1]<y+h || continue
        raw[i+2]==track.ink && raw[i+3]==track.paint || return false
        n+=1
    end
    return n==w*h
end

function sweep_fork(r,track,box,flash)
    isnothing(r.pattern) && return nothing
    length(r.pattern.windows)>=4 && sweep_flash(r,box)==flash || return nothing
    axis=iszero(track.stride[1]) ? 2 : 1
    cross=3-axis
    shape=track.patch[3:4]
    step=track.stride
    # Locate the intersection from geometry, then require every phase
    # along that segment. A missing patch cannot count as a deflection.
    depth=box[axis]+(step[axis]>0 ? 0 : box[axis+2]-shape[axis])-track.patch[axis]
    count,residue=divrem(depth,step[axis])
    iszero(residue) && 1<=count<track.count || return nothing
    incident=track.patch[1:2].+(count-1).*step
    box[cross]<=incident[cross]<=box[cross]+box[cross+2]-shape[cross] || return nothing
    all(painted_patch(r,track,track.patch[1:2].+i.*step,track.phase+i) for i in 0:count-1) || return nothing
    gates=sweep_openings(r,track,axis)
    length(gates)>=2 || return nothing
    sides=NamedTuple[]
    shifts=Set{Int}()
    for sense in (-1,1)
        edge=box[cross]+(sense<0 ? -shape[cross] : box[cross+2])
        side=Base.setindex((0,0),sense*shape[cross],cross)
        n,rem=divrem(edge-incident[cross],side[cross])
        iszero(rem) && n>=1 || return nothing
        corner=incident.+n.*side
        phase=track.phase+count-1
        all(painted_patch(r,track,incident.+i.*side,phase+i) for i in 1:n) || return nothing
        first=phase+n+1
        length_seen=0
        while painted_patch(r,track,corner.+(length_seen+1).*step,first+length_seen)
            length_seen+=1
        end
        length_seen>=2 || return nothing
        blocked=corner.+(length_seen+1).*step
        hits=filter(g->g.hole[axis]==blocked[axis] && g.phase>=first+length_seen &&
            g.box[cross]<=edge<=g.box[cross]+g.box[cross+2]-shape[cross],gates)
        length(hits)==1 || return nothing
        gate=only(hits)
        push!(shifts,gate.hole[cross]-edge)
        push!(sides,(;corner,first,count=length_seen,gate))
    end
    length(shifts)==1 && !iszero(only(shifts)) && sides[1].gate!=sides[2].gate || return nothing
    target=Base.setindex(box[1:2],box[cross]+only(shifts),cross)
    target[cross]<=incident[cross]<=target[cross]+box[cross+2]-shape[cross] || return nothing
    return (;event=r.event_id,origin=box[1:2],incident,sides,target)
end

function propose_fork!(result,rows,frame,screen,ids,trigger,group)
    length(group)>=3 || return
    r=last(group)
    earlier=@view group[1:end-1]
    track=swept_track(first(earlier))
    !isnothing(track) && all(p->swept_track(p)==track,earlier) || return
    axis=iszero(track.stride[1]) ? 2 : 1
    for key in sort!(collect(keys(screen.roles)))
        box=screen.roles[key]
        isnothing(box) && continue
        contact=get(r.left.roles,key,nothing)
        !isnothing(contact) && get(r.right.roles,key,nothing)==contact && contact[axis]==box[axis] &&
            sweep_gap(track.area,contact)==sweep_gap(track.area,box)==0 || continue
        all(!isnothing(get(p.left.roles,key,nothing)) && !isnothing(get(p.right.roles,key,nothing))
            for p in rows) || continue
        positions=[p.left.roles[key] for p in earlier]
        !allequal(positions) && all(p.right.roles[key]==b && sweep_gap(track.area,b)>0
            for (p,b) in zip(earlier,positions)) || continue
        flash=sweep_flash(first(earlier),first(positions))
        !isnothing(flash) && all(sweep_flash(p,b)==flash for (p,b) in zip(earlier,positions)) || continue
        fork=get!(r.left.bindings,(:sweep_fork,r.event_id,key,track,flash)) do
            sweep_fork(r,track,contact,flash)
        end
        isnothing(fork) && continue
        all(fork.sides) do side
            x,y,w,h=side.gate.box
            @views frame[y+1:y+h,x+1:x+w]==r.before[y+1:y+h,x+1:x+w]
        end || continue
        u,v,w,h=track.area
        x,y,a,b,c=box
        all(frame[j+1,i+1]==(x<=i<x+a && y<=j<y+b ? c : track.ink)
            for i in u:u+w-1 for j in v:v+h-1) || continue
        sources=[(event=p.event_id,origin=b[1:2]) for (p,b) in zip(earlier,positions)]
        gap=abs(box[3-axis]-fork.target[3-axis])
        proof=(;trigger,track,box,flash,gap,sources,fork)
        if iszero(gap)
            trigger in ids || continue
            push!(get!(Vector{NamedTuple},result,trigger),(;proof...,landing=nothing,remaining=0))
        else
            for (id,landing) in role_landings(rows,frame,box,ids)
                id!=trigger && landing.target==fork.target || continue
                push!(get!(Vector{NamedTuple},result,id),(;proof...,landing,remaining=0))
            end
        end
    end
end
