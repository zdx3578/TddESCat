# A rectangular role may be just a handle on a larger, changing shape.
# Follow the *observed* four-connected edits at both ends of the motion.
# Normalize them to today's handle, requiring a balanced exchange and
# the same signed footprint on every witnessed occurrence of this move.
function motion_footprint(row,part,frame)
    origin=get(row.left.roles,part.box[3:5],nothing)
    isnothing(origin) && return nothing
    offset=origin[1:2].-part.box[1:2]
    queue=Pixel[]
    for (x,y,old,new) in part.writes
        p=(x,y).+offset
        response_at(row.before,p)==old && response_at(row.after,p)==new || return nothing
        push!(queue,p)
    end
    seen=Set(queue)
    extra=ResponseWrite[]
    for p in queue,step in RESPONSE_NEIGHBOURS
        q=p.+step
        q in seen && continue
        push!(seen,q)
        old=response_at(row.before,q)
        new=response_at(row.after,q)
        old==new && continue
        site=q.-offset
        response_at(frame,site)==old || return nothing
        push!(queue,q)
        push!(extra,(site...,old,new))
    end
    isempty(extra) && return nothing
    palette=Dict{Int,Int}()
    for (_,_,old,new) in Iterators.flatten((part.writes,extra))
        palette[old]=get(palette,old,0)+1
        palette[new]=get(palette,new,0)-1
    end
    all(iszero,values(palette)) || return nothing
    return sort!(extra)
end

function motion_companion!(parts,rows,frame)
    # Multiple moving anchors need a joint attribution. A disconnected
    # clock, unsupported region or an already claimed port is never borrowed.
    moving=findall(p->p.kind=="translation" && p.mode=="move",parts)
    length(moving)==1 || return
    parent=only(moving)
    part=parts[parent]
    isempty(part.writes) && return
    sources=String[]
    writes=nothing
    support=Set(part.support)
    for row in rows
        row.event_id in support || continue
        footprint=motion_footprint(row,part,frame)
        isnothing(footprint) && return
        isnothing(writes) || writes==footprint || return
        writes=footprint
        push!(sources,row.event_id)
    end
    isnothing(writes) && return
    sources==part.support || error("Motion footprint lost a source")
    occupied=Set(w[1:2] for p in parts for w in p.writes)
    any(w->w[1:2] in occupied,writes) && return
    push!(parts,(;kind="companion",mode="move",parent,sources,writes))
    return
end
