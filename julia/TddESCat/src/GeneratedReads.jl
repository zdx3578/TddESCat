"""Demand-driven readers of a confirmed ActionFrameDiff prefix.

A site's ordinal identifies a *port*, never a feature value. A row number
identifies evidence, never a prediction input. All learning starts from the
client's loss of a requested observation under its current abstraction.
"""
module GeneratedReads

using ..TddESCat: AdjacentEffects, FinitePresentations, NativeActionCategory, LIVE_AUTHORITY, semantic_hash,
    action_key, action_object_owner, eligible_history, adjacent_from_receipt, response_source_roots,
    witnessed_joint_refinements, register_consumer!, invalidate_dependents!, receipt_query_boundary,
    scoped_event_root, content_hash

const A=AdjacentEffects
const N=NativeActionCategory
const Command=NTuple{3,Int}
const Point=NTuple{2,Int}
const Port=NTuple{2,Int}
const Guard=NTuple{3,Int}
const Word=Vector{NTuple{3,Int}}
const OMIT=-1
const CURSOR="generated-reads/cursor"
const VERSION=1

# Each position is an implicit identity unless explicitly edited. A word
# records the phase and both ends of *each* change, including restoration.
struct Sample
    before::String
    event::String
    command::Command
    frame::Matrix{UInt8}
    writes::Dict{Int,Int}
    words::Dict{Int,Int}
    phases::Int
end

struct Fiber
    sites::Vector{Int}
    answers::Vector{Int}
end

struct PortGroups
    representatives::Vector{Port}
    ports::Vector{Port}
    labels::Vector{Int}
end

# Derived only. Durable input lives in the existing trial log, qualifications
# and first-revisit requests live in its DependencyIndex. No parallel database.
mutable struct History
    anchor::String
    before::String
    frame::Matrix{UInt8}
    samples::Vector{Sample}
    groups::Vector{Fiber}
    paths::Vector{Fiber}
    words::Vector{Word}
    word_index::Dict{Word,Int}
    columns::Dict{Port,Vector{Int}}
    pairs::Dict{Point,Vector{Port}}
    cuts::Dict{Vector{Vector{Int}},NamedTuple}
    retired::Set{String}
    port_groups::Dict{Point,PortGroups}
    gains::Dict{Tuple{Vector{Int},Vector{Int}},NamedTuple}
    motion::Dict{String,NamedTuple}
    latest::Dict{Command,Int}
    whole_inputs::Dict{Tuple{Command,Int},NamedTuple}
end
History()=History("","",zeros(UInt8,0,0),Sample[],Fiber[],Fiber[],Word[],
    Dict(),Dict(),Dict(),Dict(),Set(),Dict(),Dict(),Dict(),Dict(),Dict())

function begin!(d,anchor,frame)
    !isempty(anchor) && !isempty(frame) || error("Missing public predecessor")
    d.anchor=d.before=anchor
    d.frame=frame
    initial=Fiber(collect(1:length(frame)),Int[])
    d.groups=[initial]
    d.paths=[initial]
    for field in (d.samples,d.words,d.word_index,d.columns,d.pairs,d.cuts,d.retired,d.port_groups,d.gains,d.motion,d.latest,d.whole_inputs)
        empty!(field)
    end
    d
end

site(width,x,y)=y*width+x+1
point(width,i)=((i-1)%width,(i-1)÷width)
ink(f,i)=Int(f[(i-1)÷size(f,2)+1,(i-1)%size(f,2)+1])
raster(f)=Int[ink(f,i) for i in 1:length(f)]
command(a::Command)=a
command(a)=action_key(a)
function legal(c)
    a,x,y=c
    a in 1:5 && x==y==-1 || a==6 && x in 0:63 && y in 0:63
end
# Encode the *whole* public command, including both click coordinates.
code(c)=((first(c)*65+c[2]+1)*65+c[3]+1)
token(old,new)=old==new ? 0 : old*256+new
ends(t)=t==0 ? (-1,-1) : divrem(t,256)
paint(t,prior)=t>0 && t÷256==prior ? t%256 : prior

