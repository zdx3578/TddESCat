struct EffectModel
    family::Symbol
    template::MotionShape
    position::Union{Nothing,Pixel}
    values::Vector{Int}
    visibility::MotionShape
    enclosed::Bool
    measurement::Union{Nothing,MeterBinding}
    count_domain::CountDomain
    readings::Vector{NamedTuple{(:before,:after,:event),Tuple{Int,Int,String}}}
    numeric::Union{Nothing,ScalarFrontier}
    output_relation::Union{Nothing,NamedTuple}
end

EffectModel(family,template,position,values,visibility,enclosed,measurement,domain,readings,numeric) =
    EffectModel(family,template,position,values,visibility,enclosed,measurement,domain,readings,numeric,nothing)

function EffectModel(family,template,position,values,visibility,enclosed,measurement,domain,readings)
    f = family in (:count,:measurement) ? ScalarFrontier() : nothing
    if !isnothing(f)
        capacity = isnothing(measurement) ? nothing : meter_length(measurement.face.box)
        for row in readings
            observe_numeric!(f,row.event,row.before,row.after,numeric_state(row.before);capacity)
        end
    end
    return EffectModel(family,template,position,values,visibility,enclosed,measurement,domain,readings,f)
end

EffectModel(family,template,position,values,visibility,enclosed,measurement=nothing,domain=CountDomain()) =
    EffectModel(family,template,position,values,visibility,enclosed,measurement,domain,[])

const PixelChange = Tuple{Int,Int,UInt8,UInt8}

struct FramePatch
    shape::Tuple{Int,Int}
    moving::Vector{PixelChange}
    fixed::Vector{PixelChange}
end

struct ClickBinding
    support::MotionShape
    point::Pixel
    local_pigment::Bool
    offsets::Vector{Union{Nothing,Pixel}}
end

ClickBinding(support,point,local_pigment) = ClickBinding(support,point,local_pigment,Union{Nothing,Pixel}[])
relative_effect_roles(click) = !isnothing(click) && !isempty(click.offsets)

struct JointMechanism
    id::String
    action_id::Int
    effects::Vector{EffectModel}
    references::Vector{String}
    training_event::String
    anchors::Vector{Pixel}
    spacing::Vector{Pixel}
    entry_colors::Vector{UInt8}
    parent::Union{Nothing,String}
    patch::Union{Nothing,FramePatch}
    click::Union{Nothing,ClickBinding}
end

JointMechanism(id,action,effects,references,event,anchors,spacing,colors,parent,patch) =
    JointMechanism(id,action,effects,references,event,anchors,spacing,colors,parent,patch,nothing)

function frame_patch(output, before, after, anchors; click=nothing)
    output.complete && isempty(output.residual) && all(==("response_trace"),keys(output.public_delta)) ||
        return nothing
    moving = Set{Pixel}()
    fixed = Set{Pixel}()
    for effect in output.effects
        effect.family == :measurement && continue
        portable = effect.family == :translation || relative_effect_roles(click) ||
            !isnothing(click) && click.local_pigment
        union!(portable ? moving : fixed, effect.changed)
    end
    isdisjoint(moving, fixed) || return nothing
    shift_x, shift_y = relative_effect_roles(click) ? anchor(click.support) : isempty(anchors) ?
        isnothing(click) || !click.local_pigment ? (0,0) : anchor(click.support) : first(anchors)
    changes(points, dx, dy) = PixelChange[(x-dx,y-dy,before[y+1,x+1],after[y+1,x+1])
        for (x,y) in sort!(collect(points))]
    return FramePatch(size(before), changes(moving,shift_x,shift_y), changes(fixed,0,0))
end

function support_grid(shape)
    cells = Dict((x,y)=>color for (x,y,color) in shape)
    unit = 0
    for ((x,y),color) in cells, (dx,dy) in ((1,0),(0,1))
        get(cells,(x-dx,y-dy),nothing) == color && continue
        width = 1
        while get(cells,(x+width*dx,y+width*dy),nothing) == color
            width += 1
        end
        unit = gcd(unit,width)
    end
    x0,y0 = anchor(shape)
    canonical = sort!(unique([(div(x-x0,unit),div(y-y0,unit),color) for (x,y,color) in shape]))
    length(canonical) * unit^2 == length(shape) ||
        return (unit=1, canonical=shape_template(shape))
    return (;unit,canonical)
end

geometry(shape) = [(x,y) for (x,y,_) in support_grid(shape).canonical]

function flatten_effect_terms(term)
    if term["kind"] == "Call" && term["operator"] == "pair"
        return reduce(vcat, flatten_effect_terms.(term["args"]))
    end
    return [term]
end

function effect_paths(term, definitions, path=Int[])
    if term["kind"] == "Call" && term["operator"] == "pair"
        return reduce(vcat,[effect_paths(child,definitions,[path; i-1]) for (i,child) in enumerate(term["args"])])
    end
    # A published macro can stand at one raw path while expanding to several
    # local effects. Provenance of a projected port must cover this entire call.
    packed=term["kind"]=="Call" && haskey(definitions,term["operator"])
    count=packed ? length(flatten_effect_terms(expand_library_term(term,definitions))) : 1
    return fill((;path,packed),count)
end

function projection_references(indices, original, calls, occurrences,definitions)
    paths = effect_paths(original,definitions)
    evidence = Set{String}()
    for (path,packed) in paths[indices]
        refs = String[]
        for call in calls
            covered = any(call["source_occurrences"]) do ref
                at = occurrences[ref]
                packed ? at==path : length(at) >= length(path) && at[1:length(path)] == path
            end
            covered && push!(refs,call["definition_ref"])
        end
        isempty(refs) && return String[]
        union!(evidence,refs)
    end
    return sort!(collect(evidence))
end

function joint_model(compiled, program, original, definitions, calls, occurrences, before, after)
    isempty(calls) && return nothing
    expanded = expand_library_term(program, definitions)
    effects = compiled.output.effects
    terms = flatten_effect_terms(expanded)
    length(terms) == length(effects) || error("Published effects differ from the certified relation")
    for (effect, term, (pre, post)) in zip(effects, terms, compiled.roles)
        term == decode_model_term(effect, pre, post) ||
            error("A published effect does not use its typed binding")
    end
    references = sort!(unique(String[call["definition_ref"] for call in calls]))
    id = "joint-" * content_hash(JSON.json([compiled.output.event_id, references, compiled.roles]))
    joint = observed_joint_model(compiled.output,before,after;id,references)
    worlds=[joint;competing_count_domains(joint,compiled.output,before,after)]
    moved = findall(effect->effect.family == :translation,joint.effects)
    (isempty(moved) || length(moved) == length(joint.effects)) && return worlds
    projected = projection_references(moved,original,calls,occurrences,definitions)
    isempty(projected) && return worlds
    subid = "joint-" * content_hash(JSON.json([id,moved,projected]))
    click = joint.click
    if relative_effect_roles(click)
        click = ClickBinding(click.support,click.point,false,click.offsets[moved])
    end
    return [worlds;JointMechanism(subid,joint.action_id,joint.effects[moved],projected,joint.training_event,
        joint.anchors,joint.spacing,joint.entry_colors,id,nothing,click)]
end

