struct LocalEffect
    family::Symbol
    before::MotionShape
    after::MotionShape
    values::Vector{Int}
    changed::Vector{Pixel}
    context::NamedTuple
end

struct PublicEffects
    event_id::String
    before_id::String
    action::Dict{String,Int}
    frame_before::Int
    frame_after::Int
    effects::Vector{LocalEffect}
    residual::Vector{Pixel}
    alternatives::Vector{String}
    public_delta::Dict{String,Any}
    complete::Bool
    candidate_roles::Int
    live_meters::Vector{MeterBinding}
    uncertain_meters::Vector{String}
    pattern::Union{Nothing,ReceiptPattern}
end

# Projected effects describe hypothetical outputs without a confirmed source pattern.
PublicEffects(event_id,before_id,action,frame_before,frame_after,effects,residual,alternatives,
    public_delta,complete,candidate_roles,live_meters,uncertain_meters) =
    PublicEffects(event_id,before_id,action,frame_before,frame_after,effects,residual,alternatives,
        public_delta,complete,candidate_roles,live_meters,uncertain_meters,nothing)

effect_points(shape) = Set((x, y) for (x,y,_) in shape)
"""The same public measurement interpretation delimits discrete members in every phase."""
struct CountDomain
    exclusions::Vector{MeterBinding}
    include_displays::Bool
end

CountDomain(exclusions) = CountDomain(exclusions,false)
CountDomain() = CountDomain(MeterBinding[])
function count_exclusions(domain,template)
    isempty(template) && return MeterBinding[]
    pigment = first(template)[3]
    all(cell->cell[3]==pigment,template) || return MeterBinding[]
    width,height = maximum(first,template)+1,maximum(c->c[2],template)+1
    length(template)==width*height || return MeterBinding[]
    return filter(domain.exclusions) do binding
        box = binding.face.box
        pigment in (binding.face.fill,binding.blank) &&
            (meter_axis(box)==1 ? height==box.height && width<=box.width :
                width==box.width && height<=box.height)
    end
end

count_domain_ref(domain,template) = domain.include_displays ?
    semantic_hash(["all-visible-component-count",template]) :
    semantic_hash(["discrete-component-count",template,sort!(meter_identity.(count_exclusions(domain,template)))])

function in_display(shape, binding)
    return all(cell -> in_window(binding.face.box, cell[1], cell[2]), shape)
end

function discrete_members(domain::CountDomain, template, frame, groups, meters;observed=nothing)
    candidates = isnothing(observed) ? filter(shape -> shape_template(shape) == template, groups) :
        get(Vector{MotionShape},observed,template)
    domain.include_displays && return unique(candidates)
    live = Dict(meter_identity(b) => b for b in meters)
    excluded = Set{MotionShape}()
    relevant = count_exclusions(domain,template)
    for binding in relevant
        members = filter(shape -> in_display(shape,binding), candidates)
        # A lost or rebound interpretation changes the domain, even on an empty frame.
        current = get(live,meter_identity(binding),nothing)
        (isnothing(current) || isnothing(read_meter(frame,current))) && return nothing
        union!(excluded,members)
    end
    known = Set(meter_identity(b) for b in relevant)
    any(b -> meter_identity(b) ∉ known && any(s -> in_display(s,b),candidates), meters) && return nothing
    return filter(shape -> shape ∉ excluded,candidates)
end

function group_by_shape(groups)
    by_shape = Dict{MotionShape,Vector{MotionShape}}()
    for shape in groups
        push!(get!(Vector{MotionShape}, by_shape, shape_template(shape)), shape)
    end
    return by_shape
end

function local_effect(family, before, after, values, changed; context=(;))
    covered = sort!(collect(intersect(changed, union(effect_points(before), effect_points(after)))))
    return LocalEffect(family, before, after, values, covered, context)
end

function enclosure_pairs(groups)
    pairs = []
    for surround in groups
        left, top = anchor(surround)
        right = maximum(first, surround)
        bottom = maximum(cell -> cell[2], surround)
        right > left + 1 && bottom > top + 1 || continue
        outline = effect_points(surround)
        center = (left + right) ÷ 2
        interior = findfirst(y->(center,y) ∉ outline,top:bottom)
        isnothing(interior) && continue
        band = interior - 1
        width,height = right-left+1,bottom-top+1
        0 < 2band < min(width,height) || continue
        length(outline) == width*height - (width-2band)*(height-2band) || continue
        all(((x,y),)->min(x-left,right-x,y-top,bottom-y) < band,outline) || continue
        for enclosed in groups
            all(cell -> left+band <= cell[1] <= right-band &&
                top+band <= cell[2] <= bottom-band,enclosed) || continue
            push!(pairs, (signal=surround, target=enclosed))
        end
    end
    return pairs
end

function count_visibility(before, after, disappearing, appearing, changed)
    witnesses = ColorCell[]
    footprint = union(effect_points(disappearing), effect_points(appearing))
    for (x,y) in sort!(collect(footprint))
        for (dx,dy) in FOUR_NEIGHBORS
            u,v = x + dx, y + dy
            checkbounds(Bool, before, v + 1, u + 1) || continue
            (u,v) ∉ footprint && (u,v) ∉ changed || continue
            before[v + 1, u + 1] == after[v + 1, u + 1] || continue
            push!(witnesses, (u,v,before[v + 1,u + 1]))
        end
    end
    return sort!(unique!(witnesses))
end