function changes(delta)
    width=size(delta.initial,2)
    writes=Dict(site(width,x,y)=>token(a,b) for (x,y,a,b) in delta.endpoint)
    words=Dict{Int,Word}()
    for (k,rows) in pairs(delta.windows), (x,y,a,b) in rows
        push!(get!(Word,words,site(width,x,y)),(k,a,b))
    end
    (;writes,words)
end

# Keep one representative of the unchanged residue per old block. Every
# changed occurrence still has its own source and image in the finite map.
function refine(blocks,answer)
    isempty(answer) && return Fiber[Fiber(b.sites,[b.answers;0]) for b in blocks]
    parent=Int[]
    outputs=Int[]
    fibers=Vector{Int}[]
    for (i,b) in pairs(blocks)
        unchanged=Int[]
        for p in b.sites
            t=get(answer,p,0)
            if t==0
                push!(unchanged,p)
            else
                push!(parent,i)
                push!(outputs,t)
                push!(fibers,[p])
            end
        end
        if !isempty(unchanged)
            push!(parent,i)
            push!(outputs,0)
            push!(fibers,unchanged)
        end
    end
    labels=N.labels(outputs)
    if isnothing(N.CHANNEL[])
        isnothing(LIVE_AUTHORITY[]) || error("Live occurrence projection lost its CAP worker")
        seen=Dict{Point,Int}()
        image=Int[get!(seen,(parent[i],labels[i]),i) for i in eachindex(parent)]
    else
        image=N.projection(parent,labels,ones(Int,length(parent))).representative
    end
    result=Fiber[]
    for i in eachindex(image)
        k=image[i]
        if k==i
            push!(result,Fiber(fibers[i],[blocks[parent[i]].answers;outputs[i]]))
        else
            append!(fibers[k],fibers[i])
        end
    end
    for b in result
        sort!(b.sites)
    end
    sort!(result;by=b->first(b.sites))
end

function advance!(d,delta::A.ActionFrameDiff;observe=nothing)
    delta.before==d.before && delta.initial==d.frame && !isempty(delta.windows) &&
        delta.boundary==:continuous && !isnothing(delta.endpoint) &&
        delta.event!=d.anchor && all(s->s.event!=delta.event,d.samples) &&
        legal(delta.command) && (isempty(delta.menu) || first(delta.command) in delta.menu) ||
        error("Discontinuous or unissued discovery evidence")
    observed=A.replay(delta)
    all(w->w isa Vector{A.Edit},delta.windows) || error("Missing aligned public window")
    (;writes,words)=changes(delta)
    word_ids=Dict{Int,Int}()
    for p in sort!(collect(keys(words)))
        word=words[p]
        word_ids[p]=get!(d.word_index,word) do
            push!(d.words,word)
            length(d.words)
        end
    end
    empty!(d.port_groups)
    empty!(d.gains)
    d.groups=refine(d.groups,writes)
    d.paths=isnothing(observe) ? refine(d.paths,word_ids) : observe(d,delta,d.groups,words,word_ids)
    push!(d.samples,Sample(delta.before,delta.event,delta.command,d.frame,writes,word_ids,length(delta.windows)))
    d.latest[delta.command]=length(d.samples)
    for col in 1:fieldcount(eltype(Word))
        delete!(d.whole_inputs,(delta.command,col))
    end
    d.frame=observed
    d.before=delta.event
    for (port,col) in d.columns
        push!(col,read_at(d,length(d.samples),port))
    end
    d
end

function source_ids(d)
    isempty(d.samples) ? String[d.before] : String[d.anchor;String[s.event for s in d.samples]]
end

