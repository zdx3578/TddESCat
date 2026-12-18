abstract type ConceptTerm end

"""A versioned reading signature. Bindings, observed values and permitted uses
belong to a particular invocation, never to the reusable signature.
"""
struct DimensionDefinition
    name::Symbol
    role::Symbol
    unit::String
    version::Int
    comparison::Symbol
    program::Union{Nothing,String}
    clock::Symbol
    frame::Symbol
    phase::Symbol
    uses::Tuple{Vararg{Symbol}}
    function DimensionDefinition(name,role,unit;version=1,comparison=:none,program=nothing,
            clock=:command,frame=:subject,phase=:before,uses=(:recall,))
        positive_integer(version) && !isempty(unit) && all(x->x isa Symbol && !isempty(String(x)),
            (name,role,comparison,clock,frame,phase)) || throw(ArgumentError("Invalid dimension signature"))
        phase in (:before,:after,:indexed,:final,:recovery) || throw(ArgumentError("Invalid visibility phase"))
        allowed=Tuple(sort!(unique(Symbol[u for u in uses])))
        !isempty(allowed) && all(x->x in (:recall,:experiment,:predict,:verify,:filter,:plan),allowed) ||
            throw(ArgumentError("Reading a dimension cannot authorize an action"))
        code=isnothing(program) ? nothing : canonical_bytes(program)
        new(name,role,unit,version,comparison,code,clock,frame,phase,allowed)
    end
end

function dimension_material(d::DimensionDefinition)
    signature=(name=String(d.name),role=String(d.role),unit=d.unit,
        version=d.version,comparison=String(d.comparison))
    # Retain the canonical V21 signature for primitive, default-context readers.
    isnothing(d.program) && d.clock==:command && d.frame==:subject && d.phase==:before &&
        d.uses==(:recall,) && return signature
    program=isnothing(d.program) ? nothing : parse_json(d.program)
    return (;signature...,program,clock=String(d.clock),frame=String(d.frame),
        phase=String(d.phase),uses=String.(collect(d.uses)))
end

function restore_dimension(d)
    extras=("program","clock","frame","phase","uses")
    full=any(k->haskey(d,k),extras)
    full && !all(k->haskey(d,k),extras) && throw(ArgumentError("Partial dimension contract"))
    definition=DimensionDefinition(Symbol(d["name"]),Symbol(d["role"]),d["unit"];
        version=d["version"],comparison=Symbol(d["comparison"]),program=get(d,"program",nothing),
        clock=Symbol(get(d,"clock","command")),frame=Symbol(get(d,"frame","subject")),
        phase=Symbol(get(d,"phase","before")),uses=Symbol.(get(d,"uses",["recall"])))
    canonical_bytes(dimension_material(definition))==canonical_bytes(d) ||
        throw(ArgumentError("Noncanonical dimension contract"))
    return definition
end

struct Literal <: ConceptTerm
    sort::String
    value::Union{Int,String}
    function Literal(sort, value)
        value isa String || (strict_integer(value) && typemin(Int) <= value <= typemax(Int)) ||
            throw(ArgumentError("Literal must contain an integer or string"))
        new(sort, value)
    end
end
struct Slot <: ConceptTerm
    index::Int
    function Slot(index)
        strict_integer(index) && 0 <= index <= typemax(Int) || throw(ArgumentError("Invalid free slot"))
        new(index)
    end
end
struct Parameter <: ConceptTerm
    index::Int
    function Parameter(index)
        strict_integer(index) && 0 <= index <= typemax(Int) || throw(ArgumentError("Invalid parameter"))
        new(index)
    end
end
struct Call <: ConceptTerm
    name::String
    children::Vector{ConceptTerm}
end
Call(name, children::ConceptTerm...) = Call(name, ConceptTerm[children...])

struct Primitive
    inputs::Vector{String}
    output::String
    reads::Vector{Int}
end

function primitive(inputs, output)
    return Primitive(collect(String, inputs), output, collect(1:length(inputs)))
end

function evidence_signature()
    return Dict(
        "vec" => primitive(("Integer", "Integer"), "Delta"),
        "coord" => primitive(("Integer", "Integer"), "Coord"),
        "link" => primitive(("RoleBefore", "RoleAfter", "Delta"), "Relation"),
        "pigment" => primitive(("RoleBefore", "RoleAfter", "Color", "Color"), "Relation"),
        "count_shift" => primitive(("RoleBefore", "RoleAfter", "Integer"), "Relation"),
        "display_shift" => primitive(("MeasureBefore", "MeasureAfter", "Integer"), "Relation"),
        "selection" => primitive(("RoleBefore", "RoleAfter", "Coord"), "Relation"),
        "marked" => primitive(("Relation",), "Relation"),
        "pair" => primitive(("Relation", "Relation"), "Relation"),
    )
