"""An integer expression over one public input, with a bounded measurement codomain."""
struct ScalarEffect
    coefficient::Int
    offset::Int
end

scalar_value(e::ScalarEffect,x) = big(e.coefficient)*x + e.offset

"""Natural-number coding of typed integer expressions, enumerated by finite bit length.
Tags encode the input, signed constants, unary absolute value/negation and binary
+, -, *, min and max. Both children have a smaller code than their parent.
"""
struct ScalarProgram
    code::BigInt
    # The ith occurrence of the input reads this named, same-unit operand.
    # Empty names refer to the primary input. Missing bindings stay unknown.
    ports::Tuple{Vararg{String}}
end
ScalarProgram(code::Integer) = ScalarProgram(big(code),())
Base.:(==)(a::ScalarProgram,b::ScalarProgram) = a.code == b.code && a.ports == b.ports
Base.isequal(a::ScalarProgram,b::ScalarProgram) = a == b
Base.hash(p::ScalarProgram,h::UInt) = hash((p.code,p.ports),h)

function scalar_children(payload)
    diagonal = (isqrt(8payload+1)-1)÷2
    second = payload - diagonal*(diagonal+1)÷2
    return diagonal-second,second
end

function scalar_value(program::ScalarProgram,x,slots=())
    port = 0
    function run(code)
        if iszero(code)
            port += 1
            name = port <= length(program.ports) ? program.ports[port] : ""
            value = isempty(name) ? x : get(slots,name,nothing)
            return isnothing(value) ? nothing : big(value)
        end
        payload,tag = divrem(code-1,8)
        tag == 0 && return iseven(payload) ? payload÷2 : -(payload÷2+1)
        if tag <= 2
            v = run(payload)
            return isnothing(v) ? nothing : tag == 1 ? -v : abs(v)
        end
        left,right = scalar_children(payload)
        a,b = run(left),run(right)
        (isnothing(a) || isnothing(b)) && return nothing
        tag == 3 && return a+b
        tag == 4 && return a-b
        tag == 5 && return a*b
        return tag == 6 ? min(a,b) : max(a,b)
    end
    return run(program.code)
end

scalar_constant(n) = 1+8*(n >= 0 ? 2big(n) : -2big(n)-1)
scalar_binary(tag,a,b) = 1+tag+8*((a+b)*(a+b+1)÷2+b)
function inverted_programs(x,y,capacity)
    delta = big(y)-x
    xcode = big(0)
    codes = BigInt[delta==0 ? xcode : scalar_binary(3,xcode,scalar_constant(delta)),
        scalar_constant(y),scalar_binary(4,scalar_constant(big(y)+x),xcode)]
    # Saturation is itself a program in the same grammar. Only a bound
    # carried by the reading definition licenses a clipped expression.
    if !isnothing(capacity) && (y==0 || y==capacity)
        for code in copy(codes)
            push!(codes,scalar_binary(6,scalar_constant(capacity),
                scalar_binary(7,scalar_constant(0),code)))
        end
    end
    return ScalarProgram.(unique(codes))
end

const NumericAtom = Tuple{String,Int}
numeric_state(x) = (;slots=Dict{String,Int}(),features=isnothing(x) ? Dict{String,Int}() : Dict("value"=>x))

const COMPONENT_COUNT_FEATURES = ["component-count/color/$color" for color in 0:15]
const RECTANGLE_COUNT_FEATURES = ["rectangles/color/$color" for color in 0:15]

color_count_feature(name) = name in COMPONENT_COUNT_FEATURES || name in RECTANGLE_COUNT_FEATURES

# Source identity and the output are never available in this dictionary.
function scalar_guard(guard,state)
    uncertain = false
    for (name,expected) in guard
        value = get(state.features,name,nothing)
        isnothing(value) ? (uncertain=true) : value != expected && return disproven
    end
    return uncertain ? unknown_truth : proven
end

mutable struct ScalarFrontier
    next_code::BigInt
    observations::Dict{String,Tuple{Int,Int}}
    compatible::Set{BigInt}
    excluded::Dict{BigInt,String}
    rows::Dict{String,NamedTuple}
    order::Vector{String}
    terms::Vector{ScalarProgram}
    literals::Vector{NumericAtom}
    slots::Vector{String}
    claims::Dict{Tuple,NamedTuple}
    work::Vector{Tuple}
    cursor::BigInt
    grammar_cursor::BigInt
    grammar_revision::Int
    role_language::Dict{String,NamedTuple}
