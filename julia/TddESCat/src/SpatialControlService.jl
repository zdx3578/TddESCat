# Re-proposing an already granted command and validating a measured displacement
# are separate services. Only an exact, still-live scope can carry a grant.
const EXACT_SPATIAL_CONTROL="spatial-control-context-v1"
const REVISIT_SPATIAL_CONTROL="revisit_authorized_spatial_transition"
const TEST_SPATIAL_CONTROL="validate_measured_spatial_transition"

include("MotionExperiments.jl")

function retained_spatial_use(use)
    d=use.definition
    d.owner==:spatial && d.action["id"] in 1:5 && isempty(d.ports) &&
        hasproperty(d,:context) && hasproperty(d.target,:binding) || return nothing
    saved=(;definition=deepcopy(d),training=copy(use.training))
    origin=get(use,:origin,nothing)
    if get(use,:participation,nothing)==:dispatch && hasproperty(origin,:motion_experiment)
        request=origin.motion_experiment
        if request.phase==:validate_return && hasproperty(d.target,:meter_motion)
            return merge(saved,(motion_experiment=deepcopy(request),))
        end
    end
    return saved
end

function spatial_control_watches(d,retained,ref=nothing)
    existing=recheck_watches(d)
    isnothing(retained) && return existing
    if hasproperty(retained,:motion_experiment)
        existing=(existing...,(kind=:interest,space=MOTION_EXPERIMENT,pattern=(retained.motion_experiment.law,)),
            (kind=:interest,space=MOTION_EXPERIMENT,pattern=(ref,)))
    end
    key=response_digest(d.context)
    return (existing...,(kind=:interest,space=EXACT_SPATIAL_CONTROL,pattern=(key,)))
end

function live_spatial_target(model,visual,obs,binding,action,destination,orientation)
    action in obs.available_actions && action in 1:5 || return false
    here=binding.point
    frame=last(obs.frames)
    # Contact, meters and unknown poses cannot be smuggled into a motion-only
    # experiment. A known local stop or incompatible response also vetoes it.
    destination in keys(visual.targets) && return false
    patch=footprint(frame,model.role,destination)
    isempty(patch) && return false
    motion=motion_evidence(model,here,action,frame,obs.action["id"];current=true,orientation=binding.orientation)
    if motion.status!=:untested
        motion.status in (:witnessed,:conditional_motion) && destination==motion.point &&
            (isnothing(orientation) || orientation==motion.orientation) || return false
    end
    meters=visual_meter_model(visual)
    values=resource_readings(meters,frame)
    isnothing(values) && return false
    return !any(resource_blocks(scope,action,here,Tuple(patch),last(r),values)
        for (scope,r) in zip(meters.scopes,values))
end

function rebind_spatial_grant(index,scope,model,visual,obs,binding,context,cutoff,prefix=nothing)
    grant=active_control_grant(index,scope)
    (isnothing(grant) || grant.sequence>cutoff) && return nothing
    owner=index.owners[scope].origin
    saved=get(owner,:spatial_use,nothing)
    isnothing(saved) && return nothing
    d=saved.definition
    d.context==context && d.owner==:spatial && response_digest(d)==scope || return nothing
    t=d.target
    t.role==model.role && t.orientations==model.orientations && t.binding==binding || return nothing
    # The immutable validation must still have a complete source path.
    # Never concatenate partial aliases after a withdrawal.
    reads=saved.training
    issubset(model.role_reads,reads) && !isempty(reads) && isdisjoint(reads,index.invalid) &&
        any(p->issubset(reads,p) && isdisjoint(p,index.invalid),owner.proof_paths) || return nothing
    id=d.action["id"]
    live_spatial_target(model,visual,obs,binding,id,t.destination,t.orientation) || return nothing
    expected=if !isnothing(t.signal)
        t.signal.field==visual.field || return nothing
        v=t.signal.expected
        VisualValue(v.width,v.height,parse(UInt64,v.mask),v.pigment)
    end
    origin=(;id,reason=REVISIT_SPATIAL_CONTROL,role=binding.point,t.destination,frontier=t.destination,expected,reads=copy(reads))
    isnothing(t.orientation) || (origin=merge(origin,(pose=(before=binding.orientation,after=t.orientation),)))
    use=if hasproperty(t,:meter_motion)
        !isnothing(prefix) && d.context==control_input_context(d,obs) &&
            supported_meter_motion(visual,obs,t,id)==t.meter_motion || return nothing
        current=bind_motion_return(index,(;scope,definition=d,training=copy(reads),grant),saved)
        isnothing(current) && return nothing
        proof=prefix(current)
        !isnothing(proof) && isdisjoint(proof.reads,index.invalid) || return nothing
        merge(current,(metered_proof=proof,))
    else
        spatial_control_use(index,model,origin,visual.field,obs)
    end
    !isnothing(use) && use.scope==scope && use.grant==grant && use.training==reads || return nothing
    return (;use,origin,witness=grant.event)
