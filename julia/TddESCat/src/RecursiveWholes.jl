"""Recursive composition of event-scoped witnesses from adjacent edits.

A port carries members of a measured relation. The consumer chooses an
observation of their joint fibre. Neither a positive answer nor a successful
graph colimit identifies a controllable object.
"""
module RecursiveWholes
import ..TddESCat as T
const D=T.GeneratedReads
const N=T.NativeActionCategory
const F=T.FinitePresentations
const VERSION=2
const COLUMNS=fieldcount(eltype(D.Word))
const USES=(:exists,:count,:identity)
check(ok,message)=ok || throw(ArgumentError(message))
bit(i)=big(1)<<(i-1)

# Distinguish occurrence identity from equality on this column. The same
# word may belong to many positions, and the same reading to many words.
struct Domain
    event::String
    column::Int
    keys::Vector{Int}
    letters::Vector{BigInt}
    sites::Vector{Vector{Int}}
end
function domain(d,s::D.Sample,column::Int)
    check(!isempty(s.event) && s.phases>0 && !isempty(s.frame) && column in 1:COLUMNS,
        "Incomplete event or unbound edit column")
    # A window with no change is still an observed window. Other columns
    # are restricted to their observed image, including the empty image.
    words=unique!(collect(values(s.words)))
    names=column==1 ? collect(1:s.phases) :
        sort!(unique!(Int[e[column] for j in words for e in d.words[j]]))
    ids=Dict(k=>bit(i) for (i,k) in pairs(names))
    masks=Dict(j=>foldl(|,(ids[e[column]] for e in d.words[j]);init=big(0)) for j in words)
    groups=Dict{BigInt,Vector{Int}}()
    for (p,j) in s.words
        check(1<=p<=length(s.frame) && !iszero(masks[j]),"Invalid edit attachment")
        push!(get!(Vector{Int},groups,masks[j]),p)
    end
    if length(s.words)<length(s.frame)
        # Unchanged positions are an implicit complement. Store its first
        # witness only; no positive decomposition can use this generator.
        groups[big(0)]=[findfirst(p->!haskey(s.words,p),1:length(s.frame))]
    end
    letters=sort!(collect(keys(groups)))
    Domain(s.event,column,names,letters,[sort!(groups[a]) for a in letters])
end

# A cursor is owned by this exact domain. Extending an observation (e.g.
# from existence to cardinality) must rebuild the quotient, never the facts.
mutable struct Closure
    domain::Domain
    states::Vector{BigInt}
    ids::Dict{BigInt,Int}
    paths::Vector{Vector{Int}}
    row::Int
    slot::Int
    work::Int
end
function Closure(d::Domain)
    unit=bit(length(d.keys)+1)-1
    Closure(d,[unit],Dict(unit=>1),[Int[]],1,1,0)
end
closed(c)=c.row>length(c.states)
function advance!(c::Closure,budget::Int=typemax(Int))
    check(budget>=0,"Negative work")
    # Breadth first over reachable images only. Adding another instance
    # of the same generator cannot produce a shorter derivation.
    while !closed(c)
        active=c.states[c.row]
        if !iszero(active)
            while c.slot<=length(c.domain.letters)
                budget==0 && return :pending
                next=active & c.domain.letters[c.slot]
                if !haskey(c.ids,next)
                    push!(c.states,next)
                    push!(c.paths,[c.paths[c.row];c.slot])
                    c.ids[next]=length(c.states)
                end
                c.slot+=1
                budget-=1
                c.work+=1
            end
        end
        c.row+=1
        c.slot=1
    end
    :closed
end
function build(d::Domain)
    c=Closure(d)
    advance!(c)
    c
end

