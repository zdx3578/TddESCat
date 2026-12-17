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

proof_value(x)=x isa Union{String,Int,NumericAtom,
    NamedTuple{(:source,:columns),Tuple{String,FrozenProofColumn{Int}}},
    NamedTuple{(:column,:source),Tuple{Int,String}}}
Base.size(x::FrozenProofColumn)=(length(x.cells),)
Base.getindex(x::FrozenProofColumn,i::Int)=x.cells[i]
Base.IndexStyle(::Type{<:FrozenProofColumn})=IndexLinear()

const FrozenNumericCover = @NamedTuple{status::String,selected::FrozenProofColumn{Int},
    requirements::FrozenProofColumn{NamedTuple},deletion::FrozenProofColumn{NamedTuple},
    unresolved::FrozenProofColumn{String}}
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