end
ScalarFrontier(next,observations,compatible,excluded) = ScalarFrontier(next,observations,compatible,excluded,
    Dict(),String[],ScalarProgram[],NumericAtom[],String[],Dict(),Tuple[],0,0,1,Dict())
ScalarFrontier() = ScalarFrontier(0,Dict(),Set(),Dict())

function numeric_verdict(term,guard,row)
    g = scalar_guard(guard,row.state)
    g == disproven && return :outside
    (g == unknown_truth || isnothing(row.before) || isnothing(row.after)) && return :unresolved
    v = scalar_value(term,row.before,row.state.slots)
    return isnothing(v) ? :unresolved : v==row.after ? :positive : :counterexample
end

function assess_numeric_row!(claim,term,guard,event,row)
    answer = numeric_verdict(term,guard,row)
    claim.answers[event] = answer
end

function writable_claim!(frontier,key,source)
    claim = frontier.claims[key]
    if !isnothing(source) && get(source.claims,key,nothing) === claim
        claim = (answers=copy(claim.answers),)
        frontier.claims[key] = claim
    end
    return claim
end

function schedule_numeric!(frontier,term,guard;immediate=false,source=nothing)
    key = (term,guard)
    if !haskey(frontier.claims,key)
        frontier.claims[key] = (answers=Dict{String,Symbol}(),)
        push!(frontier.work,key)
    end
    claim = frontier.claims[key]
    if immediate
        if length(claim.answers)<length(frontier.order)
            claim = writable_claim!(frontier,key,source)
            for event in frontier.order
                haskey(claim.answers,event) || assess_numeric_row!(claim,term,guard,event,frontier.rows[event])
            end
        end
    end
    return key
end

function remember_term!(f,term;immediate=false)
    term in f.terms || push!(f.terms,term)
    return schedule_numeric!(f,term,();immediate)
end

# An unconditional counterexample may define a narrower scope of the same
# expression. Each positive row can seed its own sufficient condition.
function seed_numeric_guards!(f,term;source=nothing)
    claim = f.claims[(term,())]
    any(==(:counterexample),values(claim.answers)) || return
    positives = [f.rows[e] for (e,v) in claim.answers if v==:positive]
    negatives = [f.rows[e] for (e,v) in claim.answers if v==:counterexample]
    for row in positives
        for literal in sort!(collect(row.state.features);by=first)
            atom = (first(literal),last(literal))
            atom in f.literals || continue
            all(r->get(r.state.features,atom[1],nothing) !== nothing &&
                r.state.features[atom[1]] != atom[2],negatives) || continue
            schedule_numeric!(f,term,(atom,);immediate=true,source)
        end
    end
end

"""Append one real, domain-aligned measurement. Missing readings remain explicit."""
function observe_numeric!(f,event,x,y,state;capacity=nothing,reads=String[event],phase=:final)
    row = (;before=x,after=y,state,capacity,phase,reads=unique!(collect(String,reads)))
    old = get(f.rows,event,nothing)
    isequal(old,row) && return false
    isnothing(old) && push!(f.order,event)
    f.rows[event] = row
    old_sizes = (length(f.slots),length(f.literals))
    new_role_slots=String[]
    for (name,value) in sort!(collect(state.slots);by=first)
        name in f.slots && continue
        color_count_feature(name) && iszero(value) && continue
        push!(f.slots,name)
        haskey(f.role_language,name) && push!(new_role_slots,name)
    end
    for (k,v) in sort!(collect(state.features);by=first)
        if color_count_feature(k) && !any(literal->first(literal)==k,f.literals)
            iszero(v) && continue
            if any(r->get(r.state.features,k,nothing)==0,values(f.rows))
                push!(f.literals,(k,0))
            end
        end
        (k,v) in f.literals || push!(f.literals,(k,v))
    end
    if old_sizes != (length(f.slots),length(f.literals))
        f.grammar_revision += 1
    end
    for ((term,guard),claim) in f.claims
        assess_numeric_row!(claim,term,guard,event,row)
    end
    if !isnothing(x) && !isnothing(y)
        for term in inverted_programs(x,y,capacity)
            remember_term!(f,term;immediate=true)
        end
    end
    for name in new_role_slots
        # A new public role is immediately a lawful same-unit operand. These
        # are regular terms and retain their own scoped counterexamples.
        remember_term!(f,ScalarProgram(0,(name,));immediate=true)
        for op in (3,4)
            remember_term!(f,ScalarProgram(scalar_binary(op,big(0),big(0)),("",name));immediate=true)
        end
    end
    for term in f.terms
        seed_numeric_guards!(f,term)
    end
    return true
