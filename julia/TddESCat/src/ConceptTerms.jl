abstract type ConceptTerm end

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
        "confirmed_before_role" => primitive(("Atom",), "RoleBefore"),
        "confirmed_output_role" => primitive(("Atom",), "RoleAfter"),
        "relative_color_read" => primitive(("RoleBefore", "Delta"), "SupportRead"),
        "support_color_transfer" => primitive(("RoleBefore", "RoleAfter", "SupportRead"), "Relation"),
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
