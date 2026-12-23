# Reuse a paid repair of a member concept only if it spells the *entire*
# strip change. The calibrated cost is an independent test, not the mask
# constructor. A failed match leaves the original displacement available.
function motion_member_route(frame,t,forecast,before,action)
    isnothing(forecast) && return nothing
    forecast.before==before && forecast.action==action || error("Member motion on another action")
    studies=get(forecast,:reopenings,())
    any(s->hasproperty(s,:reuse) && s.status=="reopened",studies) || return nothing
    motion=t.meter_motion
    b=motion.binding
    value=read_meter(frame,b)
    !isnothing(value) && value>motion.cost>0 || return nothing
    cells=meter_support(b,value)
    parent=member_root(cells,size(frame,2))
    pos=findfirst(r->r.parent==parent,forecast.readings)
    isnothing(pos) && return nothing
    r=forecast.readings[pos]
    # Independent methods can agree here by accident. Keep their separate
    # votes; do not attribute a mixed proof to just one of them.
    length(r.proofs)==1 && r.model.ink==b.face.fill && r.model.target==b.blank &&
        r.partition.size==length(cells) || return nothing
    p=only(r.proofs)
    hasproperty(p,:revision) || return nothing
    s=only(s for s in studies if s.definition==p.definition)
    s.status=="reopened" && hasproperty(s,:reuse) || return nothing
    p.revision==semantic_hash(s) && p.definition==semantic_hash(r.model) &&
        r.reader==semantic_hash([before,action,parent,r.partition,r.proofs]) ||
        error("Changed member motion reader")
    mask=member_split(cells,member_distances(frame,cells),r.model)
    !isnothing(mask) && member_partition(frame,cells,mask,before)==r.partition || return nothing
    changes=[(x,y) for (x,y,_) in cells[mask]]
    changes==meter_pixels(b,value,value-motion.cost) || return nothing
    sources=String[]
    origins=Dict{String,String}()
    evidence=String[s.reuse.method]
    for row in Iterators.flatten((s.sources,s.failures))
        for (ref,group) in zip((row.before,row.event),row.groups)
            isnothing(group) && return nothing
            get!(origins,ref,group)==group || error("Changed member motion group")
        end
        push!(sources,row.before,row.event)
        push!(evidence,row.id,member_area_key(row.event))
    end
    sort!(unique!(sources))
    sort!(unique!(evidence))
    box=b.face.box
    return (;r.reader,p.definition,p.revision,s.reuse.method,changes,ink=r.model.target,
        sources,evidence,origins=[origins[r] for r in sources],
        translated=length(changes)+2*length(t.role),repainted=box.width*box.height)
end

function check_motion_member(index,route)
    isnothing(route) && return
    owner=get(index.owners,route.method,nothing)
    !isnothing(owner) && owner.origin.kind==:member_method &&
        owner.origin.data.definition==route.definition && route.method==member_method_key(owner.origin.data) &&
        route.method in route.evidence && isdisjoint(route.evidence,index.invalid) &&
        isdisjoint(route.sources,index.invalid) && all(id->haskey(index.owners,id),route.evidence) ||
        error("Lost paid member motion source")
    return nothing
end

function member_motion_separate(same,route)
    # The translated example may be disjoint while its new strip reader
    # shares an ancestor with the first prediction.
    isnothing(route) && return true
    return isdisjoint(route.origins,same)
end

motion_row_scope(scope,method,route)=isnothing(route) ? motion_forecast_scope(scope,method) :
    semantic_hash(["metered-frame",method,scope,route.definition])

# Verify the method at the point of its original use, before incorporating
# the new result. A later withdrawal cannot rewrite a paid choice.
function verify_member_motion!(index,obs,forecast,event,decision)
    for c in get(decision,"question_contracts",())
        use=get(c,"control_use",nothing)
        isnothing(use) && continue
        application=get(use,"application",nothing)
        isnothing(application) && continue
        target=use["definition"]["target"]
        motion=target["meter_motion"]
        b=motion["binding"]
        f=b["face"]
        box=f["box"]
        window=Window(box["x"],box["y"],box["width"],box["height"])
        face=MeterFace(window,f["fill"],f["rim"],f["source"])
        binding=MeterBinding(face,b["blank"],b["from_end"],b["calibrated_at"])
        t=(;role=target["role"],meter_motion=(;binding,cost=motion["cost"]))
        route=motion_member_route(last(obs.frames),t,forecast,event["before_ref"],event["action"])
        check_motion_member(index,route)
        rows=application["rows"]
        length(rows)==2 && !haskey(first(rows),"member") &&
            haskey(last(rows),"member")==!isnothing(route) &&
            semantic_hash(get(last(rows),"member",nothing))==semantic_hash(route) &&
            motion_row_scope(use["scope"],"displacement",route)==last(rows)["scope"] ||
            error("Restored another member motion")
        recheck=get(decision,"motion_application_version",0)==3 && needs_motion_repaint(rows)
        haskey(application,"repaint")==recheck || error("Missing or unrequested disjoint projection")
        if !isnothing(route)
            origin=Tuple(target["binding"]["point"])
            goal=Tuple(target["destination"])
            frame=last(obs.frames)
            rebuilt=projected_motion_frame(frame,t.role,origin,goal,t.meter_motion;member=route)
            !isnothing(rebuilt) && content_hash(vec(rebuilt.frame))==last(rows)["prediction"] ||
                error("Member motion does not reconstruct the sealed frame")
            if recheck
                extra=application["repaint"]
                plain=projected_motion_frame(frame,t.role,origin,goal,t.meter_motion)
                !isnothing(plain) && plain.frame==rebuilt.frame &&
                    !haskey(extra,"member") && extra["scope"]==motion_forecast_scope(use["scope"],"displacement") &&
                    all(k->extra[k]==last(rows)[k],("from","to","origins","sources","method","debit","prediction")) ||
                    error("A reprojected frame borrowed its member source")
            end
        end
        candidates=map(rows) do row
            prior=row["prior"]
            score=(;method=row["method"],prior=(;status=Symbol(prior["status"]),groups=prior["groups"]))
            haskey(row,"member") ? merge(score,(member=route,)) : score
        end
        preferred_motion_method(candidates)==application["preferred"] || error("Changed member method preference")
    end
    return nothing
end
