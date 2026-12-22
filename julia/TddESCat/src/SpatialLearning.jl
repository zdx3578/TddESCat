struct ObservedMove
    after::Pixel
    first_landing::Pixel
    event::String
    orientation_before::Int
    orientation_after::Int
    continuable::Bool
end

struct MotionContext
    before::String
    frame::Matrix{UInt8}
    previous_action::Int
end

const MotionVariable = Union{Pixel,Symbol}

mutable struct SpatialLearning
    role::MotionShape
    orientations::Vector{MotionShape}
    role_reads::Vector{String}
    offsets::Dict{Int,Dict{Pixel,Vector{String}}}
    visits::Dict{Pixel,Int}
    trials::Dict{Tuple{Pixel,Int},Vector{ObservedMove}}
    unlocalized::Dict{Int,Dict{Tuple{Pixel,String},String}}
    layouts::Dict{Pixel,Vector{UInt8}}
    floors::Dict{UInt8,Int}
    motion_contexts::Dict{String,MotionContext}
    conditions::Dict{Tuple{Pixel,Int},Dict{MotionVariable,FiniteRelation{Int,Pixel}}}
end

SpatialLearning() = SpatialLearning(ColorCell[],MotionShape[],String[],Dict(),Dict(),Dict(),Dict(),Dict(),Dict(),Dict(),Dict())

function role_match(frame, role)
    isempty(role) && return nothing
    pigment_counts = zeros(Int,16)
    for c in frame
        pigment_counts[c+1] += 1
    end
    dx,dy,pigment = argmin(cell->pigment_counts[cell[3]+1],role)
    found = nothing
    for y in axes(frame,1), x in axes(frame,2)
        frame[y,x] == pigment || continue
        ox,oy = x-dx,y-dy
        all(role) do (u,v,color)
            checkbounds(Bool,frame,oy+v,ox+u) && frame[oy+v,ox+u] == color
        end || continue
        isnothing(found) || return :ambiguous
        found = (ox-1,oy-1)
    end
    return found
end

function locate_role(frame,role)
    found = role_match(frame,role)
    return found === :ambiguous ? nothing : found
end

function spatial_binding(frame,role,orientations)
    found = nothing
    for (orientation,template) in enumerate(Iterators.flatten(((role,),orientations)))
        point = role_match(frame,template)
        isnothing(point) && continue
        (point === :ambiguous || !isnothing(found)) && return :ambiguous
        found = (;point,orientation)
    end
    return found
end

spatial_binding(frame,model::SpatialLearning) = spatial_binding(frame,model.role,model.orientations)

# A final contact predicts a landing. It does not predict goal attainment or
# qualify a control use. Preparation steps retain their own continuation.
function scope_contact_probe(model,proposal,observation)
    isnothing(proposal) && return nothing
    get(proposal,:executes_contact,false) &&
        proposal.reason in ("experiment_on_contact_relation","learned_visual_contact") || return proposal
    contact=get(proposal,:contact,nothing)
    !isnothing(contact) && contact.point==proposal.destination==proposal.frontier &&
        proposal.role!=proposal.destination || error("Contact lost its declared destination")
    binding=spatial_binding(last(observation.frames),model)
    binding isa NamedTuple && binding.point==proposal.role && length(unique(model.role_reads))>=2 ||
        error("Contact requires a bound predecessor and observed motion")
    scope=spatial_probe_scope(observation,binding.point)
    probe_scope=spatial_probe_version(scope,model.role,model.orientations)
    return merge(proposal,(;probe_scope,reads=unique([model.role_reads;proposal.reads])))
end

