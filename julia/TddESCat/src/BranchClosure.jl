"""Two-column projection and partial-return closure, without a cross product.

The first axis is selected by the caller before seeing the query. At most
one more read is necessary. Its omission is justified for every value on
the other axis, including absent, previously unseen or missing values.
"""
module BranchClosure
import ..BranchRevisions as B

const Fibre=Dict{Tuple{Int,Int},Union{Int,Nothing}}
const Key=Tuple{Int,Int}
struct PairTable
    fields::NTuple{2,Int}
    width::Int
    heads::Set{Int}
    single::NTuple{2,Fibre}
    joined::Dict{NTuple{3,Int},Int}
    early::NTuple{2,Set{Key}}
    no_pure::NTuple{2,Set{Int}}
    hits::NTuple{2,Int}
end

function compile_pair(b)
    length(b.fields)==2 && allunique(b.fields) && 0 ∉ b.fields &&
        !isempty(b.rows) && length(b.rows)==length(b.labels)==length(b.raw) &&
        allequal(length.(b.rows)) && !isempty(first(b.rows)) ||
        throw(ArgumentError("An ordered pair of bound fields is required"))
    single=(Fibre(),Fibre())
    joined=Dict{NTuple{3,Int},Int}()
    heads=Set{Int}()
    fields=Tuple(b.fields)
    for (r,f,y) in zip(b.rows,b.raw,b.labels)
        h=first(r)
        pair=map(p->B.lookup(r,f,p),fields)
        h!=-1 && -1 ∉ pair && get!(joined,(h,pair...),y)==y ||
            throw(ArgumentError("Unknown input or ambiguous full cell"))
        push!(heads,h)
        for i in 1:2
            k=(h,pair[i])
            get!(single[i],k,y)==y || (single[i][k]=nothing)
        end
    end
    # An ambiguous marginal is already represented by nothing in its map.
    # Count *different pure outputs*, not the number of marginal values.
    pure=map(single) do table
        byhead=Dict(h=>Set{Int}() for h in heads)
        for ((h,_),y) in table
            !isnothing(y) && push!(byhead[h],y)
        end
        byhead
    end
    early=ntuple(2) do i
        keys=Set{Key}()
        for (k,y) in single[i]
            isnothing(y) && continue
            possible=pure[3-i][first(k)]
            all(==(y),possible) && push!(keys,k)
        end
        keys
    end
    no_pure=ntuple(i->Set(h for h in heads if isempty(pure[3-i][h])),2)
    hits=ntuple(2) do i
        count(zip(b.rows,b.raw)) do (r,f)
            (first(r),B.lookup(r,f,fields[i])) in early[i]
        end
    end
    PairTable(fields,length(first(b.rows)),heads,single,joined,early,no_pure,hits)
end

function final(c,h,x,z)
    a=get(c.single[1],(h,x),nothing)
    b=get(c.single[2],(h,z),nothing)
    if !isnothing(a)
        return !isnothing(b) && a!=b ? nothing : a
    end
    isnothing(b) ? get(c.joined,(h,x,z),nothing) : b
end

function immediate(c,h,i,key)
    key in c.early[i] || (h in c.no_pure[i] && !haskey(c.single[i],key))
end

function query(c::PairTable,row,screen,i::Int;adaptive=false)
    i in (1,2) || throw(ArgumentError("Unbound order"))
    length(row)==c.width && first(row) in c.heads || return (;value=nothing,read=(),next=i)
    h=first(row)
    p=c.fields[i]
    x=B.lookup(row,screen,p)
    key=(h,x)
    if immediate(c,h,i,key)
        return (;value=get(c.single[i],key,nothing),read=(p,),next=i)
    end
    q=c.fields[3-i]
    z=B.lookup(row,screen,q)
    answer=i==1 ? final(c,h,x,z) : final(c,h,z,x)
    # A one-read reply cannot be beaten. If both values are present,
    # test the other order without a second fetch or access to the label.
    next=adaptive && immediate(c,h,3-i,(h,z)) ? 3-i : i
    (;value=answer,read=(p,q),next)
end

function run(c::PairTable,row,screen,i::Int)
    a=query(c,row,screen,i)
    (;a.value,a.read)
end

function trained(c::PairTable)
    c.hits[2]>c.hits[1] ? 2 : 1
end

Base.@kwdef mutable struct FilterWork
    tried::Int=0
    skipped::Int=0
    tables::Int=0
    accepted::Int=0
    screen::Int=0
    visits::Int=0
end

"""Use an actual failed fibre to rule out impossible repairs before each full test.

Every separating field has to distinguish the witness pair. Surviving
fields still have to cover all other incompatible pairs, in the original
public order. No table of all pairs or product of possible columns is built.
"""
function refine_pair(rows,labels,old,raw;work=nothing)
    !isempty(rows) && length(rows)==length(labels)==length(raw) && length(old)==1 &&
        allequal(length.(raw)) && allequal(length.(rows)) &&
        1<=only(old)<length(first(rows)) || return
    retained=only(old)
    groups=Dict{Tuple{Int,Int},Int}()
    a=b=0
    for (i,row) in pairs(rows)
        k=(first(row),row[retained+1])
        -1 in k && return
        if iszero(b)
            j=get!(groups,k,i)
            labels[j]==labels[i] || ((a,b)=(j,i))
        end
    end
    iszero(b) && return
    original=B.Basis(rows,labels,raw,old)
    scratch=Dict{NTuple{3,Int},Int}()
    for p in B.probes(original)
        p==retained && continue
        if !isnothing(work)
            work.tried+=1
            work.screen+=p<0
        end
        u=B.lookup(rows[a],raw[a],p)
        v=B.lookup(rows[b],raw[b],p)
        if u==v || u==-1 || v==-1
            !isnothing(work) && (work.skipped+=1)
            continue
        end
        !isnothing(work) && (work.tables+=1)
        empty!(scratch)
        valid=true
        for (i,row) in pairs(rows)
            y=labels[i]
            x=i==a ? u : i==b ? v : B.lookup(row,raw[i],p)
            !isnothing(work) && (work.visits+=1)
            if x==-1 || get!(scratch,(first(row),row[retained+1],x),y)!=y
                valid=false
                break
            end
        end
        if valid
            !isnothing(work) && (work.accepted+=1)
            return B.extend(original,p)
        end
    end
    nothing
end
end