end

function input_occurrences(code)
    iszero(code) && return 1
    payload,tag = divrem(code-1,8)
    tag == 0 && return 0
    tag <= 2 && return input_occurrences(payload)
    a,b = scalar_children(payload)
    return input_occurrences(a)+input_occurrences(b)
end

# Use a prefix-free finite list of operands. The radix is independent of the
# current vocabulary, so appending a new reading can never rename an old term.
function numeric_ports(index,count,slots)
    ports = String[]
    for i in 1:count
        iszero(index) && break
        rest,position = scalar_children(index-1)
        position > length(slots) && return nothing
        push!(ports,iszero(position) ? "" : slots[Int(position)])
        index = rest
    end
    iszero(index) || return nothing
    while !isempty(ports) && isempty(last(ports))
        pop!(ports)
    end
    return Tuple(ports)
end

function advance_numeric!(f,work;source=nothing)
    work >= 0 || throw(ArgumentError("Invalid numeric construction work"))
    for _ in 1:work
        # Enumerate terms, guard conjunctions and original row checks in
        # parallel lanes. The diagonal revisits every finite tuple indefinitely,
        # including slots and literals first discovered after a previous visit.
        f.cursor += 1
        _,unit = scalar_children(f.cursor-1)
        syntax,bindings = scalar_children(unit)
        ports = numeric_ports(bindings,input_occurrences(syntax),f.slots)
        isnothing(ports) || remember_term!(f,ScalarProgram(syntax,ports))
        # A separate monotonically increasing lane reaches every unbound term.
        remember_term!(f,ScalarProgram(f.grammar_cursor))
        f.grammar_cursor += 1
        term_index,mask = scalar_children(unit)
        if term_index < length(f.terms) && ndigits(mask,base=2) <= length(f.literals)
            guard = Tuple(f.literals[i] for i in 1:ndigits(mask,base=2) if isodd(mask>>(i-1)))
            schedule_numeric!(f,f.terms[Int(term_index)+1],guard)
        end
        isempty(f.work) && continue
        key = popfirst!(f.work)
        claim = f.claims[key]
        position = findfirst(e->!haskey(claim.answers,e),f.order)
        isnothing(position) && continue
        event = f.order[position]
        claim = writable_claim!(f,key,source)
        assess_numeric_row!(claim,key...,event,f.rows[event])
        length(claim.answers) < length(f.order) && push!(f.work,key)
        length(claim.answers)==length(f.order) && isempty(key[2]) && seed_numeric_guards!(f,key[1];source)
    end
    return f
end

function advanced_numeric_frontier(source,work)
    # Confirmed rows and language entries are read-only while continuing search.
    # Only the answer maps written by this work slice need their own copy.
    f = ScalarFrontier(source.next_code,copy(source.observations),copy(source.compatible),copy(source.excluded),
        copy(source.rows),copy(source.order),copy(source.terms),copy(source.literals),copy(source.slots),
        copy(source.claims),copy(source.work),source.cursor,source.grammar_cursor,source.grammar_revision,
        copy(source.role_language))
    return advance_numeric!(f,work;source)
end

function numeric_claims(f)
    return ((key,c) for (key,c) in f.claims if length(c.answers)==length(f.order) &&
        any(==(:positive),values(c.answers)) && !any(==(:counterexample),values(c.answers)))
end

function numeric_meaning(f)
    return sort!([(code=string(term.code),ports=term.ports,guard) for ((term,guard),_) in numeric_claims(f)];
        by=x->(length(x.code),x.code,x.ports,x.guard))
end

function sort_numeric_images(images)
    length(images) <= 1 && return images
    order = Tuple{Int,Int,String,String}[(length(e.guard),length(e.code),e.code,repr(e))
        for e in (image.expression for image in images)]
    return images[sortperm(order)]
end