# Bind the actual proposal after the visual and program paths converge.
function bind_contact_trial(model,proposal,observation)
    isnothing(proposal) && return nothing
    contact=get(proposal,:contact,nothing)
    if isnothing(contact)
        get(proposal,:executes_contact,false) && return nothing
        return proposal
    end
    contact.selected_at in proposal.reads || error("Contact selection missing from frozen reads")
    frame=last(observation.frames)
    role=spatial_binding(frame,model)
    role isa NamedTuple && role.point==proposal.role && length(unique(model.role_reads))>=2 || return nothing
    terminal=proposal.executes_contact ? proposal.id : get(get(proposal,:terminal_contact_step,(;)),:action,nothing)
    terminal==contact.progress.action && terminal in observation.available_actions &&
        contact.point==proposal.frontier && visual_value(frame,contact.site.field)==contact.site.value || return nothing
    current=visual_value(frame,contact.field)==contact.context
    proposal.executes_contact && (!current || proposal.destination!=contact.point || proposal.role==contact.point) && return nothing
    session=contact_session(observation)
    binding=contact_identity(session,observation.levels_completed,model.role,contact.point,contact.site,contact.field,terminal)
    trial=(;binding,terminal,current,role=copy(model.role),orientations=deepcopy(model.orientations))
    scoped=scope_contact_probe(model,proposal,observation)
    return merge(scoped,(;contact_trial=trial,reads=unique([model.role_reads;proposal.reads])))
end

include("PhaseOccupation.jl")
include("SpatialCrossing.jl")

function spatial_probe_contract(model,proposal,observation,before_ref)
    isnothing(proposal) && return nothing
    survey_scope=get(proposal,:survey_scope,nothing)
    scope=isnothing(survey_scope) ? get(proposal,:probe_scope,nothing) : survey_scope
    isnothing(scope) && return nothing
    binding=spatial_binding(last(observation.frames),model)
    binding isa NamedTuple && binding.point==proposal.role && all(in(proposal.reads),model.role_reads) ||
        error("Spatial probe changed its declared predecessor binding")
    query=(;before_ref,scope,action=Dict("id"=>proposal.id),binding,occupation_version=2,
        role=copy(model.role),orientations=deepcopy(model.orientations),reads=copy(proposal.reads))
    isnothing(proposal.destination) && return query
    orientation=get(get(proposal,:pose,(;)),:after,nothing)
    forecast=(;proposal.destination,proposal.frontier,orientation,role_reads=copy(model.role_reads))
    side=crossing_prediction(query,forecast,last(observation.frames))
    isnothing(side) || (query=merge(query,(side_forecast=side,)))
    if !isnothing(survey_scope)
        survey=proposal.survey
        proposal.reason=="inspect_unseen_neighborhood" && survey.step==forecast.destination &&
            survey.viewpoint==forecast.frontier || error("Survey forecast lost its step or viewpoint")
        return merge(query,(;forecast,survey=(viewpoint=survey.viewpoint,step=survey.step,window=:final,scene=survey.scene)))
    end
    return merge(query,(;forecast))
end

function spatial_probe_answer(query,before,after)
    start=spatial_binding(last(before.frames),query.role,query.orientations)
    start==query.binding && query.scope==spatial_probe_version(spatial_probe_scope(before,start.point),query.role,query.orientations) &&
        after.action==query.action ||
        error("Spatial probe lost its frozen predecessor or action")
    boundary=receipt_query_boundary(before,after)
    phases=NamedTuple[]
    readable=boundary.reason==:continuous
    for (i,frame) in enumerate(after.frames)
        readable &= size(frame)==boundary.before_size
        binding=readable ? spatial_binding(frame,query.role,query.orientations) : nothing
        status=!readable ? :outside_continuous_extent : binding===:ambiguous ? :ambiguous :
            isnothing(binding) ? :unbound : :observed
        push!(phases,(;phase=i-1,status,binding=binding isa NamedTuple ? binding : nothing))
    end
    first_change=findfirst(p->isnothing(p.binding) || p.binding.point!=start.point,phases)
    first_landing=isnothing(first_change) ? start.point : get(something(phases[first_change].binding,(;)),:point,nothing)
    final=last(phases).binding
    occupation=occupation_program(query,last(before.frames),after.frames,phases,boundary.reason)
    observed=(;boundary=boundary.reason,phases,first_landing,final,occupation)
    if hasproperty(query,:side_forecast)
        side=crossing_feedback(query,last(before.frames),after.frames,observed,boundary.history==:continuous)
        observed=merge(observed,(side_forecast=side,))
    end
    complete=!isnothing(first_landing) && !isnothing(final)
    forecast=get(query,:forecast,nothing)
    # Transport asks for an ordered response. A known destination or
    # survey viewpoint has a separate, explicitly final-frame reader.
    if isnothing(forecast) && hasproperty(occupation,:timing)
        complete &= occupation.timing.status==:covered
    end
    reason=if isnothing(forecast)
        :spatial_transport_observed
    else
        agreement=isnothing(final) ? :unknown : final.point==forecast.destination &&
            (isnothing(forecast.orientation) || final.orientation==forecast.orientation) ? :supported : :refuted
        observed=merge(observed,(;forecast_agreement=agreement))
        agreement==:supported ? :spatial_destination_supported : :spatial_destination_refuted
    end
    if hasproperty(query,:survey)
        target=query.survey
        target.window==:final && target.viewpoint==forecast.frontier && target.step==forecast.destination ||
            error("Survey measurement differs from its frozen target")
        arrived=!isnothing(final) && final.point==target.viewpoint
        frame=last(after.frames)
        view=arrived ? (;point=final.point,phase=length(phases)-1,shape=size(frame),digest=frame_key(frame)) : nothing
        observed=merge(observed,(viewpoint_frame=view,))
        return (;status=complete && arrived ? :resolved : :pending,
            reason=!complete ? :spatial_window_unresolved : arrived ? :survey_viewpoint_observed : :survey_viewpoint_pending,
            observed)
    end
    status=complete ? :resolved : :pending
    complete || (reason=:spatial_window_unresolved)
    return (;status,reason,observed)