function observed_public_delta(previous, current; regions=nothing)
    a, b = previous.observation, current.observation
    delta = Dict{String,Any}()
    boundary = receipt_query_boundary(a,b)
    boundary.reason==:continuous || (delta["object_boundary"]=string(boundary.reason))
    for (name,left,right) in (("state",a.state,b.state),
            ("levels_completed",a.levels_completed,b.levels_completed),
            ("available_actions",a.available_actions,b.available_actions))
        left == right || (delta[name]=Dict("before"=>left,"after"=>right))
    end
    if length(b.frames) > 1
        earlier = continuous_scene(a,b) ? last(a.frames) : nothing
        trace = []
        for (index,frame) in enumerate(b.frames)
            changed_pixels = if isnothing(earlier)
                nothing
            elseif isnothing(regions)
                change = frame_difference(earlier,frame)
                change isa AbstractVector ? length(change) : nothing
            else
                regions.differences[index]
            end
            push!(trace,Dict("response_frame"=>index-1,"changed_pixels"=>changed_pixels))
            earlier = frame
        end
        delta["response_trace"] = trace
    end
    return delta
end

const SHARED_SCENE_TRANSLATION = "shared_scene_transform_or_joint_motion"

function scene_translation_contrasts(effects,stationary,after)
    offsets = Dict{Pixel,Vector{Pixel}}()
    for effect in effects
        effect.family == :translation || continue
        push!(get!(Vector{Pixel},offsets,Tuple(effect.values)),anchor(effect.before))
    end
    contrasts = NamedTuple[]
    candidates = filter(offsets) do (_,points)
        length(points) >= 3 || return false
        anchors = unique(points)
        length(anchors) >= 3 || return false
        a,b = anchors[1:2]
        return any(c -> (b[1]-a[1])*(c[2]-a[2]) != (b[2]-a[2])*(c[1]-a[1]),anchors[3:end])
    end
    isempty(candidates) && return contrasts
    height,width = size(after)
    interior = filter(group->all(((x,y,_),)->0 < x < width-1 && 0 < y < height-1,group),
        sort!(collect(stationary);by=first))
    for delta in sort!(collect(keys(candidates)))
        dx,dy = delta
        witness = nothing
        for group in interior
            all(((x,y,_),)->checkbounds(Bool,after,y+dy+1,x+dx+1),group) || continue
            mismatch = findfirst(((x,y,c),)->after[y+dy+1,x+dx+1] != c,group)
            isnothing(mismatch) && continue
            x,y,c = group[mismatch]
            at = (x+dx,y+dy)
            witness = (;stationary=group,at,expected=c,actual=after[at[2]+1,at[1]+1])
            break
        end
        push!(contrasts,(;delta,witness))
    end
    return contrasts
end

