# A completed guide is reusable only if an intermediate public image
# actually showed the predicted fill before the level changed. The next
# scene supplies its own marker colour and all target coordinates.
function guide_slots(shape,hole)
    return [(i,j) for i in 0:shape[1]-1 for j in 0:shape[2]-1 if (i,j)!=hole]
end

function guide_template(event,prior,response,decision)
    action=event["action"]
    action["id"]==6 && prior.guid==response.guid && prior.game_id==response.game_id &&
        prior.levels_completed<response.levels_completed && length(response.frames)>1 || return nothing
    arbitration=get(decision,"task_arbitration",nothing)
    isnothing(arbitration) && return nothing
    choice=get(arbitration,"choice",nothing)
    isnothing(choice) && return nothing
    probe=get(choice,"pulse_probe",nothing)
    !isnothing(probe) && haskey(probe,"projection") && haskey(probe,"transform") || return nothing
    event["before_ref"]==decision["before_ref"] && event["command_ref"]==decision["command_id"] &&
        choice["action"]==decision["action"]==action || error("Detached advancing guide")
    peers=ResponseBox[Tuple(b) for b in probe["peers"]]
    target=Tuple(probe["target"])
    issorted(peers) && target in peers && pulse_center(target)==action_key(action)[2:3] || return nothing
    frame=last(prior.frames)
    projected=pulse_projection(frame,response_rectangles(frame),peers,Tuple(probe["bounds"]))
    isnothing(projected) && return nothing
    parse_json(JSON.json(projected))==probe["projection"] || error("Guide projection no longer follows the original pixels")
    w,h,seed=target[3:5]
    marked=probe["transform"]["color"]
    seed!=marked && all(b->b[3:5]==target[3:5],peers) || return nothing
    visible=first(response.frames)
    size(visible)==size(frame) && length(response_edits(frame,visible))==w*h || return nothing
    for (b,value) in zip(peers,projected.colors)
        value in (seed,marked) && response_rect_value(visible,b[1:4]...)==value || return nothing
        b==target && value!=marked && return nothing
        response_rect_value(frame,b[1:4]...)==(b==target ? seed : value) || return nothing
    end
    (;shape,pitch,hole,symmetries,examples)=projected
    small=(w,h).÷shape
    origin=(minimum(first,peers),minimum(b->b[2],peers))
    offset=hole.*(pitch.+small)
    all(o->response_rect_value(frame,(o.+offset)...,small...)==marked,[examples;[origin]]) || return nothing
    slots=guide_slots(shape,hole)
    # Separate the guide code from the actual ink, and retain alternative
    # orientations only when they induce the same two codes.
    codes=Set{Tuple{Int,Int}}()
    for symmetry in symmetries
        take=guide_order(slots,shape,symmetry)
        keep=unique(projected.guide[take[i]] for i in eachindex(slots) if projected.colors[i]==seed)
        fill=unique(projected.guide[take[i]] for i in eachindex(slots) if projected.colors[i]==marked)
        length(keep)==length(fill)==1 && only(keep)!=only(fill) || return nothing
        push!(codes,(only(keep),only(fill)))
    end
    length(codes)==1 || return nothing
    keep,fill=only(codes)
    return (;advance=event["event_id"],before=event["before_ref"],level=prior.levels_completed,
        game=prior.game_id,guid=prior.guid,tile=(w,h),shape,pitch,hole,seed,marked,keep,fill,symmetries)
end

function guide_order(slots,shape,symmetry)
    position=Dict(pt=>i for (i,pt) in enumerate(slots))
    return [position[orient_slot(pt,shape,symmetry)] for pt in slots]
end

function guide_bindings(template,frame,boxes)
    (;tile,shape,pitch,hole,seed,keep,fill,symmetries)=template
    tiles=Dict(b[1:2]=>b for b in boxes if b[3:4]==tile)
    slots=guide_slots(shape,hole)
    allocations=Dict{ResponseBox,Vector{NamedTuple}}()
    regions=NamedTuple[]
    marked_at=Dict{ResponseBox,Vector{Tuple{Pixel,Int}}}()
    length(tiles)>=length(slots) || return allocations
    orders=[guide_order(slots,shape,s) for s in symmetries]
    small=tile.÷shape
    for anchor in sort!(collect(keys(tiles)))
        origin=anchor.-first(slots).*pitch
        all(pt->haskey(tiles,origin.+pt.*pitch),slots) || continue
        cue=origin.+hole.*pitch
        marker=response_rect_value(frame,(cue.+hole.*small)...,small...)
        isnothing(marker) && continue
        guide=[response_rect_value(frame,(cue.+pt.*small)...,small...) for pt in slots]
        Set(guide)==Set((keep,fill)) || continue
        peers=[tiles[origin.+pt.*pitch] for pt in slots]
        # Only a slot marked under every surviving orientation can be
        # used to rebind the other ink of a neighbouring guide.
        symbols=[[guide[take[i]] for take in orders] for i in eachindex(peers)]
        for (box,codes) in zip(peers,symbols)
            all(==(fill),codes) || continue
            push!(get!(Vector{Tuple{Pixel,Int}},marked_at,box),(cue,marker))
        end
        push!(regions,(;origin,cue,marker,guide,peers,symbols))
    end
    # Contradictory direct claims must not disappear if one of their
    # regions cannot yet bind the complementary ink.
    all(allequal(last.(marks)) for marks in values(marked_at)) || return nothing
    used=Set{Pixel}()
    resolved=Set{Pixel}()
    for (;origin,cue,marker,guide,peers,symbols) in regions
        # The original seed can change. The same physical tile is one
        # variable, even when two regions give it different local roles.
        witnesses=Tuple{Pixel,Pixel,Int}[]
        for (box,codes) in zip(peers,symbols)
            all(==(keep),codes) || continue
            for (other,ink) in get(marked_at,box,())
                other!=cue && push!(witnesses,(box[1:2],other,ink))
            end
        end
        contrast=nothing
        base=seed
        if !isempty(witnesses)
            slot,other,base=minimum(witnesses)
            base!=marker && all(t->last(t)==base,witnesses) || return nothing
            all(b->b[5] in (base,marker),peers) || return nothing
            contrast=(;slot,other,base)
            push!(used,other)
        else
            marker!=seed && all(b->b[5] in (seed,marker),peers) || continue
        end
        push!(resolved,cue)
        for (box,codes) in zip(peers,symbols)
            allequal(codes) || return nothing
            desired=first(codes)==keep ? base : marker
            claim=(;template.advance,origin,cue,marker,guide,desired)
            isnothing(contrast) || (claim=merge(claim,(;contrast)))
            push!(get!(Vector{NamedTuple},allocations,box),claim)
        end
    end
    return issubset(used,resolved) ? allocations : nothing