"""Compile specific public effects with the same binding and feedback semantics as a published definition."""
function observed_joint_model(output,before,after;id="observed-" * output.event_id,references=String[],
                              before_groups=nothing)
    effects = output.effects
    isnothing(before_groups) && (before_groups = public_components(before))
    enclosed = enclosure_pairs(before_groups)
    enclosed_targets = [item.target for item in enclosed]
    models = EffectModel[]
    moving = MotionShape[]
    for effect in effects
        before_role = effect.before
        if effect.family == :translation
            push!(moving, before_role)
        end
        meter = effect.family == :measurement ? effect.context.binding : nothing
        prototype = effect.family == :count ? effect.context.prototype :
            isnothing(meter) ? shape_template(before_role) : MotionShape()
        position = effect.family == :pigment ? anchor(before_role) : nothing
        visibility = effect.family == :count ? effect.context.visibility : ColorCell[]
        domain = get(effect.context,:domain,CountDomain())
        model = EffectModel(effect.family,prototype,position,copy(effect.values),visibility,
            effect.family==:translation && before_role in enclosed_targets,meter,domain)
        if !isnothing(model.numeric)
            data = effect.context
            x,y = effect.family==:count ? (data.before_count,data.after_count) : (data.before_value,data.after_value)
            local_output_observed(output,effect) || (y=nothing)
            meters = trial_meters(output)
            operand = numeric_operand(model,before,before_groups,meters)
            state = isnothing(operand) ? numeric_state(nothing) :
                bound_numeric_state(x,effect.family,before,before_groups,operand.members,output.action;meters)
            observe_numeric!(model.numeric,output.event_id,x,y,state;reads=[output.before_id,output.event_id],
                capacity=isnothing(meter) ? nothing : meter_length(meter.face.box))
            isnothing(y) || push!(model.readings,(before=x,after=y,event=output.event_id))
        end
        push!(models,model)
    end
    anchors = anchor.(moving)
    spacing = isempty(anchors) ? Pixel[] : [a .- first(anchors) for a in anchors]
    old_support = Set(pixel for shape in moving for pixel in effect_points(shape))
    entering = Set{Pixel}()
    for (effect, model) in zip(effects, models)
        effect.family == :translation || continue
        dx,dy = model.values
        union!(entering, setdiff(Set((x+dx,y+dy) for (x,y,_) in effect.before), old_support))
    end
    entry_colors = sort!(unique(UInt8[before[y+1,x+1] for (x,y) in entering]))
    action = output.action["id"]
    event = output.event_id
    click = if action == 6
        point = (output.action["x"],output.action["y"])
        support = point_component(before_groups,point)
        if !isnothing(support)
            local_pigment = all(effect->effect.family == :pigment && effect.before == support,effects)
            relative = all(effect->effect.family in (:translation,:pigment,:count),effects)
            offsets = relative ? Union{Nothing,Pixel}[
                effect.family == :count ? nothing : anchor(effect.before) .- anchor(support)
                for effect in effects] : Union{Nothing,Pixel}[]
            ClickBinding(support,point,local_pigment,offsets)
        end
    end
    patch = frame_patch(output,before,after,anchors;click)
    return JointMechanism(id,action,models,references,event,anchors,spacing,entry_colors,nothing,patch,click)
end

"""Competing object-count interpretations of the same confirmed display pixels."""
function competing_count_domains(rule,output,before,after;groups=nothing)
    displays=[e for e in output.effects if e.family==:measurement && local_output_observed(output,e)]
    isempty(displays) && return JointMechanism[]
    isnothing(groups) && (groups=public_components(before))
    post=public_components(after)
    domain=CountDomain(MeterBinding[],true)
    worlds=JointMechanism[]
    seen=Set{String}()
    for e in displays
        binding=e.context.binding
        members=[s for s in Iterators.flatten((groups,post)) if in_display(s,binding)]
        for s in members
            template=shape_template(s)
            definition=count_domain_ref(domain,template)
            definition in seen && continue
            push!(seen,definition)
            old=discrete_members(domain,template,before,groups,())
            new=discrete_members(domain,template,after,post,())
            x,y=length(old),length(new)
            # Keep the unchanged interpretation too. Its claim about cardinality
            # can disagree with a changing continuous read of the same pixels.
            model=EffectModel(:count,template,nothing,[y-x],ColorCell[],false,nothing,domain)
            state=bound_numeric_state(x,:count,before,groups,old,output.action;meters=trial_meters(output))
            observe_numeric!(model.numeric,output.event_id,x,y,state;reads=[output.before_id,output.event_id])
            push!(model.readings,(before=x,after=y,event=output.event_id))
            id="observed-domain-"*semantic_hash([rule.id,definition])
            click=isnothing(rule.click) ? nothing : ClickBinding(rule.click.support,rule.click.point,false,[nothing])
            push!(worlds,JointMechanism(id,rule.action_id,[model],String[],rule.training_event,
                Pixel[],Pixel[],UInt8[],rule.id,nothing,click))
        end
    end
    return worlds
end

function numeric_calibration_reads(model)
    bindings=model.family==:count ? count_exclusions(model.count_domain,model.template) :
        isnothing(model.measurement) ? () : (model.measurement,)
    return String[ref for b in bindings for ref in (b.face.source,b.calibrated_at)]
end

"""Propose the observable discrete count under a newly witnessed display boundary."""
function revised_count_scopes(rule,trial,meters,pre,post;known=(),witnesses=Dict(),frame_components=nothing)
    rule.action_id==trial.action["id"] && !isempty(meters) || return JointMechanism[]
    output=trial.effects
    isnothing(output) && return JointMechanism[]
    any(k->haskey(output.public_delta,k),("object_boundary","levels_completed")) && return JointMechanism[]
    if rule.action_id==6
        trial_click_matches(frame_components,rule.click,trial,pre) || return JointMechanism[]
    end
    sample=trial.sample
    worlds=JointMechanism[]
    for (slot,model) in enumerate(rule.effects)
        model.family==:count || continue
        template=model.template
        existing=count_exclusions(model.count_domain,template)
        prior=Set(meter_identity.(existing))
        observed=get!(witnesses,Tuple(template)) do
            filter(count_exclusions(CountDomain(meters),template)) do binding
                meter_identity(binding) ∉ output.uncertain_meters &&
                    !isnothing(read_meter(sample.before,binding)) && !isnothing(read_meter(sample.after,binding)) &&
                    any(s->shape_template(s)==template && in_display(s,binding),Iterators.flatten((pre,post)))
            end
        end
        introduced=filter(b->meter_identity(b) ∉ prior,observed)
        isempty(introduced) && continue
        domain=CountDomain(sort!([existing;introduced];by=meter_identity))
        identity=count_domain_ref(domain,template)
        id="domain-refinement-"*semantic_hash([rule.id,slot,identity])
        id in known && continue
        next=EffectModel(:count,template,nothing,Int[],model.visibility,false,nothing,domain)
        a=numeric_operand(next,sample.before,pre,meters)
        b=numeric_operand(next,sample.after,post,meters)
        (isnothing(a) || isnothing(b)) && continue
        push!(next.values,b.value-a.value)
        push!(next.readings,(before=a.value,after=b.value,event=sample.event_id))
        state=bound_numeric_state(a.value,:count,sample.before,pre,a.members,trial.action;
            meters,history=sample.previous_actions)
        observe_numeric!(next.numeric,sample.event_id,a.value,b.value,state;
            guard_input=NUMERIC_GUARD_COVER[] && numeric_guard_trial(trial) ? (;meters,a.instance) : nothing,
            reads=unique([rule.training_event;sample.before_id;sample.event_id;numeric_calibration_reads(next)]))
        click=isnothing(rule.click) ? nothing : ClickBinding(rule.click.support,rule.click.point,false,[nothing])
        push!(worlds,JointMechanism(id,rule.action_id,[next],String[],sample.event_id,
            Pixel[],Pixel[],UInt8[],rule.id,nothing,click))
    end
    return worlds
