"""Infer a position class and its response to one binary observation.

Each address has one class throughout a lesson. Different addresses may
share a class. Inputs are complete past observations for one role, one
command and one continuous interval. No class grants action authority.
"""
module MemberResponses
import ..MotionRevisions: D

const UNKNOWN = -1
const Point = Tuple{Int,Int}

# Each fully specified pair forces one distinct class. A new pair can
# cover at most one missing endpoint on each side. Pairing free endpoints
# in any order attains this lower bound, even with unequal counts.
struct Cover
    edges::Set{Point}
    free::NTuple{2,Set{Int}}
end

function cover(slots)
    edges=Set{Point}()
    free=(Set{Int}(),Set{Int}())
    for (u,v) in slots
        UNKNOWN<=u<=255 && UNKNOWN<=v<=255 || throw(ArgumentError("Invalid response"))
        if u==UNKNOWN
            v==UNKNOWN || push!(free[2],v)
        elseif v==UNKNOWN
            push!(free[1],u)
        else
            push!(edges,(u,v))
        end
    end
    for (u,v) in edges
        delete!(free[1],u)
        delete!(free[2],v)
    end
    Cover(edges,free)
end

minimum_classes(c::Cover)=length(c.edges)+max(length.(c.free)...)

# With a fixed first value x, every existing partner is feasible. If x
# has no partner and this side is longer, the opposite value is arbitrary.
# Otherwise an extra edge has to use a free endpoint of the longer side
# (of both sides in a tie). Do not select just one optimal pairing.
function partner(c::Cover,side::Int,x::Int)
    side in (1,2) && 0<=x<=255 || throw(ArgumentError("Invalid endpoint"))
    own,other=c.free[side],c.free[3-side]
    if x in own
        return length(own)<=length(other)==1 ? only(other) : UNKNOWN
    end
    length(own)<length(other) && return UNKNOWN
    result=UNKNOWN
    for e in c.edges
        e[side]==x || continue
        result==UNKNOWN || return UNKNOWN
        result=e[3-side]
    end
    result
end

struct Sample
    event::String
    command::NTuple{3,Int}
    before::Matrix{UInt8}
    after::Matrix{UInt8}
    function Sample(event::String,command::NTuple{3,Int},before::Matrix{UInt8},after::Matrix{UInt8})
        !isempty(event) && D.legal(command) && size(before)==size(after) && all(n->1<=n<=64,size(before)) ||
            throw(ArgumentError("Invalid response interval"))
        new(event,command,before,after)
    end
end

function points(frame,color)
    Point[(x,y) for y in axes(frame,1) for x in axes(frame,2) if frame[y,x]==color]
end
site(frame,p)=(p[2]-1)*size(frame,2)+p[1]
readat(frame,p)=checkbounds(Bool,frame,p[2],p[1]) ? Int(frame[p[2],p[1]]) : UNKNOWN

struct Rule
    delta::Point
    slots::Vector{Point}
    classes::Cover
end

function tabulate(rows,sites,delta,target)
    slots=fill((UNKNOWN,UNKNOWN),length(first(rows).before))
    for (r,ps) in zip(rows,sites), p in ps
        # Absent support in a complete training image counts as false.
        # At query time an off-frame address instead requires abstention.
        k=1+Int(readat(r.before,p.+delta)==target)
        n=site(r.before,p)
        value=readat(r.after,p)
        slots[n][k] in (UNKNOWN,value) || return nothing
        slots[n]=Base.setindex(slots[n],value,k)
    end
    Rule(delta,slots,cover(slots))
end

struct Model
    shape::Point
    command::NTuple{3,Int}
    sources::Vector{String}
    prior::Int
    target::Int
    fixed::Vector{Int}
    relative::Vector{Point}
    updated::Vector{Int}
    surviving::Vector{Point}
    mode::Symbol
    admitted::Int
    rules::Vector{Rule}
    witness::Union{Nothing,NTuple{3,Int}}
end

# Only the newest receipt can conflict with the original fixed map.
# A different answer at the same address forces different sensor values.
# The first such pair bounds the entire offset search by symmetric difference.
function differences(rows,witness,b)
    i,j,n=witness
    a,z=rows[i].before,rows[j].before
    y,x=divrem(n-1,size(a,2))
    Point[(s-x-1,t-y-1) for t in axes(a,1) for s in axes(a,2)
          if (a[t,s]==b)!=(z[t,s]==b)]
end