end

# Only the most recent paid action can justify continuing a series in
# competition with an ordinary endpoint contrast. The tile and any strip
# must explain the entire change. A different destination proves nothing.
function guide_progress(rows,proposals)
    isempty(rows) && return nothing
    r=last(rows)
    r.command[1]==6 || return nothing
    for (box,claims) in proposals
        pulse_center(box)==r.command[2:3] || continue
        any(c->hasproperty(c,:contrast),claims) || continue
        x,y,w,h,value=box
        value==first(claims).desired || continue
        ink=response_rect_value(r.before,x,y,w,h)
        (isnothing(ink) || ink==value || (x,y,w,h,ink) ∉ r.left.boxes || box ∉ r.right.boxes) && continue
        residual=[e for e in r.edits if !(x<=e[1]<x+w && y<=e[2]<y+h)]
        length(residual)+w*h==length(r.edits) && !ismissing(slot_tick(r,residual)) || continue
        return (;r.event_id,box,ink)
    end
    return nothing
end

function transfer_guides!(offers,templates,frame,boxes;history=()->())
    isempty(templates) && return
    proposals=Dict{ResponseBox,Vector{NamedTuple}}()
    for source in sort(templates;by=t->t.advance)
        bindings=guide_bindings(source,frame,boxes)
        isnothing(bindings) && return
        for (box,claims) in bindings
            append!(get!(Vector{NamedTuple},proposals,box),claims)
        end
    end
    isempty(proposals) && return
    # Resolve all overlapping constraints jointly. A conflict invalidates
    # the combined test, even if the contested slot would not be clicked.
    all(claims->allequal(c.desired for c in claims),values(proposals)) || return
    selected=Dict(pulse_center(b)=>b for (b,claims) in proposals if b[5]!=first(claims).desired)
    linked=any(b->any(c->hasproperty(c,:contrast),proposals[b]),values(selected))
    rows=linked ? history() : ()
    touched=Set(r.command[2:3] for r in rows if r.command[1]==6)
    progress=guide_progress(rows,proposals)
    for (i,p) in pairs(offers)
        p.reason=="probe_visible_object" && isnothing(p.goal) && !hasproperty(p,:pulse_probe) || continue
        target=get(selected,p.candidate.point,nothing)
        isnothing(target) && continue
        transfer=proposals[target]
        probe=(;target,transfer,desired=first(transfer).desired,same_command=true)
        if any(c->hasproperty(c,:contrast),transfer) && p.candidate.point ∉ touched
            measured=!isnothing(progress) && target[3:5]==(progress.box[3:4]...,progress.ink) &&
                probe.desired==progress.box[5]
            probe=merge(probe,(;joint_slot=(;previous=measured ? progress : nothing)))
        end
        offers[i]=merge(p,(;pulse_probe=probe))
    end
end

function bind_guide_probes!(offers,outcomes,obs,index,cache,store;trials=(),before=nothing)
    isempty(outcomes) && return
    6 in obs.available_actions && obs.state=="NOT_FINISHED" || return
    any(p->p.reason=="probe_visible_object" && isnothing(p.goal),offers) || return
    templates=NamedTuple[]
    for o in outcomes
        o.result==:advancement && o.level<obs.levels_completed || continue
        source=get!(cache,o.event) do
            advance=experiment_event(store,o.event)
            advance["action"]["id"]==6 || return nothing
            advance["before_ref"]==o.before && advance["event_id"]==o.event || error("Detached guide source")
            response=experiment_entry(store,advance).observation
            response.guid==obs.guid && length(response.frames)>1 || return nothing
            prior=experiment_entry(store,experiment_event(store,o.before)).observation
            prior.levels_completed==o.level || error("Wrong guide level")
            d=read_public_decision(store,advance["command_ref"]*".json")
            guide_template(advance,prior,response,d)
        end
        !isnothing(source) && source.guid==obs.guid && source.game==obs.game_id &&
            source.level<obs.levels_completed && push!(templates,source)
    end
    isempty(templates) && return
    frame=last(obs.frames)
    function history()
        ids=response_sources(trials,before,(6,-1,-1);all_commands=true)
        return response_timeline(trials,ids,index)
    end
    transfer_guides!(offers,templates,frame,response_index!(index,frame).boxes;history)
end
