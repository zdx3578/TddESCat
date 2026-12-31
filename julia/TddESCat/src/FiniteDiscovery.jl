# This catalogue is deliberately separate from specialized producers. A
# successful derivation authorizes an experiment only in the caller's scope.
module FiniteDiscovery
import ..FactorUses: T

const LANGUAGE="finite/int/order/v1"
const OPERATORS=("plus","times","quotient")
const SORTS=(:integer,:integer,:label,:label)
const Edit=NTuple{4,Int}

struct Incomplete <: Exception end
mutable struct Budget
    allowance::Int
    calls::Int
    rows::Int
end
function charge!(work)
    work.calls<work.allowance || throw(Incomplete())
    work.calls+=1
end
function fit!(work,x,y)
    work.rows+=1
    x==y
end

function number(x)
    x isa Integer && !(x isa Bool) && 0<=x<=typemax(Int32) ||
        throw(ArgumentError("Invalid public ordinal"))
    Int(x)
end
function normalized(blocks,extent,frame)
    if !isnothing(frame)
        frame isa AbstractMatrix || throw(ArgumentError("Expected public matrix"))
        isnothing(extent) && (extent=size(frame))
        Tuple(extent)==size(frame) || throw(ArgumentError("Unproved extent"))
    end
    if !isnothing(extent)
        extent=Tuple(number(x) for x in extent)
        length(extent)==2 && min(extent...)>0 || throw(ArgumentError("Empty domain"))
    end
    canonical=Vector{Edit}[]
    for block in blocks
        rows=Edit[]
        seen=Set{Tuple{Int,Int}}()
        for entry in block
            length(entry)==4 || throw(ArgumentError("Malformed edit occurrence"))
            x,y,old,new=number.(Tuple(entry))
            (x,y) ∉ seen && old!=new || throw(ArgumentError("Invalid edit occurrence"))
            !isnothing(extent) && !(x<extent[2] && y<extent[1]) &&
                throw(ArgumentError("Edit escaped observed domain"))
            push!(seen,(x,y))
            push!(rows,(x,y,old,new))
        end
        push!(canonical,sort!(rows;by=r->(r[2],r[1])))
    end
    canonical,extent
end

# Generate order isomorphisms of *occurrences*, preserving empty stages
# via their original block numbers. Labels have no arithmetic structure.
# Use every well-typed predecessor projection. Subtraction produces the
# candidate constant, whose fibre must include every applicable edge.
function orderings(rows,work)
    candidates=NamedTuple[]
    for (axis,sort) in pairs(SORTS)
        sort===:integer && allunique(r[axis] for (_,r) in rows) || continue
        for sign in (1,-1)
            charge!(work)
            order=sortperm(rows;by=row->sign*row[2][axis])
            sorted=rows[order]
            issorted(first.(sorted)) || continue
            roles=Vector{Tuple{Int,Int}}[]
            for (target,kind) in pairs(SORTS)
                functions=Tuple{Int,Int}[]
                for (source,other) in pairs(SORTS)
                    kind===other || continue
                    charge!(work)
                    c=kind===:integer ? sorted[2][2][target]-sorted[1][2][source] : 0
                    all(i->fit!(work,sorted[i-1][2][source]+c,sorted[i][2][target]),2:length(sorted)) &&
                        push!(functions,(source,c))
                end
                isempty(functions) && break
                push!(roles,functions)
            end
            length(roles)==length(SORTS) && push!(candidates,(;axis,sign,order,roles))
        end
    end
    candidates
end

include("FiniteProgramBounds.jl")
include("FiniteIntegerTerms.jl")
include("FiniteMaps.jl")

function continuation(g,rows,amount,extent,frame,work,guards)
    prior=rows[last(g.order)][2]
    output=Edit[]
    for _ in 1:amount
        charge!(work)
        next=Int[]
        for role in g.roles
            s,c=first(role)
            value=prior[s]+c
            all(p->prior[p[1]]+p[2]==value,role) || return "conflict",Edit[]
            push!(next,value)
        end
        prior=Tuple(next)
        x,y,old,new=prior
        if old==new || x<0 || y<0 || (!isnothing(extent) && (x>=extent[2] || y>=extent[1]))
            return "domain",Edit[]
        end
        if !isnothing(frame)
            observed=number(frame[y+1,x+1])
            push!(guards,(x,y,observed))
            observed==old || return "guard",Edit[]
        end
        push!(output,prior)
    end
    allunique(r[1:2] for r in output) || return "duplicate",Edit[]
    "ok",sort!(output;by=r->(r[2],r[1]))
end

"""Synthesize an observable edit set over a public prefix. Never grants control."""
rebuild(blocks;kwargs...)=search(blocks,nothing;kwargs...)
function search(blocks,accelerator;extent=nothing,frame=nothing,budget=65536)
    budget isa Int && budget>=0 || throw(ArgumentError("Bad search allowance"))
    canonical,extent=normalized(blocks,extent,frame)
    rows=Tuple{Int,Edit}[(i,r) for (i,block) in pairs(canonical) for r in block]
    work=Budget(budget,0,0)
    orders=NamedTuple[]
    terms=NamedTuple[]
    layer=Int[]
    guards=NTuple{3,Int}[]
    function finish(state,reason,edits=Edit[])
        certificate=(;language=LANGUAGE,input=T.semantic_hash(canonical),extent,guarded=!isnothing(frame),
            blocks=length(canonical),occurrences=length(rows),orders,terms,layer,guards,
            budget,charged=work.calls,checks=work.rows,reason,output=T.semantic_hash(edits))
        (;state,edits,certificate,authority=false)
    end
    (length(rows)<3 || length(canonical)<2) && return finish("unknown","evidence")
    try
        orders=orderings(rows,work)
        isempty(orders) && return finish("unknown","order")
        values=length.(canonical)
        terms,layer=integer_terms(values,work,bounds!(accelerator,values,orders))
        isempty(terms) && return finish("unknown","integer")
        counts=unique(t.answer for t in terms)
        length(counts)==1 || return finish("conflict","integer")
        amount=only(counts)
        amount>=0 || return finish("unknown","negative")
        accepted=nothing
        for order in orders
            code,result=continuation(order,rows,amount,extent,frame,work,guards)
            code=="conflict" && return finish("conflict","role")
            code=="ok" || return finish("unknown",code)
            !isnothing(accepted) && result!=accepted && return finish("conflict","order")
            accepted=result
        end
        finish("solved","unique",accepted)
    catch e
        e isa Incomplete || rethrow()
        finish("pending","budget")
    end
end
include("FiniteMethods.jl")
include("FiniteInduction.jl")
include("FiniteMethodHistory.jl")
end
