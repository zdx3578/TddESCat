struct VisualTransition
    before::VisualValue
    after::VisualValue
    event::String
    clock_reads::Tuple
end

VisualTransition(before,after,event) = VisualTransition(before,after,event,())
visual_transition_reads(rows) = unique(r for row in rows for r in (row.event,row.clock_reads...))

struct VisualContact
    point::Pixel
    phase::Int
    action_phase::Int
    patch::Tuple
    transition::VisualTransition
end

struct VisualStep
    from::Pixel
    to::Pixel
    signal_before::VisualValue
    signal_after::Union{Nothing,VisualValue}
    action::Int
    minimum_charge::Tuple
    contact::Union{Nothing,Symbol}
end

struct VisualContinuation
    steps::Vector{VisualStep}
    reason::String
    frontier::Pixel
    reads::Vector{String}
    contact_plan::Union{Nothing,NamedTuple}
    effect_gain::Int
    confirmed_preparation::Union{Nothing,NamedTuple}
end

VisualContinuation(steps,reason,frontier,reads,contact_plan,effect_gain) =
    VisualContinuation(steps,reason,frontier,reads,contact_plan,effect_gain,nothing)

mutable struct VisualControl
    field::Union{Nothing,VisualField}
    targets::Dict{Pixel,VisualSite}
    matched::Set{Pixel}
    detached::Set{Pixel}
    site_status::Dict{Pixel,String}
    site_entries::Dict{Pixel,String}
    contact_samples::Vector{ContactSample}
    goal_samples::Vector{GoalSample}
    site_completions::Dict{String,NamedTuple}
    attempt_epoch::Int
    reads::Vector{String}
    changes::Dict{Tuple,Vector{VisualTransition}}
    contacts::Vector{VisualContact}
    scene::SceneMemory
    boundary_rules::Dict{UInt8,Vector{BoundaryMotion}}
    meters::Dict{String,VisualMeterUse}
    spent::Set{Pixel}
    exhausted_evidence::Set{String}
    continuation::Union{Nothing,VisualContinuation}
    site_surveys::Vector{NamedTuple}
end

VisualControl() = VisualControl(nothing,Dict(),Set(),Set(),Dict(),Dict(),ContactSample[],GoalSample[],Dict(),0,String[],Dict(),VisualContact[],
    SceneMemory(),Dict(),Dict(),Set(),Set(),nothing,NamedTuple[])

function begin_visual_level!(control, spatial)
    if !isempty(spatial.role)
        clock = scene_clock(control.scene,spatial)
        control.changes = learned_visual_transitions(control,clock,spatial)
    end
    control.field = nothing
    empty!(control.targets)
    empty!(control.matched)
    empty!(control.detached)
    empty!(control.site_status)
    empty!(control.site_entries)
    control.attempt_epoch += 1
    empty!(control.reads)
    empty!(control.contacts)
    control.scene = SceneMemory()
    empty!(control.meters)
    empty!(control.spent)
    empty!(control.exhausted_evidence)
    control.continuation = nothing
end

function may_retry_visual_attempt!(control, spatial, level)
    # Compare learned content rather than a count of frames or events. A newly
    # revealed contact can change the next experiment even on a visited tile.
    admission = fit_contact_guards(control.contact_samples)
    progress = fit_progress_relations(control.contact_samples)
    conditions = [(key,sort!([(read,sort!(collect(keys(relation.evidence)))) for (read,relation) in rows];by=repr))
        for (key,rows) in spatial.conditions]
    evidence = [
        [control.field],
        [(p,site.field,site.value) for (p,site) in control.targets],
        [(p,action,move.first_landing,move.after)
            for ((p,action),moves) in spatial.trials for move in moves],
        [(p,tile.patch,tile.perimeter) for (p,tile) in control.scene.tiles],
        [(c.patch,c.transition.before,c.transition.after) for c in control.contacts],
        [(s.point,s.context,s.site.value,s.outcome) for s in control.contact_samples if s.level == level],
        [(id,row.patch,row.action,row.used,row.before,row.after) for (id,use) in control.meters for row in use.dynamics.gain_rows],
        conditions,collect(control.detached),
        [(guard.same,guard.different) for guard in admission.rules],
        [(name,sort!(collect(keys(relation.evidence)))) for (name,relation) in admission.scoped],
        [progress.model]
    ]
    revision = content_hash(JSON.json([sort!(unique!(JSON.json.(group))) for group in evidence]))
    revision in control.exhausted_evidence && return false
    push!(control.exhausted_evidence,revision)
    return true
end

function visual_attempt_boundary(control,spatial,origin,before,after)
    isempty(spatial.role) && return false
    model=experimental_budget(control,before)
    isnothing(model) && return false
    binding=only(model.scopes).binding
    read_meter(before,binding)==0 || return false
    initial=read_meter(origin,binding)
    !isnothing(initial) && initial>0 && initial==read_meter(after,binding) || return false
    start=locate_role(origin,spatial)
    return !isnothing(start) && start==locate_role(after,spatial)
end

function begin_visual_attempt!(control)
    empty!(control.matched)
    empty!(control.detached)
    empty!(control.site_status)
    empty!(control.site_entries)
    control.attempt_epoch += 1
    empty!(control.spent)
    control.scene.tick = 0
    control.scene.confirmed_actions = 0
    control.continuation = nothing
end

function take_site_surveys!(control)
    surveys = copy(control.site_surveys)
    empty!(control.site_surveys)
    return surveys
end

function role_size(role)
    return maximum(c->c[1],role)+1,maximum(c->c[2],role)+1
end

