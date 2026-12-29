"""A closed immutable column of a numerical proof. No answer, owner or authorization may enter it."""
struct FrozenProofColumn{T} <: AbstractVector{T}
    cells::Tuple
    function FrozenProofColumn{T}(data) where {T}
        T in (String,Int,NumericAtom,NamedTuple) || error("Invalid immutable proof column type")
        cells=Tuple(data)
        all(x->x isa T && proof_value(x),cells) || error("Invalid immutable proof value")
        return new{T}(cells)
    end
end

"""A question's read-only projection. The const tuple has no mutable descendants.
The box preserves distinct vector identities without hashing whole witness lists."""
mutable struct FrozenReadColumn{T} <: AbstractVector{T}
    const cells::Tuple
    function FrozenReadColumn{T}(rows) where {T}
        T in (String,NamedTuple) || error("Invalid receipt column type")
        cells=Tuple(rows)
        all(v->v isa T && closed_read_value(v),cells) || error("Mutable receipt column value")
        new{T}(cells)
    end
end
Base.size(x::FrozenReadColumn)=(length(x.cells),)
Base.getindex(x::FrozenReadColumn,i::Int)=x.cells[i]
Base.IndexStyle(::Type{<:FrozenReadColumn})=IndexLinear()
closed_read_value(x)=x isa Union{Nothing,Symbol,String,Bool,Int,FrozenReadColumn} ||
    (x isa Union{Tuple,NamedTuple} && all(closed_read_value,x))

function freeze_effect_reader(entry,columns)
    o=entry.origin
    get(o,:kind,nothing)===:effect_adjudication && !hasproperty(o,:control_bases) &&
        hasproperty(o,:choice) && hasproperty(o,:equivalent) && hasproperty(o,:uses) &&
        all(u->get(u,:kind,nothing)===:question,o.uses) || return entry
    # Seal only the closed public vocabulary. An extended operand or a
    # previously unknown watch with a mutable parameter takes the ordinary path.
    function column(values)
        return get!(columns,values) do
            all(v->v isa NamedTuple && closed_read_value(v),values) ? FrozenReadColumn{NamedTuple}(values) : nothing
        end
    end
    function proof(p)
        p isa NamedTuple && hasproperty(p,:operands) || return nothing
        operands=column(p.operands)
        isnothing(operands) && return nothing
        out=merge(p,(;operands))
        return closed_read_value(out) ? out : nothing
    end
    choice=proof(o.choice)
    uses=column(o.uses)
    watches=column(entry.watches)
    equivalent=get!(columns,o.equivalent) do
        alternatives=map(proof,o.equivalent)
        any(isnothing,alternatives) ? nothing : FrozenReadColumn{NamedTuple}(alternatives)
    end
    any(isnothing,(choice,uses,watches,equivalent)) && return entry
    origin=merge(o,(;uses,choice,equivalent))
    return (;origin,reads=FrozenReadColumn{String}(entry.reads),watches,proofs=FrozenReadColumn{String}(entry.proofs))
end

"""Return the only mutable child still requiring traversal, or defer to the ordinary walk."""
function frozen_reader_action(x)
    x isa NamedTuple && keys(x)==(:origin,:reads,:watches,:proofs) &&
        x.reads isa FrozenReadColumn{String} && x.watches isa FrozenReadColumn{NamedTuple} &&
        x.proofs isa FrozenReadColumn{String} || return nothing
    o=x.origin
    o isa NamedTuple && get(o,:kind,nothing)===:effect_adjudication &&
        get(o,:action,nothing) isa Dict{String} && all(v->v isa Int,values(o.action)) &&
        all(k->k===:action || closed_read_value(getproperty(o,k)),keys(o)) || return nothing
    return o.action
end

proof_value(x)=x isa Union{String,Int,NumericAtom,
    NamedTuple{(:source,:columns),Tuple{String,FrozenProofColumn{Int}}},
    NamedTuple{(:column,:source),Tuple{Int,String}}}
Base.size(x::FrozenProofColumn)=(length(x.cells),)
Base.getindex(x::FrozenProofColumn,i::Int)=x.cells[i]
Base.IndexStyle(::Type{<:FrozenProofColumn})=IndexLinear()

const FrozenNumericCover = @NamedTuple{status::String,selected::FrozenProofColumn{Int},
    requirements::FrozenProofColumn{NamedTuple},deletion::FrozenProofColumn{NamedTuple},
    unresolved::FrozenProofColumn{String}}
const FrozenGuardProof = @NamedTuple{path::String,literals::FrozenProofColumn{NumericAtom},cover::FrozenNumericCover}
const FrozenSingleGuard = @NamedTuple{proof::FrozenGuardProof,guard::Tuple{NumericAtom},mask_order::Tuple{NumericAtom}}
const FrozenGuardPartition = @NamedTuple{negatives::FrozenProofColumn{String},alternatives::Vector{NamedTuple}}
const FrozenNumericBody = @NamedTuple{anchor::String,negatives::FrozenProofColumn{String},
    path::String,literals::FrozenProofColumn{NumericAtom},cover::FrozenNumericCover}

# Freeze only after solving the cover. Store the ordered sources, including each
# omission witness. Equal columns then share the ordinary IdDict graph slot.
function freeze_numeric_cover(c)
    requirements=FrozenProofColumn{NamedTuple}((;r.source,columns=FrozenProofColumn{Int}(r.columns))
        for r in c.requirements)
    return (;c.status,selected=FrozenProofColumn{Int}(c.selected),requirements,
        deletion=FrozenProofColumn{NamedTuple}(c.deletion),unresolved=FrozenProofColumn{String}(c.unresolved))
end

function freeze_numeric_partition(negatives,alternatives)
    previous=nothing
    frozen=nothing
    for i in eachindex(alternatives)
        item=alternatives[i]
        p=item.proof
        if p.cover!==previous
            previous=p.cover
            frozen=freeze_numeric_cover(p.cover)
        end
        proof=(;p.path,literals=FrozenProofColumn{NumericAtom}(p.literals),cover=frozen)
        alternatives[i]=merge(item,(;proof))
    end
    return (;negatives=FrozenProofColumn{String}(negatives),alternatives)
end

"""Retain every proof parent, including disjunctive alternatives needed after withdrawal."""
function guard_witness_closure!(certificate)
    comparisons=certificate["comparison"]
    failed=[String[] for _ in comparisons]
    if haskey(certificate,"guard_generation")
        for proposal in certificate["guard_generation"]["proposals"], reason in ("counterexample","unknown")
            haskey(proposal,reason) || continue
            entry=proposal[reason]
            ref=entry["witness"]
            isnothing(ref) || push!(failed[entry["index"]],ref)
        end
    end
    offered=retained=0
    for (i,row) in pairs(comparisons)
        original=row["dag"]
        offered+=length(original)
        todo=failed[i]
        for ref in row["witnesses"]
            isnothing(ref) || push!(todo,ref)
        end
        selected=empty(original)
        while !isempty(todo)
            id=pop!(todo)
            haskey(selected,id) && continue
            haskey(original,id) || error("Guard certificate lacks a witness dependency")
            node=selected[id]=original[id]
            append!(todo,node["parents"])
        end
        retained+=length(selected)
        row["dag"]=selected
    end
    certificate["witness_closure"]=Dict("version"=>1,"offered"=>offered,"retained"=>retained)
    return certificate
end
