mutable struct InterventionMemory
    samples::Vector{NamedTuple}
    probes::Dict{Tuple{Int,String},Int}
    points::Set{Tuple{Int,Pixel}}
    fallback_cursor::Dict{Int,Int}
    primitive_schedule::Dict{Tuple{Int,Int},Tuple{Int,Int}}
    prior_observation::Union{Nothing,Tuple{String,PublicObservation}}
end

InterventionMemory() = InterventionMemory(NamedTuple[],Dict(),Set(),Dict(),Dict(),nothing)

function rebind_interventions!(memory)
    empty!(memory.probes)
    empty!(memory.primitive_schedule)
    memory.prior_observation = nothing
    return nothing
end

function component_probe(shape)
    left,top = anchor(shape)
    right = maximum(first,shape)
    bottom = maximum(cell->cell[2],shape)
    x,y,_ = argmin(cell->((2cell[1]-left-right)^2+(2cell[2]-top-bottom)^2,
        cell[1],cell[2]),shape)
    return (x,y)
end

function intervention_counts(values)
    counts = Dict{eltype(values),Int}()
    for value in values
        counts[value] = get(counts,value,0)+1
    end
    return counts
end

function intervention_scene(frame,groups)
    shapes = [semantic_hash(geometry(shape)) for shape in groups]
    colors = [Int(first(shape)[3]) for shape in groups]
    count_shapes = intervention_counts(shapes)
    count_colors = intervention_counts(colors)
    appearances = collect(zip(shapes,colors))
    count_appearances = intervention_counts(appearances)
    result = NamedTuple[]
    for (id,support) in enumerate(groups)
        point = component_probe(support)
        frame_area = length(frame)
        features = (geometry=shapes[id],pigment=colors[id],
            shape_multiplicity=count_shapes[shapes[id]],
            pigment_multiplicity=count_colors[colors[id]],
            appearance_multiplicity=count_appearances[appearances[id]])
        # A large region still gets a probe. Without an object/effect witness,
        # its center does not license a prediction over the rest of the region.
        boundary = count(((x,y,_),)->x == 0 || y == 0 || x == size(frame,2)-1 || y == size(frame,1)-1,support)
        broad = 4length(support) > frame_area || 2boundary > length(support)
        instance = semantic_hash([anchor(support),shape_template(support),Tuple(values(features))])
        push!(result,(;point,support,features,instance,broad))
    end
    return result
end

function point_component(groups,point)
    found = findfirst(shape->any(cell->(cell[1],cell[2]) == point,shape),groups)
    return isnothing(found) ? nothing : groups[found]
end

function intervention_models(memory)
    rows = filter(row->row.probe == :representative,memory.samples)
    positives = filter(row->row.advanced,rows)
    length(unique(row.level for row in positives)) >= 2 || return NamedTuple[]
    any(!row.advanced for row in rows) || return NamedTuple[]
    output = NamedTuple[]
    for variable in keys(first(rows).features)
        values = [getproperty(row.features,variable) for row in rows]
        relation = empirical_relation(values,Bool[row.advanced for row in rows],
            [[row.before,row.event] for row in rows])
        isnothing(relation) && continue
        repeatable = Set(key for key in relation.source if
            length(unique(row.level for row in positives if getproperty(row.features,variable) == key)) >= 2)
        isempty(repeatable) && continue
        push!(output,(;variable,relation,repeatable))
    end
    return output
end

function object_advancement(models,candidate,rows)
    isempty(models) && return nothing
    applicable = [getproperty(candidate.features,model.variable) for model in models]
    all(value in model.repeatable && empirical_successor(model.relation,value) === true
        for (value,model) in zip(applicable,models)) || return nothing
    rules = [(variable=model.variable,input=value,observed=sort!(collect(keys(model.relation.evidence))))
        for (value,model) in zip(applicable,models)]
    reads = sort!(unique!([ref for row in rows if row.probe == :representative for ref in (row.before,row.event)]))
    identity = [[string(row.variable),row.input,row.observed] for row in rules]
    return (relation="public_advancement", model="intervention-" * semantic_hash(identity),rules,reads)
end

function spatial_probe_point(index)
    # Visit all scales of the coordinate lattice before densely filling any row.
    x = 0
    y = 0
    for bit in 0:5
        x |= ((index >> (2bit+1)) & 1) << (5-bit)
        y |= ((index >> (2bit)) & 1) << (5-bit)
    end
    return (x,y)
end

