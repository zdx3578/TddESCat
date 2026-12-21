# An otherwise unchanged reply may repeatedly mark a region in its
# intermediate frames. Recover the region from the actual reads, without
# picking a colour, position or a particular number of animation frames.
function pulse_bounds(pattern)
    x0=y0=typemax(Int)
    x1=y1=-1
    for w in pattern.windows
        raw=w.edits
        for i in 1:4:length(raw)
            x,y=Int(raw[i]),Int(raw[i+1])
            x0,y0=min(x0,x),min(y0,y)
            x1,y1=max(x1,x),max(y1,y)
        end
    end
    return x1<0 ? nothing : (x0,y0,x1,y1)
end

inside_pulse(box,x,y)=box[1]<x<box[3] && box[2]<y<box[4]

function pulse_experiment(rows,frame)
    group=[r for r in rows if r.command[1]==6 && r.before==frame]
    length(group)>=2 && any(r->r.command!=first(group).command,group) || return nothing
    all(r->r.after==frame && !isnothing(r.pattern),group) || return nothing
    last_pattern=last(group).pattern
    length(last_pattern.windows)>1 || return nothing
    bounds=pulse_bounds(last_pattern)
    isnothing(bounds) && return nothing
    for r in group
        windows=r.pattern.windows
        length(windows)==length(last_pattern.windows) &&
            all(a.edits==b.edits for (a,b) in zip(windows,last_pattern.windows)) || return nothing
        inside_pulse(bounds,r.command[2],r.command[3]) && return nothing
    end
    return (;bounds,sources=[r.event_id for r in group])
end

pulse_center(b)=(b[1]+(b[3]-1)÷2,b[2]+(b[4]-1)÷2)

function pulse_classes(experiment,boxes)
    bytype=Dict{NTuple{3,Int},Vector{ResponseBox}}()
    for b in boxes
        x,y,w,h,c=b
        inside_pulse(experiment.bounds,x,y) && inside_pulse(experiment.bounds,x+w-1,y+h-1) || continue
        push!(get!(Vector{ResponseBox},bytype,(w,h,c)),b)
    end
    plurality=maximum(length,values(bytype);init=0)
    return [peers for peers in values(bytype) if length(peers)==plurality && plurality>=2]
end

# A transient only identifies a test region. The first nonempty receipt
# inside it must repaint the entire clicked member and leave no residual
# except a separately measured strip. Every subsequent receipt must be
# accounted for before transferring the rule to an untouched member.
function pulse_repaint(rows)
    length(rows)>=3 || return nothing
    for i in 3:length(rows)
        row=rows[i]
        row.command[1]==6 && !isempty(row.edits) && rows[i-1].command[1]==6 && isempty(rows[i-1].edits) || continue
        pattern=rows[i-1].pattern
        !isnothing(pattern) && length(pattern.windows)>1 || continue
        experiment=pulse_experiment(@view(rows[1:i-1]),row.before)
        isnothing(experiment) && continue
        for peers in pulse_classes(experiment,row.left.boxes)
            members=Dict(pulse_center(b)=>b for b in peers)
            hit=get(members,row.command[2:3],nothing)
            isnothing(hit) && continue
            value=response_rect_value(row.after,hit[1:4]...)
            (isnothing(value) || value==hit[5]) && continue
            tick=nothing
            support=String[]
            for r in @view rows[i:end]
                b=r.command[1]==6 ? pop!(members,r.command[2:3],nothing) : nothing
                if isnothing(b)
                    isempty(r.edits) || return nothing
                    continue
                end
                b in r.left.boxes && (b[1:4]...,value) in r.right.boxes || return nothing
                x,y,w,h,_=b
                residual=[e for e in r.edits if !(x<=e[1]<x+w && y<=e[2]<y+h)]
                length(r.edits)-length(residual)==w*h || return nothing
                measured=slot_tick(r,residual)
                (ismissing(measured) || (!isempty(support) && measured!=tick)) && return nothing
                tick=measured
                push!(support,r.event_id)
            end
            isempty(members) && return nothing
            all(b->b in last(rows).right.boxes,values(members)) || return nothing
            return (;experiment,peers,members,tick,transform=(;color=value,sources=support))
        end
    end
    return nothing
end

function repaint_response!(parts,rows,frame,command,index)
    command[1]==6 && all(p->p.kind in ("clock","strip","same_image"),parts) || return nothing
    law=pulse_repaint(rows)
    isnothing(law) && return nothing
    box=get(law.members,command[2:3],nothing)
    isnothing(box) && return nothing
    current=response_index!(index,frame)
    box in current.boxes || return nothing
    (;color,sources)=law.transform
    writes=ResponseWrite[]
    response_box_writes!(writes,frame,box[1:4],color)
    proposal=NamedTuple[(;kind="recolor",mode="replace",box,color,writes,sources)]
    if !isnothing(law.tick)
        (;face,n,value)=law.tick
        edge=first(face)
        b=get(current.faces,face,nothing)
        (isnothing(b) || n>b[edge<=2 ? 3 : 4]) && return nothing
        stripe=ResponseWrite[]
        response_box_writes!(stripe,frame,strip_box(b,edge,n),value)
        push!(proposal,(;kind="strip",mode="advance",box=b,edge,size=n,color=value,writes=stripe))
    end
    empty!(parts)
    append!(parts,proposal)
    return [law.experiment.sources;sources]
end

function bind_pulse_probes!(offers,obs,trials,before,index)
    6 in obs.available_actions && obs.state=="NOT_FINISHED" || return
    isempty(offers) && return
    prefix=response_sources(trials,before,(6,-1,-1);all_commands=true)
    length(prefix)>=2 || return
    rows=response_timeline(trials,prefix,index)
    frame=last(obs.frames)
    law=pulse_repaint(rows)
    if !isnothing(law)
        for (i,p) in pairs(offers)
            p.reason=="probe_visible_object" && isnothing(p.goal) || continue
            target=get(law.members,p.candidate.point,nothing)
            isnothing(target) && continue
            probe=(;law.experiment...,law.peers,target,law.transform)
            offers[i]=merge(p,(;pulse_probe=probe))
        end
        return
    end
    ref=last(rows)
    (!isnothing(ref.pattern) && length(ref.pattern.windows)>1 && isempty(ref.edits)) || return
    experiment=pulse_experiment(rows,frame)
    isnothing(experiment) && return
    classes=pulse_classes(experiment,response_index!(index,frame).boxes)
    for (i,p) in pairs(offers)
        p.reason=="probe_visible_object" && isnothing(p.goal) || continue
        for peers in classes
            j=findfirst(b->pulse_center(b)==p.candidate.point,peers)
            isnothing(j) && continue
            probe=(;experiment...,peers,target=peers[j])
            offers[i]=merge(p,(;pulse_probe=probe))
            break
        end
    end
end
