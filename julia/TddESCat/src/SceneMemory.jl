struct TileObservation
    patch::Tuple
    event::String
    perimeter::Bool
end

struct LandmarkObservation
    point::Pixel
    event::String
end

struct BoundaryMotion
    alignment::Pixel
    event::String
end

mutable struct SceneMemory
    tiles::Dict{Pixel,TileObservation}
    sightings::Dict{Tuple,Dict{Int,LandmarkObservation}}
    action_sightings::Dict{Tuple,Dict{Int,LandmarkObservation}}
    clock_conflicts::Set{Tuple}
    read_views::Set{String}
    viewpoints::Set{Pixel}
    tick::Int
    confirmed_actions::Int
    occlusion_ref::Union{Nothing,String}
end

SceneMemory() = SceneMemory(Dict(),Dict(),Dict(),Set(),Set(),Set(),0,0,nothing)

function observe_scene!(scene, spatial, frame, here, event)
    event in scene.read_views && return
    stride = spatial_grid(spatial)
    any(iszero,stride) && return
    base = visual_floor(spatial)
    isnothing(base) && return
    width,height = role_size(spatial.role)
    h,w = size(frame)
    edges = findall(c->c[1] in (0,width-1) || c[2] in (0,height-1),spatial.role)
    landmarks = Dict{Tuple,Vector{Pixel}}()
    obscured = 0
    for y in mod(here[2],stride[2]):stride[2]:h-height,
            x in mod(here[1],stride[1]):stride[1]:w-width
        p = (x,y)
        p == here && continue
        patch = Tuple(footprint(frame,spatial.role,p))
        if 2count(==(base),patch) < length(patch)
            previous = get(scene.tiles,p,nothing)
            obscured += !isnothing(previous) && previous.perimeter
            continue
        end
        perimeter = !isempty(edges) && all(patch[i] == base for i in edges)
        previous = get(scene.tiles,p,nothing)
        if perimeter || isnothing(previous) || !previous.perimeter
            scene.tiles[p] = TileObservation(patch,event,perimeter)
        end
        if perimeter && !allequal(patch)
            push!(get!(Vector{Pixel},landmarks,patch),p)
        end
    end
    if isnothing(scene.occlusion_ref) && obscured > 1
        scene.occlusion_ref = event
    end
    for (patch,points) in landmarks
        length(points) == 1 || continue
        p = only(points)
        for (basis,table,tick) in ((:movement,scene.sightings,scene.tick),
                (:action,scene.action_sightings,scene.confirmed_actions))
            samples = get!(Dict{Int,LandmarkObservation},table,patch)
            earlier = get(samples,tick,nothing)
            if isnothing(earlier)
                samples[tick] = LandmarkObservation(p,event)
            elseif earlier.point != p
                push!(scene.clock_conflicts,(basis,patch))
            end
        end
    end
    push!(scene.read_views,event)
    push!(scene.viewpoints,here)
    return nothing
end

function infer_landmark_period(samples, stride)
    length(samples) >= 4 || return nothing
    span = maximum(keys(samples))-minimum(keys(samples))
    for period in 2:min(span,length(samples)-2)
        locations = Dict{Int,Pixel}()
        for (tick,sample) in samples
            offset = mod(tick,period)
            get(locations,offset,sample.point) == sample.point || break
            locations[offset] = sample.point
        end
        length(locations) == period || continue
        all(locations[mod(tick,period)] == sample.point for (tick,sample) in samples) || continue
        positions = [locations[i] for i in 0:period-1]
        adjacent(a,b) = begin
            dx,dy = abs.(a .- b)
            (dx,dy) in ((0,0),(stride[1],0),(0,stride[2]))
        end
        all(adjacent(positions[i],positions[mod1(i+1,period)]) for i in 1:period) || continue
        ordered = sort!(collect(keys(samples)))
        witness = Dict{Int,String}()
        recurrence = nothing
        for tick in ordered
            phase = mod(tick,period)
            if haskey(witness,phase)
                isnothing(recurrence) && (recurrence = samples[tick].event)
            else
                witness[phase] = samples[tick].event
            end
        end
        reads = sort!(collect(values(witness)))
        isnothing(recurrence) || push!(reads,recurrence)
        return (;positions,reads)
    end
    return nothing
end

