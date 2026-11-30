"""An integer expression over one public input, with a bounded measurement codomain."""
struct ScalarEffect
    coefficient::Int
    offset::Int
end

scalar_value(e::ScalarEffect,x) = e.coefficient*x + e.offset

# Invert each input occurrence in this grammar layer before testing the source.
function inverse_scalar_effects(x,y)
    return [ScalarEffect(a,y-a*x) for a in (1,0,-1)]
end

function scalar_images(rows,input,capacity)
    isempty(rows) && return NamedTuple[]
    source = first(rows)
    candidates = inverse_scalar_effects(source.before,source.after)
    # Saturated readings constrain the intercept by an inequality. The finite
    # input/output domain bounds every observationally distinct clipped shift.
    for coefficient in (-1,1)
        lo,hi = -capacity,2capacity
        for row in rows
            offset = row.after-coefficient*row.before
            row.after > 0 && (lo=max(lo,offset))
            row.after < capacity && (hi=min(hi,offset))
        end
        append!(candidates,(ScalarEffect(coefficient,b) for b in lo:hi))
    end
    return [(;expression=e,value=clamp(scalar_value(e,input),0,capacity))
        for e in unique(candidates) if all(r->clamp(scalar_value(e,r.before),0,capacity)==r.after,rows)]
end

"""Natural-number coding of typed integer expressions, enumerated by finite bit length.
Tags encode the input, signed constants, unary absolute value/negation and binary
+, -, *, min and max. Both children have a smaller code than their parent.
"""
struct ScalarProgram
    code::BigInt
end

Base.:(==)(a::ScalarProgram,b::ScalarProgram) = a.code == b.code
Base.hash(p::ScalarProgram,h::UInt) = hash(p.code,h)

function scalar_value(program::ScalarProgram,x)
    function run(code)
        iszero(code) && return big(x)
        n = code-1
        payload,tag = divrem(n,8)
        tag == 0 && return iseven(payload) ? payload÷2 : -(payload÷2+1)
        tag == 1 && return -run(payload)
        tag == 2 && return abs(run(payload))
        diagonal = (isqrt(8payload+1)-1)÷2
        second = payload - (diagonal*(diagonal+1))÷2
        a,b = run(diagonal-second),run(second)
        tag == 3 && return a+b
        tag == 4 && return a-b
        tag == 5 && return a*b
        return tag == 6 ? min(a,b) : max(a,b)
    end
    return run(program.code)
end

mutable struct ScalarFrontier
    next_code::BigInt
    observations::Dict{String,Tuple{Int,Int}}
    compatible::Set{BigInt}
    excluded::Dict{BigInt,String}
end
ScalarFrontier() = ScalarFrontier(0,Dict(),Set(),Dict())

function observe_scalar!(frontier,event,x,y)
    old = get(frontier.observations,event,nothing)
    old == (x,y) && return
    frontier.observations[event] = (x,y)
    for code in copy(frontier.compatible)
        if scalar_value(ScalarProgram(code),x) != y
            delete!(frontier.compatible,code)
            frontier.excluded[code] = event
        end
    end
    if !isnothing(old)
        for (code,witness) in collect(frontier.excluded)
            witness == event && check_scalar!(frontier,code)
        end
    end
end

function check_scalar!(frontier,code)
    for (event,(x,y)) in frontier.observations
        if scalar_value(ScalarProgram(code),x) != y
            frontier.excluded[code] = event
            delete!(frontier.compatible,code)
            return false
        end
    end
    delete!(frontier.excluded,code)
    push!(frontier.compatible,code)
    return true
end

function advance_scalar!(frontier,work)
    work >= 0 || throw(ArgumentError("Invalid synthesis budget"))
    accepted = ScalarProgram[]
    for _ in 1:work
        code = frontier.next_code
        frontier.next_code += 1
        check_scalar!(frontier,code) && push!(accepted,ScalarProgram(code))
    end
    return accepted
end

function scalar_checkpoint(f)
    return (;next_code=string(f.next_code),observations=copy(f.observations),
        compatible=string.(sort!(collect(f.compatible))),excluded=Dict(string(k)=>v for (k,v) in f.excluded))
end

