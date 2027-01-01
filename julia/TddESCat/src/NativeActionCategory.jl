"""A single GAP process per live learner. It receives only finite diagrams."""
module NativeActionCategory
using ..TddESCat: AdjacentEffects, content_hash, runtime_config, require_keys, RoleSpanKey
import TOML

function package_digest()
    root=AdjacentEffects.ACTION_PACKAGE
    paths=sort!([relpath(joinpath(dir,name),root) for (dir,_,files) in walkdir(root)
                for name in files if splitext(name)[2] in (".g",".gd",".gi",".proof",".tsv") &&
                    !startswith(relpath(joinpath(dir,name),root),"tst/")])
    isempty(paths) && error("Missing ActionCognition")
    content_hash(join((name*"="*content_hash(read(joinpath(root,name)))*"\n" for name in paths)))
end
const ROOT=normpath(joinpath(@__DIR__,"../../.."))
backend_file(root=ROOT)=joinpath(dirname(runtime_config(root)),"action-category.toml")
const Signed=NTuple{8,Int}
const Match=NTuple{2,Int}
const CHANNEL=Base.ScopedValues.ScopedValue{Any}(nothing)

function backend(path)
    isfile(path) || error("Missing required native CAP configuration: $path")
    bytes=read(path)
    cfg=require_keys(TOML.parse(String(copy(bytes))),("schema_version","executable","package_roots","versions");
                     at="native CAP")
    cfg["schema_version"]===1 || error("Unknown native CAP configuration version")
    gap=cfg["executable"]
    gap isa String && isabspath(gap) && isfile(gap) && (filemode(gap)&0o111)!=0 ||
        error("Missing native CAP executable: $gap")
    roots=cfg["package_roots"]
    roots isa Vector && !isempty(roots) && all(r->r isa String && !occursin(';',r) &&
        isabspath(r) && isdir(r),roots) && allunique(realpath.(roots)) ||
        error("Missing or duplicate native CAP package roots in $path")
    names=("gap","cap","finsets_for_cap")
    expected=require_keys(cfg["versions"],names;at="native CAP.versions")
    all(k->expected[k] isa String && occursin(r"^[0-9]+([.-][0-9]+)+\z",expected[k]),names) ||
        error("Invalid native CAP version identity in $path")
    identity=Dict{String,Any}("version"=>3,"settings"=>content_hash(bytes),
        "program"=>package_digest(),"binary"=>content_hash(read(gap)),
        "protocol"=>AdjacentEffects.ACTION_PROTOCOL,"operations"=>collect(AdjacentEffects.ACTION_OPERATIONS),
        "versions"=>String[expected[k] for k in names])
    (;gap,roots=join(roots,';'),identity)
end

contract(frozen=false;path=backend_file())=frozen ? nothing : backend(path).identity

# Operations belong to one pre-dispatch prefix. The receiver retains a
# completed proof, but the following dispatch uses fresh mutable counters.
mutable struct Ledger
    covers::Vector{NamedTuple}
    equalizers::Vector{NamedTuple}
    decisions::Dict{Vector{Signed},Int}
    indices::Dict{Vector{Match},Int}
    links::Dict{NamedTuple,Int}
    bindings::Vector{NamedTuple}
    replies::Vector{NamedTuple}
    projections::Dict{NTuple{3,Vector{Int}},NamedTuple}
    registrations::Dict{NTuple{9,Int},Tuple{Int,Bool}}
    scoped_facts::Dict{Vector{NTuple{9,Int}},Vector{Int}}
    series_proofs::Dict{Vector{NTuple{3,Int}},Vector{Int}}
    confirmations::Dict{Vector{NTuple{3,Int}},NamedTuple}
    preflight::Dict{NTuple{8,Int},Union{Nothing,Symbol}}
    origins::Dict{NTuple{3,Bool},Symbol}
    motion::Dict{NTuple{10,Int},Symbol}
    policies::Dict{Vector{NTuple{11,Int}},String}
    entries::Dict{Vector{NTuple{13,Int}},Vector{Int}}
    producers::Dict{Vector{NTuple{6,Int}},Vector{Int}}
    groundings::Dict{Vector{NTuple{4,Int}},Vector{Int}}
    origin_routes::Dict{NTuple{3,Int},Vector{Int}}
end
# Each field owns a fresh, typed collection for this prefix.
Ledger()=Ledger(ntuple(i->fieldtype(Ledger,i)(),Val(fieldcount(Ledger)))...)

# Syntax is shared for one kernel lifetime. Neither slot names nor answers
# are cached, so a later observation can bind a previously unknown port.
const ScalarTemplate=Tuple{BigInt,BigInt,Union{Nothing,Vector{BigInt}}}