# If every generator containing w also contains w', w' can witness every
# positive continuation of w. Retaining one copy of each maximal support
# is sufficient and minimal: the generators containing a maximal support
# isolate its signature. The argument covers both slots of intersection.
function witnesses(d::Domain)
    columns=fill(big(0),length(d.keys))
    for (i,letter) in pairs(d.letters)
        value=letter
        name=bit(i)
        while !iszero(value)
            k=trailing_zeros(value)+1
            columns[k]|=name
            value&=value-1
        end
    end
    keep=big(0)
    parent=zeros(Int,length(columns))
    maximal=Int[]
    for i in sortperm(count_ones.(columns);rev=true)
        k=findfirst(j->(columns[i]&columns[j])==columns[i],maximal)
        if isnothing(k)
            push!(maximal,i)
            keep|=bit(i)
            parent[i]=i
        else
            parent[i]=maximal[k]
        end
    end
    (;keep,parent)
end

struct Interface
    closure::Closure
    use::Symbol
    keep::BigInt
    parent::Vector{Int}
    labels::Vector{Int}
    representatives::Vector{Int}
    strict::Vector{Int}
    boundaries::Vector{BigInt}
    classes::Dict{BigInt,Int}
end
function interface(c::Closure,use::Symbol=:exists)
    check(closed(c) && use in USES,"Unclosed domain or unknown consumer")
    # Distinct equally sized sets are separated by continuing with the
    # generators of either set. Hence count also requires the full image.
    keep,parent=use==:exists ? witnesses(c.domain) : (first(c.states),collect(eachindex(c.domain.keys)))
    labels=N.labels([x&keep for x in c.states])
    reps=Int[]
    strict=Int[]
    for (i,k) in pairs(labels)
        k<=length(reps) && continue
        push!(reps,i)
        length(c.paths[i])>=2 && !iszero(c.states[i]) && push!(strict,i)
    end
    boundaries=[c.states[i]&keep for i in reps]
    Interface(c,use,keep,parent,labels,reps,strict,boundaries,Dict(x=>i for (i,x) in pairs(boundaries)))
end
observe(use,x)=use==:exists ? Int(!iszero(x)) : use==:count ? count_ones(x) : x
function readout(a)
    N.labels([observe(a.use,x) for x in a.closure.states])
end
function values_at(d,mask)
    Int[d.keys[i] for i in eachindex(d.keys) if !iszero(mask&bit(i))]
end
function decompose(a,i)
    c=a.closure
    [first(c.domain.sites[j]) for j in c.paths[i]]
end
function combine(a,i,j)
    # Only the saved boundaries are read by the parent.
    a.classes[a.boundaries[a.labels[i]] & a.boundaries[a.labels[j]]]
end
function expand(c,path)
    foldl(&,(c.domain.letters[j] for j in path);init=first(c.states))
end

# A second implementation used on demand for refinement traces, shortest
# counterexamples and exhaustive tests. No state-square in the live closure.
function transitions(c)
    check(closed(c),"Unclosed transition domain")
    [c.ids[x&y] for x in c.states,y in c.domain.letters]
end
function refinement(a)
    table=transitions(a.closure)
    labels=readout(a)
    counts=[maximum(labels)]
    while true
        refined=copy(labels)
        for col in eachcol(table)
            refined=N.fibre_classes(refined,labels[col])
        end
        refined==labels && break
        maximum(refined)>last(counts) || error("Non-increasing split")
        push!(counts,maximum(refined))
        labels=refined
    end
    labels==a.labels || error("Continuation partition disagrees with witness reduction")
    counts
end
function distinguish(a,i,j)
    c=a.closure
    r=F.distinguish(transitions(c),readout(a),i,j)
    (r.status=="stable")== (a.labels[i]==a.labels[j]) || error("Inconsistent continuation")
    sites=isnothing(r.word) ? Int[] : Int[first(c.domain.sites[k]) for k in r.word]
    (;r...,sites)
end

include("WholeCertificates.jl")
include("WholeBindings.jl")
include("WholeRevision.jl")
include("WholeSubstitutions.jl")
include("WholeTrial.jl")
end