end

function locate_role(frame,model::SpatialLearning)
    found = spatial_binding(frame,model)
    return found isa NamedTuple ? found.point : nothing
end

function rebind_spatial(previous,frame,event;retain_motion=false)
    rebound = SpatialLearning()
    isnothing(locate_role(frame,previous)) && return rebound
    rebound.role = copy(previous.role)
    rebound.orientations = copy(previous.orientations)
    rebound.role_reads = unique([previous.role_reads;event])
    if retain_motion
        rebound.offsets = deepcopy(previous.offsets)
        rebound.floors = copy(previous.floors)
    end
    return rebound
end

function same_footprint_rotations(role)
    rotations = MotionShape[]
    points = effect_points(role)
    rotated = role
    for _ in 1:3
        h = maximum(cell->cell[2],rotated)+1
        rotated = sort!(ColorCell[(h-1-y,x,c) for (x,y,c) in rotated])
        rotated != role && rotated ∉ rotations && effect_points(rotated) == points &&
            push!(rotations,rotated)
    end
    return rotations
end

function full_spatial_support(frame,point,role)
    parts = color_components(frame)
    x,y = point
    members = Set(parts.owner[y+v+1,x+u+1] for (u,v,_) in role)
    return sum(i->length(parts.groups[i]),members) == length(role)
end

function witness_orientation!(model,before,after,origin,effects)
    rotations = same_footprint_rotations(model.role)
    isempty(rotations) && return nothing
    start = spatial_binding(before,model.role,rotations)
    finish = spatial_binding(after,model.role,rotations)
    start isa NamedTuple && start.point == origin.point && finish isa NamedTuple || return nothing
    finish.orientation > 1 || return nothing
    prior = start.orientation == 1 ? model.role : rotations[start.orientation-1]
    form = rotations[finish.orientation-1]
    full_spatial_support(before,start.point,prior) &&
        full_spatial_support(after,finish.point,form) || return nothing
    form ∉ model.orientations || return nothing
    push!(model.orientations,form)
    append!(model.role_reads,[effects.before_id,effects.event_id])
    unique!(model.role_reads)
    return (point=finish.point,orientation=length(model.orientations)+1)
end

function spatial_role(effects, before, after)
    shifts = Dict{Pixel,Vector{MotionShape}}()
    for effect in effects.effects
        effect.family == :translation && !all(iszero,effect.values) || continue
        push!(get!(Vector{MotionShape},shifts,Tuple(effect.values)),effect.before)
    end
    # Touching components with a common witnessed displacement are a candidate support.
    candidates = MotionShape[]
    for parts in values(shifts)
        points = Dict((x,y)=>c for part in parts for (x,y,c) in part)
        while !isempty(points)
            p = first(keys(points))
            queue = [p]
            whole = ColorCell[(p...,pop!(points,p))]
            for (x,y) in queue, (dx,dy) in FOUR_NEIGHBORS
                q = (x+dx,y+dy)
                haskey(points,q) || continue
                push!(whole,(q...,pop!(points,q)))
                push!(queue,q)
            end
            length(whole) > 1 || continue
            role = collect(shape_template(sort!(whole)))
            a,b = locate_role(before,role),locate_role(after,role)
            if !isnothing(a) && !isnothing(b) && a != b
                push!(candidates,role)
            end
        end
    end
    isempty(candidates) && return ColorCell[]
    sort!(candidates;by=length,rev=true)
    length(candidates) > 1 && length(candidates[1]) == length(candidates[2]) && return ColorCell[]
    return first(candidates)