function bind_visual_fields!(control, spatial, frame, here, event)
    stride = spatial_grid(spatial)
    any(iszero,stride) && return
    w,h = role_size(spatial.role)
    push!(control.site_surveys,(event=event,origin=here,stride,role=copy(spatial.role)))
    sites = Dict{Pixel,VisualSite}()
    windows = VisualField[]
    occupied = Set(here .+ (x,y) for (x,y,_) in spatial.role)
    for (point,site) in control.targets
        b = site.field.box
        checkbounds(Bool,frame,b.y+b.height,b.x+b.width) || continue
        any(((x,y),)->in_window(b,x,y),occupied) && continue
        if point ∉ control.detached &&
                all(==(site.field.background),@view frame[b.y+1:b.y+b.height,b.x+1:b.x+b.width])
            push!(control.detached,point)
            control.site_status[point] = event
        end
    end
    for motif in visual_motifs(frame,2max(w,h)+1)
        b = motif.field.box
        centered = (2b.x+b.width-w,2b.y+b.height-h)
        point = div.(centered,2)
        on_lattice = all(iseven,centered) && all(iszero,mod.(point .- here,stride))
        if !on_lattice
            push!(windows,motif.field)
        elseif b.width <= w && b.height <= h &&
                motif_contrast_boundary(frame,motif.field,max(w,h))
            sites[point] = VisualSite(motif.field,motif.value,event)
        end
    end
    isempty(sites) && return
    modified = isnothing(control.field)
    if modified
        isempty(windows) && return
        # Prefer a less compressed observation window as the initial context.
        # This choice places no condition on admitted interactions.
        control.field = first(sort!(windows;by=f->(-f.box.width*f.box.height,f.box.y,f.box.x)))
    end
    for (point,site) in sites
        existing = get(control.targets,point,nothing)
        if point in control.detached || isnothing(existing) || existing.value != site.value || existing.field != site.field
            delete!(control.matched,point)
            delete!(control.detached,point)
            delete!(control.site_entries,point)
            control.targets[point] = site
            control.site_status[point] = event
            modified = true
        end
    end
    modified && push!(control.reads,event)
end

# At equal public position and signal an earlier prefix with more budget
# and fewer spent refills can reproduce the same hypothetical suffix.
# This comparison only applies to the tentative, single-counter model.
function retain_budget_route!(labels,key,used,remaining)
    frontier=get!(Vector{Tuple{Tuple,Int}},labels,key)
    any(pair->last(pair)>=remaining && all(in(used),first(pair)),frontier) && return false
    filter!(pair->last(pair)>remaining || !all(in(first(pair)),used),frontier)
    push!(frontier,(used,remaining))
    return true
end

function scene_survey(control, spatial, obs, decision)
    scene = control.scene
    isnothing(scene.occlusion_ref) && return nothing
    frame = last(obs.frames)
    here = locate_role(frame,spatial)
    isnothing(here) && return nothing
    floor = visual_floor(spatial)
    isnothing(floor) && return nothing
    stride = spatial_grid(spatial)
    any(iszero,stride) && return nothing
    targets = collect(keys(control.targets))
    actions = sort!([row.action["id"] for row in decision.ranked if length(row.action) == 1 &&
        haskey(spatial.offsets,row.action["id"])])
    isempty(actions) && return nothing
    motions = Dict(id=>measured_offset(spatial,id) for id in actions)
    budget=get(decision,:budget_experiment,false) ? experimental_budget(control,frame) : nothing
    meter_model = isnothing(budget) ? visual_meter_model(control) : budget
    charge = resource_readings(meter_model,frame)
    isnothing(charge) && return nothing
    state = (here,charge,Tuple(sort!(collect(control.spent))))
    agenda = NamedTuple[(state=state,action=0,first_point=here,parent=0,reads=String[],depth=0)]
    best = 0
    rank = (0,0,0)
    reached = Set{Tuple}([(here,state[3],charge)])
    edges = Dict{Tuple{Pixel,Int,Bool},Union{Nothing,NamedTuple}}()
    tiles = Dict{Pixel,NamedTuple}()
    novelties = Dict{Pixel,Int}()
    transfers = Dict{Tuple,Union{Nothing,NamedTuple}}()
    preferred=Dict{Tuple,Vector{Tuple{Tuple,Int}}}()
    for (index,row) in enumerate(agenda)
        p,left,used = row.state
        if p ∉ scene.viewpoints && !isempty(scene.viewpoints)
            novelty = get!(novelties,p) do
                minimum(sum(abs.(p .- q) .÷ stride) for q in scene.viewpoints)
            end
            score = (novelty,resource_rank(left),-row.depth)
            if score > rank
                rank = score
                best = index
            end
        end
        for id in actions
            delta,sources = motions[id]
            current = row.depth == 0
            edge = get!(edges,(p,id,current)) do
                projected_motion(control,spatial,frame,p,id,delta,here,floor,targets;
                    current,previous_action=obs.action["id"])
            end
            isnothing(edge) && continue
            q = edge.point
            q in targets && q ∉ control.matched && continue
            tile = get!(tiles,q) do
                scene_tile(scene,spatial,frame,q,here)
            end
            isempty(tile.patch) && continue
            haskey(spatial.layouts,q) || 2count(==(floor),tile.patch) >= length(tile.patch) || continue
            already_used,moved = q in used,p != q
            # These visual meter rows are trained from the current frame
            # and command. A raw observation carries no settlement witness.
            transfer = get!(transfers,(p,id,tile.patch,left,already_used,moved,current)) do
                visual_meter_prediction(control,meter_model,id,tile.patch,left,already_used;moved,origin=p,
                    frame=current ? frame : nothing)
            end
            isnothing(transfer) && continue
            remaining = transfer.value
            next_used = resource_gained(left,remaining) ? extend_visual_set(used,q) : used
            if isnothing(budget)
                key = (q,next_used,remaining)
                key in reached && continue
                push!(reached,key)
            else
                retain_budget_route!(preferred,q,next_used,resource_rank(remaining)) || continue
            end
            reads = [first(sources);edge.reads;tile.reads;transfer.reads]
            push!(agenda,(state=(q,remaining,next_used),action=row.action == 0 ? id : row.action,
                first_point=row.action == 0 ? q : row.first_point,parent=index,reads,depth=row.depth+1))
        end
    end
    best == 0 && return nothing
    path = Int[]
    index = best
    while agenda[index].parent != 0
        push!(path,index)
        index = agenda[index].parent
    end
    reads = [spatial.role_reads;control.reads;scene.occlusion_ref]
    isnothing(budget) || append!(reads,only(budget.scopes).reads)
    for index in Iterators.reverse(path)
        append!(reads,agenda[index].reads)
    end
    selected = agenda[best]
    first_motion = motion_evidence(spatial,here,selected.action,frame,obs.action["id"];current=true)
    witnessed_first = first_motion.point == selected.first_point &&
        !isnothing(get(first_motion,:orientation,nothing))
    survey = (viewpoint=selected.state[1],step=selected.first_point,witnessed_first)
    control.continuation = nothing
    offer = (id=selected.action,reason="inspect_unseen_neighborhood",reads=unique!(reads),
        role=here,destination=selected.first_point,frontier=selected.state[1],expected=nothing,survey)
    length(spatial.role_reads)>=2 || return offer
    scope=spatial_probe_version(spatial_probe_scope(obs,here),spatial.role,spatial.orientations)
    domain=semantic_hash([scene.occlusion_ref,obs.game_id,obs.guid,obs.levels_completed,size(frame),spatial.role])
    return merge(offer,(survey_scope=scope,survey_domain=domain,survey=merge(survey,(scene=scene.occlusion_ref,))))