function numeric_successors(f,state,input;lower=0,upper=nothing)
    # A guard changes applicability and its reads. The program itself gets
    # exactly the same input and slots for every guard in this binding.
    evaluated = Dict{ScalarProgram,Union{Nothing,BigInt}}()
    function successor(term,guard,claim,applicable)
        value = get!(evaluated,term) do
            scalar_value(term,input,state.slots)
        end
        legal = !isnothing(value) && (isnothing(lower) || value>=lower) && (isnothing(upper) || value<=upper)
        result = legal ? (typemin(Int)<=value<=typemax(Int) ? Int(value) : value) : nothing
        return (;term,guard,claim,applicable,value=result)
    end
    bindings = ((term,guard,claim,scalar_guard(guard,state)) for ((term,guard),claim) in numeric_claims(f))
    return (successor(term,guard,claim,applicable)
        for (term,guard,claim,applicable) in bindings if applicable != disproven)
end

function numeric_images(f,state,input;lower=0,upper=nothing)
    images = NamedTuple[]
    for (;term,guard,claim,applicable,value) in numeric_successors(f,state,input;lower,upper)
        syntax = (;code=string(term.code),ports=term.ports,guard)
        refs = unique!(String[r for e in f.order if claim.answers[e] in (:positive,:outside) for r in f.rows[e].reads])
        definitions=String[]
        for name in (term.ports...,first.(guard)...)
            role=get(f.role_language,name,nothing)
            isnothing(role) && continue
            union!(refs,role.reads)
            role.parent in definitions || push!(definitions,role.parent)
        end
        push!(images,(;expression=syntax,value,applicable,reads=refs,definitions))
    end
    return sort_numeric_images(images)
end

function scalar_images(rows,input,capacity)
    f = ScalarFrontier()
    for r in rows
        observe_numeric!(f,r.event,r.before,r.after,numeric_state(r.before);capacity)
    end
    return numeric_images(f,numeric_state(input),input;upper=capacity)
end

# The scalar-only API exposes the unconditional slice of the shared frontier.
# A mismatch here leaves every conditioned interpretation independently live.
function check_scalar!(f,code)
    term=ScalarProgram(code)
    key=remember_term!(f,term;immediate=true)
    answers=f.claims[key].answers
    counter=findfirst(e->get(answers,e,:unresolved)==:counterexample,f.order)
    if isnothing(counter)
        push!(f.compatible,code)
        delete!(f.excluded,code)
        return true
    end
    f.excluded[code]=f.order[counter]
    delete!(f.compatible,code)
    return false
end

function observe_scalar!(f,event,x,y)
    f.observations[event]=(x,y)
    observe_numeric!(f,event,x,y,numeric_state(x)) || return
    for code in 0:f.next_code-1
        check_scalar!(f,code)
    end
    return nothing
end

function advance_scalar!(f,work)
    advance_numeric!(f,work)
    terms=ScalarProgram[]
    for _ in 1:work
        code=f.next_code
        f.next_code+=1
        check_scalar!(f,code) && push!(terms,ScalarProgram(code))
    end
    return terms
end

