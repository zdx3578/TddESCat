struct MeterTransition
    action::Int
    patch::Tuple
    used::Bool
    moved::Bool
    before::Int
    after::Int
    event::String
end

mutable struct MeterDynamics
    local_rows::Vector{MeterTransition}
    gain_rows::Vector{MeterTransition}
end

MeterDynamics() = MeterDynamics(MeterTransition[],MeterTransition[])

function record_meter_transition!(memory,action,patch,used,moved,before,after,event)
    row = MeterTransition(action,patch,used,moved,before,after,event)
    prior = findfirst(r->r.event == event,memory.local_rows)
    if !isnothing(prior)
        old = memory.local_rows[prior]
        (old.action,old.patch,old.used,old.moved,old.before,old.after) ==
            (action,patch,used,moved,before,after) || error("Conflicting measurement for intervention")
        return old
    end
    push!(memory.local_rows,row)
    moved && after > before && push!(memory.gain_rows,row)
    return row
end

function fit_meter_dynamics(memory)
    gains = Set(row.patch for row in memory.gain_rows)
    at_site = Dict{Tuple{Tuple,Bool},Vector{MeterTransition}}()
    ordinary = Dict{Tuple{Int,Bool},Vector{MeterTransition}}()
    for row in memory.local_rows
        if row.patch in gains && row.moved
            push!(get!(Vector{MeterTransition},at_site,(row.patch,row.used)),row)
        end
    end
    for row in memory.local_rows
        row.after <= row.before && row.patch ∉ gains || continue
        push!(get!(Vector{MeterTransition},ordinary,(row.action,row.moved)),row)
    end
    return (;gains,at_site,ordinary)
end

function meter_result(rows,before,capacity)
    isempty(rows) && return nothing
    images = scalar_images(rows,before,capacity)
    isempty(images) && return nothing
    values = unique(image.value for image in images)
    length(values) == 1 || return nothing
    return (value=only(values),reads=unique([row.event for row in rows]))
end

function meter_transition(model,action,patch,before,capacity;used=false,moved=true)
    if moved && patch in model.gains
        rows = get(model.at_site,(patch,used),MeterTransition[])
        directed = [row for row in rows if row.action == action]
        candidate = meter_result(isempty(directed) ? rows : directed,before,capacity)
        if !used || !isempty(rows)
            return candidate
        end
        # A repeat without evidence cannot count on another acquisition.
        # Its conservative execution cost still uses witnessed ordinary moves.
    end
    rows = get(model.ordinary,(action,moved),MeterTransition[])
    return meter_result(rows,before,capacity)
end

mutable struct VisualMeterUse
    binding::MeterBinding
    dynamics::MeterDynamics
    contrasts::Dict{Tuple,Dict{String,NamedTuple}}
end

VisualMeterUse(binding) = VisualMeterUse(binding,MeterDynamics(),Dict())

# A control use needs an observable consequence under comparable movement
# and role bindings. A falling reading alone is just a measurement.
function meter_control_domains(use)
    domains = Dict{Tuple,Vector{String}}()
    for (context,events) in use.contrasts
        # Two indicators falling together do not establish either one's
        # independent role. Retain each as a hypothesis until a matched
        # decision holds the other public readings fixed.
        grouped = Dict{Tuple,Vector{NamedTuple}}()
        for row in values(events)
            push!(get!(Vector{NamedTuple},grouped,get(row,:other_values,())),row)
        end
        for (other_values,rows) in grouped
            any(r->r.before==0 && r.moved,rows) && continue
            spent = filter(r->r.before > r.after && r.moved,rows)
            blocked = filter(r->r.before == 0 && !r.moved,rows)
            (isempty(spent) || isempty(blocked)) && continue
            domains[(context,other_values)] = sort!([x.event for x in [spent;blocked]])
        end
    end
    return domains
end

function meter_control_actions(use)
    actions = Dict{Int,Vector{String}}()
    for ((context,_),refs) in meter_control_domains(use)
        append!(get!(Vector{String},actions,first(context)),refs)
    end
    return actions
end

function visual_meter_model(control)
    scopes = NamedTuple[]
    gains = Set{Tuple}()
    for (id,use) in sort!(collect(control.meters);by=first)
        actions = meter_control_actions(use)
        isempty(actions) && continue
        model = fit_meter_dynamics(use.dynamics)
        union!(gains,model.gains)
        reads = sort!(unique!([r for refs in values(actions) for r in refs]))
        push!(scopes,(;id,binding=use.binding,capacity=meter_length(use.binding.face.box),actions,model,reads,
            domains=meter_control_domains(use),definition=semantic_hash([METER_METHOD,METER_UNIT,id,reads])))
    end
    return (;scopes,gains)
end

function resource_readings(model,frame)
    dimensions = Tuple{String,Tuple}[]
    for r in model.scopes
        value = read_meter(frame,r.binding)
        isnothing(value) && return nothing
        push!(dimensions,(r.id,(value,)))
    end
    return Tuple(dimensions)
end

resource_rank(state) = minimum((minimum(values) for (_,values) in state);init=typemax(Int))
resource_gained(before,after) = any(minimum(last(a)) > maximum(last(b)) for (a,b) in zip(after,before))
resource_matches(actual,expected) = length(actual)==length(expected) &&
    all(a[1]==e[1] && issubset(a[2],e[2]) for (a,e) in zip(actual,expected))

function resource_blocks(scope,action,origin,patch,values,all_readings)
    0 in values || return false
    return any(keys(scope.domains)) do (context,others)
        context == (action,(origin,patch)) && all(others) do (id,expected)
            any(r->first(r)==id && last(r)==(expected,),all_readings)
        end
    end
end

function visual_meter_prediction(control, model, action, patch, charge, used; moved=true,origin=nothing)
    output = Tuple{String,Tuple}[]
    refs = String[]
    for (scope,(id,inputs)) in zip(model.scopes,charge)
        id == scope.id || return nothing
        if moved && resource_blocks(scope,action,origin,patch,inputs,charge) && patch ∉ scope.model.gains
            return nothing
        end
        rows = if moved && patch in scope.model.gains
            selected = get(scope.model.at_site,(patch,used),MeterTransition[])
            directed = filter(r->r.action == action,selected)
            isempty(directed) ? selected : directed
        else
            get(scope.model.ordinary,(action,moved),MeterTransition[])
        end
        isempty(rows) && return nothing
        values = Int[]
        for x in inputs
            images = scalar_images(rows,x,scope.capacity)
            isempty(images) && return nothing
            append!(values,(image.value for image in images))
        end
        push!(output,(id,Tuple(sort!(unique!(values)))))
        append!(refs,scope.reads)
        append!(refs,(r.event for r in rows))
    end
    return (value=Tuple(output),reads=unique!(refs))
end

function visual_exhaustion_proven(control,obs)
    isempty(obs.available_actions) || return false
    model = visual_meter_model(control)
    current = resource_readings(model,last(obs.frames))
    return !isnothing(current) && any(r->last(r) == (0,),current)
end
