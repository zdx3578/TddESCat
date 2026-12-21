# After a representative click with no visible effect, compare two questions.
# A repeat changes position only. A second shape with the same ink also
# admits a colour contrast if there is a translated twin with the same rim.
# This is evidence for an experiment, never for a predicted effect.
function form_rim(frame,group,ink)
    rim=nothing
    for (x,y,_) in group,(u,v) in ((x+1,y),(x-1,y),(x,y+1),(x,y-1))
        checkbounds(Bool,frame,v+1,u+1) || return nothing
        c=Int(frame[v+1,u+1])
        c==ink && continue
        !isnothing(rim) && c!=rim && return nothing
        rim=c
    end
    return rim
end

function form_probes(frame,point,event,available,visited)
    result=Dict{Pixel,NamedTuple}()
    length(available)>=3 || return result
    groups=color_components(frame).groups
    origin=point_component(groups,point)
    isnothing(origin) && return result
    component_probe(origin)==point || return result
    ink=Int(first(origin)[3])
    source=(;event,point,ink)
    # Index the untested twins once. Never expand the Cartesian product
    # of same-colour and other-colour representatives.
    matches=Dict{Tuple{Vector{Pixel},Int},Vector{Pixel}}()
    peers=Dict{Tuple{Vector{Pixel},Int},Pixel}()
    original=form_offsets(origin)
    for group in groups
        q=component_probe(group)
        q in available && q ∉ visited || continue
        c=Int(first(group)[3])
        offsets=form_offsets(group)
        if offsets==original
            c==ink && (result[q]=(;source,role="repeat"))
            continue
        end
        rim=form_rim(frame,group,c)
        isnothing(rim) && continue
        key=(offsets,rim)
        if c==ink
            push!(get!(matches,key,Pixel[]),q)
        else
            peers[key]=min(q,get(peers,key,q))
        end
    end
    isempty(result) && return result
    found=false
    for (key,points) in matches
        haskey(peers,key) || continue
        found=true
        peer=peers[key]
        color=Int(frame[peer[2]+1,peer[1]+1])
        for q in points
            result[q]=(;source,role="contrast",peer,color,rim=last(key),cells=length(first(key)))
        end
    end
    found || empty!(result)
    return result
end

function form_offsets(group)
    x0,y0=anchor(group)
    return sort!(Pixel[(x-x0,y-y0) for (x,y,_) in group])
end

point_offer(p)=isnothing(p.goal) && p.reason=="probe_visible_object" && p.action["id"]==6 &&
    !hasproperty(p,:permutation_probe) && !hasproperty(p,:slot_probes) && !hasproperty(p,:pulse_probe)

function bind_form_probes!(offers,trials,before,frame)
    isempty(trials) && return
    last_trial=last(trials)
    s=last_trial.sample
    s.action==6 && s.event_id==before && !isnothing(last_trial.effects) || return
    pattern=last_trial.effects.pattern
    !isnothing(pattern) && length(pattern.windows)==1 && s.before==s.after==frame || return
    available=Set{Pixel}(action_key(p.action)[2:3] for p in offers if point_offer(p))
    length(available)>=3 || return
    command=action_key(last_trial.action)
    ids=response_sources(trials,before,command;all_commands=true)
    isempty(ids) && return
    visited=Set{Pixel}(action_key(trials[i].action)[2:3] for i in ids if trials[i].sample.action==6)
    probes=form_probes(frame,command[2:3],before,available,visited)
    isempty(probes) && return
    for (i,p) in pairs(offers)
        point_offer(p) || continue
        q=action_key(p.action)[2:3]
        haskey(probes,q) && (offers[i]=merge(p,(form_probe=probes[q],)))
    end
end

function form_frontier(leaders,tied)
    base=leaders[first(tied)]
    repeat=get(base,:form_probe,nothing)
    isnothing(repeat) && return nothing
    repeat.role=="repeat" && ordinary_click(base) || return nothing
    domain=Set(tied)
    for key in tied
        p=leaders[key]
        evidence=get(p,:form_probe,nothing)
        isnothing(evidence) && continue
        evidence.role=="contrast" && evidence.source==repeat.source && ordinary_click(p) || continue
        peer=(6,evidence.peer...)
        peer in domain && ordinary_click(leaders[peer]) || continue
        trial=(;version=1,without=(;base.action,base.question),peer=leaders[peer].question,
            changed_command=true,changed_question=true)
        return (;winner=key,trial)
    end
    return nothing
end