end

function footprint(frame, role, p)
    x,y = p
    return all(((u,v,_),)->checkbounds(Bool,frame,y+v+1,x+u+1),role) ?
        UInt8[frame[y+v+1,x+u+1] for (u,v,_) in role] : UInt8[]
end

function dominant_pixel(patch)
    isempty(patch) && return nothing
    pixels = sort!(unique(patch))
    return argmax(pigment->count(==(pigment),patch),pixels)
end

function motion_value(variable, frame, previous_action)
    variable == :previous_action && return previous_action
    x,y = variable
    return checkbounds(Bool,frame,y+1,x+1) ? Int(frame[y+1,x+1]) : nothing
end

function fit_motion_conditions(model, rows)
    outcomes = Pixel[row.after for row in rows]
    different = findfirst(!=(first(outcomes)),outcomes)
    isnothing(different) && return Dict{MotionVariable,FiniteRelation{Int,Pixel}}()
    contexts = [model.motion_contexts[row.event] for row in rows]
    witnesses = [[context.before,row.event] for (context,row) in zip(contexts,rows)]
    a,b = first(contexts),contexts[different]
    variables = MotionVariable[]
    a.previous_action != b.previous_action && push!(variables,:previous_action)
    if size(a.frame) == size(b.frame)
        for y in axes(a.frame,1), x in axes(a.frame,2)
            a.frame[y,x] != b.frame[y,x] && push!(variables,(x-1,y-1))
        end
    end
    candidates = Dict{MotionVariable,FiniteRelation{Int,Pixel}}()
    for variable in variables
        values = [motion_value(variable,ctx.frame,ctx.previous_action) for ctx in contexts]
        any(isnothing,values) && continue
        relation = empirical_relation(Int[v for v in values],outcomes,witnesses)
        isnothing(relation) || (candidates[variable] = relation)
    end
    return candidates
end

function motion_evidence(model, origin, action, frame, previous_action; current,orientation=nothing)
    key = (origin,action)
    rows = get(model.trials,key,ObservedMove[])
    if !isempty(rows) && !isempty(model.orientations)
        if current && isnothing(orientation)
            binding = spatial_binding(frame,model)
            if !(binding isa NamedTuple && binding.point == origin)
                return (status=:conflict,point=nothing,reads=model.role_reads)
            end
            orientation = binding.orientation
        end
        if !isnothing(orientation)
            rows = filter(row->row.orientation_before == orientation,rows)
        elseif length(Set(row.orientation_before for row in rows)) <= length(model.orientations)
            return (status=:conflict,point=nothing,reads=model.role_reads)
        end
    end
    isempty(rows) && return (status=:untested,point=nothing,reads=String[])
    landings = Set(row.after for row in rows)
    function next_orientation(point)
        matching = filter(row->row.after == point,rows)
        isempty(matching) && return nothing
        all(row->row.continuable && row.orientation_after == first(matching).orientation_after,matching) ||
            return nothing
        return first(matching).orientation_after
    end
    if length(landings) == 1
        point = only(landings)
        return (status=point == origin ? :stopped : :witnessed,point,
            orientation=next_orientation(point),reads=[first(rows).event])
    end
    reads = unique([ref for row in rows for ref in (model.motion_contexts[row.event].before,row.event)])
    unknown = (status=:conflict,point=nothing,reads)
    current || return unknown
    candidates = get(model.conditions,key,nothing)
    (isnothing(candidates) || isempty(candidates)) && return unknown
    projected = [empirical_successor(relation,motion_value(variable,frame,previous_action))
        for (variable,relation) in candidates]
    (any(isnothing,projected) || !allequal(projected)) && return unknown
    point = first(projected)
    return (status=point == origin ? :conditional_stop : :conditional_motion,point,
        orientation=next_orientation(point),reads)
end