end

function refresh_visual_facts!(control,spatial,obs,event)
    isempty(spatial.role) && return
    frame = last(obs.frames)
    here = locate_role(frame,spatial)
    isnothing(here) && return
    observe_scene!(control.scene,spatial,frame,here,event)
    isnothing(control.field) && bind_visual_fields!(control,spatial,frame,here,event)
end

function visual_frontier_step(continuation,step)
    return length(continuation.steps)==1 && continuation.reason=="experiment_on_unknown_visual_effect" &&
        isnothing(continuation.contact_plan) && isnothing(step.contact) && isnothing(step.signal_after) &&
        step.to==continuation.frontier && step.from!=step.to
end

function observes_visual_frontier(proposal)
    proof=get(proposal,:visual_continuation,nothing)
    return !isnothing(proof) && get(proof.next,:observe_frontier,false)
end

function visual_preparation_step(step;observe_frontier=false)
    record=(;action=Dict("id"=>step.action),before=step.from,landing=step.to,
        signal_before=visual_control_value(step.signal_before),signal_after=visual_control_value(step.signal_after),
        prepares=isnothing(step.contact))
    return observe_frontier ? merge(record,(observe_frontier=true,)) : record
end

function freeze_visual_preparation(proposal,continuation,field,spatial,obs,event;frontier_experiments=false)
    (isnothing(proposal) || isnothing(continuation) || isnothing(field) ||
        isempty(continuation.steps) || get(proposal,:executes_contact,false) ||
        isnothing(get(proposal,:expected,nothing)) || length(spatial.role_reads)<2) && return nothing
    after=visual_control_value(proposal.expected)
    next=first(continuation.steps)
    frame=last(obs.frames)
    observe_frontier=frontier_experiments && visual_frontier_step(continuation,next) &&
        next.to==proposal.frontier && next.action ∉ (0,6) && !isempty(footprint(frame,spatial.role,next.to))
    step=visual_preparation_step(next;observe_frontier)
    followable=step.prepares ? !isnothing(step.signal_after) || observe_frontier :
        step.landing==proposal.frontier && !isnothing(continuation.contact_plan)
    followable && step.before==proposal.destination && step.signal_before==after &&
        step.action["id"] in obs.available_actions || return nothing
    before=spatial_binding(frame,spatial)
    before isa NamedTuple && before.point==proposal.role || return nothing
    return (;before_ref=event,action=Dict("id"=>proposal.id),start=before,landing=proposal.destination,
        after,field,role=copy(spatial.role),orientations=deepcopy(spatial.orientations),role_reads=copy(spatial.role_reads),
        frontier=proposal.frontier,next=step)
end

# Preserve the original ticket if no different proposal can be prepared.
# The later arbiter retains all control, deadline and confirmation checks.
function vary_spatial_probe(control,spatial,obs,decision,event,ticket,choice,observations;regions=nothing,kwargs...)
    basis=stationary_probe_basis(spatial,choice,obs,observations)
    isnothing(basis) && return (;ticket,choice,review=nothing)
    alternate=merge(decision,(defer_spatial=basis.id,))
    preview=peek_visual_plan(control,spatial,obs,alternate,event;kwargs...)
    offer=isnothing(preview.proposal) ? spatial_experiment(spatial,obs,alternate;regions) : preview.proposal
    changed=!isnothing(offer) && offer.id!=basis.id
    proposal=changed ? offer : choice
    review=(;before=event,basis,changed,proposed=proposal.id,reason=proposal.reason)
    return (;ticket=changed ? preview : ticket,choice=proposal,review)
end

function peek_visual_plan(control,spatial,obs,decision,event;preparation_version=0,kwargs...)
    # Evidence collections are read-only during route search. Only the cursor is mutable.
    draft = VisualControl((getfield(control,f) for f in fieldnames(VisualControl))...)
    draft.continuation = deepcopy(control.continuation)
    proposal = autonomous_visual_plan(draft,spatial,obs,decision,event;facts_ready=true,kwargs...)
    if !isnothing(proposal) && !isnothing(draft.continuation) && !isempty(draft.continuation.steps)
        stop = last(draft.continuation.steps)
        proposal = merge(proposal,(terminal_contact_step=(from=stop.from,action=stop.action),))
    end
    preparation=preparation_version>=1 ?
        freeze_visual_preparation(proposal,draft.continuation,control.field,spatial,obs,event;
            frontier_experiments=preparation_version>=2) : nothing
    return (;proposal,continuation=draft.continuation,preparation)
end

function settle_visual_plan!(control,ticket,choice,after,spatial_feedback,visual_feedback;
                             event=nothing,boundary=nothing,preparation_version=0)
    # A different or unread receipt cannot leave a dispatch-qualified prefix.
    preparation_version>=1 && (control.continuation = nothing)
    isnothing(ticket) && return nothing
    choice === ticket.proposal && !isnothing(choice) || return nothing
    choice.id == after.action["id"] || return nothing
    hasproperty(choice,:destination) || return nothing
    matched = !isnothing(spatial_feedback) && spatial_feedback.after == choice.destination
    if !isnothing(get(choice,:expected,nothing)) || !isnothing(visual_feedback)
        matched &= !isnothing(visual_feedback) && visual_feedback.verdict == "supported"
    end
    matched || (control.continuation = nothing; return nothing)
    continuation=ticket.continuation
    control.continuation = if preparation_version>=1 && !isnothing(continuation)
        VisualContinuation(continuation.steps,continuation.reason,continuation.frontier,
            continuation.reads,continuation.contact_plan,continuation.effect_gain)
    else
        continuation
    end
    preparation_version>=1 || return nothing
    plan=get(ticket,:preparation,nothing)
    (isnothing(plan) || isnothing(event) || isnothing(boundary) || boundary.reason!=:continuous ||
        any(!=(boundary.before_size),boundary.sizes)) && return nothing
    plan.before_ref==event["before_ref"] && plan.action==event["action"]==after.action &&
        event["completion"]=="confirmed" && !isnothing(visual_feedback) || return nothing
    final=last(after.frames)
    binding=spatial_binding(final,plan.role,plan.orientations)
    binding isa NamedTuple && binding.point==plan.landing &&
        visual_control_value(visual_value(final,plan.field))==plan.after || return nothing
    confirmed=(;event=event["event_id"],before_ref=plan.before_ref,action=plan.action,
        response=event["response_blob"],phase=length(after.frames)-1,landing=binding.point,signal=plan.after,
        frontier=plan.frontier,plan.next,plan.field,plan.role,plan.orientations)
    control.continuation=VisualContinuation(continuation.steps,continuation.reason,continuation.frontier,
        continuation.reads,continuation.contact_plan,continuation.effect_gain,confirmed)
    return confirmed