end

function infer_term(term::ConceptTerm, registry; slots=String[], params=String[], mode=:program)
    if term isa Literal
        term.sort in ("Integer", "Color", "Atom") || throw(ArgumentError("Unknown literal sort"))
        valid = term.sort == "Integer" ? term.value isa Int :
            term.sort == "Color" ? term.value isa Int && 0 <= term.value <= 15 :
            term.value isa String && valid_id(term.value)
        valid || throw(ArgumentError("Literal does not have its declared sort"))
        return (sort=term.sort, reads=Tuple{Symbol,Int}[])
    elseif term isa Slot || term isa Parameter
        kind = term isa Slot ? :slot : :param
        context = term isa Slot ? slots : params
        (kind == :slot ? mode == :program : mode == :definition) &&
            0 <= term.index < length(context) || throw(ArgumentError("Undeclared term reference"))
        return (sort=context[term.index + 1], reads=[(kind, term.index)])
    end
    op = get(registry, term.name, nothing)
    isnothing(op) && throw(ArgumentError("Unknown operator"))
    args = [infer_term(child, registry; slots, params, mode) for child in term.children]
    [arg.sort for arg in args] == op.inputs || throw(ArgumentError("Operator input sort mismatch"))
    reads = Tuple{Symbol,Int}[reference for index in op.reads for reference in args[index].reads]
    return (sort=op.output, reads=unique(reads))
end

function historical_program(correspondence::SupportCorrespondence)
    dx, dy = correspondence.delta
    return Call("link", Slot(0), Slot(1), Call("vec", Literal("Integer", dx), Literal("Integer", dy)))
end

function render_term(term::ConceptTerm)
    if term isa Slot
        return "\$" * string(term.index)
    elseif term isa Parameter
        return "?#" * string(term.index)
    elseif term isa Literal
        return term.sort == "Integer" ? "i" * string(term.value) :
            term.sort == "Color" ? "color" * string(term.value) : string(term.value)
    end
    return isempty(term.children) ? term.name :
        "(" * join([term.name; render_term.(term.children)], " ") * ")"
end

"""Least general typed pattern with two reconstructible source substitutions.

Each pair of source subterms denotes one parameter, including repeated public
variables. Sorts distinguish observation phases. The parameters are found in
preorder, independently of the source slot numbers.
"""
function anti_unify(left::ConceptTerm,right::ConceptTerm,registry;left_slots=String[],right_slots=String[])
    pairs = Dict{Tuple{String,String,String},Int}()
    sorts = String[]
    left_args,right_args = ConceptTerm[],ConceptTerm[]
    function generalize(a,b)
        l = infer_term(a,registry;slots=left_slots)
        r = infer_term(b,registry;slots=right_slots)
        l.sort == r.sort || return nothing
        if a isa Call && b isa Call && a.name == b.name
            children = ConceptTerm[]
            for (u,v) in zip(a.children,b.children)
                term = generalize(u,v)
                isnothing(term) && return nothing
                push!(children,term)
            end
            return Call(a.name,children)
        end
        if a isa Literal && b isa Literal && a.sort == b.sort && a.value == b.value
            return a
        end
        key = (l.sort,render_term(a),render_term(b))
        index = get!(pairs,key) do
            push!(sorts,l.sort)
            push!(left_args,a)
            push!(right_args,b)
            length(sorts)-1
        end
        return Parameter(index)
    end
    pattern = generalize(left,right)
    isnothing(pattern) && return nothing
    result = infer_term(pattern,registry;params=sorts,mode=:definition)
    return (;pattern,sorts,left_args,right_args,result_sort=result.sort)
end

function instantiate_term(pattern::ConceptTerm,args)
    pattern isa Parameter && return args[pattern.index+1]
    pattern isa Call && return Call(pattern.name,ConceptTerm[instantiate_term(child,args) for child in pattern.children])
    return pattern
end

# Construction methods are typed syntax over the ordinary scalar wire. A bound
# operator reference expands to a standard Call before any query is executed.
function construction_method_calls(term)
    term["kind"]=="ApplyMethod" && return String[term["method"]]
    term["kind"]=="Call" || return String[]
    return unique(String[id for arg in term["args"] for id in construction_method_calls(arg)])
end