end

# The action may leave a calibrated display unchanged. Such an endpoint is
# evidence only when the same binding is readable over the recorded receipt.
function observed_meter_transition(trial, instance)
    output = trial.effects
    isnothing(output) && return nothing
    instance in output.uncertain_meters && return nothing
    matching = filter(e -> e.family == :measurement && e.context.instance == instance, output.effects)
    if !isempty(matching)
        length(matching) == 1 && local_output_observed(output, only(matching)) || return nothing
        reading = only(matching).context
        return (before=reading.before_value, after=reading.after_value, event=trial.sample.event_id)
    end
    live = findfirst(b -> meter_identity(b) == instance, output.live_meters)
    isnothing(live) && return nothing
    binding = output.live_meters[live]
    before = read_meter(trial.sample.before, binding)
    after = read_meter(trial.sample.after, binding)
    isnothing(before) || before != after ? nothing : (;before, after, event=trial.sample.event_id)
end

function numeric_operand(model,frame,groups,meters;visibility=model.visibility,projection=nothing,observed=nothing)
    if model.family==:count
        visible_support(frame,visibility) || return nothing
        domain=model.count_domain
        members = if !isnothing(projection) && domain.include_displays && isempty(domain.exclusions)
            projected_count_members!(projection,model.template)
        else
            discrete_members(domain,model.template,frame,groups,meters;observed)
        end
        isnothing(members) && return nothing
        return (;kind=:count,instance=count_domain_ref(model.count_domain,model.template),
            unit="discrete-component",members,value=length(members),capacity=nothing,visibility)
    end
    isnothing(model.measurement) && return nothing
    binding = match_meter(model.measurement,meters)
    isnothing(binding) && return nothing
    value = read_meter(frame,binding)
    isnothing(value) && return nothing
    box=binding.face.box
    support=ColorCell[(x,y,frame[y+1,x+1]) for x in box.x:box.x+box.width-1 for y in box.y:box.y+box.height-1]
    return (;kind=:measurement,unit=METER_UNIT,method=METER_METHOD,instance=meter_identity(binding),
        members=[support],binding,value,capacity=meter_length(box))
end

"""Scope and symbol meanings frozen once per action/port for independent raw-frame replay."""
function numeric_read_contract(model,part;value_only=false)
    family=string(model.family)
    input=part.operand
    if model.family==:count
        source=(;template=model.template,include_displays=model.count_domain.include_displays,
            exclusions=count_exclusions(model.count_domain,model.template),input.visibility)
    else
        source=(;input.binding)
    end
    if value_only
        meters=model.family==:count && !source.include_displays ? part.live_meters : ()
        return (;family,input.instance,input.unit,input.capacity,source,before=part.basis,meters)
    end
    return (;family,input.instance,input.unit,input.capacity,source,before=part.basis,
        component_palette=collect(0:15),numeric_history_version=NUMERIC_HISTORY_VERSION,
        state=part.numeric_state,meters=part.live_meters,language=model.numeric.role_language)
end

function quantity_scope_reads(scope)
    bindings=scope.family=="count" ? [scope.source.exclusions;collect(scope.meters)] : (scope.source.binding,)
    return unique(String[ref for b in bindings for ref in (b.face.source,b.calibrated_at)])
end

function frozen_count_members(scope,frame,groups)
    scope.family=="count" || error("Unsupported numeric observation family")
    source=scope.source
    visible_support(frame,source.visibility) || return nothing
    domain=CountDomain(source.exclusions,source.include_displays)
    return discrete_members(domain,source.template,frame,groups,scope.meters)
end

function frozen_numeric_value(scope,frame,groups)
    scope.family=="measurement" && return read_meter(frame,scope.source.binding)
    members=frozen_count_members(scope,frame,groups)
    return isnothing(members) ? nothing : length(members)
end

function quantity_source_points(scope,before_members,after_members,frame)
    points=Set((x,y) for members in (before_members,after_members) for support in members for (x,y,_) in support)
    scope.family=="count" && union!(points,effect_points(scope.source.visibility))
    # A zero-to-zero count without a visible anchor covers the complete frame.
    isempty(points) && union!(points,((p[2]-1,p[1]-1) for p in CartesianIndices(frame)))
    return points
end

"""Only aligned final readings of the original adjacent events support a numerical distinction."""
function numeric_guard_trial(trial)
    output=trial.effects
    isnothing(output) && return false
    sample=trial.sample
    pattern=output.pattern
    return !isnothing(pattern) && pattern.event==output.event_id==sample.event_id &&
        pattern.before==output.before_id==sample.before_id && output.action==trial.action &&
        sample.action==trial.action["id"] && pattern.boundary==:continuous &&
        pattern.before_phase==output.frame_before && !isempty(pattern.windows) &&
        length(pattern.windows)==output.frame_after+1 &&
        first(pattern.windows).before_size==size(sample.before) &&
        last(pattern.windows).after_size==size(sample.after) &&
        all(w->w.alignment==:aligned,pattern.windows)
end

function numeric_training_row(model,trial;language=model.numeric.role_language,scope_witness=false)
    output = trial.effects
    isnothing(output) && return nothing
    sample=trial.sample
    meters = trial_meters(output)
    (;groups,projection)=numeric_training_view(sample.before,meters)
    operand = numeric_operand(model,sample.before,groups,meters;projection)
    isnothing(operand) && return (;before=nothing,after=nothing,state=numeric_state(nothing))
    x = operand.value
    state = bound_numeric_state(x,model.family,sample.before,groups,operand.members,trial.action;
        meters,history=sample.previous_actions,language,training_projection=projection)
    if haskey(output.public_delta,"levels_completed") || haskey(output.public_delta,"object_boundary")
        return (;before=x,after=nothing,state)
    end
    function read_post()
        frame=numeric_training_view(sample.after,meters)
        numeric_operand(model,sample.after,frame.groups,meters;projection=frame.projection)
    end
    post=nothing
    y = if model.family==:measurement
        # A geometrically similar but newly calibrated meter is another domain.
        row = meter_identity(model.measurement)==operand.instance ? observed_meter_transition(trial,operand.instance) : nothing
        isnothing(row) || row.before!=x ? nothing : row.after
    else
        changed = filter(output.effects) do e
            e.family==:count && count_domain_ref(e.context.domain,e.context.prototype)==operand.instance
        end
        if length(changed)==1 && local_output_observed(output,only(changed))
            c = only(changed).context
            c.before_count==x ? c.after_count : nothing
        elseif model.count_domain.include_displays || scope_witness || isempty(changed) && isempty(output.residual) && isempty(output.alternatives) && output.complete
            post = read_post()
            isnothing(post) ? nothing : post.value
        end
    end
    if NUMERIC_GUARD_COVER[] && !isnothing(y) && numeric_guard_trial(trial)
        # Keep the calibration set that was used for this row. A later
        # display discovery must not silently reinterpret an old count.
        isnothing(post) && (post=read_post())
        if !isnothing(post) && post.instance==operand.instance && post.value==y
            return (;before=x,after=y,state,guard_input=(;meters,operand.instance))
        end
    end
    return (;before=x,after=y,state)
end