function observed_effects(previous, current; meters=MeterContext(), before_regions=nothing, after_regions=nothing)
    sample = motion_example(previous, current)
    action = current.observation.action
    frame_before = length(previous.observation.frames) - 1
    frame_after = length(current.observation.frames) - 1
    before, after = sample.before, sample.after
    effects = LocalEffect[]
    alternatives = String[]
    public_delta = observed_public_delta(previous,current;regions=after_regions)
    pattern = if !isnothing(after_regions) && !isnothing(after_regions.pattern)
        after_regions.pattern
    elseif current.observation isa PublicObservation
        receipt_pattern(previous,current)
    end
    if haskey(public_delta,"object_boundary")
        return PublicEffects(sample.event_id,sample.before_id,action,frame_before,frame_after,effects,Pixel[],
            ["unresolved_old_scene_roles"],public_delta,false,0,MeterBinding[],String[],pattern)
    end
    if size(before) != size(after)
        return PublicEffects(sample.event_id, sample.before_id, action, frame_before, frame_after,
            effects, Pixel[], ["different_frame_domains"], public_delta, false, 0,MeterBinding[],String[],pattern)
    end
    changed = Set((pixel.x, pixel.y) for pixel in frame_difference(before, after))
    before_groups = isnothing(before_regions) ? color_components(before).groups : copy(last(before_regions.frames).groups)
    after_groups = isnothing(after_regions) ? color_components(after).groups : copy(last(after_regions.frames).groups)
    candidate_roles = length(before_groups) + length(after_groups)
    meter_context!(meters,previous.observation)
    readings = NamedTuple[]
    live_meters = MeterBinding[]
    uncertain_meters = String[]
    if previous.observation.levels_completed == current.observation.levels_completed
        measured = meter_readings!(meters,before,current.observation.frames,before_groups,
            sample.before_id,sample.event_id)
        readings,live_meters,uncertain_meters = measured.readings,measured.live,measured.unresolved
        if !isempty(uncertain_meters)
            push!(alternatives,"measurement_visibility_unresolved")
            public_delta["unresolved_meter_windows"] = [meter_window(b.face.box) for b in values(meters.bindings)
                if meter_identity(b) in uncertain_meters]
        end
    end
    for row in readings
        binding = row.binding
        from,to = first(row.values),last(row.values)
        from == to && continue
        pixels = meter_pixels(binding,from,to)
        push!(effects,LocalEffect(:measurement,meter_support(binding,from),meter_support(binding,to),
            [to-from],pixels,(measurement=meter_contract(),binding,instance=meter_identity(binding),
                before_value=from,after_value=to,response_values=row.values[2:end],
                reads=unique([binding.face.source,binding.calibrated_at,sample.before_id,sample.event_id]))))
    end
    count_domain = CountDomain(sort!(collect(values(meters.bindings));by=meter_identity))
    count_before, count_after = before_groups, after_groups
    # A certified display profile already explains these supports. Keep the
    # same pixels out of the discrete-component and pigment interpretations.
    if !isempty(readings)
        inside_display(shape) = any(row -> in_display(shape,row.binding), readings)
        before_groups = filter(!inside_display,before_groups)
        after_groups = filter(!inside_display,after_groups)
    end
    B, A = group_by_shape(before_groups), group_by_shape(after_groups)
    static_support = Set(intersect(before_groups,after_groups))
    for key in sort!(collect(intersect(keys(B), keys(A))))
        old, new = B[key], A[key]
        length(old) == length(new) || continue
        departed = filter(s -> s ∉ static_support, old)
        arrived = filter(s -> s ∉ static_support, new)
        isempty(departed) && continue
        if length(departed) == 1 && length(arrived) == 1
            a, b = only(departed), only(arrived)
            delta = anchor(b) .- anchor(a)
            delta != (0,0) || continue
            push!(effects, local_effect(:translation, a, b, collect(delta), changed;
                context=(unmatched_before=length(departed), stationary=length(old) - 1)))
        else
            push!(alternatives, "competing_support_correspondences")
            append!(get!(Vector{MotionShape},public_delta,"competing_supports"),[departed;arrived])
        end
    end
    seen_outline = Set{Pixel}()
    by_anchor = Dict{Pixel,Vector{MotionShape}}()
    for shape in after_groups
        push!(get!(Vector{MotionShape}, by_anchor, anchor(shape)), shape)
    end
    for first in before_groups, second in get(by_anchor, anchor(first), MotionShape[])
        length(first) == length(second) && anchor(first) == anchor(second) &&
            first[1][3] != second[1][3] && effect_points(first) == effect_points(second) || continue
        push!(effects, local_effect(:pigment, first, second, Int[first[1][3],second[1][3]], changed))
        union!(seen_outline, effect_points(first))
    end
    for key in sort!(collect(union(keys(B), keys(A))))
        length(get(B,key,())) == length(get(A,key,())) && continue
        old = discrete_members(count_domain,key,before,count_before,count_domain.exclusions)
        new = discrete_members(count_domain,key,after,count_after,count_domain.exclusions)
        (isnothing(old) || isnothing(new) || length(old) == length(new)) && continue
        departed = reduce(vcat, filter(s -> s ∉ static_support, old); init=ColorCell[])
        arrived = reduce(vcat, filter(s -> s ∉ static_support, new); init=ColorCell[])
        # A contour changing while part of the same support stays visible does not
        # certify a disappearing/appearing whole component of this prototype.
        any(((x,y,color),)->after[y+1,x+1] == color,departed) && continue
        any(((x,y,color),)->before[y+1,x+1] == color,arrived) && continue
        !isempty(intersect(seen_outline, union(effect_points(departed), effect_points(arrived)))) && continue
        witnesses = count_visibility(before, after, departed, arrived, changed)
        isempty(witnesses) && continue
        affected = local_effect(:count, reduce(vcat, old; init=ColorCell[]),
            reduce(vcat, new; init=ColorCell[]), [length(new) - length(old)], changed;
            context=(prototype=collect(key), domain=count_domain, before_count=length(old), after_count=length(new), before_members=old,after_members=new,visibility=witnesses))
        isempty(affected.changed) || push!(effects, affected)
    end
    if action["id"] == 6
        from, to = enclosure_pairs(before_groups), enclosure_pairs(after_groups)
        xy = (action["x"], action["y"])
        if length(from) == length(to) == 1
            before_role, after_role = only(from), only(to)
            clicked = [s for s in before_groups if xy in effect_points(s)]
            unique_hit = length(clicked) == 1 && only(clicked) == after_role.target
            if before_role.target != after_role.target && unique_hit
                filter!(effect -> !(effect.family == :translation && effect.before == before_role.signal &&
                    effect.after == after_role.signal),effects)
                pixels = union(effect_points(before_role.signal), effect_points(after_role.signal))
                push!(effects, LocalEffect(:selection, before_role.target, after_role.target, collect(xy),
                    sort!(collect(intersect(changed, pixels))),
                    (before_signal=before_role.signal, after_signal=after_role.signal)))
            end
        elseif !isempty(changed) && (!isempty(from) || !isempty(to))
            push!(alternatives, "ambiguous_selection_binding")
            public_delta["possible_selection_targets"] = [r.target for r in [from;to]]
        end
    end
    if haskey(public_delta,"response_trace")
        # Equal snapshots contribute frame evidence to the same public action.
        # A trace with extra visible transitions needs its own interpretation.
        counts = [row["changed_pixels"] for row in public_delta["response_trace"]]
        one_transition = all(!isnothing,counts) && count(>(0),counts) <= 1
        one_transition || push!(alternatives,"intermediate_frames_require_separate_interpretation")
    end
    contrasts = scene_translation_contrasts(effects,static_support,after)
    if !isempty(contrasts)
        public_delta["scene_translation_contrasts"] = contrasts
        push!(alternatives,SHARED_SCENE_TRANSLATION)
    end
    if length(current.observation.frames) > 1 && !isempty(effects)
        groups_by_phase = isnothing(after_regions) ? public_components.(current.observation.frames) :
            [r.groups for r in after_regions.frames]
        public_delta["phase_outputs"] = [(query=local_effect_key(e),values=[
            local_phase_value(e,frame,groups_by_phase[i],count_domain.exclusions,i)
            for (i,frame) in enumerate(current.observation.frames)]) for e in effects]
    end
    covered = Set(pixel for effect in effects for pixel in effect.changed)
    return PublicEffects(sample.event_id, sample.before_id, action, frame_before, frame_after,
        effects, sort!(collect(setdiff(changed, covered))), unique(alternatives), public_delta,
        isempty(alternatives), candidate_roles,live_meters,uncertain_meters,pattern)
end

function endpoint_effects_observed(output::PublicEffects)
    output.complete && return true
    isempty(output.alternatives) && return false
    return all(output.alternatives) do alternative
        if alternative == "intermediate_frames_require_separate_interpretation"
            trace = get(output.public_delta,"response_trace",[])
            return !isempty(trace) && all(row->row["changed_pixels"] isa Int,trace)
        elseif alternative == SHARED_SCENE_TRANSLATION
            contrasts = get(output.public_delta,"scene_translation_contrasts",[])
            return !isempty(contrasts) && all(row->!isnothing(row.witness),contrasts)
        end
        return false
    end
end