function scene_clock(scene, spatial)
    strides = spatial_grid(spatial)
    moving = Dict{Tuple,Any}()
    movement_period = action_period = 1
    for (patch,samples) in scene.action_sightings
        different = length(Set(s.point for s in values(samples))) > 1
        different || (:movement,patch) in scene.clock_conflicts || continue
        by_move = (:movement,patch) in scene.clock_conflicts ? nothing :
            infer_landmark_period(scene.sightings[patch],strides)
        by_action = (:action,patch) in scene.clock_conflicts ? nothing : infer_landmark_period(samples,strides)
        isnothing(by_move) || (movement_period=lcm(movement_period,length(by_move.positions)))
        isnothing(by_action) || (action_period=lcm(action_period,length(by_action.positions)))
        if !isnothing(by_move) && !isnothing(by_action)
            # A stationary action can separate clocks that agreed on every
            # observed move. Check agreement only on the requested cell.
            moving[patch] = (basis=:dual,movement=by_move,action=by_action,
                reads=sort!(unique!([by_move.reads;by_action.reads])))
        elseif !isnothing(by_move)
            moving[patch] = merge(by_move,(basis=:movement,))
        elseif !isnothing(by_action)
            moving[patch] = merge(by_action,(basis=:action,))
        else
            moving[patch] = nothing
        end
    end
    period = lcm(movement_period,action_period)
    return (;moving,period,movement_period,action_period,action_offset=scene.confirmed_actions-scene.tick)
end

function scene_tile(scene, spatial, frame, target, here)
    cached = get(scene.tiles,target,nothing)
    if target != here
        patch = Tuple(footprint(frame,spatial.role,target))
        base = visual_floor(spatial)
        if !isempty(patch) && (isnothing(cached) || 2count(==(base),patch) >= length(patch))
            return (;patch,reads=String[])
        end
    end
    isnothing(cached) && return (patch=Tuple(get(spatial.layouts,target,UInt8[])),reads=String[])
    return (patch=cached.patch,reads=[cached.event])
end

function timed_patch(clock,patch,point,phase,plain;action_phase=phase+clock.action_offset)
    isempty(clock.moving) && return (;patch,reads=String[],matches=(),status=:resolved)
    matches = Tuple[]
    reads = String[]
    disputed = false
    at(path,tick) = path.positions[mod(tick,length(path.positions))+1] == point
    for (symbol,path) in clock.moving
        if isnothing(path)
            disputed |= symbol == patch
            continue
        end
        if path.basis == :dual
            moved = at(path.movement,phase)
            acted = at(path.action,action_phase)
            disputed |= moved != acted
            present = moved || acted
        else
            present = at(path,path.basis == :action ? action_phase : phase)
        end
        if present
            push!(matches,symbol)
        end
        if present || symbol == patch
            append!(reads,path.reads)
        end
    end
    # No occlusion order is known. Keep the alternatives and their original
    # clocks rather than deriving a transition from iteration order.
    sort!(unique!(reads))
    sort!(unique!(matches))
    if disputed || length(matches)>1
        return (;patch=(),reads,matches,status=disputed ? :clock_unresolved : :collision)
    end
    value = !isempty(matches) ? only(matches) : haskey(clock.moving,patch) ? plain : patch
    return (;patch=value,reads,matches,status=:resolved)
end

function boundary_pigments(frame, p, (width,height), floor)
    x,y = p
    candidates = Tuple{Pixel,UInt8}[]
    for d in FOUR_NEIGHBORS
        dx,dy = d
        u = x + (dx < 0 ? -1 : dx > 0 ? width : 0)
        v = y + (dy < 0 ? -1 : dy > 0 ? height : 0)
        line = dx == 0 ? [(u+i,v) for i in 0:width-1] : [(u,v+i) for i in 0:height-1]
        all(((w,h),)->checkbounds(Bool,frame,h+1,w+1),line) || continue
        pigment = frame[v+1,u+1]
        pigment == floor && continue
        all(frame[b+1,a+1] == pigment for (a,b) in line) && push!(candidates,(d,pigment))
    end
    return candidates
end

function observe_boundary_motion!(rules, spatial, frame, move)
    footprint_shift = sign.(move.after .- move.first_landing)
    sum(abs,footprint_shift) == 1 || return
    shade = visual_floor(spatial)
    isnothing(shade) && return
    tags = boundary_pigments(frame,move.first_landing,role_size(spatial.role),shade)
    isempty(tags) && return
    sort!(tags;by=t->count(==(last(t)),frame))
    length(tags) > 1 && count(==(tags[1][2]),frame) == count(==(tags[2][2]),frame) && return
    ((dx,dy),pigment) = first(tags)
    a,b = footprint_shift
    witness = BoundaryMotion((dx*a+dy*b,dx*b-dy*a),move.event)
    rows = get!(Vector{BoundaryMotion},rules,pigment)
    any(r->r.alignment == witness.alignment && r.event == witness.event,rows) || push!(rows,witness)
end

function boundary_projection(rules, spatial, frame, at)
    tags = boundary_pigments(frame,at,role_size(spatial.role),visual_floor(spatial))
    possible = []
    for ((dx,dy),pigment) in tags
        rows = get(rules,pigment,BoundaryMotion[])
        isempty(rows) && continue
        all(r->r.alignment == first(rows).alignment,rows) || continue
        a,b = first(rows).alignment
        stride = spatial_grid(spatial)
        offset = (a*dx-b*dy,a*dy+b*dx) .* stride
        reads = sort!(unique(r.event for r in rows))
        push!(possible,(;offset,event=first(reads),reads))
    end
    length(possible) == 1 || return nothing
    return only(possible)
end