"""Enrich an existing reading only if its original inputs and output replay exactly.
No new observation, vocabulary, or ordinary search step is charged for this operation."""
function backfill_numeric_guard!(f,event,before_id,row,capacity)
    NUMERIC_GUARD_COVER[] && !isnothing(row) || return false
    prior=get(f.rows,event,nothing)
    isnothing(prior) && return false
    input=get(row,:guard_input,nothing)
    !isnothing(input) && isnothing(get(prior,:guard_input,nothing)) &&
        prior.phase==:final && prior.capacity==capacity &&
        !isnothing(prior.before) && !isnothing(prior.after) &&
        prior.before==row.before && prior.after==row.after && prior.state==row.state &&
        before_id in prior.reads && event in prior.reads || return false
    f.rows[event]=merge(prior,(guard_input=input,))
    # Previously the missing row ruled out every cover. Ordinary seeded
    # guards and scheduled searches keep their own answers and positions.
    batch=numeric_partition_batch()
    for term in f.terms
        seed_numeric_covers!(f,term,f.claims[(term,())].answers;batch)
    end
    return true
end

# Only an absent event with a readable trial is certain to add a new row.
# A re-observation can be identical and a guard backfill need not run at all.
function appending_numeric_row(f,trial,backfill)
    event=trial.sample.event_id
    !isnothing(trial.effects) && !(event in backfill) && !haskey(f.rows,event)
end

# Duplicates make the boundary arrive earlier, which remains conservative.
function frozen_numeric_refit(f,pending,backfill)
    length(pending)>1 || return nothing
    run=RefitSingletons(f)
    for trial in Iterators.reverse(pending)
        appending_numeric_row(f,trial,backfill) || continue
        run.boundary=trial.sample.event_id
        break
    end
    run
end

function refine_measurement_scope(rule,trials;work=1,language=nothing,frame_components=nothing)
    any(e->!isnothing(e.numeric),rule.effects) || return rule
    source = findfirst(t->t.sample.event_id==rule.training_event,trials)
    isnothing(source) && return rule
    action=trials[source].action
    refined=map(rule.effects) do model
        isnothing(model.numeric) && return model
        extension=additional_numeric_roles(model.numeric.role_language,language;deduplicate=NUMERIC_RELEVANCE[])
        expanded=!isempty(extension)
        backfill=Set{String}()
        pending=filter(trials) do trial
            trial.action["id"]==action["id"] || return false
            event=trial.sample.event_id
            prior=get(model.numeric.rows,event,nothing)
            # A settled row needs neither a fresh click comparison nor a
            # training read unless its language, history or guard may grow.
            revisit=expanded || isnothing(prior) || event==rule.training_event &&
                !haskey(prior.state.features,"previous-public-action") &&
                !isnothing(numeric_previous_action(trial.action["id"],trial.sample.previous_actions))
            if !revisit && !(NUMERIC_GUARD_COVER[] && isnothing(get(prior,:guard_input,nothing)) &&
                    prior.phase==:final && !isnothing(prior.before) && !isnothing(prior.after))
                count_work!("trial_scope_unchanged")
                return false
            end
            if rule.action_id==6 && trial.action!=action
                trial_click_matches(frame_components,rule.click,trial) || return false
            end
            revisit && return true
            # Initial observations without action history still require a
            # replay of their aligned original row to establish guard input.
            numeric_guard_trial(trial) || return false
            push!(backfill,event)
            return true
        end
        isempty(pending) && return model
        withdraw=appending_numeric_row(model.numeric,first(pending),backfill)
        f=refit_numeric_frontier(model.numeric;withdraw)
        expanded && merge!(f.role_language,extension)
        readings=copy(model.readings)
        capacity=isnothing(model.measurement) ? nothing : meter_length(model.measurement.face.box)
        changed=expanded
        refit=frozen_numeric_refit(f,pending,backfill)
        for trial in pending
            row=numeric_training_row(model,trial;language=f.role_language,
                scope_witness=startswith(rule.id,"domain-refinement-") && trial.sample.event_id==rule.training_event)
            isnothing(row) && continue
            event=trial.sample.event_id
            if event in backfill
                changed |= backfill_numeric_guard!(f,event,trial.sample.before_id,row,capacity)
                continue
            end
            changed=true
            reads=unique([trial.sample.before_id;event;numeric_calibration_reads(model)])
            if startswith(rule.id,"domain-refinement-") && event==rule.training_event
                old=get(model.numeric.rows,event,nothing)
                isnothing(old) || union!(reads,old.reads)
            end
            observe_numeric!(f,event,row.before,row.after,row.state;capacity,reads,refit,
                guard_input=get(row,:guard_input,nothing))
            idx=findfirst(r->r.event==event,readings)
            if !isnothing(row.before) && !isnothing(row.after)
                measured=(before=row.before,after=row.after,event)
                isnothing(idx) ? push!(readings,measured) : (readings[idx]=measured)
            elseif !isnothing(idx)
                deleteat!(readings,idx)
            end
            advance_numeric!(f,work)
        end
        check_numeric_refit(f,refit)
        if !isnothing(refit) && refit.requested>0
            count_work!("numeric_refit_singletons_requested",refit.requested)
            count_work!("numeric_refit_singletons_scheduled",refit.scheduled)
        end
        changed || return model
        return EffectModel(model.family,model.template,model.position,model.values,model.visibility,
            model.enclosed,model.measurement,model.count_domain,readings,f)
    end
    all(x->first(x)===last(x),zip(rule.effects,refined)) && return rule
    return JointMechanism(rule.id,rule.action_id,refined,rule.references,rule.training_event,rule.anchors,
        rule.spacing,rule.entry_colors,rule.parent,rule.patch,rule.click)
end

function advance_numeric_port(rule,slot,work)
    models=copy(rule.effects)
    m=models[slot]
    f=advanced_numeric_frontier(m.numeric,work)
    models[slot]=EffectModel(m.family,m.template,m.position,m.values,m.visibility,m.enclosed,m.measurement,
        m.count_domain,m.readings,f)
    return JointMechanism(rule.id,rule.action_id,models,rule.references,rule.training_event,rule.anchors,
        rule.spacing,rule.entry_colors,rule.parent,rule.patch,rule.click)
end

function decode_model_term(effect, pre, post)
    convert(term::Literal) = wire_const(term.sort, term.value)
    convert(term::Slot) = wire_slot(term.index)
    convert(term::Call) = wire_call(term.name, convert.(term.children))
    return convert(effect_program(effect, Slot(pre), Slot(post)))
end

function read_joint_mechanisms(published, corpus, pairs)
    bundle = published.bundle
    bundle["source_programs"] == corpus.programs &&
        (bundle["origins"] == corpus.origins || bundle["origins"] == exact_effect_origins(corpus,bundle["library"])) ||
        error("Released training sources differ from public evidence")
    registry, definitions = registry_from(bundle["signature"],bundle["library"])
    occurrences = Dict(row["occurrence_id"]=>row["expression_path"] for row in bundle["origins"])
    frames = Dict(post.event["event_id"]=>(last(pre.observation.frames),last(post.observation.frames))
        for (pre,post) in pairs)
    models = JointMechanism[]
    for (index, (text, compiled)) in enumerate(zip(bundle["rewritten_programs"], corpus.compiled))
        calls = filter(call -> call["program_index"] == index - 1, bundle["calls"])
        original = decode_program(corpus.programs[index],registry)
        learned = joint_model(compiled,decode_program(text,registry),original,definitions,calls,
            occurrences,frames[compiled.output.event_id]...)
        isnothing(learned) || append!(models,learned)
    end
    return models
end

binding_view(model) = model.enclosed ? "geometry-support" : "color-support"

const RolePostings = Dict{Symbol,Dict{Any,Vector{MotionShape}}}