function coordinate_intervention(memory,level,available)
    6 in available || return nothing
    first_index = get(memory.fallback_cursor,level,0)
    for distance in 0:4095
        index = mod(first_index+distance,4096)
        point = spatial_probe_point(index)
        (level,point) in memory.points && continue
        return (point,index)
    end
    return nothing
end

click_action(point) = Dict("id"=>6,"x"=>point[1],"y"=>point[2])

function same_intervention_context(a,b)
    return a.levels_completed == b.levels_completed && a.state == b.state &&
        a.available_actions == b.available_actions
end

intervention_frame_distance(a,b) = count(pair->first(pair) != last(pair),zip(a,b))

function primitive_outcome(earlier,prev,next)
    same_intervention_context(prev,next) || return :new_observation
    before,after = last(prev.frames),last(next.frames)
    all(==(before),next.frames) && return :unchanged
    if !isnothing(earlier) && same_intervention_context(earlier,prev)
        prior = last(earlier.frames)
        restored = intervention_frame_distance(prior,after)
        if restored < min(intervention_frame_distance(prior,before),intervention_frame_distance(before,after))
            return :revisited
        end
    end
    return :new_observation
end

function primitive_alternatives(memory,obs,ranked,attempts,confirmed_count;ordinary_only=false)
    level=obs.levels_completed
    primitive = filter(ranked) do row
        id = row.action["id"]
        ordinary_only && !(1<=id<=5 && id in obs.available_actions) && return false
        _,eligible_at = get(memory.primitive_schedule,(level,id),(0,0))
        return id != 6 && confirmed_count >= eligible_at
    end
    sort!(primitive;by=row->(get(attempts,action_key(row.action),0),row.rank))
    return NamedTuple[(action=row.action,probe=:primitive,candidate=nothing,goal=nothing,fallback=nothing,
        reason="sample_action_alternative") for row in primitive]
end

function intervention_offers(memory,scene,obs,ranked,attempts;
                             explore,goal_learning,confirmed_count,agenda=nothing,adaptive=false,
                             groups=nothing,meters=(),condition_view=nothing,empty_followups=nothing)
    6 in obs.available_actions || (scene = ())
    level = obs.levels_completed
    offers = NamedTuple[]
    models = goal_learning ? intervention_models(memory) : NamedTuple[]
    for candidate in scene
        get(memory.probes,(level,candidate.instance),0) > 0 && continue
        goal = object_advancement(models,candidate,memory.samples)
        isnothing(goal) || push!(offers,(action=click_action(candidate.point),
            probe=:representative,candidate,goal,fallback=nothing,reason="apply_learned_object_advancement"))
    end
    explore || return offers
    if !isnothing(agenda)
        append!(offers,changed_context_probes(agenda,obs,scene))
    end
    alternatives = primitive_alternatives(memory,obs,ranked,attempts,confirmed_count;ordinary_only=adaptive)
    # The active contract presents all available primitives to the common
    # experimental arbiter. Legacy checkpoints keep the old presentation.
    (adaptive || iseven(confirmed_count)) && append!(offers,alternatives)
    context = isnothing(agenda) ? nothing : relation_context(obs)
    roles = [c for c in scene if get(memory.probes,(level,c.instance),0) == 0 ||
        !isnothing(agenda) && !c.broad && !haskey(agenda.visits,(context,action_key(click_action(c.point))))]
    sort!(roles;by=c->(c.broad,(level,c.point) in memory.points,c.features.shape_multiplicity,-length(c.support),c.point))
    fallback = coordinate_intervention(memory,level,obs.available_actions)
    coordinate = if !isnothing(fallback)
        point,index = fallback
        role = findfirst(c->any(cell->(cell[1],cell[2]) == point,c.support),scene)
        candidate = isnothing(role) ? nothing : scene[role]
        (;action=click_action(point),probe=:coordinate,candidate,goal=nothing,fallback=index,
            reason="distinguish_uncovered_coordinate")
    end
    !adaptive && !isnothing(coordinate) && mod(confirmed_count,7)==6 && push!(offers,coordinate)
    if !isnothing(agenda)
        # Coverage tracks representative visits. Comparisons below track the
        # currently bound effect's model and conditions at the same object.
        for task in object_effect_followups(agenda,obs,context,scene;groups,meters,condition_view,empty_followups)
            push!(offers,(action=click_action(task.candidate.point),probe=:representative,candidate=task.candidate,
                task.tests,goal=nothing,fallback=nothing,effect_experiment=task.purpose,reason="extend_observed_object_effect"))
        end
    end
    for candidate in roles
        push!(offers,(action=click_action(candidate.point),probe=:representative,candidate,goal=nothing,
            fallback=nothing,reason="probe_visible_object"))
    end
    !isnothing(coordinate) && (adaptive || mod(confirmed_count,7)!=6) && push!(offers,coordinate)
    !adaptive && isodd(confirmed_count) && append!(offers,alternatives)
    return offers
