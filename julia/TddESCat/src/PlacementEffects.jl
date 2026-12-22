# A click can specify a destination without specifying the displacement.
# One previous click establishes the origin. Only later moves of that
# established role can teach a transition and the pixels it uncovers.
placement_covers(box,x,y)=box[1]<=x<box[1]+box[3] && box[2]<=y<box[2]+box[4]

# Valid ACTION6 coordinates belong to the protocol square. They are
# zero-based screen pixels, not a license to scale or clamp a short image.
function placement_point_status(frame,point)
    all(coord,point) || return :invalid_screen_point
    x,y=point
    return checkbounds(Bool,frame,y+1,x+1) ? :readable : :outside_frame
end

function placement_read_status(before,after,point)
    size(before)==size(after) || return :frame_change
    return placement_point_status(before,point)
end

function placement_missing!(status)
    count_work!("placement_"*string(status))
    return nothing
end

function placement_observe!(surface,frame,box,hidden)
    x,y,w,h,c=box
    for i in 0:w-1,j in 0:h-1
        placement_covers(hidden,x+i,y+j) && continue
        value=Int(frame[y+j+1,x+i+1])
        value!=c && get!(surface,(i,j),value)==value || return false
    end
    return true
end

function placement_model(rows,marker)
    current=tick=nothing
    surface=Dict{Pixel,Int}()
    sources=String[]
    shifts=Set{Pixel}()
    for row in rows
        id,u,v=row.command
        if id==6
            status=placement_read_status(row.before,row.after,(u,v))
            status==:readable || return placement_missing!(status)
        end
        if id!=6 || row.before[v+1,u+1]!=marker
            isnothing(current) || current in row.right.boxes || return nothing
            continue
        end
        landed=findfirst(b->pulse_center(b)==(u,v),row.right.boxes)
        isnothing(landed) && return nothing
        box=row.right.boxes[landed]
        box[5]!=marker && box ∉ row.left.boxes || return nothing
        push!(sources,row.event_id)
        if !isnothing(current)
            current[3:5]==box[3:5] && current in row.left.boxes && current ∉ row.right.boxes || return nothing
            placement_observe!(surface,row.before,box,current) &&
                placement_observe!(surface,row.after,current,box) || return nothing
            residual=[p for p in row.edits if !placement_covers(current,p[1],p[2]) && !placement_covers(box,p[1],p[2])]
            value=slot_tick(row,residual)
            (ismissing(value) || length(sources)>2 && value!=tick) && return nothing
            tick=value
            push!(shifts,box[1:2].-current[1:2])
        end
        current=box
    end
    # A single displacement is also explained by an ordinary translation.
    length(shifts)>=2 || return nothing
    length(surface)==current[3]*current[4] || return nothing
    return (;current,marker,surface,shifts,sources,tick)
end

function placement_trial(model,frame,point)
    (;current,surface,sources,tick)=model
    x,y=point
    placement_point_status(frame,point)==:readable && frame[y+1,x+1]==model.marker || return nothing
    a,b,w,h,c=current
    u,v=x-(w-1)÷2,y-(h-1)÷2
    0<=u && 0<=v && u+w<=size(frame,2) && v+h<=size(frame,1) || return nothing
    destination=(u,v,w,h,c)
    writes=ResponseWrite[]
    underlay=Int[]
    for i in 0:w-1,j in 0:h-1
        old=surface[(i,j)]
        push!(underlay,old)
        if !placement_covers(destination,a+i,b+j)
            push!(writes,(a+i,b+j,c,old))
        end
        if !placement_covers(current,u+i,v+j)
            frame[v+j+1,u+i+1]==old || return nothing
            push!(writes,(u+i,v+j,old,c))
        end
    end
    return (;current,destination,underlay,writes=sort!(writes),sources,tick)
end

function placement_response!(parts,rows,frame,command,index;model=nothing)
    command[1]==6 && length(rows)>=3 && all(p->p.kind in ("clock","strip"),parts) || return nothing
    x,y=command[2:3]
    status=placement_point_status(frame,(x,y))
    status==:readable || return placement_missing!(status)
    isnothing(model) && (model=placement_model(rows,frame[y+1,x+1]))
    isnothing(model) && return nothing
    trial=placement_trial(model,frame,(x,y))
    isnothing(trial) && return nothing
    (;current,destination,underlay,writes,sources,tick)=trial
    screen=response_index!(index,frame)
    current in screen.boxes || return nothing
    proposal=NamedTuple[(;kind="placement",mode="move",box=current,destination,underlay,writes,sources)]
    if !isnothing(tick)
        (;face,n,value)=tick
        edge=first(face)
        box=get(screen.faces,face,nothing)
        (isnothing(box) || n>box[edge<=2 ? 3 : 4]) && return nothing
        band=ResponseWrite[]
        response_box_writes!(band,frame,strip_box(box,edge,n),value)
        push!(proposal,(;kind="strip",mode="advance",box,edge,size=n,color=value,writes=band))
    end
    # A destination hypothesis cannot silently discard a different
    # already predicted clock. A repeated identical strip is charged once.
    if !isempty(parts)
        length(parts)==1 && !isnothing(tick) || return nothing
        p=only(parts)
        response_face(p.box,p.edge)==tick.face && p.writes==last(proposal).writes || return nothing
        proposal[end]=p
    end
    empty!(parts)
    append!(parts,proposal)
    return sources
end