end

function read_visual_continuations(contracts,before,after,event,boundary)
    results=Dict{String,NamedTuple}()
    for contract in contracts
        proof=get(contract,:visual_continuation,nothing)
        isnothing(proof) && continue
        prior,step=proof.previous,proof.next
        observe_frontier=get(step,:observe_frontier,false)
        prior.event==event["before_ref"] && step.action==event["action"]==after.action &&
            step.prepares && (observe_frontier ? isnothing(step.signal_after) && step==prior.next &&
                step.landing==prior.frontier && step.landing!=step.before :
                !isnothing(step.signal_after)) || error("Visual continuation changed its original command")
        frame=last(before.frames)
        if observe_frontier
            length(step.action)==1 && step.action["id"] in before.available_actions && step.action["id"] ∉ (0,6) &&
                !isempty(footprint(frame,prior.role,step.landing)) ||
                error("Visual frontier experiment lacks a readable landing or legal complete command")
        end
        source=spatial_binding(frame,prior.role,prior.orientations)
        source isa NamedTuple && source.point==step.before &&
            visual_control_value(visual_value(frame,prior.field))==step.signal_before ||
            error("Visual continuation lost its verified starting observation")
        aligned=boundary.reason==:continuous && all(==(boundary.before_size),boundary.sizes)
        final=aligned ? spatial_binding(last(after.frames),prior.role,prior.orientations) : nothing
        landing=final isa NamedTuple ? final.point : nothing
        signal=aligned ? visual_control_value(visual_value(last(after.frames),prior.field)) : nothing
        reading=(;event=event["event_id"],previous=prior.event,response=event["response_blob"],landing,signal)
        if observe_frontier
            landing_status=isnothing(landing) ? :unread : landing==step.landing ? :supported : :refuted
            signal_change=isnothing(signal) ? :unread : signal==step.signal_before ? :unchanged : :changed
            public_outcome=(;boundary.levels_before,boundary.levels_after,boundary.advanced,boundary.state,boundary.terminal)
            boundary_observed=boundary.reason in (:continuous,:level_boundary) && (boundary.advanced || boundary.terminal)
            status=boundary_observed ? :boundary_observed : landing_status==:refuted ? :refuted :
                landing_status==:supported && !isnothing(signal) ? :observed : :unread
            results[contract.question]=merge(reading,(;landing_status,signal_change,public_outcome,status))
        else
            status=isnothing(landing) || isnothing(signal) ? :unread :
                landing==step.landing && signal==step.signal_after ? :supported : :refuted
            results[contract.question]=merge(reading,(;status))
        end
    end
    return results
end

function autonomous_visual_plan(control,spatial,obs,decision,event;goal=nothing,relationship=nothing,refuted=nothing,facts_ready=false)
    proposed = visual_plan(control,spatial,obs,decision,event;goal,relationship,refuted,facts_ready)
    if !isnothing(proposed) &&
            (proposed.reason in ("learned_visual_contact","experiment_on_contact_relation") ||
            observes_visual_frontier(proposed) ||
            get(proposed,:effect_gain,0) > 0)
        return proposed
    end
    survey = scene_survey(control,spatial,obs,decision)
    return isnothing(survey) ? proposed : survey
end

function meter_motion_status(spatial,before,after,origin,move)
    (isnothing(origin) || isnothing(move)) && return :unread
    continuous_scene(before,after) && all(f->size(f)==size(last(before.frames)),after.frames) || return :unread
    move.after!=origin && return :moved
    move.first_landing!=origin && return :returned
    phases=@view after.frames[1:end-1]
    return all(f->locate_role(f,spatial)==origin,phases) ? :stationary : :unread
end

function observe_visual!(control, spatial, before, after, move, effects)
    a,b = last(before.observation.frames),last(after.observation.frames)
    here = locate_role(a,spatial)
    there = isnothing(move) ? locate_role(b,spatial) : move.after
    moved = !isnothing(move) && here != there
    bindings = Dict(meter_identity(m)=>m for m in effects.live_meters)
    for e in effects.effects
        e.family == :measurement || continue
        binding = e.context.binding
        bindings[meter_identity(binding)] = binding
    end
    for (id,binding) in bindings
        get!(() -> VisualMeterUse(binding),control.meters,id)
    end
    meter_motion=isempty(bindings) ? :unread : meter_motion_status(spatial,before.observation,after.observation,here,move)
    control.scene.confirmed_actions += 1
    if moved
        control.scene.tick += 1
        move.first_landing != move.after && observe_boundary_motion!(control.boundary_rules,spatial,a,move)
    end
    patch = moved ? Tuple(footprint(a,spatial.role,there)) : ()
    counters = NamedTuple[]
    live = keys(bindings)
    acquired = false
    pre_readings = sort!([(id,read_meter(a,binding)) for (id,binding) in bindings];by=first)
    for (id,use) in sort!(collect(control.meters);by=first)
        id in live || continue
        met = use.binding
        old,new = read_meter(a,met),read_meter(b,met)
        action = after.observation.action["id"]
        changed = !isnothing(old) && !isnothing(new) && old != new
        confirmed=observed_meter_transition((;effects,sample=(before=a,after=b,event_id=effects.event_id)),id)
        if !isnothing(confirmed) && !haskey(effects.public_delta,"object_boundary")
            box=met.face.box
            cells=ColorCell[(x,y,a[y+1,x+1]) for x in box.x:box.x+box.width-1 for y in box.y:box.y+box.height-1]
            state=bound_numeric_state(old,:measurement,a,public_components(a),[cells],after.observation.action;
                meters=values(bindings))
            row = record_meter_transition!(use.dynamics,action,patch,there in control.spent,moved,old,new,effects.event_id;
                state,capacity=meter_length(box),reads=[effects.before_id,effects.event_id])
            motion = measured_offset(spatial,action)
            if !isnothing(motion) && !isnothing(here) && !isnothing(there) && isempty(effects.uncertain_meters) &&
                    all(t->!isnothing(last(t)),pre_readings)
                site = (here,Tuple(footprint(a,spatial.role,here .+ first(motion))))
                get!(Dict{String,NamedTuple},use.contrasts,(action,site))[row.event] =
                    (;row.before,row.after,row.moved,row.event,motion=meter_motion,
                        other_values=Tuple(r for r in pre_readings if first(r)!=id))
            end
            acquired |= moved && new > old
        elseif haskey(use.dynamics.frontiers,action)
            observe_numeric!(use.dynamics.frontiers[action],effects.event_id,old,nothing,numeric_state(old);
                capacity=meter_length(met.face.box),reads=[effects.before_id,effects.event_id])
        end
        purpose = meter_control_actions(use)
        push!(counters,(;field=met.face,binding=met,before=old,after=new,changed,
            definition=id,unit=METER_UNIT,motion_actions=sort!(collect(keys(purpose)))))
    end
    acquired && push!(control.spent,there)
    changed_meters = filter(x->x.changed,counters)
    counter = length(changed_meters)==1 ? only(changed_meters) : length(counters)==1 ? only(counters) : nothing
    if moved
        first_view = there ∉ control.scene.viewpoints
        observe_scene!(control.scene,spatial,b,there,effects.event_id)
        if isnothing(control.field) || isempty(control.targets)
            bind_visual_fields!(control,spatial,a,here,effects.before_id)
        end
        first_view && bind_visual_fields!(control,spatial,b,there,effects.event_id)
    end
    signal = nothing
    if !isnothing(control.field)
        old = visual_value(a,control.field)
        trace = [visual_value(frame,control.field) for frame in after.observation.frames]
        signal = (field=control.field,before=old,trace)
        if !isnothing(there) && !isnothing(old) && !isnothing(last(trace)) && (moved || old != last(trace))
            push!(control.contacts,VisualContact(there,control.scene.tick,control.scene.confirmed_actions,patch,
                VisualTransition(old,last(trace),effects.event_id)))
        end
    end
    result=(before_ref=effects.before_id,event_ref=effects.event_id,
        motion=isnothing(move) ? :unbound : moved ? :moved : :stationary,
        counter,counters,signal,action_count=control.scene.confirmed_actions,movement_count=control.scene.tick)
    return isempty(counters) ? result : merge(result,(;meter_motion))