function local_effect_key(e)
    binding = if e.family == :measurement
        e.context.instance
    elseif e.family == :count
        count_domain_ref(e.context.domain,e.context.prototype)
    end
    return semantic_hash([string(e.family),binding,e.before,e.after,e.values])
end
function local_phase_value(e,frame,groups,meters,i)
    if e.family == :measurement
        values = get(e.context,:response_values,[])
        return checkbounds(Bool,values,i) ? values[i] : nothing
    elseif e.family == :count
        members = discrete_members(e.context.domain,e.context.prototype,frame,groups,meters)
        return isnothing(members) ? nothing : length(members)
    elseif e.family == :translation
        e.after in groups && e.before ∉ groups && return Tuple(e.values)
        e.before in groups && e.after ∉ groups && return (0,0)
    elseif e.family == :pigment
        observed = filter(g->effect_points(g)==effect_points(e.after),groups)
        length(observed) == 1 && return Int(first(only(observed))[3])
    elseif e.family == :selection
        bound = enclosure_pairs(groups)
        length(bound) == 1 && return anchor(only(bound).target)
    end
    return nothing
end

function append_stationary_spatial_effects(output,candidates,before_groups,phase_groups)
    isempty(candidates) && return output
    pattern=output.pattern
    !isnothing(pattern) && pattern.boundary==:continuous && length(phase_groups)==output.frame_after+1 &&
        all(w->w.alignment==:aligned,pattern.windows) ||
        return output
    seen=Set(e.before for e in output.effects if e.family==:translation)
    added=LocalEffect[]
    for effect in candidates
        support=effect.before
        effect.after==support && effect.values==[0,0] && isempty(effect.changed) &&
            support ∉ seen && support in before_groups && all(g->support in g,phase_groups) || continue
        push!(seen,support)
        push!(added,effect)
    end
    isempty(added) && return output
    delta=output.public_delta
    if output.frame_after>0
        delta=copy(delta)
        phases=NamedTuple[get(delta,"phase_outputs",())...]
        append!(phases,[(query=local_effect_key(e),values=fill((0,0),output.frame_after+1)) for e in added])
        delta["phase_outputs"]=phases
    end
    return PublicEffects(output.event_id,output.before_id,output.action,output.frame_before,output.frame_after,
        [output.effects;added],output.residual,output.alternatives,delta,output.complete,output.candidate_roles,
        output.live_meters,output.uncertain_meters,pattern)
end

"""Use the fully read original role of a frozen spatial question as a zero-displacement output."""
function observe_stationary_spatial_effects(output,contracts,answers,before_groups,phase_groups)
    isempty(answers) && return output
    candidates=LocalEffect[]
    for contract in contracts
        probe=get(contract,:spatial_probe,nothing)
        isnothing(probe) && continue
        observed=answers[contract.question].observed
        all(phase->phase.binding==probe.binding,observed.phases) || continue
        origin=probe.binding.point
        orientation=probe.binding.orientation
        form=orientation==1 ? probe.role : probe.orientations[orientation-1]
        role=Set((x+origin[1],y+origin[2],c) for (x,y,c) in form)
        members=filter(group->all(in(role),group),before_groups)
        sum(length,members;init=0)==length(role) && all(g->all(in(g),members),phase_groups) || continue
        witness=(question=contract.question,scope=probe.scope)
        append!(candidates,[LocalEffect(:translation,g,g,[0,0],Pixel[],(stationary_probe=witness,)) for g in members])
    end
    return append_stationary_spatial_effects(output,candidates,before_groups,phase_groups)
end

function local_output_observed(output,effect;phase=output.frame_after)
    0 <= phase <= output.frame_after || return false
    # Coordinates and identified object slots belong to the pre-action scene.
    (haskey(output.public_delta,"object_boundary") || haskey(output.public_delta,"levels_completed")) && return false
    if phase < output.frame_after
        # A final endpoint observed later cannot supply a missing phase.
        rows = get(output.public_delta,"phase_outputs",())
        found = findfirst(r->r.query == local_effect_key(effect),rows)
        (isnothing(found) || isnothing(rows[found].values[phase+1])) && return false
    end
    required = union(effect_points(effect.before),effect_points(effect.after),effect.changed)
    for alt in output.alternatives
        if alt == "intermediate_frames_require_separate_interpretation"
            trace = get(output.public_delta,"response_trace",())
            (isempty(trace) || any(row->!(row["changed_pixels"] isa Int),trace[1:min(phase+1,length(trace))])) && return false
        elseif alt == "ambiguous_selection_binding"
            effect.family == :selection && return false
        elseif alt == "competing_support_correspondences"
            supports = get(output.public_delta,"competing_supports",nothing)
            isnothing(supports) && return false
            any(s->!isdisjoint(effect_points(s),required),supports) && return false
        elseif alt == "measurement_visibility_unresolved"
            if effect.family == :measurement
                effect.context.instance in output.uncertain_meters && return false
            elseif effect.family == :count
                any(b->meter_identity(b) in output.uncertain_meters,effect.context.domain.exclusions) && return false
            else
                windows = get(output.public_delta,"unresolved_meter_windows",nothing)
                isnothing(windows) && return false
                any(any(b[1]-1 <= x <= b[1]+b[3] && b[2]-1 <= y <= b[2]+b[4] for (x,y) in required)
                    for b in windows) && return false
            end
        elseif alt == SHARED_SCENE_TRANSLATION
            if effect.family == :translation && !hasproperty(effect.context,:stationary_probe)
                alternatives = filter(r->r.delta == Tuple(effect.values),get(output.public_delta,"scene_translation_contrasts",[]))
                (isempty(alternatives) || any(r->isnothing(r.witness),alternatives)) && return false
            end
        else
            return false
        end
    end
    !output.complete && isempty(output.alternatives) && return false
    isempty(output.residual) && return true
    effect.family == :count && return false
    if effect.family == :measurement
        box = effect.context.binding.face.box
        return all(output.residual) do (x,y)
            !(box.x-1 <= x <= box.x+box.width && box.y-1 <= y <= box.y+box.height)
        end
    end
    return isdisjoint(required,output.residual)