function spatial_probe_scope(observation,origin)
    frame = last(observation.frames)
    context = semantic_hash([observation.levels_completed,size(frame),content_hash(vec(frame)),
        sort(observation.available_actions),action_key(observation.action)])
    return (origin,context)
end

spatial_probe_version(scope,role,orientations) = semantic_hash([last(scope),role,orientations])

function observe_spatial!(model, before, after, effects)
    old_obs,new_obs = before.observation,after.observation
    old_obs.levels_completed == new_obs.levels_completed || return nothing
    action = new_obs.action["id"]
    # Spatial roles require a non-coordinate intervention witness.
    action == 6 && return nothing
    a,b = last(old_obs.frames),last(new_obs.frames)
    if isempty(model.role)
        candidate = spatial_role(effects,a,b)
        isempty(candidate) && return nothing
        model.role = candidate
        append!(model.role_reads,[effects.before_id,effects.event_id])
    end
    start = spatial_binding(a,model)
    start isa NamedTuple || return nothing
    finish = spatial_binding(b,model)
    isnothing(finish) && (finish = witness_orientation!(model,a,b,start,effects))
    origin = start.point
    if !(finish isa NamedTuple)
        attempts = get!(Dict{Tuple{Pixel,String},String},model.unlocalized,action)
        get!(attempts,spatial_probe_scope(old_obs,origin),effects.event_id)
        return nothing
    end
    landing = finish.point
    first_landing = landing
    if length(new_obs.frames) > 1
        for frame in new_obs.frames
            candidate = locate_role(frame,model)
            if !isnothing(candidate) && candidate != origin
                first_landing = candidate
                break
            end
        end
    end
    move = ObservedMove(landing,first_landing,effects.event_id,start.orientation,finish.orientation,
        new_obs.state == "NOT_FINISHED")
    key = (origin,action)
    rows = get!(Vector{ObservedMove},model.trials,key)
    model.motion_contexts[move.event] = MotionContext(effects.before_id,a,old_obs.action["id"])
    push!(rows,move)
    if any(row->row.after != landing,rows)
        model.conditions[key] = fit_motion_conditions(model,rows)
    end
    model.visits[landing] = get(model.visits,landing,0)+1
    if origin != landing
        delta = first_landing .- origin
        samples = get!(Dict{Pixel,Vector{String}},model.offsets,action)
        push!(get!(Vector{String},samples,delta),effects.event_id)
        patch = footprint(a,model.role,landing)
        shade = dominant_pixel(patch)
        if !isnothing(shade)
            model.layouts[landing] = patch
            model.floors[shade] = get(model.floors,shade,0)+1
        end
        model.layouts[origin] = footprint(b,model.role,origin)
    end
    return move
end

function measured_offset(model, id)
    values = get(model.offsets,id,nothing)
    isnothing(values) && return nothing
    # A frequent displacement is the hypothesis for a new binding. Observed local
    # edges carry their actual landing position, including longer displacements.
    rows = sort!(collect(values);by=row->(-length(last(row)),sum(abs,first(row)),first(row)))
    return first(rows)
end

function frontier_score(model, frame, destination)
    patch = get(model.layouts,destination,nothing)
    isnothing(patch) && (patch = footprint(frame,model.role,destination))
    isempty(patch) && return 0
    colors = Set(patch)
    occupied = haskey(model.layouts,destination)
    base = isempty(model.floors) ? nothing :
        first(sort!(collect(keys(model.floors));by=c->(-model.floors[c],c)))
    common = !isnothing(base) && 2count(==(base),patch) >= length(patch)
    return occupied ? 4 : common ? (length(colors)>1 ? 5 : 4) : length(colors)>1 ? 2 : 1
end

function spatial_grid(model)
    offsets = [first(measured_offset(model,id)) for id in keys(model.offsets)]
    x = foldl(gcd,(abs(first(d)) for d in offsets);init=0)
    y = foldl(gcd,(abs(last(d)) for d in offsets);init=0)
    return x,y
end

