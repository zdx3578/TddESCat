# A different reader from observed_orders. A forecast may only see public
# inputs, never the pending MotionExample, its inferred effects or verdict.
const REBINDING_VIEWS=(
    set=DimensionDefinition(:set,:focus,"visible-pixel";comparison=:subset),
    attribute=DimensionDefinition(:attribute,:peer,"equal-pigment-offset";comparison=:extension),
    condition=DimensionDefinition(:condition,:interface,"available-port";comparison=:implies),
    object=DimensionDefinition(:object,:neighbor,"joint-contact";comparison=:submap),
    mechanism=DimensionDefinition(:mechanism,:focus,"observed-support-change";comparison=:transition_subset),
    time=DimensionDefinition(:time,:history,"relative-command";comparison=:prefix))
const REBINDING_SCHEMA="public-relative-port/v1/"
const CONTACT_OFFSETS=((-1,0),(0,-1),(0,1),(1,0))

# The intervention on a button has no direction across environments. In
# particular, two games using the same integer do not imply equal semantics.
relative_command(code,now)=code==now ? "same_port" : code==6 ? "point" : "other_button"
order_game(game)=first(split(game,'-'))

mutable struct RebindingHistory
    game::String
    before::String
    prefix::String
    commands::Vector{Int}
    events::Vector{String}
    readings::Dict{Tuple{String,Int},Vector{NamedTuple}}
end
RebindingHistory(game,before)=RebindingHistory(game,before,"",Int[],String[],Dict())

function order_root(state,obs,action)
    # Sessions and event names are not independent training facts.
    return semantic_hash((;state.prefix,game=order_game(state.game),obs.levels_completed,
        obs.state,frames=[(size(frame),frame_key(frame)) for frame in obs.frames],
        obs.available_actions,action))
end

# Component identity and colour equality are local to the frame. Assign
# separate ranks to repeated neighbours, and group all sides belonging to
# one member *before* taking an incidence projection.
function rebind_scene(frame)
    parts=public_components(frame)
    labels=zeros(Int,size(frame))
    templates=Dict{String,Vector{Pixel}}()
    peers=Dict{Tuple{String,UInt8},Vector{Int}}()
    roles=map(eachindex(parts)) do n
        cells=parts[n]
        x0,y0=anchor(cells)
        for (x,y,_) in cells
            labels[y+1,x+1]=n
        end
        shape=sort!([(x-x0,y-y0) for (x,y,_) in cells])
        key=semantic_hash(shape)
        get!(templates,key,shape)==shape || error("Ambiguous relative template")
        group=(key,last(first(cells)))
        push!(get!(Vector{Int},peers,group),n)
        (;cells,origin=(x0,y0),point=minimum(shape),key,group)
    end
    return (;roles,labels,peers,templates)
end

function relative_incidence(scene,index)
    role=scene.roles[index]
    x0,y0=role.origin
    visible=Set{Pixel}()
    contact=Dict{Int,Vector{NTuple{4,Int}}}()
    for (x,y,_) in role.cells
        for (dx,dy) in CONTACT_OFFSETS
            i,j=x+dx,y+dy
            checkbounds(Bool,scene.labels,j+1,i+1) || continue
            neighbor=scene.labels[j+1,i+1]
            neighbor==index && continue
            push!(visible,(i-x0,j-y0))
            push!(get!(Vector{NTuple{4,Int}},contact,neighbor),(x-x0,y-y0,dx,dy))
        end
    end
    edges=[("focus","touch",cmp(length(scene.roles[i].cells),length(role.cells)),sort!(sides))
        for (i,sides) in contact]
    peers=[scene.roles[i].origin .- role.origin for i in scene.peers[role.group] if i!=index]
    return (;visible,peers,edges)
end

function before_role_orders(state,action,scene,index,temporal,ports)
    role=scene.roles[index]
    code=action["id"]
    point=code==6 ? (action["x"],action["y"]) .- role.origin : nothing
    kind=code==6 ? "point" : "button"
    key=semantic_hash((kind,role.key,point))
    past=get(state.readings,(key,code),())
    local_rows=relative_incidence(scene,index)
    witnesses=unique([(kind,"focus",String(r.value)) for r in past])
    function value(axis,x;closed=true)
        d=getproperty(REBINDING_VIEWS,axis)
        return order_value(d,REBINDING_SCHEMA*String(axis),x;possible=closed ? x : nothing)
    end
    # The fifth axis denotes the finite set of previously *witnessed*
    # transitions in this binding. No trial means open, never an empty law.
    axes=(set=value(:set,local_rows.visible),attribute=value(:attribute,local_rows.peers),
        condition=ports,object=value(:object,local_rows.edges),
        mechanism=value(:mechanism,witnesses;closed=!isempty(past)),time=temporal)
    return (;key,point,kind,origin=role.origin,site=role.point .+ role.origin,shape=role.key,
        axes,reads=sort!(unique([r.event for r in past])),history=copy(state.events))
