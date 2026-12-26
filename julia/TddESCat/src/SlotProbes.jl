# An advancing slot experiment can motivate a structurally homologous
# probe in a later scene. Neither a goal nor a route is copied between
# levels. Only untried representative points already admitted by the
# ordinary intervention path can receive this annotation.
const SLOT_PROBE_VERSION=3

# The greatest integer replication factor is the gcd of horizontal and
# vertical boundary offsets. Interior points supply no new constraint.
function slot_silhouette(group)
    left=minimum(first,group)
    top=minimum(c->c[2],group)
    shape=Set((x-left,y-top) for (x,y,_) in group)
    unit=0
    for (x,y) in shape
        (x-1,y) in shape || (unit=gcd(unit,x))
        (x+1,y) in shape || (unit=gcd(unit,x+1))
        (x,y-1) in shape || (unit=gcd(unit,y))
        (x,y+1) in shape || (unit=gcd(unit,y+1))
        unit==1 && break
    end
    cells=sort!(unique([(x÷unit,y÷unit) for (x,y) in shape]))
    length(cells)*unit^2==length(group) || error("Lossy silhouette reduction")
    return (;unit,cells,color=Int(first(group)[3]))
end

function slot_probe_source(proof,source)
    a=slot_preparation(proof)
    isnothing(a) && return nothing
    action=action_key(proof.action)
    action[1]==6 && source.game_id==proof.game && source.levels_completed==proof.level || return nothing
    fields=proof.fields
    box=fields[a.column].box
    from=fields[a.source].box
    axis=findall(i->box[i]!=from[i],1:2)
    length(axis)==1 && box_size(box)==box_size(from) || return nothing
    group=point_component(public_components(last(source.frames)),action[2:3])
    isnothing(group) && return nothing
    shape=slot_silhouette(group)
    # A uniform tile alone fails to distinguish actuator and operand.
    length(shape.cells)<(maximum(first,shape.cells)+1)*(maximum(last,shape.cells)+1) || return nothing
    return (;proof=proof.id,origin=proof.refs[end-1],advance=last(proof.refs),level=proof.level,
        source=action,shape,axis=only(axis),color=a.color,extent=box_size(box),
        cue=advancement_cue(proof,a,last(source.frames)))
end

function slot_probe_match(source,candidate,tiles)
    Int(first(candidate.support)[3])==source.shape.color || return nothing
    current=slot_silhouette(candidate.support)
    current.cells==source.shape.cells || return nothing
    # The observed motion determines the axis along which a click and
    # the distinctive slot can be aligned. This predicts no direction.
    transverse=3-source.axis
    seats=ResponseBox[]
    for b in tiles
        b[5]==source.color && b[3:4].*source.shape.unit==source.extent.*current.unit || continue
        b[transverse]<=candidate.point[transverse]<b[transverse]+b[transverse+2] && push!(seats,b)
    end
    isempty(seats) && return nothing
    return (;source.proof,source.origin,source.advance,source.level,source.source,source.axis,
        scale=(current.unit,source.shape.unit),target=candidate.point,seats)
end

# A changed actuator placement can invalidate the axis while preserving
# both the exact silhouette and a separately witnessed destination cue.
# Recheck every homologous role, including previously tried ones. A single
# aligned target only justifies the original explanation if an actuator
# lines up with an actual operand. If none does, preserve the same axis
# and require alignment to an independently evidenced destination.
function displaced_slot_roles(source,scene,tiles)
    roles=Dict{Pixel,NamedTuple}()
    isnothing(source.cue) && return roles
    candidates=Dict{Int,Vector{Pixel}}()
    for candidate in scene
        Int(first(candidate.support)[3])==source.shape.color || continue
        role=slot_silhouette(candidate.support)
        role.cells==source.shape.cells || continue
        push!(get!(Vector{Pixel},candidates,role.unit),candidate.point)
    end
    for (unit,points) in candidates
        scaled=source.extent.*unit
        any(x->x%source.shape.unit!=0,scaled) && continue
        shape=scaled.÷source.shape.unit
        goal=aligned_goal(source,shape,tiles)
        isnothing(goal) && continue
        transverse=3-source.axis
        aligned(p,q)=q[transverse]<=p[transverse]<q[transverse]+shape[transverse]
        by_goal=any(p->any(q->aligned(p,q),goal.targets),points)
        by_goal && any(p->any(q->aligned(p,q),goal.start),points) && continue
        seats=[b for b in tiles if b[3:4]==shape && b[5]==source.color]
        for target in points
            displaced=(;source.cue,goal.targets)
            if by_goal
                matched=filter(q->aligned(target,q),goal.targets)
                isempty(matched) && continue
                displaced=merge(displaced,(;matched))
            end
            roles[target]=(;source.proof,source.origin,source.advance,source.level,source.source,source.axis,
                scale=(unit,source.shape.unit),target,seats,displaced)
        end
    end
    return roles
