# A calibrated strip is an input to a *new* transition, never a reason to
# relax equality on an old grant. The static part is reversible: the strip
# and its complete cross sections reconstruct every input and output pixel.
function metered_scene(obs,meter)
    frame=copy(last(obs.frames))
    render_meter!(frame,meter,meter_length(meter.face.box)) || return nothing
    return semantic_hash([obs.levels_completed,size(frame),content_hash(vec(frame)),sort(obs.available_actions)])
end

function metered_context(obs,meter)
    scene=metered_scene(obs,meter)
    isnothing(scene) && return nothing
    return (;obs.game_id,obs.guid,scene,previous=action_key(obs.action),history=nothing)
end

function control_input_context(d,obs,history=nothing)
    m=get(d.target,:meter_motion,nothing)
    isnothing(m) && return control_use_context(obs,history)
    d.owner==:spatial && isempty(d.ports) && isnothing(history) || return nothing
    input=read_meter(last(obs.frames),m.binding)
    !isnothing(input) && input>m.cost>0 || return nothing
    return metered_context(obs,m.binding)
end

function projected_motion_frame(frame,role,start,finish,m;member=nothing)
    input=read_meter(frame,m.binding)
    !isnothing(input) && input>m.cost>0 && !isempty(role) && start!=finish || return nothing
    b=m.binding.face.box
    background=nothing
    for (x,y,c) in role
        i,j=start .+ (x,y)
        u,v=finish .+ (x,y)
        for (a,d) in ((i,j),(u,v))
            checkbounds(Bool,frame,d+1,a+1) || return nothing
            b.x-1<=a<=b.x+b.width && b.y-1<=d<=b.y+b.height && return nothing
        end
        frame[j+1,i+1]==c || return nothing
        floor=frame[v+1,u+1]
        isnothing(background) && (background=floor)
        c!=floor==background || return nothing
    end
    predicted=copy(frame)
    for (dx,dy,c) in role
        predicted[start[2]+dy+1,start[1]+dx+1]=background
        predicted[finish[2]+dy+1,finish[1]+dx+1]=c
    end
    if isnothing(member)
        render_meter!(predicted,m.binding,input-m.cost) || return nothing
    else
        member.ink==m.binding.blank && member.changes==meter_pixels(m.binding,input,input-m.cost) ||
            error("Member writes beyond the calibrated debit")
        for (x,y) in member.changes
            predicted[y+1,x+1]=member.ink
        end
        read_meter(predicted,m.binding)==input-m.cost || error("Wrong member debit")
    end
    return (;input,expected=input-m.cost,frame=predicted)
end

function metered_result(role,start,finish,m,before,after)
    prediction=projected_motion_frame(last(before.frames),role,start,finish,m)
    isnothing(prediction) && return nothing
    frame=last(after.frames)
    observed=read_meter(frame,m.binding)
    complete=length(after.frames)==1 && before.state==after.state=="NOT_FINISHED" &&
        before.game_id==after.game_id && before.guid==after.guid &&
        before.levels_completed==after.levels_completed && sort(before.available_actions)==sort(after.available_actions) &&
        frame==prediction.frame && exposed_mover(last(before.frames),frame,role,start,finish)
    return (;prediction.input,prediction.expected,observed,complete)
end

function metered_calibration(m,rows,samples)
    met=m.binding
    face=met.face
    b=face.box
    meter_length(b)>=4meter_thickness(b)>0 && allunique((face.fill,face.rim,met.blank)) || return false
    i=findfirst(r->r["event_id"]==face.source,rows)
    j=findfirst(r->r["event_id"]==met.calibrated_at,rows)
    (isnothing(i) || isnothing(j) || i>=j) && return false
    read_meter(last(samples[i].frames),met)==meter_length(b) || return false
    for k in i+1:j
        strips=[meter_strips(f,face) for f in (last(samples[k-1].frames),samples[k].frames...)]
        binding=calibrate_meter(face,strips,rows[k]["event_id"])
        isnothing(binding) || return k==j && binding==met
    end
    return false
end