# A partial history has no value on the missing prefix. A port with depth
# zero cannot read any phase of the as yet unissued command.
function read_at(d,i,p::Port,live=nothing)
    lag,k=p
    lag>=0 && !(lag==0 && k<0) || throw(ArgumentError("Post-action port in pre-action reader"))
    j=i-lag
    j>0 || return OMIT
    if j==length(d.samples)+1
        return k==0 ? code(live) : ink(d.frame,k)
    end
    s=d.samples[j]
    k==0 && return code(s.command)
    k>0 && return ink(s.frame,k)
    phase,slot=divrem(-k-1,length(s.frame))
    phase+=1
    slot+=1
    phase<=s.phases || return OMIT
    value=ink(s.frame,slot)
    w=get(s.words,slot,0)
    if w!=0
        for (a,_,new) in d.words[w]
            a<=phase || break
            value=new
        end
    end
    value
end
read_now(d,c,p)=read_at(d,length(d.samples)+1,p,c)

function column(d,p)
    get!(d.columns,p) do
        Int[read_at(d,i,p) for i in eachindex(d.samples)]
    end
end

# First compare the actual public inputs, then (only on a collision) the
# closest pair of settled predecessors. Absence does not separate a pair.
function distinguishing_ports(d,i,j)
    get!(d.pairs,(i,j)) do
        ports=Port[]
        for lag in 0:min(i,j)-1
            a,b=d.samples[i-lag],d.samples[j-lag]
            a.command==b.command || push!(ports,(lag,0))
            if a.frame!=b.frame
                for k in 1:length(a.frame)
                    ink(a.frame,k)!=ink(b.frame,k) && push!(ports,(lag,k))
                end
            end
            if lag>0 && isempty(ports) && a.words!=b.words
                for k in sort!(union(collect(keys(a.words)),collect(keys(b.words))))
                    get(a.words,k,0)==get(b.words,k,0) && continue
                    for phase in 1:min(a.phases,b.phases)
                        p=(lag,-((phase-1)*length(a.frame)+k))
                        if read_at(d,i,p)!=read_at(d,j,p)
                            push!(ports,p)
                            break
                        end
                    end
                end
            end
            isempty(ports) || break
        end
        ports
    end
end

function joint_reads(columns,choices,bindings;limit=4096,resume=nothing)
    witnessed_joint_refinements(columns,choices;bindings,limit,resume)
end

# A pair of different output labels is eliminated iff the candidate gives
# different measured values. Count by fibers and their intersections, never
# materialize all pairs of old observations.
function disagreements(answers,rows,col=nothing)
    cells=Dict{Point,Int}()
    totals=Dict{Int,Int}()
    pairs=0
    for i in rows
        a=answers[i]
        k=isnothing(col) ? 0 : col[i]
        k==OMIT && continue
        n=get(totals,k,0)
        m=get(cells,(k,a),0)
        pairs+=n-m
        totals[k]=n+1
        cells[k,a]=m+1
    end
    pairs
end

# Scoring depends only on the historical values. Live command values
# can alter the next support but never the availability of a port here:
# negative addresses can only read a settled phase at a positive lag.
function port_groups(d,c,ports)
    groups=PortGroups(Port[],Port[],Int[])
    seen=Dict{Vector{Int},Int}()
    for p in ports
        read_now(d,c,p)==OMIT && continue
        j=get!(seen,column(d,p)) do
            push!(groups.representatives,p)
            length(groups.representatives)
        end
        push!(groups.ports,p)
        push!(groups.labels,j)
    end
    groups
end

function score_ports(d,answers,active,groups)
    total=disagreements(answers,active)
    best=-1
    gains=Int[]
    for p in groups.representatives
        col=column(d,p)
        valid=OMIT in col ? filter(i->col[i]!=OMIT,active) : active
        gain=(valid===active ? total : disagreements(answers,valid))-disagreements(answers,valid,col)
        best=max(best,gain)
        push!(gains,gain)
    end
    alternatives=Port[p for (p,j) in zip(groups.ports,groups.labels) if gains[j]==best]
    port=isempty(alternatives) ? nothing : first(alternatives)
    (;port,total,removed=best,alternatives)