function restore_scalar(checkpoint)
    f = ScalarFrontier()
    for (event,xy) in checkpoint["observations"]
        observe_scalar!(f,event,Int(xy[1]),Int(xy[2]))
    end
    f.next_code = parse(BigInt,checkpoint["next_code"])
    union!(f.compatible,parse.(BigInt,checkpoint["compatible"]))
    for (code,event) in checkpoint["excluded"]
        f.excluded[parse(BigInt,code)] = event
    end
    f.next_code == length(f.compatible)+length(f.excluded) && isdisjoint(f.compatible,keys(f.excluded)) &&
        all(k->0<=k<f.next_code,Iterators.flatten((f.compatible,keys(f.excluded)))) ||
        error("Incomplete scalar search checkpoint")
    for (code,witness) in f.excluded
        x,y = f.observations[witness]
        scalar_value(ScalarProgram(code),x) != y || error("Invalid exclusion witness")
    end
    all(code->all(xy->scalar_value(ScalarProgram(code),first(xy))==last(xy),values(f.observations)),
        f.compatible) || error("Invalid retained scalar program")
    return f
end

const METER_METHOD = "rectangular-strip-v1"
const METER_UNIT = "complete-cross-section"

struct MeterFace
    box::Window
    fill::UInt8
    rim::UInt8
    source::String
end

struct MeterBinding
    face::MeterFace
    blank::UInt8
    from_end::Bool
    calibrated_at::String
end

mutable struct MeterContext
    faces::Dict{NTuple{4,Int},MeterFace}
    bindings::Dict{NTuple{4,Int},MeterBinding}
    scene::Union{Nothing,Tuple{String,Int}}
end

MeterContext() = MeterContext(Dict(),Dict(),nothing)
meter_window(b::Window) = (b.x,b.y,b.width,b.height)
meter_length(b::Window) = max(b.width,b.height)
meter_thickness(b::Window) = min(b.width,b.height)
meter_axis(b::Window) = b.width > b.height ? 1 : 2
meter_point(b,u,v) = meter_axis(b) == 1 ? (b.x+u,b.y+v) : (b.x+v,b.y+u)
meter_identity(binding) = semantic_hash([METER_METHOD,METER_UNIT,meter_window(binding.face.box),
    binding.face.source,binding.face.fill,binding.face.rim,binding.blank,binding.from_end])
meter_contract() = Dict("method"=>METER_METHOD,"unit"=>METER_UNIT)

function meter_context!(context,observation)
    scene = (observation.guid,observation.levels_completed)
    if context.scene != scene || observation.action["id"] == 0
        empty!(context.faces)
        empty!(context.bindings)
        context.scene = scene
    end
    return context
end

function meter_rim(frame,b)
    left,right = b.x,b.x+b.width+1
    top,bottom = b.y,b.y+b.height+1
    checkbounds(Bool,frame,top,left) && checkbounds(Bool,frame,bottom,right) || return nothing
    ink = frame[top,left]
    all(x->frame[top,x] == frame[bottom,x] == ink,left:right) &&
        all(y->frame[y,left] == frame[y,right] == ink,top:bottom) || return nothing
    return ink
end

function bind_meter_faces!(context,frame,groups,event)
    for shape in groups
        x,y = anchor(shape)
        b = Window(x,y,maximum(first,shape)-x+1,maximum(cell->cell[2],shape)-y+1)
        length(shape) == b.width*b.height && meter_length(b) >= 4meter_thickness(b) || continue
        rim = meter_rim(frame,b)
        fill = first(shape)[3]
        (isnothing(rim) || rim == fill) && continue
        get!(context.faces,meter_window(b),MeterFace(b,fill,rim,event))
    end
end

function meter_strips(frame,face)
    b = face.box
    meter_rim(frame,b) == face.rim || return nothing
    strips = UInt8[]
    for u in 0:meter_length(b)-1
        x,y = meter_point(b,u,0)
        ink = frame[y+1,x+1]
        all(0:meter_thickness(b)-1) do v
            s,t = meter_point(b,u,v)
            frame[t+1,s+1] == ink
        end || return nothing
        push!(strips,ink)
    end
    return strips
end

function meter_value(strips, binding)
    isnothing(strips) && return nothing
    ordered = binding.from_end ? Iterators.reverse(strips) : strips
    n = 0
    empty_started = false
    for ink in ordered
        if ink == binding.blank
            empty_started = true
        elseif ink == binding.face.fill && !empty_started
            n += 1
        else
            return nothing
        end
    end
    return n
end

read_meter(frame,binding) = meter_value(meter_strips(frame,binding.face),binding)