function region_probe_sites(model,frame,here,regions)
    sites = Dict{Pixel,Int}()
    isnothing(regions) && return sites
    floor = visual_floor(model)
    isnothing(floor) && return sites
    stride = spatial_grid(model)
    all(iszero,stride) && return sites
    role = effect_points(model.role)
    occupied = Set(here .+ point for point in role)
    aligned(point) = all(i->iszero(stride[i]) ? point[i] == here[i] :
        iszero(mod(point[i]-here[i],stride[i])),1:2)
    for (index,group) in enumerate(last(regions.frames).groups)
        length(group) <= length(role) && first(group)[3] != floor || continue
        support = effect_points(group)
        isdisjoint(support,occupied) || continue
        representative = first(group)[1:2]
        for offset in role
            point = representative .- offset
            aligned(point) || continue
            all(pixel->pixel .- point in role,support) || continue
            patch = footprint(frame,model.role,point)
            isempty(patch) && continue
            if haskey(model.visits,point) && get(model.layouts,point,nothing) == patch
                continue
            end
            get!(sites,point,index)
        end
    end
    return sites
end

# Translate the role together with its immediate contact boundary. Offscreen
# cells cannot match visible cells, even when the visible colour is zero.
function same_spatial_neighborhood(role,a,p,b,q)
    size(a)==size(b) || return false
    for (dx,dy,_) in role, u in dx-1:dx+1, v in dy-1:dy+1
        x,y=p[1]+u+1,p[2]+v+1
        i,j=q[1]+u+1,q[2]+v+1
        visible=checkbounds(Bool,a,y,x)
        visible==checkbounds(Bool,b,j,i) || return false
        visible && a[y,x]!=b[j,i] && return false
    end
    return true
end

# An opportunity to inspect another frontier, never a prediction of no
# effect. A moved role, an altered remote pixel or a transient change in the
# same context defeats the comparison. All matches come from real receipts.
function stationary_probe_basis(model,proposal,obs,observations)
    (isnothing(proposal) || proposal.reason!="test_unbound_spatial_action" ||
        isnothing(get(proposal,:probe_scope,nothing))) && return nothing
    id,previous=proposal.id,obs.action["id"]
    1<=id<=5 && 1<=previous<=5 && !haskey(model.offsets,id) && !haskey(model.unlocalized,id) || return nothing
    frame=last(obs.frames)
    binding=spatial_binding(frame,model)
    binding isa NamedTuple && binding.point==proposal.role || return nothing
    shape=binding.orientation==1 ? model.role : model.orientations[binding.orientation-1]
    public_reads=receipt_public_reads(obs)
    supports=NamedTuple[]
    for ((origin,action),rows) in model.trials
        action==id || continue
        for row in rows
            row.orientation_before==binding.orientation || continue
            ctx=get(model.motion_contexts,row.event,nothing)
            isnothing(ctx) && return nothing
            ctx.previous_action==previous && same_spatial_neighborhood(shape,ctx.frame,origin,frame,binding.point) ||
                continue
            origin!=binding.point && row.continuable && row.first_landing==row.after==origin &&
                row.orientation_after==binding.orientation || return nothing
            effect=get(observations,row.event,nothing)
            (isnothing(effect) || isnothing(effect.pattern)) && return nothing
            r=effect.pattern
            r.event==row.event && r.before==ctx.before && effect.action==Dict("id"=>id) &&
                r.boundary==:continuous && r.public_before==r.public_after==public_reads &&
                !isempty(r.windows) && all(w->w.alignment==:aligned && isempty(w.edits),r.windows) ||
                return nothing
            old=spatial_binding(ctx.frame,model)
            old isa NamedTuple && old.point==origin && old.orientation==binding.orientation || return nothing
            push!(supports,(;origin,before=ctx.before,event=row.event))
        end
    end
    length(supports)>=2 || return nothing
    sort!(supports;by=s->s.event)
    unique!(s->s.origin,supports)
    length(supports)>=2 || return nothing
    return (;id,previous,binding,role=copy(model.role),orientations=deepcopy(model.orientations),
        role_reads=copy(model.role_reads),witnesses=supports[1:2],scope=proposal.probe_scope)
end

# Freeze the input independently of the decision to report a deferral.
# Keep references only for commands with a usable, unbound spatial role.
function stationary_opportunity(model,proposal,obs,ref)
    original=isnothing(proposal) ? nothing : (;proposal.id,proposal.reason)
    eligible=!isnothing(proposal) && proposal.reason=="test_unbound_spatial_action" &&
        !isnothing(get(proposal,:probe_scope,nothing)) && 1<=proposal.id<=5 && 1<=obs.action["id"]<=5
    domain=if eligible
        (;proposal.role,proposal.probe_scope,proposal.unlocated_before,
         template=copy(model.role),orientations=deepcopy(model.orientations),reads=copy(model.role_reads))
    end
    return (;version=1,before=ref,original,domain)