end

function contact_facts(control, previous_action)
    points = sort!([p for p in keys(control.targets) if p ∉ control.matched && p ∉ control.detached])
    reads = sort!(unique!([[site.event for site in values(control.targets)];collect(values(control.site_status))]))
    return ContactFacts([(point,control.targets[point]) for point in points],previous_action,reads)
end

function observe_visual_contact!(control, spatial, before, after;learn=true)
    isnothing(control.field) && return nothing
    before_obs, after_obs = before.observation,after.observation
    frame = last(before_obs.frames)
    origin = locate_role(frame,spatial)
    action = after_obs.action["id"]
    offset = measured_offset(spatial,action)
    (isnothing(origin) || isnothing(offset)) && return nothing
    point = origin .+ first(offset)
    point in control.detached && return nothing
    site = get(control.targets,point,nothing)
    isnothing(site) && return nothing
    context = visual_value(frame,control.field)
    isnothing(context) && return nothing
    read_site = visual_value(frame,site.field)
    read_site == site.value || return nothing
    positions = [locate_role(result,spatial) for result in after_obs.frames]
    progress = before_obs.levels_completed < after_obs.levels_completed
    outcome = if progress && point in positions
        :progress
    elseif progress
        return nothing
    elseif last(positions) == point
        :entered
    elseif all(==(origin),positions)
        :blocked
    else
        return nothing
    end
    facts = contact_facts(control,before_obs.action["id"])
    if outcome == :entered
        control.site_entries[point] = after.event["event_id"]
    end
    sample = ContactSample(before_obs.levels_completed,point,context,site,control.field,origin,
        action,outcome,before.event["event_id"],after.event["event_id"],spatial.role,
        first(last(offset)),facts,after_obs.state,contact_session(before_obs))
    if learn
        push!(control.contact_samples,sample)
        push!(control.goal_samples,goal_sample(sample,before,after;attempt=control.attempt_epoch))
    end
    return sample
end

function learned_visual_transitions(control, clock, spatial)
    result = Dict(k=>copy(v) for (k,v) in control.changes)
    plain = Tuple(fill(visual_floor(spatial),length(spatial.role)))
    for contact in control.contacts
        timed = timed_patch(clock,contact.patch,contact.point,contact.phase,plain;action_phase=contact.action_phase)
        patch = timed.patch
        isempty(patch) && continue
        row = contact.transition
        allequal(patch) && row.before != row.after && continue
        if !isempty(timed.reads)
            row = VisualTransition(row.before,row.after,row.event,Tuple(timed.reads))
        end
        rows = get!(Vector{VisualTransition},result,patch)
        any(r->r.event == row.event && r.before == row.before && r.after == row.after,rows) || push!(rows,row)
    end
    return result
end

function visual_prediction(transitions, patch, value)
    samples = get(transitions,patch,VisualTransition[])
    exact = [row for row in samples if row.before == value]
    if !isempty(exact)
        allequal(row.after for row in exact) || return nothing
        return (value=first(exact).after,reads=visual_transition_reads(exact))
    end
    isempty(samples) && return nothing
    transforms = filter(RECTANGLE_TRANSFORMS) do op
        all(visual_transform(row.before,op) == row.after for row in samples)
    end
    if !isempty(transforms)
        choices = unique(visual_transform(value,op) for op in transforms)
        length(choices) == 1 && return (value=only(choices),reads=visual_transition_reads(samples))
    end
    if all(r->r.before.mask == r.after.mask && r.before.width == r.after.width &&
            r.before.height == r.after.height,samples)
        by_color = filter(r->r.before.pigment == value.pigment,samples)
        pigments = unique(row.after.pigment for row in by_color)
        if length(pigments) == 1
            return (value=VisualValue(value.width,value.height,value.mask,only(pigments)),
                reads=visual_transition_reads(by_color))
        end
    end
    if all(row->row.before.pigment == row.after.pigment,samples)
        # Test whether the same operation on a rotated input also rotates the output.
        # A disagreement between compatible witnesses leaves the result unresolved.
        matches = VisualValue[]
        reads = String[]
        for row in samples, op in RECTANGLE_TRANSFORMS
            a = visual_transform(row.before,op)
            (a.width,a.height,a.mask) == (value.width,value.height,value.mask) || continue
            b = visual_transform(row.after,op)
            push!(matches,VisualValue(b.width,b.height,b.mask,value.pigment))
            push!(reads,row.event)
            append!(reads,row.clock_reads)
        end
        !isempty(matches) && allequal(matches) && return (value=first(matches),reads=unique(reads))
    end
    return nothing