end

"""Compile confirmed endpoint writes and retain every omitted write as a
residual that later code must check against its own required inputs."""
function local_effect_projection(output)
    # Keep the projection back to the original receipt. A filtered-out write
    # can precede a valid port, including another write of the same family.
    ports = findall(e->local_output_observed(output,e),output.effects)
    length(ports) == length(output.effects) && return output,ports
    accepted = output.effects[ports]
    pending = Set(output.residual)
    for e in output.effects
        e in accepted || union!(pending,e.changed)
    end
    return PublicEffects(output.event_id,output.before_id,output.action,output.frame_before,
        output.frame_after,accepted,sort!(collect(pending)),output.alternatives,output.public_delta,
        false,output.candidate_roles,output.live_meters,output.uncertain_meters,output.pattern),ports
end

local_effect_slice(output)=first(local_effect_projection(output))

function local_query_observation(output,effect,phase=output.frame_after)
    local_output_observed(output,effect;phase) || return nothing
    if haskey(output.public_delta,"phase_outputs")
        rows = output.public_delta["phase_outputs"]
        found = findfirst(r->r.query == local_effect_key(effect),rows)
        return isnothing(found) ? nothing : rows[found].values[phase+1]
    end
    effect.family == :translation && return Tuple(effect.values)
    effect.family == :measurement && return effect.context.after_value
    effect.family == :count && return effect.context.after_count
    effect.family == :pigment && return last(effect.values)
    return effect.family == :selection ? anchor(effect.after) : nothing
end

scene_translation_unresolved(output::PublicEffects) = SHARED_SCENE_TRANSLATION in output.alternatives

function replay_effects!(observations, episodes)
    for episode in episodes
        all(after->after.observation.action["id"] == 0 || haskey(observations,after.event["event_id"]),
            Iterators.drop(episode,1)) && continue
        meters = MeterContext()
        for (before,after) in zip(episode,Iterators.drop(episode,1))
            after.observation.action["id"] == 0 && continue
            after.event["before_ref"] == before.event["event_id"] || (meters = MeterContext(); continue)
            ref = after.event["event_id"]
            result = observed_effects(before,after;meters)
            if haskey(observations,ref)
                original=observations[ref]
                stationary=filter(e->hasproperty(e.context,:stationary_probe),original.effects)
                if !isempty(stationary)
                    result=append_stationary_spatial_effects(result,stationary,public_components(last(before.observation.frames)),
                        public_components.(after.observation.frames))
                end
                parse_json(JSON.json(public_effect_record(original))) ==
                    parse_json(JSON.json(public_effect_record(result))) ||
                    error("Replayed public observation differs from its earlier interpretation")
            else
                observations[ref] = result
            end
        end
    end
    return observations
end

function effect_record(effect::LocalEffect)
    return Dict("family"=>string(effect.family), "before"=>effect.before, "after"=>effect.after,
        "values"=>effect.values, "changed"=>effect.changed, "context"=>effect.context)
end

function public_effect_record(result::PublicEffects)
    return Dict("event_ref"=>result.event_id, "before_ref"=>result.before_id, "action"=>result.action,
        "frames"=>[result.frame_before,result.frame_after], "effects"=>effect_record.(result.effects),
        "residual"=>result.residual, "alternatives"=>result.alternatives,
        "public_delta"=>result.public_delta,"complete"=>result.complete,
        "candidate_roles"=>result.candidate_roles,"live_meters"=>result.live_meters,
        "uncertain_meters"=>result.uncertain_meters)
end

function effect_program(effect, before, after)
    ints = [Literal("Integer", n) for n in effect.values]
    if effect.family == :translation
        return Call("link", before, after, Call("vec", ints...))
    elseif effect.family == :pigment
        return Call("pigment", before, after, [Literal("Color", value) for value in effect.values]...)
    elseif effect.family == :count
        return Call("count_shift", before, after, only(ints))
    elseif effect.family == :measurement
        return Call("display_shift", before, after, only(ints))
    elseif effect.family == :selection
        return Call("selection", before, after, Call("coord", ints...))
    end
    error("No public effect semantics for " * string(effect.family))
end

effect_sort(family,after) = (family == :measurement ? "Measure" : "Role") * (after ? "After" : "Before")

function compose_effects(terms, lo=firstindex(terms), hi=lastindex(terms))
    lo == hi && return terms[lo]
    middle = (lo + hi) ÷ 2
    return Call("pair", compose_effects(terms, lo, middle), compose_effects(terms, middle + 1, hi))
end

function observed_effect_interfaces(output)
    interfaces=NamedTuple[]
    each_effect_interface(output) do index,definition,data
        push!(interfaces,(;definition...,rows=[data],complete=true))
    end
    return interfaces
end

