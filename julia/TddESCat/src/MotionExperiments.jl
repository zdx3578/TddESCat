# A paid, reversible approach gives a short-lived chance to check a motion
# under another resource reading and then revisit its *original* scope.
# The inverse is an experiment with its own ticket, never a borrowed grant.
const MOTION_EXPERIMENT="metered-return-experiment-v1"

function motion_experiment(offer,index,model,visual,obs,before_ref,read_motion,prefix)
    d=offer.use.definition
    t=d.target
    action=obs.action
    id=action["id"]
    id in 1:5 && id in obs.available_actions && id!=offer.origin.id || return offer
    source=get(model.motion_contexts,before_ref,nothing)
    isnothing(source) && return offer
    source.previous_action ∉ (0,7) && isdisjoint((before_ref,source.before),index.invalid) || return offer
    # Discard non-inverses and ambiguous poses before loading the paid pair,
    # and check for a same-site trial before reading the whole prefix.
    spatial_binding(source.frame,model)==(point=t.destination,orientation=1) || return offer
    any(r->r.after==t.destination,get(model.trials,(t.binding.point,offer.origin.id),())) || return offer
    m=supported_meter_motion(visual,obs,t,offer.origin.id)
    isnothing(m) && return offer
    input=read_meter(last(obs.frames),m.binding)
    !isnothing(input) && input>3m.cost || return offer
    law=response_digest([obs.game_id,obs.guid,obs.levels_completed,t.role,d.action,action,
        t.destination .- t.binding.point,m])
    isempty(get(index.watches,(:interest,MOTION_EXPERIMENT,1,law),())) || return offer
    trial=read_motion(before_ref,source.before)
    isnothing(trial) && return offer
    a,b=trial
    a.action["id"]==source.previous_action && last(a.frames)==source.frame && b.action==action &&
        a.guid==b.guid==obs.guid && a.game_id==b.game_id==obs.game_id && b.frames==obs.frames &&
        b.levels_completed==obs.levels_completed && sort(b.available_actions)==sort(obs.available_actions) &&
        receipt_query_boundary(a,b).history==:continuous || return offer
    previous=metered_result(t.role,t.destination,t.binding.point,m,a,b)
    !isnothing(previous) && previous.complete && previous.observed==input || return offer
    isnothing(t.signal) || visual_control_value(visual_value(source.frame,t.signal.field))==t.signal.expected || return offer
    ordinary=merge(offer.use,(training=sort!(unique([offer.use.training;source.before;before_ref])),))
    use=metered_spatial_use(index,model,visual,obs,ordinary,prefix)
    hasproperty(use,:metered_proof) && isnothing(use.grant) && !haskey(index.owners,use.scope) &&
        use.scope ∉ index.invalid || return offer
    request=(;version=2,phase=:validate_return,seed=source.before,turn=before_ref,reverse=copy(action),law,input)
    origin=merge(offer.origin,(reads=copy(use.training),motion_experiment=request))
    return (;use,origin,offer.witness)
end

function return_experiment(index,model,visual,obs,binding,before_ref,cutoff,read_motion)
    # Only the original primary reader, at its first confirmed receipt, can
    # open the inverse. Pending aliases and replays on another input cannot.
    postings=get(index.watches,(:interest,MOTION_EXPERIMENT,1,before_ref),())
    for scope in sort!(collect(String,postings))
        owner=get(index.owners,scope,nothing)
        isnothing(owner) && continue
        saved=get(owner.origin,:spatial_use,nothing)
        request=get(something(saved,(;)),:motion_experiment,nothing)
        isnothing(request) && continue
        grant=active_control_grant(index,scope)
        !isnothing(grant) && grant.event==before_ref && grant.sequence==cutoff &&
            grant.before==request.turn && request.phase==:validate_return || continue
        if request.version>=2
            pending=motion_request(index,before_ref)
            !isnothing(pending) && pending.grant==grant.id && pending.intent==request &&
                pending.id ∉ index.invalid && !haskey(index.owners,motion_return_key(grant.id)) || continue
        end
        d=saved.definition
        t=d.target
        m=t.meter_motion
        destination=t.binding.point
        id=request.reverse["id"]
        d.action==obs.action && response_digest(d)==scope && t.destination==binding.point &&
            t.role==model.role && isempty(model.orientations) && d.context.previous==action_key(request.reverse) &&
            issubset(model.role_reads,saved.training) && isdisjoint(saved.training,index.invalid) &&
            live_spatial_target(model,visual,obs,binding,id,destination,nothing) || continue
        trial=read_motion(before_ref,request.turn)
        isnothing(trial) && continue
        a,b=trial
        b.frames==obs.frames && b.action==d.action && b.guid==obs.guid && b.game_id==obs.game_id &&
            b.levels_completed==obs.levels_completed && sort(b.available_actions)==sort(obs.available_actions) &&
            receipt_query_boundary(a,b).history==:continuous && d.context==control_input_context(d,a) || continue
        first_leg=metered_result(t.role,destination,t.destination,m,a,b)
        !isnothing(first_leg) && first_leg.complete && first_leg.input==request.input &&
            first_leg.observed>2m.cost || continue
        predicted=projected_motion_frame(last(obs.frames),t.role,binding.point,destination,m)
        isnothing(predicted) && continue
        reconstructed=copy(predicted.frame)
        render_meter!(reconstructed,m.binding,request.input) && last(a.frames)==reconstructed || continue
        expected=if !isnothing(t.signal)
            t.signal.field==visual.field || continue
            value=visual_value(last(obs.frames),visual.field)
            visual_control_value(value)==t.signal.expected || continue
            value
        end
        reads=sort!(unique([model.role_reads;request.seed;request.turn;before_ref]))
        isdisjoint(reads,index.invalid) || continue
        experiment=(;version=request.version,phase=:restore_input,request,scope,grant=grant.id,event=before_ref,
            expected=predicted.expected)
        origin=(;id,reason=TEST_SPATIAL_CONTROL,role=binding.point,destination,frontier=destination,expected,reads,
            motion_experiment=experiment)
        use=spatial_control_use(index,model,origin,visual.field,obs)
        (isnothing(use) || haskey(index.owners,use.scope) || use.scope in index.invalid) && continue
        return (;use,origin,witness=request.turn)
    end
    return nothing
end

function motion_phase(p)
    service=get(p,:spatial_service,nothing)
    isnothing(service) && return nothing
    experiment=get(service.origin,:motion_experiment,nothing)
    return isnothing(experiment) ? nothing : experiment.phase
end