end

function choose_port(d,c,answers,active,ports,pair,excluded)
    # A withdrawal is scoped to an individual derivation. Do not read or
    # populate the unrestricted table while looking for a substitute.
    !isnothing(excluded) && return score_ports(d,answers,active,port_groups(d,c,ports))
    key=(answers,active)
    haskey(d.gains,key) && return d.gains[key]
    groups=get!(d.port_groups,pair) do
        port_groups(d,c,ports)
    end
    result=score_ports(d,answers,active,groups)
    # query narrows active in place, so its evidence mask must be detached.
    d.gains[(answers,copy(active))]=result
    result
end

# Fixed order is an explicitly separate reconstruction control. It is never
# used to decide that an input is inherently necessary.
function query(d,c,answers;reference=false,excluded=nothing)
    active=collect(eachindex(answers))
    path=Guard[]
    steps=NamedTuple[]
    status="no_samples"
    while !isempty(active)
        i=first(active)
        pivot=findfirst(k->answers[k]!=answers[i],active)
        if isnothing(pivot)
            return (;status="known",value=answers[i],path,active,steps)
        end
        j=active[pivot]
        ports=distinguishing_ports(d,i,j)
        if isempty(ports) || (reference && first(first(ports))!=0)
            push!(steps,(;i,j,port=nothing,total=disagreements(answers,active),removed=0,alternatives=Port[]))
            status="inseparable"
            break
        end
        if !isnothing(excluded)
            ports=filter(p->(i,j,p) ∉ excluded,ports)
            if isempty(ports)
                push!(steps,(;i,j,port=nothing,total=disagreements(answers,active),removed=0,alternatives=Port[]))
                status="withdrawn"
                break
            end
        end
        result=reference ? (;port=first(ports),total=0,removed=0,alternatives=Port[]) :
            choose_port(d,c,answers,active,ports,(i,j),excluded)
        push!(steps,(;i,j,result...))
        if isnothing(result.port)
            status="missing_read"
            break
        end
        p=result.port
        value=read_now(d,c,p)
        col=column(d,p)
        push!(path,(p...,value))
        filter!(k->col[k]==value,active)
        status="unseen"
    end
    (;status,value=0,path,active,steps)
end

# The endpoint pair belongs to the old two-reader consumer. It sees no
# phase, rank, name or result from the action being considered.
function prediction_pair(d,before,action)
    c=command(action)
    before==d.before || error("Detached prediction prefix")
    legal(c) || return nothing
    plain=raster(d.frame)
    latest=copy(plain)
    previous=findlast(s->s.command==c,d.samples)
    for block in d.groups
        q=query(d,c,block.answers;reference=true)
        q.status=="known" && q.value!=0 || continue
        for i in block.sites
            plain[i]=paint(q.value,plain[i])
        end
    end
    if !isnothing(previous)
        for (i,t) in d.samples[previous].writes
            latest[i]=paint(t,latest[i])
        end
    end
    (;plain,last=latest)
end

include("GeneratedConditions.jl")
include("GeneratedTransfers.jl")
include("GeneratedFeedback.jl")
include("GeneratedReadRegions.jl")
include("GeneratedPhaseRegions.jl")
include("GeneratedPhaseProjection.jl")
include("GeneratedPhaseAvailability.jl")
include("GeneratedReadSettlement.jl")
include("GeneratedDomainReads.jl")
include("GeneratedRebindings.jl")

end

generated_prediction_pair(history,before,action)=GeneratedReads.prediction_pair(history,before,action)
discovery_reads(history)=GeneratedReads.source_ids(history)
discovery_forecasts(history,obs,before,commands)=GeneratedReads.forecasts(history,obs,before,commands)
discovery_requirements(history,obs,before)=GeneratedReads.requirements(history,obs,before)
freeze_generated_reads(args...;options...)=GeneratedReads.freeze(args...;options...)
settle_generated_reads!(args...;options...)=GeneratedReads.settle!(args...;options...)