# Replay the exact declared occurrences from the source, including nested
# count members and alias identity. This never selects a witness or solves
# a second join. Visit one interface at a time during the handoff.
function each_effect_interface(visit,output)
    component_ids,phases = Dict{Symbol,IdDict}(:before=>IdDict(),:after=>IdDict()),(:before,:after)
    event = "event-" * output.event_id
    action = "action-" * output.event_id
    state = (before="state-" * output.before_id,after="state-" * output.event_id)
    prefix = "public-prefix-through-" * output.before_id
    for (index,effect) in enumerate(output.effects)
        ports = [(ref=event,sort="Event",phase="event"),(ref=action,sort="PublicCommand",phase="event"),
            (ref=state.before,sort="SceneBefore",phase="before"),(ref=state.after,sort="SceneAfter",phase="after"),
            (ref=prefix,sort="PublicHistoryPrefix",phase="before")]
        edges = [(event,action),(event,state.before),(event,state.after),(prefix,state.before)]
        data = Dict{String,Any}(event=>output.event_id,action=>semantic_hash(output.action),
            state.before=>(output.before_id,output.frame_before),state.after=>(output.event_id,output.frame_after),
            prefix=>output.before_id)
        distinct = Tuple{String,String}[]
        function observed_component(shape,phase)
            ids = component_ids[phase]
            return get!(ids,shape) do
                string(phase,"-component-",length(ids)+1)
            end
        end
        ids = map(phases) do phase
            after = phase == :after
            shape = after ? effect.after : effect.before
            label = after ? :after_variable : :before_variable
            name = if hasproperty(effect.context,label)
                string(phase,"-declared-",getproperty(effect.context,label))
            elseif effect.family == :measurement
                string(phase,"-measurement-",effect.context.instance)
            elseif effect.family == :count
                string(phase,"-count-",count_domain_ref(get(effect.context,:domain,CountDomain()),effect.context.prototype))
            else
                observed_component(shape,phase)
            end
            push!(ports,(ref=name,sort=effect_sort(effect.family,after),phase=string(phase)))
            push!(edges,(getproperty(state,phase),name))
            data[name] = semantic_hash(sort(shape))
            field = after ? :after_members : :before_members
            members = String[]
            for member in get(effect.context,field,())
                component = observed_component(member,phase)
                push!(ports,(ref=component,sort=effect_sort(:component,after),phase=string(phase)))
                push!(edges,(name,component))
                data[component] = semantic_hash(sort(member))
                push!(members,component)
            end
            # A discrete count explicitly asserts distinct members in this one
            # interpretation and phase. No injectivity is imposed across other roles.
            if effect.family == :count
                append!(distinct,((a,b) for (i,a) in enumerate(members) for b in Iterators.drop(members,i)))
            end
            return name
        end
        push!(edges,(ids[1],ids[2]))
        footprint=hasproperty(effect,:changed) ? effect.changed : ()
        operation=(String(effect.family),Tuple(effect.values),footprint)
        # These four references come from one issued public event, regardless
        # of how many effect contracts read it. The other edges are private
        # witnesses, including parallel before/after pairs.
        occurrences=Union{Nothing,RoleOccurrence}[(;origin=event,ref=role,role,phase)
            for (role,phase) in (("command","event"),("source","before"),
                ("result","after"),("prefix","before"))]
        append!(occurrences,fill(nothing,length(edges)-4))
        visit(index,(;ref=string(event,"-effect-",index),event,before=ids[1],after=ids[2],
            ports,incidence=edges,occurrences,distinct,operation),data)
    end
end

# Only one source role per competing template is selected for a first
# experiment. Its post-state alternatives are actual observed endpoints,
# not a factorial enumeration of possible object permutations.
function competing_role_questions(output)
    supports=get(output.public_delta,"competing_supports",nothing)
    isnothing(supports) && return NamedTuple[]
    "competing_support_correspondences" in output.alternatives ||
        error("Missing ambiguity behind competing supports")
    questions=NamedTuple[]
    by_template=group_by_shape(supports)
    for template in sort!(collect(keys(by_template)))
        members=by_template[template]
        n=length(members)÷2
        n>=2 && 2*n==length(members) && allunique(members) ||
            error("Broken competing support partition")
        # observed_effects appends departed then arrived, once per template.
        prior=sort(members[1:n])
        targets=sort(members[n+1:end])
        subject=first(prior)
        event="event-"*output.event_id
        pre,post="source","destination"
        ref="unresolved-"*semantic_hash([output.event_id,template])
        ports=[(ref=event,sort="Event",phase="event"),(ref=pre,sort="RoleBefore",phase="before"),
            (ref=post,sort="RoleAfter",phase="after")]
        anchor_hash=semantic_hash(subject)
        rows=[Dict(event=>output.event_id,pre=>anchor_hash,post=>semantic_hash(shape)) for shape in targets]
        # The visible locations are real. Persistence of the object itself
        # remains open, so no member of this relation is a learned transition.
        contract=(;ref,event,before=pre,after=post,ports,incidence=[(event,pre),(pre,post)],rows,complete=false)
        joined=join_effect_roles([contract])
        result=role_distinctions(joined)
        result.status==:ambiguous && result.basis==[post] && result.cases==n ||
            error("Competing role alternatives collapsed")
        cells(shape)=[Int[x,y,c] for (x,y,c) in shape]
        attribute=Dict("origins"=>cells.(prior),"targets"=>cells.(targets))
        x,y,c=first(subject)
        spec=(kind="role_destination",point=(x,y),phase=-1,attribute,ink=Int(c))
        push!(questions,(;ref,event=output.event_id,before=output.before_id,action=output.action,
            result,spec,wake="source_without_competitors"))
    end
    return questions
end

function registered_pattern(wire)
    kind=wire["kind"]
    kind=="Param" && return Parameter(wire["index"])
    kind=="Slot" && return Slot(wire["index"])
    kind=="Const" && return Literal(wire["sort"],wire["value"])
    kind=="Call" || error("Invalid registered effect term")
    return Call(wire["operator"],ConceptTerm[registered_pattern(arg) for arg in wire["args"]])
end