end

function visual_floor(spatial)
    isempty(spatial.floors) && return nothing
    return first(sort!(collect(keys(spatial.floors));by=c->(-spatial.floors[c],c)))
end

struct VisualRouteState
    point::Pixel
    signal::VisualValue
    charge::Tuple
    spent::Tuple
    phase::Tuple{Int,Int}
end

function visual_phase(clock,phase,moved)
    return (mod(phase[1]+moved,clock.movement_period),mod(phase[2]+1,clock.action_period))
end

struct VisualRouteLink
    state::VisualRouteState
    parent::Int
    action::Int
    reads::Vector{String}
    predicted::Bool
    depth::Int
end

function extend_visual_set(items, point)
    point in items && return items
    return Tuple(sort!([items...;[point]]))
end

function route_proposal(control, route, probe, evidence, here; contact_plan=nothing, effect_gain=0)
    reads = [evidence;probe.reads]
    index = probe.index
    source = route[index].state
    mode = isnothing(contact_plan) ? nothing : contact_plan.conditions.judgment
    steps = [VisualStep(source.point,probe.point,source.signal,nothing,probe.action,source.charge,mode)]
    certain = true
    while route[index].parent != 0
        link = route[index]
        source = route[link.parent].state
        certain &= link.predicted
        append!(reads,link.reads)
        push!(steps,VisualStep(source.point,link.state.point,source.signal,
            link.predicted ? link.state.signal : nothing,link.action,source.charge,nothing))
        index = link.parent
    end
    reverse!(steps)
    reason = if isnothing(contact_plan)
        "experiment_on_unknown_visual_effect"
    elseif mode == :admitted && certain
        "learned_visual_contact"
    else
        "experiment_on_contact_relation"
    end
    control.continuation = VisualContinuation(steps,reason,probe.point,unique!(reads),contact_plan,effect_gain)
    return take_visual_step!(control,here)
end

function take_visual_step!(control, here; checked=String[])
    continuation = control.continuation
    step = popfirst!(continuation.steps)
    isempty(continuation.steps) && (control.continuation = nothing)
    # The terminal plan is refitted on the newly confirmed frame. The old
    # route evidence alone does not include that selection observation.
    reads = [continuation.reads;checked]
    plan = continuation.contact_plan
    isnothing(plan) || push!(reads,plan.selected_at)
    return (id=step.action,reason=continuation.reason,reads=unique!(reads),role=here,
        destination=step.to,frontier=continuation.frontier,expected=step.signal_after,
        contact=continuation.contact_plan,executes_contact=!isnothing(step.contact),
        effect_gain=continuation.effect_gain)
end

function confirmed_visual_successor(continuation,step,event;observe_frontier=false)
    confirmed=continuation.confirmed_preparation
    isnothing(confirmed) && return nothing
    next=visual_preparation_step(step;observe_frontier)
    confirmed.event==event && confirmed.landing==next.before && confirmed.signal==next.signal_before &&
        confirmed.next==next || return nothing
    return (;previous=confirmed,next)
end

function revalidate_visual_step!(control, spatial, frame, here, signal, charge, motions,
        floor, targets, clock, transitions, fitted, progress, facts, level, event, meter_model,session)
    isnothing(control.continuation) && return nothing
    step = first(control.continuation.steps)
    plan = control.continuation.contact_plan
    if !isnothing(plan) && (plan.progress.model != progress.model ||
            plan.progress.facts.remaining != facts.remaining)
        control.continuation = nothing
        return nothing
    end
    if step.from == here && step.signal_before == signal && resource_matches(charge,step.minimum_charge) &&
            haskey(motions,step.action)
        delta = first(motions[step.action])
        motion = projected_motion(control,spatial,frame,here,step.action,delta,here,floor,targets;
            current=true,previous_action=facts.previous_action)
        if !isnothing(motion) && motion.point == step.to
            tile = scene_tile(control.scene,spatial,frame,step.to,here)
            plain = Tuple(fill(floor,length(spatial.role)))
            timed = timed_patch(clock,tile.patch,step.to,control.scene.tick+(step.to!=here),plain;
                action_phase=control.scene.confirmed_actions+1)
            if timed.status != :resolved
                control.continuation = nothing
                return nothing
            end
            patch = timed.patch
            reads = [control.reads;motion.reads;tile.reads;timed.reads]
            if !isempty(clock.moving)
                # The first step may still be safe when a later clock
                # collision has invalidated the reason to take it.
                movement = control.scene.tick + (step.to!=here)
                for i in 2:length(control.continuation.steps)
                    later = control.continuation.steps[i]
                    movement += later.to != later.from
                    site = scene_tile(control.scene,spatial,frame,later.to,here)
                    future = timed_patch(clock,site.patch,later.to,movement,plain;
                        action_phase=control.scene.confirmed_actions+i)
                    if future.status != :resolved
                        control.continuation = nothing
                        return nothing
                    end
                    append!(reads,site.reads)
                    append!(reads,future.reads)
                end
            end
            get(meter_model,:experimental,false) && append!(reads,only(meter_model.scopes).reads)
            if step.to in targets && !isnothing(step.contact)
                site = control.targets[step.to]
                signature = contact_signature(signal,site.value)
                judgment = contact_judgment(fitted,signature,facts,step.action)
                tested = contact_observed(control.contact_samples,level,step.to,signal,site.value;
                    facts,action=step.action,session,role=spatial.role,site,field=control.field)
                planned_site = control.continuation.contact_plan.site
                if site == planned_site && visual_value(frame,site.field) == site.value &&
                        judgment == step.contact && (!tested || judgment == :admitted)
                    completion = progress_conditions(progress,facts,step.action)
                    if plan.progress.judgment == completion.judgment
                        updated = merge(plan,(conditions=contact_conditions(fitted,signature,facts,step.action),
                            progress=completion,selected_at=event))
                        terminal=confirmed_visual_successor(control.continuation,step,event)
                        control.continuation = VisualContinuation(control.continuation.steps,
                            control.continuation.reason,control.continuation.frontier,
                            control.continuation.reads,updated,control.continuation.effect_gain)
                        proposal=take_visual_step!(control,here;checked=[reads;fitted.reads;completion.reads])
                        return isnothing(terminal) ? proposal : merge(proposal,(visual_terminal_continuation=terminal,))
                    end
                end
            elseif step.to ∉ targets && isnothing(step.contact)
                inferred = visual_prediction(transitions,patch,signal)
                value = if isnothing(inferred)
                    !isempty(patch) && (allequal(patch) || patch in meter_model.gains) ? signal : nothing
                else
                    inferred.value
                end
                transfer = visual_meter_prediction(control,meter_model,step.action,patch,charge,
                    step.to in control.spent;moved=step.to!=here,origin=here,frame)
                if value == step.signal_after && !isnothing(transfer)
                    isnothing(inferred) || append!(reads,inferred.reads)
                    append!(reads,transfer.reads)
                    observe_frontier=visual_frontier_step(control.continuation,step) && !isempty(patch) &&
                        !isempty(footprint(frame,spatial.role,step.to))
                    preparation=isnothing(step.signal_after) && !observe_frontier ? nothing :
                        confirmed_visual_successor(control.continuation,step,event;observe_frontier)
                    proposal=take_visual_step!(control,here;checked=reads)
                    return isnothing(preparation) ? proposal : merge(proposal,(;visual_continuation=preparation))
                end
            end
        end
    end
    control.continuation = nothing
    return nothing