include("NativeMembers.jl")
mutable struct Worker
    kernel::AdjacentEffects.ActionKernel
    identity::Dict{String,Any}
    versions::Vector{String}
    ledger::Ledger
    counts::Vector{Int}
    elapsed_ns::UInt64
    inventory::Union{Nothing,NamedTuple}
    scalar_templates::Dict{BigInt,ScalarTemplate}
    role_spans::Dict{RoleSpanKey,Vector{Int}}
    generalizations::Dict{Tuple{Int,Int,Vector{Vector{Int}}},Vector{Int}}
    members::MemberCache
    ordered_lengths::Set{Int}
    finite_leases::Dict{Int,String}
    wire_schedules::Dict{Tuple{Int,Vector{NTuple{4,Int}},Vector{NTuple{4,Int}},Vector{Int}},Vector{Int}}
end

include("NativeSections.jl")
import ..AdjacentEffects: goal_block, goal_fiber
include("NativeProjection.jl")
include("NativeStructure.jl")
include("NativePredicates.jl")

function exchange(w,request,tag,::Type{T}=Int) where T<:Integer
    start=time_ns()
    answer=AdjacentEffects.action_exchange(w.kernel,request,tag,T)
    w.elapsed_ns+=time_ns()-start
    answer
end

function with_backend(f,expected;frozen=false,path=backend_file())
    if frozen
        isnothing(expected) && isnothing(CHANNEL[]) || error("Frozen session cannot use a live CAP worker")
        return f()
    end
    (;gap,roots,identity)=backend(path)
    identity==expected || error("Changed or missing required native CAP backend")
    parent=CHANNEL[]
    if !isnothing(parent)
        parent.identity==identity && process_running(parent.kernel.process) && AdjacentEffects.ACTIVE_QUOTIENT[]===parent.kernel ||
            error("Native CAP worker no longer matches the sealed launch")
        return f()
    end
    started=time_ns()
    return AdjacentEffects.with_action_kernel(gap,roots,identity["versions"]) do kernel
        w=Worker(kernel,identity,kernel.versions,Ledger(),zeros(Int,8),0,nothing,Dict(),Dict(),Dict(),MemberCache(),Set{Int}(),Dict(),Dict())
        startup=time_ns()-started
        result=Base.ScopedValues.with(f,CHANNEL=>w,AdjacentEffects.ACTIVE_QUOTIENT=>kernel)
        println(stderr,"action_cap versions=",join(w.versions,',')," covers=",w.counts[1],
                " distinct_covers=",w.counts[2]," equalizers=",w.counts[3]," distinct_equalizers=",w.counts[4],
                " bindings=",w.counts[5]," distinct_bindings=",w.counts[6],
                " projections=",w.counts[7]," distinct_projections=",w.counts[8],
                " startup_ns=",startup," bridge_ns=",w.elapsed_ns)
        return result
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
    (;version=2,versions=w.versions,covers=w.ledger.covers,equalizers=w.ledger.equalizers,
      bindings=w.ledger.bindings)
end

# A projection of the pullback can use any enumeration. The agreement
# of the whole permutation makes each signature class exactly one
# connected component of the translated pullback. Store the linear
# quotient and incidence counts, not another copy of every edge.
function binding_proof(move::Vector{Int},left::Vector{Int},right::Vector{Int})
    w=CHANNEL[]
    isnothing(w) && error("Native binding proof requested outside a live worker")
    n=length(move)
    n>0 && length(left)==length(right)==n && isperm(move) &&
        sort!(unique(left))==1:maximum(left) && left==right[move] ||
        error("Invalid binding diagram")
    key=(;move,left,right)
    log=w.ledger
    w.counts[5]+=1
    index=get!(log.links,key) do
        w.counts[6]+=1
        request=IOBuffer()
        println(request,n)
        for values in (move,left,right)
            println(request,join(values,' '))
        end
        fields=exchange(w,request,"binding")
        length(fields)>=2 || error("Missing binding counts")
        edges,accepted=fields[1],fields[2]
        n<=edges<=n*n && accepted==n && length(fields)==2+2edges+accepted+n ||
            error("Incomplete binding result")
        p=2+edges
        q=p+edges
        answer=(;left=fields[3:p],right=fields[p+1:q],
                agreement=fields[q+1:q+n],classes=fields[q+n+1:end])
        AdjacentEffects.binding_commutes(answer,(;left,right)) ||
            error("Native binding failed the compatibility check")
        push!(log.replies,answer)
        push!(log.bindings,(;move,left,right,edges,agreement=sort(answer.agreement),
                             classes=copy(answer.classes),uses=0))
        length(log.replies)
    end
    row=log.bindings[index]
    log.bindings[index]=merge(row,(uses=row.uses+1,))
    log.replies[index]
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
        println(request,length(rows))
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
    isnothing(w) && error("Native action quotient requires an active CAP worker")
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
    isnothing(w) && error("Native action equalizer requires an active CAP worker")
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
        println(request,length(basis))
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
