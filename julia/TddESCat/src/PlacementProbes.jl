# Compare extent, not utility. If different displacements on a ray have
# landed at their actual clicked positions for the same visible charge,
# try the most distant *witnessed* step among otherwise equal questions.
# A skipped point inside that paid span remains an ordinary question.
function placement_probes(rows,frame,points,index)
    result=Dict{Pixel,NamedTuple}()
    length(rows)>=3 && length(points)>=2 || return result
    recent=last(rows)
    recent.command[1]==6 && recent.after==frame || return result
    origin=recent.command[2:3]
    u,v=origin
    status=placement_read_status(recent.before,recent.after,origin)
    if status!=:readable
        placement_missing!(status)
        return result
    end
    marker=recent.before[v+1,u+1]
    frame[v+1,u+1]!=marker || return result
    count(q->placement_point_status(frame,q)==:readable && frame[q[2]+1,q[1]+1]==marker,points)>=2 || return result
    model=placement_model(rows,marker)
    isnothing(model) && return result
    (;current,shifts,sources)=model
    pulse_center(current)==origin || return result
    screen=response_index!(index,frame)
    current in screen.boxes || return result
    a,b=first(shifts)
    all(d->a*d[2]==b*d[1] && a*d[1]+b*d[2]>0,shifts) || return result
    visited=Set(row.command[2:3] for row in rows if row.command[1]==6)
    clocks=forecast_clocks(rows,frame,screen)
    for point in points
        (point in visited || placement_point_status(frame,point)!=:readable) && continue
        delta=point.-origin
        step=delta in shifts
        # Only allow a comparison with a paid step or its reverse.
        step || (origin.-point) in shifts || continue
        parts=NamedTuple[clocks...]
        isnothing(placement_response!(parts,rows,frame,(6,point...),index;model)) && continue
        length(Set(w[1:2] for p in parts for w in p.writes))==sum(p->length(p.writes),parts) || continue
        span=(step ? 1 : -1)*sum(abs,delta)
        result[point]=(;origin,delta,span,sources)
    end
    length(result)>=2 && any(p->p.span>0,values(result)) || empty!(result)
    return result
end

function bind_placement_probes!(offers,trials,before,frame,index)
    length(trials)>=3 && !isnothing(index) || return
    row=last(trials)
    s=row.sample
    s.event_id==before && s.action==6 && s.before!=s.after || return
    points=Set{Pixel}(action_key(p.action)[2:3] for p in offers if point_offer(p))
    length(points)>=2 || return
    ids=response_sources(trials,before,action_key(row.action);all_commands=true)
    length(ids)>=3 && last(ids)==lastindex(trials) && s.after==frame || return
    x,y=action_key(row.action)[2:3]
    status=placement_read_status(s.before,s.after,(x,y))
    status==:readable || return placement_missing!(status)
    s.before[y+1,x+1]!=s.after[y+1,x+1] || return
    probes=placement_probes(response_timeline(trials,ids,index),frame,points,index)
    isempty(probes) && return
    for (i,p) in pairs(offers)
        point_offer(p) || continue
        q=action_key(p.action)[2:3]
        haskey(probes,q) && (offers[i]=merge(p,(placement_probe=probes[q],)))
    end
end

function placement_frontier(leaders,tied)
    original=first(tied)
    base=leaders[original]
    m=get(base,:placement_probe,nothing)
    !isnothing(m) && ordinary_click(base) || return nothing
    best=max(0,m.span)
    winner=original
    for k in tied
        p=leaders[k]
        t=get(p,:placement_probe,nothing)
        !isnothing(t) && t.span>best && t.origin==m.origin && t.sources==m.sources && ordinary_click(p) || continue
        winner=k
        best=t.span
    end
    winner==original && return nothing
    trial=(;version=1,without=(;base.action,base.question),changed_command=true,changed_question=true)
    return (;winner,trial)
end