end

function experiment_relevance(samples, current, sites, fitted)
    changed = foldl(|,(xor(contact_signature(sample.before,sample.after),
        (1 << length(CONTACT_COMPARISONS))-1) for sample in samples);init=0)
    iszero(changed) && return 0
    score = 0
    for target in sites, guard in fitted.rules
        current_signature = contact_signature(current,target)
        required = guard.same | guard.different
        unmet = xor(current_signature,guard.same) & required
        score = max(score,count_ones(unmet & changed))
    end
    return score
end

function projected_motion(control, spatial, frame, from, action, delta, here, floor, targets;
        current=false, previous_action=0)
    entry = from .+ delta
    evidence = motion_evidence(spatial,from,action,frame,previous_action;current)
    if evidence.status in (:witnessed,:conditional_motion)
        return (point=evidence.point,reads=evidence.reads)
    elseif evidence.status in (:conflict,:conditional_stop)
        return nothing
    elseif evidence.status == :stopped && entry ∉ targets
        return nothing
    end
    effect = boundary_projection(control.boundary_rules,spatial,frame,entry)
    (isnothing(effect) || effect.offset == (0,0)) && return (point=entry,reads=String[])
    reads = copy(effect.reads)
    while true
        step = entry .+ effect.offset
        step in targets && break
        tile = scene_tile(control.scene,spatial,frame,step,here)
        isempty(tile.patch) && break
        2count(==(floor),tile.patch) >= length(tile.patch) || break
        entry = step
        append!(reads,tile.reads)
    end
    return (point=entry,reads=reads)
end