function scalar_checkpoint(f)
    scoped = isempty(f.rows) && iszero(f.cursor) ? nothing : pack_cognition((;schema=1,
        f.rows,f.order,f.terms,f.literals,f.slots,f.claims,f.work,f.cursor,f.grammar_cursor,f.grammar_revision,f.role_language))
    return (;scoped,scoped_digest=isnothing(scoped) ? nothing : semantic_hash(scoped),next_code=string(f.next_code),observations=copy(f.observations),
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
    saved=get(checkpoint,"scoped",nothing)
    if !isnothing(saved)
        semantic_hash(saved)==checkpoint["scoped_digest"] || error("Numeric frontier digest differs")
        restored=unpack_cognition(saved)
        restored.schema==1 && Set(restored.order)==Set(keys(restored.rows)) && allunique(restored.order) ||
            error("Invalid numeric evidence ordering")
        for name in (:rows,:order,:terms,:literals,:slots,:claims,:work,:cursor,:grammar_cursor,:grammar_revision)
            setproperty!(f,name,getproperty(restored,name))
        end
        hasproperty(restored,:role_language) && (f.role_language=restored.role_language)
        for ((term,guard),c) in f.claims
            term in f.terms && all(a->a in f.literals,guard) || error("Unknown numeric definition")
            all(numeric_verdict(term,guard,f.rows[e])==v for (e,v) in c.answers) ||
                error("Numeric witness differs from source")
        end
    end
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

# A finite interpretation of currently readable operands. Geometry is relative
# to the named port. Discrete membership is kept as separate components.
function bound_numeric_state(n,family,frame,groups,members,action;meters=(),history=nothing,language=nothing)
    state = numeric_state(n)
    features,slots = state.features,state.slots
    features["command"] = action["id"]
    if !isnothing(history) && !isempty(history)
        features["previous-public-action"] = last(history)
    end
    counts = zeros(Int,16)
    for shape in groups
        counts[Int(first(shape)[3])+1] += 1
    end
    for (k,count) in zip(COMPONENT_COUNT_FEATURES,counts)
        features[k] = count
        family==:count && (slots[k]=count)
    end
    for m in meters
        v = read_meter(frame,m)
        isnothing(v) && continue
        name = "display/$(meter_identity(m))"
        features[name] = v
        family==:measurement && (slots[name]=v)
    end
    if !isnothing(language) && !isempty(language)
        observed=group_by_shape(groups)
        for (name,role) in language
            count=length(get(observed,role.template,()))
            features[name]=count
            family==:count && (slots[name]=count)
        end
    end
    features["role-members"] = length(members)
    if action["id"]==6 && haskey(action,"x") && haskey(action,"y")
        point = (action["x"],action["y"])
        features["selected-member"] = Int(any(s->any(c->(c[1],c[2])==point,s),members))
    end
    return state
end

function numeric_obligations(f)
    outcomes=Dict{String,Dict{Int,Vector{String}}}()
    missing=String[]
    for event in f.order
        row=f.rows[event]
        if isnothing(row.before) || isnothing(row.after)
            push!(missing,event)
            continue
        end
        key=semantic_hash([row.before,row.state])
        push!(get!(Vector{String},get!(Dict{Int,Vector{String}},outcomes,key),row.after),event)
    end
    indistinguishable=sort!([sort!(vcat(values(xs)...)) for xs in values(outcomes) if length(xs)>1];by=first)
    return (;indistinguishable,missing)
end

function numeric_consensus(images)
    expected=nothing
    for image in images
        (image.applicable==proven && !isnothing(image.value)) || return nothing
        if isnothing(expected)
            expected=image.value
        elseif image.value!=expected
            return nothing
        end
    end
    return expected
end

"""Freeze the alternative successor values of one named public measurement.
The experiment shares the same qualified reading and arithmetic expressions
as the joint-effect decoder and the resource program.
"""
function measurement_trials(rule,fragments;freeze_read=false)
    trials = NamedTuple[]
    for (slot,part) in pairs(fragments)
        !isnothing(part) && part.family in (:count,:measurement) && hasproperty(part,:images) || continue
        alternatives = [(definition=semantic_hash([part.instance,x.expression]),
            value=x.value,applicable=x.applicable) for x in part.images]
        obligations = get(part,:numeric_obligations,(indistinguishable=[],missing=[]))
        isempty(alternatives) && isempty(obligations.indistinguishable) && isempty(obligations.missing) && continue
        identity = Any[rule.id,part.instance,part.basis,[(a.definition,a.value,string(a.applicable)) for a in alternatives]]
        binding = freeze_read ? numeric_read_contract(rule.effects[slot],part;value_only=true) : nothing
        if !isnothing(binding) && part.family==:count
            push!(identity,(binding.source.visibility,sort!([meter_identity(m) for m in binding.meters])))
        end
        id = semantic_hash(identity)
        trial=(;id,instance=part.instance,input=part.basis,alternatives,obligations,
            reads=unique([rule.training_event;part.reads]))
        push!(trials,isnothing(binding) ? trial : merge(trial,(;binding)))
    end
    return trials
end

function measurement_separation(trials)
    scopes = Dict{Tuple{String,Int},Dict{String,BigInt}}()
    for trial in trials
        group = get!(Dict{String,BigInt},scopes,(trial.instance,trial.input))
        for option in trial.alternatives
            (isnothing(option.value) || get(option,:applicable,proven)!=proven) && continue
            group[option.definition] = option.value
        end
    end
    return maximum((length(g)-maximum(v->count(==(v),values(g)),unique(values(g)))
        for g in values(scopes) if !isempty(g));init=0)
end