function expand_construction_calls(term,methods,registry,header,bindings=String[])
    resolve(ref) = ref isa String ? ref : bindings[ref]
    kind=term["kind"]
    if kind=="Call"
        return wire_call(resolve(term["operator"]),
            [expand_construction_calls(arg,methods,registry,header,bindings) for arg in term["args"]])
    elseif kind=="ApplyMethod"
        method=methods[term["method"]]
        method["header"]==header || error("Construction method changed its ordered input domain")
        operators=String[resolve(ref) for ref in term["operators"]]
        length(operators)==length(method["parameters"]) || error("Invalid construction method arity")
        for (name,ports) in zip(operators,method["parameters"])
            op=registry[name]
            (op["inputs"]==ports["inputs"] && op["output"]==ports["output"]) ||
                error("Construction method received an operator with different ports")
        end
        return expand_construction_calls(method["body"],methods,registry,header,operators)
    end
    return term
end

"""Lift mismatched call heads while preserving argument positions and repeated bindings."""
function anti_unify_construction_calls(left,right,registry,methods)
    parameters=Dict{String,Any}[]
    lvalues,rvalues=String[],String[]
    pairs=Dict{Tuple{String,String},Int}()
    function generalize_head(a,b)
        a==b && return a
        l,r=registry[a],registry[b]
        (l["inputs"]==r["inputs"] && l["output"]==r["output"]) || return nothing
        return get!(pairs,(a,b)) do
            push!(parameters,Dict("inputs"=>l["inputs"],"output"=>l["output"]))
            push!(lvalues,a)
            push!(rvalues,b)
            length(parameters)
        end
    end
    function generalize(a,b)
        kind=a["kind"]
        kind==b["kind"] || return nothing
        if kind=="ApplyMethod"
            a["method"]==b["method"] && haskey(methods,a["method"]) || return nothing
            length(a["operators"])==length(b["operators"]) || return nothing
            operators=map(generalize_head,a["operators"],b["operators"])
            any(isnothing,operators) && return nothing
            return Dict("kind"=>kind,"method"=>a["method"],"operators"=>operators)
        elseif kind=="Call"
            length(a["args"])==length(b["args"]) || return nothing
            head=generalize_head(a["operator"],b["operator"])
            isnothing(head) && return nothing
            args=map(generalize,a["args"],b["args"])
            any(isnothing,args) && return nothing
            return Dict("kind"=>kind,"operator"=>head,"args"=>args)
        end
        return a==b ? a : nothing
    end
    body=generalize(left,right)
    (isnothing(body) || isempty(parameters)) && return nothing
    return (;body,parameters,lvalues,rvalues)
end

construction_method_call(id,operators) = Dict("kind"=>"ApplyMethod","method"=>id,"operators"=>operators)

"""Recover callable arguments from an existing ordinary expression."""
function match_construction_method(method,wire,methods,options)
    bound=fill!(Vector{Union{Nothing,String}}(undef,length(options)),nothing)
    function match(pattern,instance,arguments)
        resolve(ref)=ref isa String ? ref : arguments[ref]
        kind=pattern["kind"]
        if kind=="ApplyMethod"
            source=methods[pattern["method"]]
            return match(source["body"],instance,map(resolve,pattern["operators"]))
        end
        kind=="Call" || return pattern==instance
        instance["kind"]=="Call" || return false
        length(pattern["args"])==length(instance["args"]) || return false
        head=resolve(pattern["operator"])
        actual=instance["operator"]
        if head isa Int
            actual in options[head] || return false
            isnothing(bound[head]) && (bound[head]=actual)
            bound[head]==actual || return false
        else
            head==actual || return false
        end
        return all(match(a,b,arguments) for (a,b) in zip(pattern["args"],instance["args"]))
    end
    match(method["body"],wire,eachindex(options)) && all(!isnothing,bound) || return nothing
    return String[ref for ref in bound]
end

"""Return one consistent, typed substitution for a new grounded instance."""
function match_term(pattern::ConceptTerm,instance::ConceptTerm,sorts,registry;slots=String[],on_type_mismatch=nothing)
    bindings = Dict{Int,ConceptTerm}()
    path=Int[]
    function visit(p,x)
        if p isa Parameter
            actual=infer_term(x,registry;slots).sort
            expected=sorts[p.index+1]
            if actual!=expected
                isnothing(on_type_mismatch) || on_type_mismatch((;parameter=p.index,expected,actual,input=render_term(x),path=copy(path)))
                return false
            end
            match = get!(bindings,p.index,x)
            return render_term(match) == render_term(x)
        elseif p isa Call
            x isa Call && p.name==x.name && length(p.children)==length(x.children) || return false
            for (i,(u,v)) in enumerate(zip(p.children,x.children))
                push!(path,i)
                matches=visit(u,v)
                pop!(path)
                matches || return false
            end
            return true
        end
        return typeof(p) == typeof(x) && render_term(p) == render_term(x)
    end
    visit(pattern,instance) && length(bindings) == length(sorts) || return nothing
    return ConceptTerm[bindings[i] for i in 0:length(sorts)-1]
end