struct EffectRoleIndex
    grids::IdDict{MotionShape,NamedTuple}
    signatures::RolePostings
    competition::Union{Nothing,NamedTuple}
    comparisons::Vector{NamedTuple}
end

EffectRoleIndex(competition=nothing) = EffectRoleIndex(IdDict(),Dict(),competition,NamedTuple[])

indexed_grid(shape,::Nothing) = support_grid(shape)
indexed_grid(shape,index::EffectRoleIndex) = get!(() -> support_grid(shape),index.grids,shape)

function support_signature(shape,view,index)
    view == :appearance && return shape_template(shape)
    view == :geometry_sha256 && return open_role_geometry(shape)
    grid = indexed_grid(shape,index).canonical
    return view == :enclosure ? [(x,y) for (x,y,_) in grid] : grid
end

function matching_supports(index,groups,view,expected)
    if isnothing(index)
        return filter(shape->support_signature(shape,view,index) == expected,groups)
    end
    postings = get!(index.signatures,view) do
        by_signature = Dict{Any,Vector{MotionShape}}()
        for shape in groups
            key = support_signature(shape,view,index)
            push!(get!(Vector{MotionShape},by_signature,key),shape)
        end
        by_signature
    end
    return get(postings,expected,MotionShape[])
end

function model_candidates(model, groups, enclosed_targets, role_index)
    view = model.enclosed ? :enclosure : :grid
    expected = support_signature(model.template,view,role_index)
    return matching_supports(role_index,model.enclosed ? enclosed_targets : groups,view,expected)
end

function model_binding(model, groups, enclosed_targets; position=nothing, role_index=nothing)
    candidates = model_candidates(model,groups,enclosed_targets,role_index)
    isnothing(position) || (candidates = filter(shape->anchor(shape) == position,candidates))
    return length(candidates) == 1 ? only(candidates) : nothing
end

"""Enumerate witnessed spacings as joins over the absolute anchors of candidate roles."""
function motion_role_bindings(rule,movers,groups,enclosure,index;join_pairs=exact_join_pairs)
    length(movers) == length(rule.spacing) && !isempty(movers) || return Vector{MotionShape}[]
    targets = [role.target for role in enclosure]
    first_model = rule.effects[first(movers)]
    source_unit = indexed_grid(first_model.template,index).unit
    origins = model_candidates(first_model,groups,targets,index)
    rows = [[shape] for shape in origins]
    for (port,id) in enumerate(movers[2:end])
        isempty(rows) && break
        candidates = model_candidates(rule.effects[id],groups,targets,index)
        positions = Pixel[]
        pending = Vector{MotionShape}[]
        for row in rows
            delta = rule.spacing[port+1] .* indexed_grid(first(row),index).unit
            all(v->mod(v,source_unit) == 0,delta) || continue
            point = anchor(first(row)) .+ div.(delta,source_unit)
            any(shape->anchor(shape) == point,row) && continue
            push!(pending,row)
            push!(positions,point)
        end
        matches = join_pairs(positions,Pixel[anchor(shape) for shape in candidates])
        rows = [[pending[left];[candidates[right]]] for (left,right) in matches]
    end
    return rows
end

const MOTION_DIMENSION=DimensionDefinition(:translation,:support,"screen-pixel")

function evaluate_dimension(definition::DimensionDefinition,delta,trained_unit,bound_unit)
    definition==MOTION_DIMENSION && length(delta)==2 && all(strict_integer,delta) &&
        positive_integer(trained_unit) && positive_integer(bound_unit) ||
        throw(ArgumentError("Expected displacement and two positive grid units"))
    scaled=Tuple(Base.Checked.checked_mul(v,bound_unit) for v in delta)
    all(v->iszero(mod(v,trained_unit)),scaled) || return nothing
    return div.(scaled,trained_unit)
end

function motion_fragment(model,bound,index,relative;groups=nothing,before_ref=nothing,history=nothing,defer=false)
    if !isnothing(model.output_relation)
        solved = open_effect_value(model.output_relation,bound,groups,index;before_ref,history,defer)
        isnothing(solved) && return nothing
        return merge(solved,(;family=:translation,basis=bound,expected=solved.value,value=anchor(bound),relative,
            reads=model.output_relation.reads))
    end
    unit = indexed_grid(model.template,index).unit
    expected=evaluate_dimension(MOTION_DIMENSION,model.values,unit,indexed_grid(bound,index).unit)
    isnothing(expected) && return nothing
    return (family=:translation,basis=bound,expected,value=anchor(bound),relative=relative)
end

function destination_colors(frame,movers)
    prior = Set(point for part in movers for point in effect_points(part.basis))
    destination = Set((x+part.expected[1],y+part.expected[2]) for part in movers for (x,y,_) in part.basis)
    all(((x,y),)->checkbounds(Bool,frame,y+1,x+1),destination) || return nothing
    return sort!(unique(UInt8[frame[y+1,x+1] for (x,y) in setdiff(destination,prior)]))
end

function joint_motion_fragments(rule,movers,frame,groups,enclosure,index,guard;
                                base,before_ref=nothing,history=nothing,rows=motion_role_bindings(rule,movers,groups,enclosure,index))
    isempty(rows) && return nothing
    fragments = [[motion_fragment(rule.effects[id],shape,index,true;groups,before_ref,history) for (id,shape) in zip(movers,row)] for row in rows]
    length(rows) == 1 && return any(isnothing,only(fragments)) ? nothing : only(fragments)
    colors = [any(isnothing,parts) ? nothing : destination_colors(frame,parts) for parts in fragments]
    observed = findall(!isnothing,colors)
    competition = isnothing(index) ? nothing : index.competition
    verdicts = fill(unknown_truth,length(rows))
    guards = map(fragments) do parts
        (isnothing(guard) || any(isnothing,parts)) && return unknown_truth
        joint = copy(base)
        joint[movers] = parts
        return guard(joint)
    end
    result = competing_entry_colors(competition,rule.entry_colors,colors[observed])
    for (at,same) in zip(observed,result.matches)
        verdicts[at] = ismissing(same) ? unknown_truth : same ? proven : disproven
    end
    for i in eachindex(verdicts)
        if guards[i] == disproven
            verdicts[i] = disproven
        elseif !isnothing(guard) && guards[i] == unknown_truth && verdicts[i] == proven
            verdicts[i] = unknown_truth
        end
    end
    if !isnothing(index) && !isnothing(competition)
        push!(index.comparisons,(;rule=rule.id,training=rule.training_event,expected_entry=rule.entry_colors,
            backend=result.backend,scope=:entry_and_guard,reads=result.reads,receipt=competition.snapshot,
            candidates=[(;positions=anchor.(rows[i]),entry=colors[i],guard=isnothing(guard) ? "not_required" : string(guards[i]),
                verdict=string(verdicts[i])) for i in eachindex(rows)]))
    end
    accepted = findall(==(proven),verdicts)
    length(accepted) == 1 && all(!=(unknown_truth),verdicts) || return nothing
    alternatives = Tuple(sort!([isnothing(c) ? (:outside,) : Tuple(Int.(c)) for c in colors];by=repr))
    layout = Tuple(sort!([(Tuple(anchor.(row)),isnothing(c) ? nothing : Tuple(c))
        for (row,c) in zip(rows,colors)];by=first))
    rivals = length(movers) == 1 ? [(support=only(row),bounds=(extrema(first,only(row))...,
        extrema(cell->cell[2],only(row))...)) for row in rows] : nothing
    return [merge(part,(;entry_alternatives=alternatives,rival_layout=layout,rival_regions=rivals))
        for part in fragments[only(accepted)]]