end
choose_intervention(args...;kwargs...) = first_offer(intervention_offers(args...;kwargs...))

function executed_intervention(choice,scene,action)
    isnothing(choice) || return choice
    if action["id"] != 6
        return (;action,probe=:primitive,candidate=nothing,goal=nothing,fallback=nothing,
            reason="observed_primitive")
    end
    point = (action["x"],action["y"])
    found = findfirst(c->any(cell->(cell[1],cell[2]) == point,c.support),scene)
    candidate = isnothing(found) ? nothing : scene[found]
    probe = !isnothing(candidate) && candidate.point == point ? :representative : :coordinate
    return (;action,probe,candidate,goal=nothing,fallback=nothing,reason="observed_click")
end

function intervention_record(choice,before)
    candidate = choice.candidate
    binding = isnothing(candidate) ? nothing : (id=candidate.instance,
        point=candidate.point,features=candidate.features,cells=length(candidate.support))
    return (;before,probe=choice.probe,action=choice.action,binding,goal=choice.goal,
        hypothesis=get(choice,:hypothesis,nothing),reason=choice.reason)
end

# Early reconsideration is earned by an actual decrease in the measured
# gaps of every bound role. A predicted shift alone never shortens a wait.
function sweep_reconsideration(selected,prev,next)
    isnothing(selected) && return nothing
    sweeps=get(get(selected,:operator_probe,(;)),:sweeps,())
    isempty(sweeps) && return nothing
    selected.action==next.action && same_intervention_context(prev,next) &&
        next.state=="NOT_FINISHED" && prev.game_id==next.game_id && prev.guid==next.guid || return nothing
    roles=response_role_index(response_rectangles(last(next.frames)))
    measured=NamedTuple[]
    for p in sweeps
        !isnothing(p.landing) && 0<p.remaining<p.gap || return nothing
        box=get(roles,p.box[3:5],nothing)
        !isnothing(box) && box[1:2]==p.landing.target || return nothing
        gap=sweep_gap(p.track.area,box)
        gap==p.remaining || return nothing
        push!(measured,(;p.trigger,origin=p.box,observed=box,prior=p.gap,gap))
    end
    return (;question=selected.question,measured)
end

function observe_intervention!(memory,choice,before,after,effects;learn=true,ordinal,selected=nothing,adaptive=false)
    prev,next = before.observation,after.observation
    event = after.event["event_id"]
    prior = before.event["event_id"]
    earlier = memory.prior_observation
    memory.prior_observation = (prior,prev)
    isnothing(choice) && return nothing
    choice.action == next.action || error("Intervention differs from the public receipt")
    level = prev.levels_completed
    advanced = next.levels_completed > level
    if choice.action["id"] == 6
        point = (choice.action["x"],choice.action["y"])
        push!(memory.points,(level,point))
    end
    isnothing(choice.fallback) || (memory.fallback_cursor[level] = mod(choice.fallback+1,4096))
    if !isnothing(choice.candidate) && choice.probe == :representative
        candidate = choice.candidate
        key = (level,candidate.instance)
        memory.probes[key] = get(memory.probes,key,0)+1
        if learn
            push!(memory.samples,(;level,event,before=prior,probe=choice.probe,advanced,
                features=candidate.features,point=candidate.point))
        end
    end
    schedule = if choice.probe == :primitive && learn
        key = (level,choice.action["id"])
        repeats,_ = get(memory.primitive_schedule,key,(0,0))
        outcome = primitive_outcome(isnothing(earlier) ? nothing : last(earlier),prev,next)
        repeats = outcome == :new_observation ? 0 : repeats+1
        ordinary = ordinal + 2*(repeats+1)^2
        test = outcome==:new_observation ? sweep_reconsideration(selected,prev,next) : nothing
        eligible_at = adaptive || !isnothing(test) ? ordinal : ordinary
        memory.primitive_schedule[key] = (repeats,eligible_at)
        plan=(;outcome,eligible_at,repeats,earlier=outcome == :revisited ? first(earlier) : nothing)
        isnothing(test) ? plan : merge(plan,(reconsideration=(;ordinary,test...),))
    end
    return (;event,before=prior,probe=choice.probe,action=choice.action,
        advanced,won=next.state == "WIN",result=isnothing(choice.goal) ? "observed" :
            advanced ? "established" : "refuted",
        effect_scope=unique(string(effect.family) for effect in effects.effects),schedule)
end