# The training set includes an exposed motion at this very site under a
# different reading, plus a displaced origin. All comparable trials in the
# contiguous prefix have to agree. A reset never counts as a transition.
function replicated_metered_motion(d,rows,samples,witnesses)
    t=d.target
    m=t.meter_motion
    metered_calibration(m,rows,samples) || return false
    seen_here=false
    seen_elsewhere=false
    readings=Set{Int}()
    origin=t.binding.point
    delta=t.destination .- origin
    current=last(samples)
    input=read_meter(last(current.frames),m.binding)
    isnothing(projected_motion_frame(last(current.frames),t.role,origin,t.destination,m)) && return false
    events=Set(witnesses)
    for i in 3:length(samples)
        rows[i]["event_id"] in events || continue
        before,after=samples[i-1],samples[i]
        start=locate_role(last(before.frames),t.role)
        isnothing(start) && return false
        result=metered_result(t.role,start,start .+ delta,m,before,after)
        (isnothing(result) || !result.complete) && return false
        push!(readings,result.input)
        if start==origin
            seen_here |= result.input!=input && metered_scene(before,m.binding)==d.context.scene
        else
            seen_elsewhere=true
        end
    end
    return seen_here && seen_elsewhere && length(readings)>=2
end

function metered_prefix(use,store,before_ref,cutoff)
    uses=Dict{String,NamedTuple}("prefix"=>merge(use,(;before_ref,cutoff)))
    freeze_spatial_replications!(uses,store)
    return uses["prefix"].replication
end

function supported_meter_motion(visual,obs,t,id)
    landing=Tuple(footprint(last(obs.frames),t.role,t.destination))
    isempty(landing) && return nothing
    result=nothing
    for (key,meter) in visual.meters
        binding=meter.binding
        meter_identity(binding)==key || continue
        value=read_meter(last(obs.frames),binding)
        isnothing(value) && continue
        cost=nothing
        consistent=true
        for row in meter.dynamics.local_rows
            row.action==id && row.moved && row.patch==landing || continue
            spent=row.before-row.after
            isnothing(cost) && (cost=spent)
            if !(0<cost==spent<value && row.after>0)
                consistent=false
                break
            end
        end
        consistent && !isnothing(cost) || continue
        isnothing(result) || return nothing
        result=(;binding,cost)
    end
    return result
end

function metered_spatial_use(index,model,visual,obs,ordinary,prefix)
    (isnothing(ordinary) || !isnothing(ordinary.grant) || haskey(index.owners,ordinary.scope) ||
        ordinary.scope in index.invalid || isempty(visual.meters) || obs.action["id"] in (0,7)) && return ordinary
    d=ordinary.definition
    t=d.target
    id=d.action["id"]
    isempty(t.orientations) && isnothing(t.orientation) &&
        any(r->r.after==t.destination,get(model.trials,(t.binding.point,id),())) &&
        live_spatial_target(model,visual,obs,t.binding,id,t.destination,nothing) || return ordinary
    m=supported_meter_motion(visual,obs,t,id)
    isnothing(m) && return ordinary
    context=metered_context(obs,m.binding)
    definition=merge(d,(;context,target=merge(t,(meter_motion=m,))))
    training=[ordinary.training;m.binding.face.source;m.binding.calibrated_at]
    isdisjoint(training,index.invalid) || return ordinary
    use=proposed_control_use(index,definition,training)
    isnothing(use) && return ordinary
    # A direct revisit must retain the original proof, just like a posted
    # service. New observations go in the separate, freshly frozen prefix.
    if !isnothing(use.grant)
        saved=index.owners[use.scope].origin.spatial_use
        issubset(model.role_reads,saved.training) && isdisjoint(saved.training,index.invalid) || return ordinary
        use=bind_motion_return(index,merge(use,(training=copy(saved.training),)),saved)
        isnothing(use) && return ordinary
    end
    proof=prefix(use)
    (isnothing(proof) || !isdisjoint(proof.reads,index.invalid)) && return ordinary
    return merge(use,(metered_proof=proof,))
end

# Bounded diagnostic. Remove only an otherwise live permission before
# constructing offers. Both the original grant and every observation survive.
function eligible_metered_prefix!(excluded,use,sequence,proof,index)
    (isnothing(sequence) || isnothing(proof) || isnothing(use.grant) || use.grant.sequence!=sequence) && return proof
    isdisjoint(proof.reads,index.invalid) && proof.scope==use.scope &&
        use.grant==active_control_grant(index,use.scope) || return nothing
    row=(;use.scope,use.grant,proof)
    hasproperty(use,:return_receipt) && (row=merge(row,(;use.return_receipt)))
    row in excluded || push!(excluded,row)
    return nothing
end