end

visible_support(frame,visibility) = all(cell -> checkbounds(Bool,frame,cell[2]+1,cell[1]+1) &&
    frame[cell[2]+1,cell[1]+1] == cell[3],visibility)

function model_count(model, frame, groups; visibility=model.visibility,meters=())
    visible_support(frame,visibility) || return nothing
    members = discrete_members(model.count_domain,model.template,frame,groups,meters)
    return isnothing(members) ? nothing : length(members)
end

function bound_quantity_fragment(model,operand,meters)
    n=operand.value
    fragment=(;family=model.family,basis=n,value=n,operand,operand.instance,live_meters=meters)
    if model.family==:count
        support=sort!(reduce(vcat,operand.members;init=ColorCell[]))
        return merge(fragment,(;token_support=support,operand.visibility,meters=collect(meters)))
    end
    return merge(fragment,(;operand.binding))
end

# Only a frame's measured pixels and memberships are shared between trials.
# The index of qualified programs still belongs to the current rule fit.
struct TrialNumericInputs
    programs::TrialProgramCache
    frame::RelationNumericInputs
end

function result_model(model, before, groups, enclosure, action; meters=(),clicked=nothing,
                      position=nothing,shift=nothing,role_index=nothing,history=nothing,numeric_cache=nothing,before_ref=nothing,
                      defer=false,trial_consensus_only=false)
    if model.family == :translation
        bound = model_binding(model, groups, [role.target for role in enclosure];position,role_index)
        isnothing(bound) && return nothing
        return motion_fragment(model,bound,role_index,!isnothing(position);groups,before_ref,history,defer)
    elseif model.family in (:count,:measurement)
        visibility = isnothing(shift) ? model.visibility :
            ColorCell[(x+shift[1],y+shift[2],color) for (x,y,color) in model.visibility]
        work=numeric_cache isa NamedTuple && numeric_cache.work.before==before_ref ? numeric_cache.work : nothing
        projection=if NUMERIC_ROLE_DEMAND[] && !isnothing(work) && work.version==2
            get(work.projections,(before,groups,meters),nothing)
        end
        trial=numeric_cache isa TrialNumericInputs
        reader=trial ? numeric_cache.frame : numeric_cache
        scene=if reader isa RelationNumericInputs && isnothing(model.output_relation) &&
                model.family==:count && visible_support(before,visibility)
            relation_numeric_scene!(reader,before,groups,meters;trial)
        end
        observed=isnothing(scene) ? nothing : scene.observed
        operand = numeric_operand(model,before,groups,meters;visibility,projection,observed)
        isnothing(operand) && return nothing
        if !isnothing(model.output_relation)
            fragment=bound_quantity_fragment(model,operand,meters)
            previous_action=numeric_previous_action(action["id"],history)
            solved=evaluate_output_image(model.output_relation,[(operand.value,)],Tuple[],previous_action,before_ref;defer)
            isnothing(solved) && return nothing
            scope=numeric_read_contract(model,fragment;value_only=true)
            reads=union(model.output_relation.reads,quantity_scope_reads(scope))
            return merge(fragment,solved,(;value=operand.value,expected=solved.value,reads))
        end
        n = operand.value
        guard_instance=visibility==model.visibility ? operand.instance : nothing
        if reader isa RelationNumericInputs && isnothing(scene)
            scene=relation_numeric_scene!(reader,before,groups,meters;trial)
        end
        state = bound_numeric_state(n,model.family,before,groups,operand.members,action;meters,history,
            language=model.numeric.role_language,work,relation_scene=scene)
        if trial_consensus_only
            programs=trial ? numeric_cache.programs : numeric_cache
            expected=programs isa TrialProgramCache ?
                trial_consensus!(programs,model.numeric,state,n,operand.capacity,guard_instance) :
                numeric_consensus(numeric_successors(model.numeric,state,n;upper=operand.capacity,instance=guard_instance))
            return merge(bound_quantity_fragment(model,operand,meters),(;expected))
        end
        function evaluated(obligations)
            scalar_binding=if numeric_cache isa NamedTuple && numeric_cache.work.before==before_ref
                (;numeric_cache.work,numeric_cache.version,numeric_cache.port,action=action_key(action),
                    channel=effect_channel(model.family,operand.instance),operand.capacity)
            end
            spellings=numeric_cache isa RelationNumericInputs ? numeric_cache.spellings : nothing
            blocks,images = numeric_image_batch(model.numeric,state,n;upper=operand.capacity,scalar_binding,instance=guard_instance,spellings)
            definition=model.family==:count ? COUNT_DIMENSION : METER_DIMENSION
            reading=evaluate_dimension(definition,images)
            reads = numeric_image_reads(blocks)
            return (;images,reading.expected,reads,numeric_obligations=obligations)
        end
        result = if isnothing(numeric_cache)
            evaluated(numeric_obligations(model.numeric))
        else
            cache=numeric_cache isa Union{NamedTuple,RelationNumericInputs} ? numeric_cache.profiles : numeric_cache
            profiles = get!(Dict{Any,NamedTuple},cache,model.numeric)
            obligations = get!(() -> numeric_obligations(model.numeric),profiles,:numeric_obligations)
            get!(() -> evaluated(obligations),profiles,(state,n,operand.capacity,operand.instance,guard_instance))
        end
        common = (;family=model.family,basis=n,result.expected,value=n,operand,result.images,result.reads,operand.instance,
            numeric_state=state,live_meters=meters,result.numeric_obligations)
        if model.family==:count
            support = sort!(reduce(vcat,operand.members;init=ColorCell[]))
            return merge(common,(;token_support=support,visibility,meters=collect(meters)))
        end
        return merge(common,(;operand.binding))
    elseif model.family == :pigment
        position = isnothing(clicked) ? something(position,model.position) : anchor(clicked)
        x,y = position
        seen = isnothing(clicked) ? [s for s in groups if anchor(s) == position &&
            position_offsets(s) == position_offsets(model.template)] : [clicked]
        length(seen) == 1 || return nothing
        bound = only(seen)
        if !isnothing(model.output_relation)
            solved = open_effect_value(model.output_relation,bound,groups,role_index;before_ref,history,defer)
            isnothing(solved) && return nothing
            return merge(solved,(;family=:pigment,basis=bound,expected=solved.value,value=Int(before[y+1,x+1]),
                reads=model.output_relation.reads))
        end
        return (family=:pigment, basis=bound, expected=last(model.values), value=Int(before[y+1,x+1]))
    elseif model.family != :selection
        error("No joint consumer for " * string(model.family))
    end
    length(enclosure) == 1 || return nothing
    xy = (action["x"],action["y"])
    control_shape = only(enclosure).target
    targets = [shape for shape in groups if xy in effect_points(shape) &&
        geometry(shape) == geometry(model.template) &&
        position_offsets(shape) == position_offsets(control_shape)]
    length(targets) == 1 || return nothing
    return (family=:selection, basis=only(targets), expected=anchor(only(targets)), value=anchor(only(enclosure).target))
end

function role_at_click(groups,point,regions=nothing,bindings=nothing)
    x,y = point
    support = if isnothing(regions)
        point_component(groups,point)
    elseif checkbounds(Bool,regions.owner,y+1,x+1)
        regions.groups[regions.owner[y+1,x+1]]
    end
    isnothing(support) && return (;support=nothing)
    binding = isnothing(bindings) ? click_support_signature(support) :
        get!(() -> click_support_signature(support),bindings,support)
    return click_role_signature(binding,point)
end

