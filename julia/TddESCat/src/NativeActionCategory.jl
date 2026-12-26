"""A single GAP process per live learner. It receives only finite diagrams."""
module NativeActionCategory
using ..TddESCat: AdjacentEffects, content_hash

const PROGRAM=joinpath(@__DIR__,"ActionCategories.g")
const GAP_ENV="TDDE_ACTION_CAP_GAP"
const ROOT_ENV="TDDE_ACTION_CAP_ROOTS"
const Signed=NTuple{8,Int}
const Match=NTuple{2,Int}
const CHANNEL=Base.ScopedValues.ScopedValue{Any}(nothing)

function contract(frozen=false)
    frozen && return nothing
    gap,roots=get(ENV,GAP_ENV,""),get(ENV,ROOT_ENV,"")
    isempty(gap) && isempty(roots) && return nothing
    isabspath(gap) && isfile(gap) || error("Missing native action GAP executable")
    all(path->isabspath(path) && isdir(path),split(roots,';';keepempty=true)) ||
        error("Invalid native action package roots")
    Dict{String,Any}("version"=>1,"program"=>content_hash(read(PROGRAM)),"binary"=>content_hash(read(gap)))
end

# Operations belong to one pre-dispatch prefix. The receiver retains a
# completed proof, but the following dispatch uses fresh mutable counters.
mutable struct Ledger
    covers::Vector{NamedTuple}
    equalizers::Vector{NamedTuple}
    decisions::Dict{Vector{Signed},Int}
    indices::Dict{Vector{Match},Int}
end
Ledger()=Ledger(NamedTuple[],NamedTuple[],Dict(),Dict())

mutable struct Worker
    process::Base.Process
    versions::Vector{String}
    ledger::Ledger
    counts::Vector{Int}
    elapsed_ns::UInt64
end

function exchange(w,request,tag)
    start=time_ns()
    write(w.process,take!(request))
    flush(w.process)
    fields=split(readline(w.process))
    !isempty(fields) && first(fields)==tag || error("Missing native action answer for $tag")
    answer=parse.(Int,fields[2:end])
    w.elapsed_ns+=time_ns()-start
    answer
end

function with_backend(f,expected;frozen=false)
    contract(frozen)==expected || error("Changed native action backend")
    isnothing(expected) && return f()
    gap,roots=ENV[GAP_ENV],ENV[ROOT_ENV]
    started=time_ns()
    worker=open(`$gap -l $roots -b -q -r -A --quitonbreak --alwaystrace $PROGRAM`,"r+")
    try
        reply=split(readline(worker))
        length(reply)==4 && first(reply)=="ready" && all(v->occursin(r"^[0-9.-]+$",v),reply[2:end]) ||
            error("Missing native action category packages")
        w=Worker(worker,String.(reply[2:end]),Ledger(),zeros(Int,4),0)
        startup=time_ns()-started
        result=Base.ScopedValues.with(f,CHANNEL=>w)
        println(worker,"0 0")
        close(worker.in)
        totals=split(readline(worker))
        length(totals)==3 && first(totals)=="finished" || error("Incomplete native action session")
        blocks,shapes=parse.(Int,totals[2:end])
        0<=shapes<=min(blocks,254) || error("Invalid finite quotient count")
        wait(worker)
        success(worker) || error("Native action session failed")
        println(stderr,"action_cap versions=",join(w.versions,',')," covers=",w.counts[1],
                " distinct_covers=",w.counts[2]," equalizers=",w.counts[3]," distinct_equalizers=",w.counts[4],
                " quotient_blocks=",blocks," native_quotients=",shapes,
                " startup_ns=",startup," bridge_ns=",w.elapsed_ns)
        return result
    finally
        isopen(worker.in) && close(worker.in)
        process_running(worker) && kill(worker)
        wait(worker)
        close(worker)
    end
end

function begin_dispatch!()
    w=CHANNEL[]
    isnothing(w) || (w.ledger=Ledger())
    nothing
end

function certificate()
    w=CHANNEL[]
    isnothing(w) && return nothing
    (;version=1,versions=w.versions,covers=w.ledger.covers,equalizers=w.ledger.equalizers)
end

# Check minimality by projection, avoiding a positive by negative product.
function separation(rows,mask)
    occupied=Dict{AdjacentEffects.Readout,Int}()
    for row in rows
        key=AdjacentEffects.project_readout(row,mask)
        sign=row[8]
        prior=get(occupied,key,0)
        prior==0 || (prior==sign && sign!=3) || return nothing
        occupied[key]=sign
    end
    length(occupied)
end

function cover!(w,rows)
    log=w.ledger
    w.counts[1]+=1
    id=get!(log.decisions,rows) do
        w.counts[2]+=1
        request=IOBuffer()
        println(request,"2 ",length(rows))
        for row in rows
            println(request,join(row," "))
        end
        reply=exchange(w,request,"cover")
        length(reply)==4 || error("Incomplete action cover")
        mask,unresolved,classes,diagrams=reply
        selected=findfirst(v->!isnothing(separation(rows,v)),AdjacentEffects.COVER_ORDER)
        !isnothing(selected) && AdjacentEffects.COVER_ORDER[selected]==mask &&
            separation(rows,mask)==classes && count(r->last(r)==3,rows)==unresolved &&
            1<=diagrams<=selected || error("Native action cover differs from finite projection")
        push!(log.covers,(;rows,mask,unresolved,classes,diagrams,uses=0))
        length(log.covers)
    end
    answer=log.covers[id]
    log.covers[id]=merge(answer,(uses=answer.uses+1,))
    answer
end

function solve(problems)
    w=CHANNEL[]
    isnothing(w) && return AdjacentEffects.julia_cover(problems)
    answers=AdjacentEffects.Distinctions[]
    for p in problems
        !isempty(p.accepted) && !isempty(p.rejected) || error("Expected both polarities")
        rows=sort!(Signed[(r...,Int(r in p.accepted)+2Int(r in p.rejected))
                          for r in union(p.accepted,p.rejected)])
        answer=cover!(w,rows)
        push!(answers,(answer.mask,length(p.accepted)*length(p.rejected),answer.unresolved))
    end
    answers
end

function equalize(pairs)
    w=CHANNEL[]
    isnothing(w) && return AdjacentEffects.local_equalizer(pairs)
    isempty(pairs) && return falses(0)
    log=w.ledger
    w.counts[3]+=1
    occurrences=Dict{Match,Int}()
    for pair in pairs
        occurrences[pair]=get(occurrences,pair,0)+1
    end
    basis=sort!(collect(keys(occurrences)))
    id=get!(log.indices,basis) do
        w.counts[4]+=1
        atoms=sort!(unique!(vcat(first.(basis),last.(basis))))
        labels=Dict(value=>i for (i,value) in enumerate(atoms))
        request=IOBuffer()
        println(request,"1 ",length(basis))
        for (a,b) in basis
            println(request,labels[a]," ",labels[b])
        end
        selected=exchange(w,request,"matches")
        selected==findall(pair->first(pair)==last(pair),basis) ||
            error("Native equalizer disagrees with member readings")
        push!(log.equalizers,(;basis,selected,weights=zeros(Int,length(basis)),uses=0))
        length(log.equalizers)
    end
    answer=log.equalizers[id]
    log.equalizers[id]=merge(answer,(uses=answer.uses+1,))
    active=BitSet(answer.selected)
    included=Set{Match}()
    for (i,pair) in enumerate(basis)
        answer.weights[i]+=occurrences[pair]
        i in active && push!(included,pair)
    end
    BitVector(pair in included for pair in pairs)
end

end
