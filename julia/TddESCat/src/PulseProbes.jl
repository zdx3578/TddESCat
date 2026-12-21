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

# A repeated shape fully inside an untried region is a possible actuator.
# Do not treat this transfer as a prediction of its effect. Keep the
# original control permissions and the exact component representatives.
function bind_pulse_probes!(offers,obs,trials,before,index)
    6 in obs.available_actions && obs.state=="NOT_FINISHED" || return
    isempty(offers) && return
    prefix=response_sources(trials,before,(6,-1,-1);all_commands=true)
    length(prefix)>=2 || return
    ref=trials[last(prefix)]
    (isnothing(ref.effects) || isnothing(ref.effects.pattern)) && return
    length(ref.effects.pattern.windows)>1 && ref.sample.before==ref.sample.after || return
    frame=last(obs.frames)
    experiment=pulse_experiment(response_timeline(trials,prefix,index),frame)
    isnothing(experiment) && return
    boxes=response_index!(index,frame).boxes
    bytype=Dict{NTuple{3,Int},Vector{ResponseBox}}()
    for b in boxes
        x,y,w,h,c=b
        inside_pulse(experiment.bounds,x,y) && inside_pulse(experiment.bounds,x+w-1,y+h-1) || continue
        push!(get!(Vector{ResponseBox},bytype,(w,h,c)),b)
    end
    plurality=maximum(length,values(bytype);init=0)
    plurality>=2 || return
    for (i,p) in pairs(offers)
        p.reason=="probe_visible_object" && isnothing(p.goal) || continue
        x,y=p.candidate.point
        inside_pulse(experiment.bounds,x,y) || continue
        for peers in values(bytype)
            length(peers)==plurality || continue
            j=findfirst(b->b[1]<=x<b[1]+b[3] && b[2]<=y<b[2]+b[4],peers)
            isnothing(j) && continue
            probe=(;experiment...,peers,target=peers[j])
            offers[i]=merge(p,(;pulse_probe=probe))
            break
        end
    end
end