function visual_plan(control, spatial, obs, decision, event;goal=nothing,relationship=nothing,refuted=nothing,facts_ready=false)
    isempty(spatial.role) && return nothing
    frame = last(obs.frames)
    here = locate_role(frame,spatial)
    isnothing(here) && return nothing
    facts_ready || refresh_visual_facts!(control,spatial,obs,event)
    candidates = sort!([row.action["id"] for row in decision.ranked if length(row.action) == 1])
    unbound = spatial_unbound(spatial,here,candidates,obs;deferred=get(decision,:defer_spatial,nothing))
    isnothing(unbound) || return unbound
    if !isnothing(refuted)
        control.continuation = nothing
    end
    isnothing(control.field) && return nothing
    signal = visual_value(frame,control.field)
    isnothing(signal) && return nothing
    floor = visual_floor(spatial)
    isnothing(floor) && return nothing
    clock = scene_clock(control.scene,spatial)
    transitions = learned_visual_transitions(control,clock,spatial)
    plain = Tuple(fill(floor,length(spatial.role)))
    action_ids = filter(id->haskey(spatial.offsets,id),candidates)
    isempty(action_ids) && return nothing
    motions = Dict(id=>measured_offset(spatial,id) for id in action_ids)
    budget=get(decision,:budget_experiment,false) ? experimental_budget(control,frame) : nothing
    meter_model = isnothing(budget) ? visual_meter_model(control) : budget
    charge = resource_readings(meter_model,frame)
    isnothing(charge) && return nothing
    facts = contact_facts(control,obs.action["id"])
    targets = first.(facts.remaining)
    if !isnothing(budget) && isempty(targets) && !isnothing(control.scene.occlusion_ref)
        control.continuation=nothing
        return nothing
    end
    fitted = fit_contact_guards(control.contact_samples)
    progress = isnothing(goal) ? fit_progress_relations(control.contact_samples) : goal.fit
    use_history = any(row->uses_progress_history(first(row)),progress.models) ||
        !isempty(control.contact_samples)
    level = obs.levels_completed
    continued = revalidate_visual_step!(control,spatial,frame,here,signal,charge,motions,
        floor,targets,clock,transitions,fitted,progress,facts,level,event,meter_model,contact_session(obs))
    isnothing(continued) || return continued
    initial = VisualRouteState(here,signal,charge,Tuple(sort!(collect(control.spent))),
        (mod(control.scene.tick,clock.movement_period),mod(control.scene.confirmed_actions,clock.action_period)))
    cache = Dict{Pixel,NamedTuple}()
    edges = Dict{Tuple{Pixel,Int,Bool},Union{Nothing,NamedTuple}}()
    predictions = Dict{Tuple{Tuple,VisualValue},Union{Nothing,NamedTuple}}()
    contacts = Dict{Tuple{Pixel,VisualValue,Int,Int},NamedTuple}()
    route = [VisualRouteLink(initial,0,0,String[],true,0)]
    visited = Set{Tuple}([(here,signal,initial.spent,initial.phase,use_history ? facts.previous_action : 0,charge)])
    experiment = nothing
    best_score = nothing
    contact = nothing
    contact_rank = nothing
    intermediate = nothing
    evidence = unique([event;spatial.role_reads;control.reads])
    isnothing(budget) || append!(evidence,only(budget.scopes).reads)
    goals = [control.targets[p].value for p in targets]
    effect_scores = Dict{Tuple{Tuple,VisualValue},Int}()
    meter_predictions = Dict{Tuple,Any}()
    best_charge=Dict{Tuple,Vector{Tuple{Tuple,Int}}}()
    near=Dict{Pixel,Bool}()
    for (index,row) in enumerate(route)
        s = row.state
        !isnothing(budget) && resource_rank(s.charge)==0 && continue
        for id in action_ids
            delta,sources = motions[id]
            current = row.parent == 0
            if current && !isnothing(refuted) && here == refuted.origin && id == refuted.action
                continue
            end
            edge = get!(edges,(s.point,id,current)) do
                projected_motion(control,spatial,frame,s.point,id,delta,here,floor,targets;
                    current,previous_action=obs.action["id"])
            end
            isnothing(edge) && continue
            destination = edge.point
            tile = get!(cache,destination) do
                scene_tile(control.scene,spatial,frame,destination,here)
            end
            phase = visual_phase(clock,s.phase,destination!=s.point)
            timed = timed_patch(clock,tile.patch,destination,phase[1],plain;action_phase=phase[2])
            patch = timed.patch
            isempty(patch) && continue
            reads = [first(sources);tile.reads;timed.reads;edge.reads]
            if destination in targets
                site = control.targets[destination]
                prior = current ? facts.previous_action : row.action
                context = ContactFacts(facts.remaining,prior,facts.domain_reads)
                key = (destination,s.signal,prior,id)
                observation = get!(contacts,key) do
                    signature = contact_signature(s.signal,site.value)
                    judgment = contact_judgment(fitted,signature,context,id)
                    tested = contact_observed(control.contact_samples,level,destination,s.signal,site.value;
                        facts=context,action=id,session=contact_session(obs),role=spatial.role,site,field=control.field)
                    (;signature,judgment,tested)
                end
                draft = (index=index,action=id,point=destination,reads=[reads;site.event;fitted.reads])
                if observation.judgment == :admitted
                    completion = progress_conditions(progress,context,id)
                    draft = merge(draft,(reads=[draft.reads;completion.reads],))
                    plan = (point=destination,site=site,context=s.signal,field=control.field,
                        conditions=contact_conditions(fitted,observation.signature,context,id),selected_at=event,
                        progress=completion)
                    demanded = relationship == "observed_site_change" ? :enter_only :
                        relationship == "discriminate" ? :unknown : :progress
                    if isnothing(progress.model) || completion.judgment == demanded &&
                            (isnothing(goal) || destination in goal.targets)
                        return route_proposal(control,route,draft,evidence,here;contact_plan=plan)
                    end
                    isnothing(intermediate) && (intermediate=(probe=draft,plan))
                    continue
                end
                if !observation.tested
                    rank = (observation.judgment == :unknown,-row.depth,resource_rank(s.charge))
                    if isnothing(contact_rank) || rank > contact_rank
                        contact_rank = rank
                        contact = (probe=draft,context=s.signal,site=site,signature=observation.signature,
                            facts=context)
                    end
                end
                continue
            end
            opened = destination in control.matched
            if !opened && !haskey(spatial.layouts,destination) && 2count(==(floor),patch) < length(patch)
                continue
            end
            prediction = get!(predictions,(patch,s.signal)) do
                visual_prediction(transitions,patch,s.signal)
            end
            collectible = patch in meter_model.gains
            if isnothing(prediction) && (allequal(patch) || collectible || opened)
                prediction = (value=s.signal,reads=String[])
            end
            predicted = !isnothing(prediction)
            if !predicted
                gain = get!(effect_scores,(patch,s.signal)) do
                    samples = get(transitions,patch,VisualTransition[])
                    any(sample->sample.before == s.signal,samples) && return 0
                    experiment_relevance(samples,s.signal,goals,fitted)
                end
                score = (gain,-row.depth,resource_rank(s.charge))
                if isnothing(best_score) || score > best_score
                    best_score = score
                    witnesses = visual_transition_reads(get(transitions,patch,VisualTransition[]))
                    experiment = (index=index,action=id,point=destination,
                        reads=unique([reads;witnesses;fitted.reads]),gain)
                end
                any(value->contact_judgment(fitted,contact_signature(s.signal,value)) == :admitted,goals) ||
                    continue
                prediction = (value=s.signal,reads=String[])
            end
            meter_key = (s.point,id,patch,s.charge,destination in s.spent,destination!=s.point,current)
            transfer = get!(meter_predictions,meter_key) do
                visual_meter_prediction(control,meter_model,id,patch,s.charge,destination in s.spent;
                    moved=destination!=s.point,origin=s.point,frame=current ? frame : nothing)
            end
            if isnothing(transfer)
                if current && isnothing(experiment)
                    experiment = (index=index,action=id,point=destination,reads,gain=0)
                    best_score = (0,-row.depth,resource_rank(s.charge))
                end
                continue
            end
            new_charge = transfer.value
            spent = resource_gained(s.charge,new_charge) ? extend_visual_set(s.spent,destination) : s.spent
            if !isnothing(budget)
                # Prior command is read at a contact only. After an intervening
                # movement the prior command will be that new movement.
                adjacent=get!(near,destination) do
                    any(action_ids) do next
                        result=get!(edges,(destination,next,false)) do
                            projected_motion(control,spatial,frame,destination,next,first(motions[next]),
                                here,floor,targets;current=false,previous_action=obs.action["id"])
                        end
                        !isnothing(result) && result.point in targets
                    end
                end
                state=(destination,prediction.value,phase,use_history && adjacent ? id : 0)
                retain_budget_route!(best_charge,state,spent,resource_rank(new_charge)) || continue
            else
                key = (destination,prediction.value,spent,phase,use_history ? id : 0,new_charge)
                key in visited && continue
                push!(visited,key)
            end
            append!(reads,[prediction.reads;transfer.reads])
            push!(route,VisualRouteLink(VisualRouteState(destination,prediction.value,new_charge,spent,phase),
                index,id,reads,predicted,row.depth+1))
        end
    end
    if !isnothing(intermediate)
        return route_proposal(control,route,intermediate.probe,evidence,here;contact_plan=intermediate.plan)
    end
    if !isnothing(contact) && (contact_rank[1] || isnothing(experiment))
        completion = progress_conditions(progress,contact.facts,contact.probe.action)
        plan = (point=contact.probe.point,site=contact.site,context=contact.context,field=control.field,
            conditions=contact_conditions(fitted,contact.signature,contact.facts,contact.probe.action),
            selected_at=event,progress=completion)
        probe = merge(contact.probe,(reads=[contact.probe.reads;completion.reads],))
        return route_proposal(control,route,probe,evidence,here;contact_plan=plan)
    end
    isnothing(experiment) && return nothing
    return route_proposal(control,route,experiment,evidence,here;effect_gain=experiment.gain)
end