end

# Bind the alternative to the chosen sponsor before sending the action.
# The large templates, orientations and witnesses stay in the public decision.
function stationary_obligation(record)
    haskey(record,"stationary_input") && haskey(record,"spatial_probe_review") || return nothing
    input,review=record["stationary_input"],record["spatial_probe_review"]
    f=response_field
    basis=f(review,:basis)
    domain=f(input,:domain)
    original=f(input,:original)
    before=record["before_ref"]
    id,proposed,changed=f(basis,:id),f(review,:proposed),f(review,:changed)
    previous=f(basis,:previous)
    f(input,:version)===1 && f(input,:before)==before==f(review,:before) &&
        !isnothing(domain) && f(original,:reason)=="test_unbound_spatial_action" &&
        id isa Int && 1<=id<=5 && id===f(original,:id) &&
        previous isa Int && 1<=previous<=5 &&
        proposed isa Int && 1<=proposed<=5 && changed===(id!=proposed) &&
        f(basis,:scope)==f(domain,:probe_scope) && f(f(basis,:binding),:point)==f(domain,:role) &&
        f(basis,:role)==f(domain,:template) && f(basis,:orientations)==f(domain,:orientations) &&
        f(basis,:role_reads)==f(domain,:reads) || error("Stationary review lost its original input")
    chosen=f(record["task_arbitration"],:choice)
    source,reason,proposal=f(chosen,:source),f(chosen,:reason),f(review,:reason)
    f(chosen,:action)==record["action"] && source isa Union{Symbol,AbstractString} &&
        reason isa AbstractString && proposal isa AbstractString ||
        error("Stationary review has no matching command and sponsor")
    return (;before,original=id,previous,proposed,changed,proposal=String(proposal),
        source=string(source),reason=String(reason))
end

function check_stationary_dispatch(record,retained)
    frozen=stationary_obligation(record)
    haskey(retained,"stationary_obligation")==!isnothing(frozen) &&
        isequal(get(retained,"stationary_obligation",nothing),frozen) &&
        (isnothing(frozen) || retained["action"]==record["action"]) ||
        error("Restored stationary obligation differs from the public decision")
end

# An alternative can share a real command with a different reader. Never
# give an unissued proposal an observation, or a quiet receipt a control use.
function stationary_response(decision,prior,after,ref)
    review=get(decision,"stationary_obligation",nothing)
    isnothing(review) && return nothing
    prior.action["id"]==review.previous && after.action==decision["action"] &&
        decision["before_ref"]==review.before || error("Stationary receipt lost its dispatch binding")
    issued=after.action==Dict("id"=>review.proposed)
    sponsored=issued && review.source=="spatial" && review.reason==review.proposal
    receipt=if issued
        boundary=receipt_query_boundary(prior,after)
        status=if boundary.history!=:continuous
            :boundary
        elseif receipt_public_reads(prior)!=receipt_public_reads(after)
            :public_changed
        elseif any(!=(last(prior.frames)),after.frames)
            :pixels_changed
        else
            :unchanged
        end
        (;event=ref,status)
    end
    return (;review.before,review.original,review.proposed,review.changed,
        issued,sponsored,receipt)
end