function relation_corpus(pairs; previous_signature=nothing, observations=Dict{String,PublicEffects}(),
        library=nothing, prior_constructions=(), residual_proofs=Dict(),
        interface_reader=observed_effect_interfaces)
    programs = String[]
    origins = Dict{String,Any}[]
    bindings = Dict{String,Any}()
    observed = [get!(() -> observed_effects(previous,current),observations,current.event["event_id"])
        for (previous,current) in pairs]
    compiled = []
    dispositions = Dict{String,String}()
    interface_failures = Dict{String,Any}()
    role_questions = Dict{String,Vector{NamedTuple}}()
    values = Set(-64:64)
    for output in observed, effect in output.effects, value in effect.values
        if effect.family in (:count,:measurement)
            push!(values, value)
        end
    end
    if !isnothing(previous_signature)
        for op in previous_signature["operators"]
            op["output"] == "Integer" && isempty(op["inputs"]) || continue
            occursin(r"^i-?[0-9]+$",op["symbol"]) && push!(values,parse(Int,op["symbol"][2:end]))
        end
    end
    signature = typed_motion_signature(((v,0) for v in values))
    isnothing(previous_signature) || merge_semantic_signature!(signature,previous_signature)
    registry,definitions = registry_from(signature,isnothing(library) ? [] : library.entries)
    slots = Dict{String,Any}[]
    ports = Dict{Tuple{Int,String},Int}()
    schemas = NamedTuple[]
    schema_ids = Set{String}()
    additional_sources = Dict{String,Vector{NamedTuple}}()
    source_terms = Dict{String,Dict{String,NamedTuple}}()
    compared = Set{Tuple{String,String}}()
    typed_registry = evidence_signature()
    entries=isnothing(library) ? Dict{String,Any}[] : library.entries
    published=Dict(e["stable_id"]=>e for e in entries)
    historical=NamedTuple[]
    for proof in prior_constructions
        ref=proof["stable_id"]
        entry=published[ref]
        d=entry["definition"]
        push!(historical,(;ref,entry,pattern=registered_pattern(d["body"]),sorts=d["parameter_sorts"],sources=proof["events"],source_proof=semantic_hash(proof)))
    end
    for (id,d) in definitions
        typed_registry[id]=primitive(d["parameter_sorts"],d["result_sort"])
    end
    remaining=Set(o.event_id for o in observed)
    function generalize!(term,port,event,sorts,links)
        syntax_key=semantic_hash([render_term(term),sorts])
        # Keep the first ordinary representative shared. A later, measured
        # residual is an additional provenance alternative for the same body.
        key=isempty(links) ? syntax_key : semantic_hash([syntax_key,event,port,[r["problem"] for r in links]])
        referents=get!(Dict{String,NamedTuple},source_terms,term.name)
        made=String[]
        for oldkey in sort!(collect(keys(referents)))
            source=referents[oldkey]
            source.event==event && continue
            compared_key=minmax(key,oldkey)
            compared_key in compared && continue
            push!(compared,compared_key)
            g=anti_unify(source.term,term,typed_registry;left_slots=source.slots,right_slots=sorts)
            (isnothing(g) || !(g.pattern isa Call)) && continue
            e=constructed_definition(g.pattern,g.sorts,g.result_sort,registry)
            id=e["stable_id"]
            if id ∉ schema_ids || !isempty(source.links) || !isempty(links)
                inputs=(render_term(source.term),render_term(term))
                args=(g.left_args,g.right_args)
                all(render_term(instantiate_term(g.pattern,x))==t for (x,t) in zip(args,inputs)) ||
                    error("A generalized effect did not reconstruct its source")
                haskey(definitions,id) || check_register!(registry,definitions,id,e["definition"])
                typed_registry[id]=primitive(g.sorts,g.result_sort)
                schema=(;ref=id,entry=e,pattern=g.pattern,sorts=g.sorts,sources=(source.event,event),
                    inputs,slot_sorts=(source.slots,copy(sorts)),ports=(source.port,port),substitutions=map(x->render_term.(x),args),
                    residual_sources=[source.links;links])
                push!(schemas,merge(schema,(source_proof=semantic_hash(constructed_source_record(schema)),)))
                push!(schema_ids,id)
            end
            push!(made,id)
        end
        get!(referents,key,(;event,term,slots=copy(sorts),port,links))
        return made
    end
    # Indexed reads have their own candidate owner. A final effect can be
    # compiled independently, but cannot account for those earlier changes.
    indexed_questions=Dict{String,Vector{NamedTuple}}()
    for ((before,after),output) in zip(pairs,observed)
        if !isnothing(output.pattern) && length(output.pattern.windows)>1 &&
                haskey(after.event,"response_blob") && haskey(after.event,"sequence") && haskey(before.event,"sequence")
            questions=transient_residual_queries(before,after,output)
            isempty(questions) || (indexed_questions[output.event_id]=questions)
        end
        competing=competing_role_questions(output)
        isempty(competing) || (role_questions[output.event_id]=competing)
        available=[filter(v->all(e->e ∉ remaining,v.sources),historical);schemas]
        delete!(remaining,output.event_id)
        if isempty(output.effects)
            dispositions[output.event_id] = isempty(output.alternatives) ? "no_supported_effect" : "unresolved"
            continue
        end
        raw = output
        output,receipt_ports = local_effect_projection(raw)
        if isempty(output.effects)
            dispositions[raw.event_id] = scene_translation_unresolved(raw) ?
                "ambiguous_scene_transform" : "unresolved_effect_queries"
            continue
        end
        count_work!("role_interface_opportunities")
        interfaces = interface_reader(output)
        joined = join_effect_roles(interfaces)
        count_work!("role_interface_"*string(joined.resolution))
        if joined.status != :bound
            dispositions[output.event_id] = "unresolved_effect_interfaces"
            interface_failures[output.event_id] = Dict("event"=>output.event_id,"before"=>output.before_id,
                "action"=>output.action,"interfaces"=>interfaces,"result"=>role_distinctions(joined))
            continue
        end
        local_slots = Dict{Tuple{Int,String},Int}()
        function role_slot(role,effect,after)
            sort = effect_sort(effect.family,after)
            local_position = get!(local_slots,(role,sort),length(local_slots)+1)
            return get!(ports,(local_position,sort)) do
                index = length(slots)
                push!(slots,Dict("index"=>index,"sort"=>sort,"time_role"=>after ? "after" : "before","role_constraints"=>[]))
                index
            end
        end
        role_slots = [(role_slot(pre,effect,false),role_slot(post,effect,true))
            for (effect,(pre,post)) in zip(output.effects, joined.roles)]
        diagram=bound_effect_program(output,interfaces,joined,role_slots)
        # Only the terms returned across the typed interface reach definition
        # discovery. No effect, call or proof is granted by graph shape alone.
        effect_terms=diagram.terms
        slot_sorts = String[row["sort"] for row in slots]
        compiled_schema = String[]
        applications=NamedTuple[]
        type_rejections=NamedTuple[]
        function use_definition(term,port)
            choice=nothing
            for schema in available
                schema.pattern isa Call && schema.pattern.name==term.name || continue
                arguments=match_term(schema.pattern,term,schema.sorts,typed_registry;slots=slot_sorts,
                    on_type_mismatch=w->push!(type_rejections,merge(w,(;definition=schema.ref,port,slots=slot_sorts,source=render_term(term)))))
                isnothing(arguments) && continue
                push!(applications,(;port,definition=schema.ref,arguments=render_term.(arguments),sources=schema.sources,source_proof=schema.source_proof))
                if schema.ref in schema_ids && hasproperty(schema,:ports) && output.event_id ∉ schema.sources
                    evidence=get!(Vector{NamedTuple},additional_sources,schema.ref)
                    if !any(row->row.event==output.event_id,evidence)
                        push!(evidence,(;event=output.event_id,input=render_term(term),slots=copy(slot_sorts),
                            port,arguments=render_term.(arguments)))
                    end
                end
                push!(compiled_schema,schema.ref)
                if isnothing(choice) || schema.ref<choice.name
                    choice=Call(schema.ref,arguments)
                end
            end
            return isnothing(library) || isnothing(choice) ? term : choice
        end
        prior_residual=get(residual_proofs,output.event_id,())
        for (i,term) in enumerate(effect_terms)
            links=Dict{String,Any}[]
            if !isempty(prior_residual)
                footprint=Set(output.effects[i].changed)
                for proof in prior_residual
                    get(proof,"window","final")=="final" || continue
                    !isempty(proof["points"]) && all(p->Tuple(p) in footprint,proof["points"]) &&
                        push!(links,merge(proof,Dict("port"=>i)))
                end
            end
            append!(compiled_schema,generalize!(term,i,output.event_id,slot_sorts,links))
            effect_terms[i]=use_definition(term,i)
        end
        term=compose_effects(effect_terms)
        if term isa Call && term.name=="pair" && any(t->startswith(t.name,"lib_"),effect_terms)
            # Repeated compositions can introduce definitions that depend on
            # definitions from an earlier prefix. Port zero denotes the joint
            # relation and retains variable sharing across the actual effects.
            append!(compiled_schema,generalize!(term,0,output.event_id,slot_sorts,[]))
            term=use_definition(term,0)
        end
        rendered = render_term(term)
        syntax = decode_program(rendered,registry)
        count_work!("role_program_consumptions")
        index = length(programs)
        push!(programs, rendered)
        dispositions[output.event_id] = output.complete ? "compiled" : "compiled_with_unresolved_interpretation"
        push!(compiled,(;output,roles=role_slots,applications,receipt_ports))
        reference = "effects-" * output.event_id
        bindings[reference] = merge(public_effect_record(output),
            Dict("open_program"=>diagram.proof,
                "definition_applications"=>applications,"type_rejections"=>type_rejections,"qualified_queries"=>local_effect_key.(output.effects),
                "omitted_queries"=>[local_effect_key(e) for e in raw.effects if e ∉ output.effects],
                "catlab_event"=>joined.event, "catlab_role_vertices"=>joined.roles, "role_slots"=>last(compiled).roles,
                "variable_map"=>joined.vertices,"variable_types"=>joined.types,"binding_witnesses"=>joined.binding.rows,
                "role_pushout"=>joined.span,
                "effect_schemas"=>unique(compiled_schema),
                "schema_definitions"=>[Dict("ref"=>s.ref,"pattern"=>render_term(s.pattern),"sorts"=>s.sorts,
                    "substitutions"=>s.substitutions,"source_programs"=>s.inputs,"events"=>s.sources)
                    for s in schemas if s.ref in compiled_schema],
                "interfaces"=>[(ref=c.ref,before=c.before,after=c.after,incidence=c.incidence,distinct=c.distinct)
                    for c in interfaces]))
        walk_wire(syntax) do node,path
            kind=!isnothing(library) && constructed_origin(node,registry,definitions) ? "constructed" : "observed"
            push!(origins, Dict("program_index"=>index, "expression_path"=>path,
                "occurrence_id"=>"occ-" * join([index;path],"."),
                "event_ref"=>output.event_id, "interpretation_ref"=>"bounded-event-effects-v1",
                "slot_bindings_ref"=>reference,"support_ref"=>reference,"source_kind"=>kind))
        end
    end
    for schema in copy(schemas)
        extra=filter(row->row.event ∉ schema.sources,get(additional_sources,schema.ref,()))
        isempty(extra) && continue
        extended=merge(schema,(;sources=(schema.sources...,getproperty.(extra,:event)...),
            inputs=(schema.inputs...,getproperty.(extra,:input)...),
            slot_sorts=(schema.slot_sorts...,getproperty.(extra,:slots)...),
            ports=(schema.ports...,getproperty.(extra,:port)...),
            substitutions=(schema.substitutions...,getproperty.(extra,:arguments)...)))
        push!(schemas,merge(extended,(;source_proof=semantic_hash(constructed_source_record(extended)))))
    end
    return (; signature, slots, programs, origins, bindings, observed, compiled, dispositions,schemas,interface_failures,role_questions,indexed_questions,residual_proofs,
        complete=isempty(interface_failures) && isempty(role_questions) && isempty(indexed_questions) &&
            all(output -> output.complete, observed))
end