function click_support_signature(support)
    grid = support_grid(support)
    return (;support,geometry=[(x,y) for (x,y,_) in grid.canonical],origin=anchor(support),
        unit=grid.unit,template=shape_template(support))
end

click_role_signature(binding,point) = merge(binding,(;click=relative_click(point,binding.origin,binding.unit)))

same_click_geometry(actual,expected)=actual.geometry==expected.geometry && actual.click==expected.click

function same_calibrated_measurements(rule,meters)
    return !isempty(rule.effects) && all(rule.effects) do effect
        effect.family==:measurement && !isnothing(effect.measurement) || return false
        binding=match_meter(effect.measurement,meters)
        return !isnothing(binding) && meter_identity(binding)==meter_identity(effect.measurement)
    end
end

function evaluate_joint_rule(rule, before, groups, enclosure, action; meters=(), relative_transfer=false,
                             measurement_transfer=false,observed_click=nothing, trained_click=nothing,
                             role_index=nothing,binding_guard=nothing,role_condition=nothing,history=nothing,before_ref=nothing,
                             output_binding_only=false,numeric_cache=nothing,trial_consensus_only=false,joint_compiler=nothing)
    clicked = nothing
    support = nothing
    relative = false
    shift = nothing
    if rule.action_id == 6 && !all(effect->effect.family == :selection,rule.effects)
        scope = rule.click
        if !isnothing(scope)
            point = (action["x"],action["y"])
            actual = isnothing(observed_click) ? role_at_click(groups,point) : observed_click
            support = actual.support
            matches = false
            if !isnothing(support)
                expected = isnothing(trained_click) ?
                    click_role_signature(click_support_signature(scope.support),scope.point) : trained_click
                relative = relative_effect_roles(scope)
                same_template=actual.template==expected.template
                if same_click_geometry(actual,expected)
                    same_measurement=measurement_transfer && !relative && same_template &&
                        actual.origin!=expected.origin && same_calibrated_measurements(rule,meters)
                    matches=(scope.local_pigment || actual.origin==expected.origin || relative && relative_transfer || same_measurement) &&
                        (!relative || scope.local_pigment || same_template)
                end
                matches && scope.local_pigment && (clicked = support)
                matches && relative && (shift = actual.origin .- expected.origin)
            end
        else
            matches = false
        end
        matches || return (truth=unknown_truth, fragments=fill(nothing,length(rule.effects)),reason="click_role_unproved")
    end
    positions = relative ? [isnothing(offset) ? nothing : anchor(support) .+ offset for offset in rule.click.offsets] :
        fill(nothing,length(rule.effects))
    joint_image=typed_joint_image(rule)
    defer=output_binding_only || !isnothing(joint_image)
    fragments = Union{Nothing,NamedTuple}[result_model(effect,before,groups,enclosure,action;
        meters,clicked,position,shift,role_index,history,before_ref,defer,trial_consensus_only,
        numeric_cache=numeric_cache isa NamedTuple ? merge(numeric_cache,(;port)) : numeric_cache)
        for (port,(effect,position)) in enumerate(zip(rule.effects,positions))]
    output_binding_only && return (truth=unknown_truth,fragments,reason="read_output_binding")
    if !isnothing(role_condition)
        model = only(rule.effects)
        domain = model.enclosed ? [pair.target for pair in enclosure] : groups
        # Color rebinding stays within directly witnessed appearances and geometry.
        shapes = [s for s in domain if length(s) == length(model.template) &&
            position_offsets(s) == position_offsets(model.template)]
        rows = [[s] for s in shapes]
        bound = joint_motion_fragments(rule,[1],before,groups,enclosure,role_index,binding_guard;base=fragments,rows,before_ref,history)
        fragments[1] = isnothing(bound) ? nothing : merge(only(bound),(;contrast_binding=true))
    elseif !relative && any(isnothing,fragments)
        movers = findall(effect->effect.family == :translation,rule.effects)
        if any(i->isnothing(fragments[i]),movers)
            bound = joint_motion_fragments(rule,movers,before,groups,enclosure,role_index,binding_guard;base=fragments,before_ref,history)
            if !isnothing(bound)
                for (i,part) in zip(movers,bound)
                    fragments[i] = part
                end
            end
        end
    end
    closed = !defer || resolve_joint_outputs!(fragments,rule,joint_image,action,before_ref;compiler=joint_compiler)
    any(isnothing,fragments) && return (truth=unknown_truth, fragments, reason="incomplete_effect_binding")
    closed || return (truth=unknown_truth, fragments, reason="unresolved_joint_output")
    open_joint_bindings_agree(rule,fragments) ||
        return (truth=unknown_truth,fragments,reason="unresolved_joint_role_equality")
    relative && (fragments = [merge(part,(click_origin=anchor(support),)) for part in fragments])
    for (effect,fragment) in zip(rule.effects, fragments)
        if effect.family in (:count,:measurement) && isnothing(fragment.expected)
            return (truth=unknown_truth,fragments,reason="competing_measurement_successors")
        elseif effect.family == :count && fragment.expected < 0
            return (truth=disproven, fragments, reason="resource_precondition")
        elseif effect.family == :measurement && !(0 <= fragment.expected <= meter_length(fragment.binding.face.box))
            return (truth=disproven,fragments,reason="resource_precondition")
        elseif effect.family == :pigment && fragment.value != first(effect.values)
            return (truth=disproven, fragments, reason="observed_color_precondition")
        elseif effect.family == :selection && fragment.expected == fragment.value
            return (truth=disproven, fragments, reason="selection_already_matches")
        end
    end
    movers = filter(item->item.family == :translation,fragments)
    anchors = [item.value for item in movers]
    if !isempty(anchors)
        spacing = [p .- first(anchors) for p in anchors]
        first_model = findfirst(effect -> effect.family == :translation,rule.effects)
        trained_unit = support_grid(rule.effects[first_model].template).unit
        bound_unit = support_grid(first(movers).basis).unit
        aligned = length(spacing) == length(rule.spacing) &&
            all(actual .* trained_unit == trained .* bound_unit for (actual,trained) in zip(spacing,rule.spacing))
        if !allunique(anchors) || !aligned
            return (truth=disproven, fragments, reason="joint_role_placement")
        end
        if any(part->part.family == :count, fragments) && anchors != rule.anchors && !relative
            return (truth=unknown_truth, fragments, reason="resource_interaction_scope")
        end
        colors = destination_colors(before,movers)
        isnothing(colors) && return (truth=unknown_truth,fragments,reason="unobserved_destination")
        colors == rule.entry_colors || return (truth=disproven,fragments,reason="entry_colors_out_of_scope")
    end
    any(part->haskey(part,:entry_alternatives),fragments) &&
        return (truth=unknown_truth,fragments,reason="unverified_competing_binding")
    return (truth=proven, fragments, reason="published_joint_effects")
end

assessable_binding(result) = result.truth == proven || result.reason == "unverified_competing_binding"

effect_channel(family, match) = string(family) * "-" * (match isa Tuple ? join(match,"-") : string(match))

function scope_key(fragment)
    # Include the operand binding so two moving roles remain separate channels.
    match = fragment.family == :translation ? fragment.value :
        fragment.family in (:count,:measurement) ? fragment.instance :
        anchor(fragment.basis)
    return effect_channel(fragment.family,match)
end

function plan_channels(fragments)
    scope = Dict{String,Any}()
    for part in fragments
        key = scope_key(part)
        (haskey(scope,key) || isnothing(part.expected) || joint_alternatives(get(part,:joint_prediction,nothing))) && return nothing
        scope[key] = part.expected
    end
    return scope
