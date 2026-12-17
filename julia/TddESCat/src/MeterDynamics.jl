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
    frontiers::Dict{Int,ScalarFrontier}
end

MeterDynamics() = MeterDynamics(MeterTransition[],MeterTransition[],Dict())

function record_meter_transition!(memory,action,patch,used,moved,before,after,event;
        state=resource_numeric_state(before,action,()),capacity=nothing,reads=[event])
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
    frontier=get!(ScalarFrontier,memory.frontiers,action)
    observe_numeric!(frontier,event,before,after,state;capacity,reads)
    advance_numeric!(frontier,1)
    return row
end

function fit_meter_dynamics(memory)
    # Actual acquisitions may propose a target. Neither acquisition nor the
    # post-action movement label selects which events train a numeric program.
    return (;gains=Set(row.patch for row in memory.gain_rows),frontiers=memory.frontiers)
end

function resource_numeric_state(value,action,charge)
    state=numeric_state(value)
    state.features["command"]=action
    state.features["role-members"]=1
    for (id,possible) in charge
        length(possible)==1 || continue
        key="display/$id"
        state.features[key]=only(possible)
        state.slots[key]=only(possible)
    end
    return state
end

function meter_result(frontier::ScalarFrontier,state,before,capacity)
    images=numeric_images(frontier,state,before;upper=capacity)
    value=numeric_consensus(images)
    isnothing(value) && return nothing
    return (;value,reads=unique!(String[r for image in images for r in image.reads]))
end

function meter_transition(model,action,patch,before,capacity;used=false,moved=true)
    f=get(model.frontiers,action,nothing)
    isnothing(f) && return nothing
    return meter_result(f,resource_numeric_state(before,action,()),before,capacity)
end

mutable struct VisualMeterUse
    binding::MeterBinding
    dynamics::MeterDynamics
    contrasts::Dict{Tuple,Dict{String,NamedTuple}}
end

VisualMeterUse(binding) = VisualMeterUse(binding,MeterDynamics(),Dict())

meter_motion(row) = get(row,:motion,row.moved ? :moved : :unread)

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
            any(r->r.before==0 && meter_motion(r) in (:moved,:returned),rows) && continue
            spent = filter(r->r.before > r.after && meter_motion(r)==:moved,rows)
            blocked = filter(r->r.before == 0 && meter_motion(r)==:stationary,rows)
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

# A tentative budget can guide an experiment well before an intervention
# establishes a meter's causal effect on movement. Never grant control here.
function experimental_budget(control,frame)
    scopes=NamedTuple[]
    gains=Set{Tuple}()
    grouped=Dict{Tuple,Vector{MeterTransition}}()
    uses=Dict{Tuple,String}()
    for (id,use) in sort!(collect(control.meters);by=first)
        b=use.binding
        key=meter_pattern(b)
        append!(get!(Vector{MeterTransition},grouped,key),use.dynamics.local_rows)
        uses[key]=id
    end
    for (key,rows) in grouped
        id=uses[key]
        use=control.meters[id]
        falls=filter(r->r.before>r.after && r.moved,rows)
        length(falls)>=2 || continue
        rates=unique(r.before-r.after for r in falls if r.after>0)
        length(rates)==1 || continue
        rate=only(rates)
        any(r->r.after!=max(0,r.before-rate),falls) && continue
        value=read_meter(frame,use.binding)
        isnothing(value) && continue
        acquired=Dict{Tuple,Int}()
        ambiguous=Set{Tuple}()
        for r in rows
            r.moved && r.after>r.before || continue
            r.before>0 && !r.used && !isempty(r.patch) && !allequal(r.patch) || continue
            get(acquired,r.patch,r.after)==r.after || push!(ambiguous,r.patch)
            acquired[r.patch]=r.after
        end
        # A spend-set comparison assumes a refill can never leave the
        # route with less resource than a path where that site is spent.
        for patch in ambiguous
            delete!(acquired,patch)
        end
        filter!(p->last(p)==meter_length(use.binding.face.box),acquired)
        union!(gains,keys(acquired))
        push!(scopes,(;id,binding=use.binding,rate,acquired,reads=[r.event for r in rows]))
    end
    length(scopes)==1 || return nothing
    return (;scopes,gains,experimental=true)
end

function visual_meter_prediction(control, model, action, patch, charge, used; moved=true,origin=nothing,frame=nothing,previous_action=nothing)
    if get(model,:experimental,false)
        s=only(model.scopes)
        length(charge)==1 && first(only(charge))==s.id || return nothing
        left=only(last(only(charge)))
        0<left<=meter_length(s.binding.face.box) || return nothing
        remaining=moved && !used && haskey(s.acquired,patch) ? s.acquired[patch] : max(0,left-s.rate)
        return (value=((s.id,(remaining,)),),reads=String[],definitions=String[])
    end
    output = Tuple{String,Tuple}[]
    refs = String[]
    definitions=String[]
    for (scope,(id,inputs)) in zip(model.scopes,charge)
        id == scope.id || return nothing
        if moved && resource_blocks(scope,action,origin,patch,inputs,charge) && patch ∉ scope.model.gains
            return nothing
        end
        frontier=get(scope.model.frontiers,action,nothing)
        isnothing(frontier) && return nothing
        values=Int[]
        for x in inputs
            state=if isnothing(frame)
                resource_numeric_state(x,action,charge)
            else
                read_meter(frame,scope.binding)==x || return nothing
                meter_operand=scope.binding
                box=meter_operand.face.box
                cells=ColorCell[(u,v,frame[v+1,u+1]) for u in box.x:box.x+box.width-1 for v in box.y:box.y+box.height-1]
                meters=isnothing(control) ? [s.binding for s in model.scopes] : [use.binding for use in Base.values(control.meters)]
                bound_numeric_state(x,:measurement,frame,public_components(frame),[cells],Dict("id"=>action);
                    meters,history=isnothing(previous_action) ? nothing : [previous_action])
            end
            images=numeric_images(frontier,state,x;upper=scope.capacity)
            isempty(images) && return nothing
            any(i->i.applicable==proven,images) && all(i->!isnothing(i.value),images) || return nothing
            append!(values,(i.value for i in images))
            append!(definitions,(semantic_hash([id,i.expression]) for i in images))
            append!(refs,(r for i in images for r in i.reads))
        end
        push!(output,(id,Tuple(sort!(unique!(values)))))
        append!(refs,scope.reads)
    end
    return (value=Tuple(output),reads=unique!(refs),definitions=unique!(definitions))
end

function visual_exhaustion_proven(control,obs)
    isempty(obs.available_actions) || return false
    model = visual_meter_model(control)
    current = resource_readings(model,last(obs.frames))
    return !isnothing(current) && any(r->last(r) == (0,),current)
end