function spatial_experiment(model::SpatialLearning, obs, decision;regions=nothing)
    frame = last(obs.frames)
    here = spatial_binding(frame,model)
    here isa NamedTuple || return nothing
    active = [row for row in decision.ranked if length(row.action) == 1]
    isempty(active) && return nothing
    action_ids = [row.action["id"] for row in active]
    unbound = spatial_unbound(model,here.point,action_ids,obs;orientation=here.orientation,
                              deferred=get(decision,:defer_spatial,nothing))
    isnothing(unbound) || return unbound
    sites = region_probe_sites(model,frame,here.point,regions)
    distance(a,b) = sum(abs,a .- b)
    closest(point) = argmin(site->(distance(point,site),site),keys(sites))
    initial_distance = isempty(sites) ? 0 : distance(here.point,closest(here.point))
    points = [here]
    parent = Dict{typeof(here),Tuple{Int,typeof(here),Vector{String}}}()
    visited = Set([here])
    visited_points = Set([here.point])
    best = nothing
    best_rank = nothing
    for p in points
        for id in action_ids
            observed = motion_evidence(model,p.point,id,frame,obs.action["id"];
                current=p == here,orientation=p.orientation)
            orientation = get(observed,:orientation,nothing)
            if !isnothing(orientation)
                target = (point=observed.point,orientation=orientation)
                if target ∉ visited
                    parent[target] = (id,p,observed.reads)
                    push!(visited,target)
                    push!(visited_points,target.point)
                    push!(points,target)
                end
                continue
            elseif observed.status == :conflict && p == here
                # A new scope is an experiment. It supplies no projected successor.
                rows = model.trials[(p.point,id)]
                tested = any(rows) do row
                    context = model.motion_contexts[row.event]
                    context.previous_action == obs.action["id"] && context.frame == frame
                end
                if !tested
                    return (id=id,reason="distinguish_motion_context",
                        reads=unique([model.role_reads;observed.reads]),role=here.point,
                        destination=nothing,frontier=here.point)
                end
            end
            observed.status == :untested || continue
            offset = measured_offset(model,id)
            isnothing(offset) && continue
            target = p.point .+ first(offset)
            target in visited_points && !haskey(model.visits,target) && continue
            quality = frontier_score(model,frame,target)
            quality > 0 || continue
            site = isempty(sites) ? nothing : closest(target)
            cost = isnothing(site) ? 0 : distance(target,site)
            approaching = !isnothing(site) && cost < initial_distance
            travel, first_action, first_step = 0,id,(point=target,orientation=here.orientation)
            reads = [model.role_reads;last(offset)]
            q = p
            while q != here
                first_action, predecessor, sources = parent[q]
                first_step = q
                append!(reads,sources)
                travel += 1
                q = predecessor
            end
            rank = (approaching,approaching ? -cost : 0,quality,!haskey(model.visits,target),-travel,-id)
            if isnothing(best_rank) || rank > best_rank
                best_rank = rank
                reason = approaching ? "approach_untried_region_relation" : "experiment_at_learned_spatial_frontier"
                if approaching
                    push!(reads,regions.event)
                end
                best = (id=first_action,reason,
                    reads=unique(reads),role=here.point,destination=first_step.point,frontier=target)
                if approaching
                    best = merge(best,(;region_probe=(event=regions.event,region=sites[site],point=site,
                        status=:unresolved)))
                end
                if first_step.point == here.point && first_step.orientation != here.orientation
                    best = merge(best,(;pose=(before=here.orientation,after=first_step.orientation)))
                end
            end
        end
    end
    if !isnothing(best) && best.reason=="experiment_at_learned_spatial_frontier" && length(model.role_reads)>=2
        scope=spatial_probe_scope(obs,here.point)
        return merge(best,(;probe_scope=spatial_probe_version(scope,model.role,model.orientations)))
    end
    return best
end

function spatial_unbound(model, here, action_ids, obs;orientation=nothing,deferred=nothing)
    if isnothing(orientation) && !isempty(model.orientations)
        binding = spatial_binding(last(obs.frames),model)
        binding isa NamedTuple && (orientation = binding.orientation)
    end
    tried(row) = isnothing(orientation) || row.orientation_before == orientation
    candidates = [id for id in action_ids if id!=deferred && !haskey(model.offsets,id) &&
        !any(tried,get(model.trials,(here,id),()))]
    isempty(candidates) && return nothing
    scope = spatial_probe_scope(obs,here)
    options = NamedTuple[]
    for id in candidates
        trials = get(model.unlocalized,id,nothing)
        if isnothing(trials)
            push!(options,(;id,unlocated_before=0))
        elseif !haskey(trials,scope)
            push!(options,(;id,unlocated_before=length(trials)))
        end
    end
    isempty(options) && return nothing
    chosen = argmin(option->option.unlocated_before,options)
    probe_scope=length(model.role_reads)>=2 ? spatial_probe_version(scope,model.role,model.orientations) : nothing
    return (;chosen.id,chosen.unlocated_before,reason="test_unbound_spatial_action",
        reads=copy(model.role_reads),role=here,destination=nothing,frontier=here,probe_scope)
end