end

function judge_joint(models, denied, before, action)
    groups = public_components(before)
    enclosure = enclosure_pairs(groups)
    choices = []
    reasons = String[]
    for model in models
        model.action_id == action["id"] && model.id ∉ denied || continue
        evaluation = evaluate_joint_rule(model,before,groups,enclosure,action)
        push!(reasons,evaluation.reason)
        evaluation.truth == proven || continue
        channels = plan_channels(evaluation.fragments)
        isnothing(channels) || push!(choices,(; model, channels, evaluation.fragments))
    end
    isempty(choices) && return (choice=nothing, reason=join(sort!(unique(reasons)),","))
    if any(choice->choice.channels != first(choices).channels, choices)
        return (choice=nothing,reason="competing_effects")
    end
    return (choice=first(choices),reason="published_joint_effects")
end

"""Truth of a joint effect from its actually observed query verdicts."""
function joint_query_truth(assessments)
    checks = values(assessments)
    "refuted" in checks && return disproven
    return !isempty(checks) && all(==("supported"),checks) ? proven : unknown_truth
end

joint_alternatives(prediction) = hasproperty(prediction,:alternatives)

include("DimensionEvidence.jl")

function unique_joint_motion_source(basis,groups)
    template=shape_template(basis)
    return count(s->length(s)==length(basis) && shape_template(s)==template,groups)==1
end

scoped_joint_visual(part) = part.family in (:translation,:pigment) &&
    hasproperty(get(part,:joint_prediction,nothing),:scope)

function read_scoped_joint_visual(part,groups)
    basis=part.basis
    if part.family==:translation
        template=shape_template(basis)
        candidates=filter(s->length(s)==length(basis) && shape_template(s)==template,groups)
        return length(candidates)==1 ? anchor(only(candidates)).-anchor(basis) : nothing
    end
    origin=anchor(basis)
    offsets=position_offsets(basis)
    candidates=filter(s->anchor(s)==origin && position_offsets(s)==offsets,groups)
    return length(candidates)==1 ? Int(first(only(candidates))[3]) : nothing
end

function compiled_joint_observation(fragments,actual)
    isempty(fragments) && return nothing
    first_part=first(fragments)
    hasproperty(first_part,:joint_prediction) || return nothing
    prediction=first_part.joint_prediction
    all(p->hasproperty(p,:joint_prediction) && p.joint_prediction==prediction,fragments) ||
        error("Joint output observations changed their frozen binding")
    values=[get(actual,scope_key(part),nothing) for part in fragments]
    row=any(isnothing,values) ? nothing : Tuple(Iterators.flatten(v isa Tuple ? v : (v,) for v in values))
    matching = joint_alternatives(prediction) ? any(r->r.row==row,prediction.alternatives) : row==prediction.row
    return (;prediction,row,status=isnothing(row) ? :unresolved : matching ? :established : :refuted)
end

function measure_joint(choice, after;effects=nothing,groups=nothing,boundary=nothing,window=:final,phase=-1,
                       enclosure=nothing,role_index=nothing)
    isnothing(groups) && (groups = public_components(after))
    isnothing(enclosure) && (enclosure = enclosure_pairs(groups))
    actual = Dict{String,Any}()
    assessments = Dict{String,String}()
    remaining = Set(groups)
    unresolved = Int[]
    reasons = Dict{String,Symbol}()
    partial = any(isnothing,choice.fragments)
    length(choice.model.effects)==length(choice.fragments) || error("Effect binding does not match the declaration")
    for (slot,(model,part)) in enumerate(zip(choice.model.effects,choice.fragments))
        if isnothing(part)
            push!(unresolved,slot)
            key=string("unbound:",choice.model.id,":",slot)
            assessments[key] = "unknown"
            reasons[key] = :unbound_role
            continue
        end
        name = scope_key(part)
        visual=scoped_joint_visual(part)
        covered = if !isnothing(boundary)
            query_window(boundary,window,phase;global_extent=visual || part.family in (:count,:selection,:translation))
        elseif !isnothing(effects) && (haskey(effects.public_delta,"object_boundary") || haskey(effects.public_delta,"levels_completed"))
            (;readable=false,reason=:scene_boundary)
        else
            (;readable=true,reason=:observed)
        end
        local_check = partial || !isnothing(effects) && (!effects.complete || !isempty(effects.residual))
        if !covered.readable || !visual && local_check && !partial_receipt_observes(model,part,effects,groups)
            reasons[name] = covered.readable ? :local_receipt_incomplete : covered.reason
            actual[name]=nothing
            assessments[name]="unknown"
            push!(unresolved,slot)
            continue
        end
        value = if visual
            read_scoped_joint_visual(part,groups)
        elseif part.family == :translation
            targets = [role.target for role in enclosure]
            corresponding = if get(part,:relative,false)
                destination = part.value .+ part.expected
                # Other identical supports do not certify that the bound one moved.
                if get(part,:contrast_binding,false)
                    domain = model.enclosed ? targets : groups
                    template = shape_template(part.basis)
                    matched = [shape for shape in domain if length(shape) == length(template) &&
                        shape_template(shape) == template]
                    at_origin = findfirst(shape->anchor(shape) == part.value,matched)
                    at_target = findfirst(shape->anchor(shape) == destination,matched)
                    at_origin = isnothing(at_origin) ? nothing : matched[at_origin]
                    at_target = isnothing(at_target) ? nothing : matched[at_target]
                else
                    at_origin = model_binding(model,groups,targets;position=part.value,role_index)
                    at_target = model_binding(model,groups,targets;position=destination,role_index)
                end
                if destination==part.value
                    !isnothing(at_origin) && at_origin in remaining ? at_origin : nothing
                else
                    isnothing(at_origin) && !isnothing(at_target) && at_target in remaining ?
                        at_target : !isnothing(at_origin) && isnothing(at_target) ? at_origin : nothing
                end
            else
                model_binding(model,groups,targets;role_index)
            end
            isnothing(corresponding) || delete!(remaining,corresponding)
            isnothing(corresponding) ? nothing : anchor(corresponding) .- part.value
        elseif part.family == :count
            meters = isnothing(effects) ? get(part,:meters,()) : trial_meters(effects)
            model_count(model,after,groups;visibility=get(part,:visibility,model.visibility),meters)
        elseif part.family == :measurement
            read_meter(after,part.binding)
        elseif part.family == :pigment
            position = anchor(part.basis)
            offsets = position_offsets(part.basis)
            matches = filter(s -> anchor(s) == position && position_offsets(s) == offsets, groups)
            length(matches) == 1 ? Int(first(only(matches))[3]) : nothing
        elseif part.family == :selection
            length(enclosure) == 1 ? anchor(only(enclosure).target) : nothing
        else
            error("No public feedback semantics for " * string(part.family))
        end
        actual[name] = value
        reasons[name] = isnothing(value) ? :unobserved_role : :observed
        assessments[name] = measure_relation_effect(part,value)
    end
    if !isnothing(effects)
        for (slot,part) in enumerate(choice.fragments)
            (slot in unresolved || part.family != :translation || scoped_joint_visual(part)) && continue
            changes = filter(effect->effect.family == :translation && effect.before == part.basis,effects.effects)
            length(changes) == 1 || continue
            name = scope_key(part)
            displacement = Tuple(only(changes).values)
            actual[name] = displacement
            reasons[name] = :observed
            assessments[name] = measure_relation_effect(part,displacement)
        end
    end
    return (;actual,assessments,reasons,unresolved_ports=unresolved)
end