function revise(rows::Vector{Sample},a::Int,b::Int)
    length(rows)>=2 && 0<=a<=255 && 0<=b<=255 && a!=b ||
        throw(ArgumentError("Missing past evidence or typed change"))
    shape=size(first(rows).before)
    cmd=first(rows).command
    ids=[r.event for r in rows]
    allunique(ids) && all(r->size(r.before)==shape && r.command==cmd,rows) ||
        throw(ArgumentError("Mixed response scope"))
    fixed=fill(UNKNOWN,prod(shape))
    origins=zeros(Int,length(fixed))
    sites=[points(r.before,a) for r in rows]
    relative=Point[]
    seeded=false
    for i in 1:length(rows)-1
        r=rows[i]
        for p in sites[i]
            n=site(r.before,p)
            v=readat(r.after,p)
            v in (a,b) && fixed[n] in (UNKNOWN,v) || throw(ArgumentError("Invalid fixed history"))
            fixed[n]=v
            origins[n]=i
            if !seeded && v==b
                append!(relative,(q.-p for q in points(r.before,b)))
                seeded=true
            end
        end
    end
    matches(i,d)=all(p->(readat(rows[i].before,p.+d)==b ? b : a)==readat(rows[i].after,p),sites[i])
    filter!(d->all(i->matches(i,d),1:length(rows)-1),relative)
    !isempty(relative) && a in fixed || throw(ArgumentError("No earlier competing explanations"))
    updated=copy(fixed)
    surviving=filter(d->matches(length(rows),d),relative)
    witness=nothing
    fixed_ok=true
    r=last(rows)
    for p in last(sites)
        n=site(r.before,p)
        v=readat(r.after,p)
        if fixed[n] ∉ (UNKNOWN,v) && isnothing(witness)
            witness=(origins[n],length(rows),n)
        end
        fixed_ok &= v in (a,b) && fixed[n] in (UNKNOWN,v)
        updated[n]=v
    end
    rules=Rule[]
    mode=fixed_ok ? (isempty(surviving) ? :fixed : :both) : :relative
    admitted=0
    if !fixed_ok && isempty(surviving)
        # Keep the original read if a different response suffices.
        # Store only minimum covers and keep all ties across offsets.
        mode=:unresolved
        for kind in (:response,:read)
            kind==:read && isnothing(witness) && break
            offsets=kind==:response ? relative : differences(rows,witness,b)
            best=typemax(Int)
            for d in offsets
                kind==:read && d in relative && continue
                rule=tabulate(rows,sites,d,b)
                isnothing(rule) && continue
                admitted+=1
                k=minimum_classes(rule.classes)
                k>best && continue
                k<best && empty!(rules)
                best=k
                push!(rules,rule)
            end
            isempty(rules) && continue
            mode=kind
            break
        end
    end
    Model(shape,cmd,ids,a,b,fixed,relative,updated,surviving,mode,admitted,rules,witness)
end

function relative_answer(frame,p,offsets,a,b)
    answer=UNKNOWN
    for d in offsets
        v=readat(frame,p.+d)
        v==UNKNOWN && return UNKNOWN
        value=v==b ? b : a
        answer in (UNKNOWN,value) || return UNKNOWN
        answer=value
    end
    answer
end

function joint_answer(m,frame,p,n)
    answer=direct=UNKNOWN
    for r in m.rules
        v=readat(frame,p.+r.delta)
        v==UNKNOWN && return (UNKNOWN,UNKNOWN)
        k=1+Int(v==m.target)
        pair=r.slots[n]
        pair==(UNKNOWN,UNKNOWN) && return (UNKNOWN,UNKNOWN)
        x=pair[k]
        if x==UNKNOWN
            direct=UNKNOWN
            x=partner(r.classes,3-k,pair[3-k])
        elseif r===first(m.rules)
            direct=x
        end
        (x==UNKNOWN || answer ∉ (UNKNOWN,x)) && return (UNKNOWN,UNKNOWN)
        answer=x
    end
    direct,answer
end

"""Return old predictions, survival alone, observed slots and the revised consensus.

An invalid source revokes the entire fitted lesson. Rebuilding without it
also rebuilds the old explanations and all competitors derived from them.
"""
function forecast(m::Model,command,frame::Matrix{UInt8};invalid=Set{String}())
    command==m.command && size(frame)==m.shape || throw(ArgumentError("Changed query scope"))
    isdisjoint(m.sources,invalid) || throw(ArgumentError("Withdrawn response evidence"))
    out=NTuple{6,Int}[]
    for p in points(frame,m.prior)
        n=site(frame,p)
        old=relative_answer(frame,p,m.relative,m.prior,m.target)
        current=relative_answer(frame,p,m.surviving,m.prior,m.target)
        fixed=m.updated[n]
        keep=m.mode==:fixed ? fixed : m.mode==:relative ? current :
             m.mode==:both && fixed==current ? fixed : UNKNOWN
        observed,answer=isempty(m.rules) ? (keep,keep) : joint_answer(m,frame,p,n)
        push!(out,(n,m.fixed[n],old,keep,observed,answer))
    end
    out
end

include("ResponseBundles.jl")
end