end

preaction_orders(state::RebindingHistory,obs,action,before)=
    preaction_orders(state,obs,action,before,rebind_scene(last(obs.frames)))

function preaction_orders(state::RebindingHistory,obs,action,before,scene)
    state.before==before && state.game==obs.game_id || error("Unrelated role prefix")
    code=action["id"]
    code in obs.available_actions && guard_command(code) || throw(ArgumentError("Unbound intervention"))
    frame=last(obs.frames)
    indices=if code==6
        x,y=action["x"],action["y"]
        checkbounds(Bool,frame,y+1,x+1) || throw(ArgumentError("Unbound point"))
        (scene.labels[y+1,x+1],)
    else
        eachindex(scene.roles)
    end
    # Compare most recent public symbols first. Do not encode arbitrary
    # action ids as displacement coordinates.
    symbols=[relative_command(id,code) for id in Iterators.reverse(state.commands)]
    temporal=order_value(REBINDING_VIEWS.time,REBINDING_SCHEMA*"time",symbols)
    menu=[id==6 ? "point" : id==7 ? "isolated" : "button" for id in obs.available_actions]
    ports=order_value(REBINDING_VIEWS.condition,REBINDING_SCHEMA*"condition",menu)
    roles=[before_role_orders(state,action,scene,index,temporal,ports) for index in indices]
    return (;game=state.game,before,root=order_root(state,obs,action),action=copy(action),roles)
end

function role_change(frame,after,cells)
    changed=count(((x,y,c),)->begin
        frame[y+1,x+1]==c || error("Changed before support")
        after[y+1,x+1]!=c
    end,cells)
    return changed==0 ? :retained : changed==length(cells) ? :replaced : :partial
end

function settle_role_orders!(state::RebindingHistory,request,prior,entry)
    obs=entry.observation
    event=entry.event["event_id"]
    state.before==entry.event["before_ref"] && state.game==obs.game_id==prior.game_id &&
        event!=state.before || error("Broken public prefix")
    code=obs.action["id"]
    guard_command(code)==!isnothing(request) || error("Missing or unexpected role query")
    boundary=receipt_query_boundary(prior,obs)
    readings=NamedTuple[]
    if !isnothing(request)
        request.game==state.game && request.before==state.before && request.action==obs.action ||
            error("Forecast used for another command")
        frame=last(prior.frames)
        scene=rebind_scene(frame)
        replay=preaction_orders(state,prior,obs.action,state.before,scene)
        request.root==replay.root && length(request.roles)==length(replay.roles) || error("Missing pre-action role")
        for (role,recovered) in zip(request.roles,replay.roles)
            role.key==recovered.key && role.origin==recovered.origin && role.site==recovered.site &&
                role.point==recovered.point && role.shape==recovered.shape && role.kind==recovered.kind &&
                role.reads==recovered.reads && role.history==recovered.history &&
                all(k->order_material(role.axes[k])==order_material(recovered.axes[k]),ASSOCIATION_AXES) ||
                error("Changed pre-action reading")
            cells=scene.roles[scene.labels[role.site[2]+1,role.site[1]+1]].cells
            value=boundary.history==:continuous ? role_change(frame,last(obs.frames),cells) : nothing
            push!(readings,(;state.game,request.root,event,before=state.before,action=copy(obs.action),role,value))
        end
    end
    if boundary.history==:continuous
        # Insert the whole event only after *all* of its bindings have been read.
        push!(state.commands,code)
        push!(state.events,event)
        for r in readings
            records=get!(Vector{NamedTuple},state.readings,(r.role.key,code))
            any(x->x.event==event && x.value==r.value,records) || push!(records,(;event,r.value))
        end
    else
        empty!(state.commands)
        empty!(state.events)
        empty!(state.readings)
    end
    state.prefix=isnothing(request) ? order_root(state,prior,obs.action) : request.root
    state.before=event
    return readings
end