function meter_layout(binding)
    box = binding.face.box
    return (meter_axis(box),meter_thickness(box),meter_length(box),binding.from_end)
end

meter_pattern(binding) = (meter_window(binding.face.box),binding.face.fill,binding.face.rim,
    binding.blank,binding.from_end)

function match_meter(source,meters)
    id = meter_identity(source)
    exact = findfirst(binding->meter_identity(binding) == id,meters)
    isnothing(exact) || return meters[exact]
    exact = findfirst(binding->meter_pattern(binding) == meter_pattern(source),meters)
    isnothing(exact) || return meters[exact]
    candidates = [binding for binding in meters if meter_layout(binding) == meter_layout(source)]
    return length(candidates) == 1 ? only(candidates) : nothing
end

function calibrate_meter(face,strips,event)
    any(isnothing,strips) && return nothing
    blanks = unique(ink for row in strips for ink in row if ink != face.fill)
    length(blanks) == 1 && only(blanks) != face.rim || return nothing
    candidates = [MeterBinding(face,only(blanks),side,event) for side in (false,true)]
    filter!(binding->all(row->!isnothing(meter_value(row,binding)),strips),candidates)
    return length(candidates) == 1 ? only(candidates) : nothing
end

function meter_ink(binding,n,u)
    index = binding.from_end ? meter_length(binding.face.box)-1-u : u
    return index < n ? binding.face.fill : binding.blank
end

function meter_support(binding,n)
    b = binding.face.box
    return sort!(ColorCell[(meter_point(b,u,v)...,binding.face.fill)
        for u in 0:meter_length(b)-1 for v in 0:meter_thickness(b)-1
        if meter_ink(binding,n,u) == binding.face.fill])
end

function meter_pixels(binding,from,to)
    b = binding.face.box
    return sort!(Pixel[meter_point(b,u,v)
        for u in 0:meter_length(b)-1 for v in 0:meter_thickness(b)-1
        if meter_ink(binding,from,u) != meter_ink(binding,to,u)])
end

function render_meter!(frame,binding,n)
    b = binding.face.box
    0 <= n <= meter_length(b) && !isnothing(read_meter(frame,binding)) || return false
    for u in 0:meter_length(b)-1, v in 0:meter_thickness(b)-1
        x,y = meter_point(b,u,v)
        frame[y+1,x+1] = meter_ink(binding,n,u)
    end
    return true
end

function meter_readings!(context,before,frames,groups,before_ref,event)
    live = [binding for (_,binding) in sort!(collect(context.bindings);by=first)
        if !isnothing(read_meter(before,binding))]
    bind_meter_faces!(context,before,groups,before_ref)
    readings = NamedTuple[]
    unresolved = String[]
    for (key,face) in sort!(collect(context.faces);by=first)
        strips = [meter_strips(frame,face) for frame in (before,frames...)]
        binding = get(context.bindings,key,nothing)
        if isnothing(binding)
            binding = calibrate_meter(face,strips,event)
            isnothing(binding) && continue
            context.bindings[key] = binding
        end
        values = [meter_value(row,binding) for row in strips]
        if any(isnothing,values)
            push!(unresolved,meter_identity(binding))
            continue
        end
        push!(readings,(binding=binding,values=Int[values...]))
    end
    return (;readings,unresolved,live)
end

"""Freeze the alternative successor values of one named public measurement.
The experiment shares the same qualified reading and arithmetic expressions
as the joint-effect decoder and the resource program.
"""
function measurement_trials(rule,fragments)
    trials = NamedTuple[]
    for part in fragments
        !isnothing(part) && part.family==:measurement && hasproperty(part,:images) || continue
        alternatives = [(definition=semantic_hash([part.instance,x.expression.coefficient,x.expression.offset]),
            value=x.value) for x in part.images]
        isempty(alternatives) && continue
        id = semantic_hash([rule.id,part.instance,part.basis,alternatives])
        push!(trials,(;id,instance=part.instance,input=part.basis,alternatives,
            reads=unique([rule.training_event;part.reads])))
    end
    return trials
end

function measurement_separation(trials)
    scopes = Dict{Tuple{String,Int},Dict{String,Int}}()
    for trial in trials
        group = get!(Dict{String,Int},scopes,(trial.instance,trial.input))
        for option in trial.alternatives
            group[option.definition] = option.value
        end
    end
    return maximum((length(g)-maximum(v->count(==(v),values(g)),unique(values(g)))
        for g in values(scopes));init=0)
end