end

function slot_reopen(offers,ready;repaint=false)
    isempty(ready) && return String[]
    result=String[]
    measured=String[]
    endpoint=false
    for p in offers
        if p.question in ready
            ordinary=(p.source==:intervention && p.reason in ("probe_visible_object","distinguish_uncovered_coordinate")) ||
                (p.source==:experiment && p.reason=="distinguish_public_experiment")
            !p.control && !hasproperty(p,:slot_probes) && !hasproperty(p,:pulse_probe) &&
                !hasproperty(p,:permutation_probe) && !hasproperty(p,:common_probe) &&
                !hasproperty(p,:operational_probe) || return String[]
            if !ordinary
                repaint && p.source==:endpoint && p.reason=="test_endpoint_transform" &&
                    p.unit==:controlled_contrast && !hasproperty(p,:endpoint_repetition) || return String[]
                endpoint=true
            end
        elseif !hasproperty(p,:permutation_probe)
            if repaint
                (hasproperty(p,:slot_probes) || p.control) && continue
                probe=get(p,:pulse_probe,(;))
                if hasproperty(probe,:joint_slot)
                    push!(result,p.question)
                    isnothing(probe.joint_slot.previous) || push!(measured,p.question)
                elseif hasproperty(probe,:transform)
                    push!(result,p.question)
                end
            elseif any(r->hasproperty(r,:displaced),get(p,:slot_probes,()))
                push!(result,p.question)
            end
        end
    end
    return sort!(unique!(endpoint ? measured : result))
end

function bind_slot_probes!(offers,outcomes,obs,trials,before,index,cache,read_entry;composition=false,scene=nothing)
    isempty(outcomes) && return
    6 in obs.available_actions && obs.state=="NOT_FINISHED" || return
    sources=NamedTuple[]
    for o in outcomes
        hasproperty(o,:slot_preparation) || continue
        proof=o.slot_progress
        proof.game==obs.game_id && proof.level<obs.levels_completed && proof.action["id"]==6 || continue
        last(proof.refs)==o.event && proof.refs[end-1]==o.before ||
            error("Slot hypothesis lost its actual preparation")
        source=get!(cache,proof.id) do
            entry=read_entry(o.before)
            entry.event["event_id"]==o.before || error("Detached slot experiment")
            entry.observation.guid==obs.guid ? slot_probe_source(proof,entry.observation) : nothing
        end
        isnothing(source) || push!(sources,source)
    end
    isempty(sources) && return
    prefix=response_sources(trials,before,(6,-1,-1);all_commands=true)
    tried=Set(action_key(trials[i].action) for i in prefix)
    if composition && !isempty(prefix) && any(s->!isnothing(s.cue),sources)
        rows=response_timeline(trials,prefix,index)
        bind_permutation_plans!(offers,sources,rows,last(obs.frames),index,tried)
    end
    tiles=response_index!(index,last(obs.frames)).boxes
    isnothing(scene) && (scene=intervention_scene(last(obs.frames),public_components(last(obs.frames))))
    displaced=[displaced_slot_roles(s,scene,tiles) for s in sources]
    for (i,offer) in pairs(offers)
        offer.reason=="probe_visible_object" && action_key(offer.action) ∉ tried || continue
        probes=NamedTuple[]
        for (source,alternative) in zip(sources,displaced)
            probe=slot_probe_match(source,offer.candidate,tiles)
            isnothing(probe) && (probe=get(alternative,offer.candidate.point,nothing))
            isnothing(probe) || push!(probes,probe)
        end
        isempty(probes) || (offers[i]=merge(offer,(;slot_probes=sort!(probes;by=p->p.proof))))
    end
end