end

function measured_motion_offer(index,model,visual,obs,binding,id,read_motion)
    offsets=get(model.offsets,id,nothing)
    (isnothing(offsets) || length(offsets)!=1 || !isempty(model.orientations)) && return nothing
    delta,refs=only(offsets)
    (isempty(refs) || delta==(0,0)) && return nothing
    i=findfirst(ref->haskey(model.motion_contexts,ref) && ref ∉ index.invalid,refs)
    isnothing(i) && return nothing
    witness=refs[i]
    source=model.motion_contexts[witness]
    source.previous_action==7 && return nothing
    prior=source.frame
    old=locate_role(prior,model.role)
    isnothing(old) && return nothing
    destination=binding.point .+ delta
    live_spatial_target(model,visual,obs,binding,id,destination,nothing) || return nothing
    frame=last(obs.frames)
    size(frame)==size(prior) && footprint(frame,model.role,destination)==footprint(prior,model.role,old .+ delta) ||
        return nothing
    expected=if !isnothing(visual.field)
        value=visual_value(frame,visual.field)
        !isnothing(value) && value==visual_value(prior,visual.field) || return nothing
        value
    end
    reads=sort!(unique([model.role_reads;source.before;witness]))
    isdisjoint(reads,index.invalid) || return nothing
    origin=(;id,reason=TEST_SPATIAL_CONTROL,role=binding.point,destination,frontier=destination,expected,reads)
    use=spatial_control_use(index,model,origin,visual.field,obs)
    # A known grant is never rediscovered through an approximate offset.
    (isnothing(use) || haskey(index.owners,use.scope) || use.scope in index.invalid) && return nothing
    # Read the paid motion only after checking all current, inexpensive guards.
    trial=read_motion(witness,source.before)
    isnothing(trial) && return nothing
    before,moved=trial
    before.action["id"]==source.previous_action && id in before.available_actions && last(before.frames)==prior &&
        moved.game_id==obs.game_id && moved.guid==obs.guid && moved.levels_completed==obs.levels_completed &&
        moved.action==Dict("id"=>id) && receipt_query_boundary(before,moved).history==:continuous || return nothing
    poses=[locate_role(f,model.role) for f in moved.frames]
    !isempty(poses) && all(p->p==old || p==old .+ delta,poses) && last(poses)==old .+ delta &&
        exposed_mover(prior,last(moved.frames),model.role,old,last(poses)) || return nothing
    isnothing(expected) || visual_value(last(moved.frames),visual.field)==expected || return nothing
    return (;use,origin,witness)
end

function spatial_control_services(index,model,visual,obs,cutoff,existing,read_motion;prefix=nothing,
                                  before_ref=nothing,remaining=0)
    rows=NamedTuple[]
    (isnothing(model) || isnothing(visual) || obs.action["id"] in (0,7) || obs.state!="NOT_FINISHED" ||
        length(unique(model.role_reads))<2+length(model.orientations)) && return rows
    binding=spatial_binding(last(obs.frames),model)
    binding isa NamedTuple || return rows
    offered=Set{Int}()
    isnothing(existing) || push!(offered,existing.id)
    function revisit(context)
        isnothing(context) && return
        key=response_digest(context)
        postings=get(index.watches,(:interest,EXACT_SPATIAL_CONTROL,1,key),())
        for scope in sort!(collect(String,postings))
            restored=rebind_spatial_grant(index,scope,model,visual,obs,binding,context,cutoff,prefix)
            isnothing(restored) && continue
            restored.origin.id in offered && continue
            push!(rows,restored)
            push!(offered,restored.origin.id)
        end
    end
    revisit(control_use_context(obs))
    if !isnothing(prefix)
        for key in sort!(collect(keys(visual.meters)))
            revisit(metered_context(obs,visual.meters[key].binding))
        end
    end
    paired=!isnothing(prefix) && !isnothing(before_ref) && !isnothing(remaining) && remaining>=2
    inverse=paired ? return_experiment(index,model,visual,obs,binding,before_ref,cutoff,read_motion) : nothing
    if !isnothing(inverse) && !any(row->row.origin.id==inverse.origin.id,rows)
        push!(rows,inverse)
        push!(offered,inverse.origin.id)
    end
    for id in sort(obs.available_actions)
        (id in 1:5 && id ∉ offered) || continue
        candidate=measured_motion_offer(index,model,visual,obs,binding,id,read_motion)
        isnothing(candidate) && continue
        if paired && remaining>=3 && isnothing(inverse)
            candidate=motion_experiment(candidate,index,model,visual,obs,before_ref,read_motion,prefix)
        end
        push!(rows,candidate)
    end
    return rows
end
