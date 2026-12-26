"""Target-bound questions about reciprocal public effects. No action grant is imported."""
module V22Transfer
using ..TddESCat: NativeActionCategory, AdjacentEffects, content_hash, parse_json
import JSON

const Point=NTuple{2,Int}
const Command=AdjacentEffects.Command
const Edit=AdjacentEffects.Edit
const Row=NTuple{5,Int}
const Role=Tuple{Int,Int,Vector{Point}}
const Image=Matrix{UInt8}
const ACTIVE=Base.ScopedValues.ScopedValue{Any}(nothing)

# GAP owns the role, partial action and membership tests. The bridge keeps
# the original event identities, and never sends them to the finite kernel.
function ask(mode,rows;head=(),table=Row[])
    isempty(rows) && error("Missing role evidence")
    worker=NativeActionCategory.CHANNEL[]
    isnothing(worker) && error("No live transfer kernel")
    request=IOBuffer()
    println(request,"40 ",length(rows))
    println(request,mode)
    isempty(head) || println(request,join(head,' '))
    isempty(table) || println(request,join(Iterators.flatten(table),' '))
    println(request,join(Iterators.flatten(rows),' '))
    NativeActionCategory.exchange(worker,request,"transfer")
end

struct Binding
    before::String
    event::String
    command::Command
    u::Int
    v::Int
    delta::Point
    members::Vector{Point}
    role::Role
end

function discover(original,result,before,event,command,edits=AdjacentEffects.edits(original,result))
    isempty(edits) && return Binding[]
    counts=zeros(Int,256)
    for c in result
        counts[Int(c)+1]+=1
    end
    observations=[(x,y,u,v,counts[u+1],counts[v+1]) for (x,y,u,v) in edits]
    reply=ask(4,observations)
    out=Binding[]
    i=0
    while i<length(reply)
        u,v,dx,dy,n=reply[i+1:i+5]
        i+=5
        n>0 || error("Missing role member")
        members=Point[edits[j][1:2] for j in view(reply,i+1:i+n)]
        issorted(members) && allunique(members) || error("Unordered target members")
        i+=n
        key=(u,v,[p.-first(members) for p in members])
        push!(out,Binding(before,event,command,u,v,(dx,dy),members,key))
    end
    out
end

mutable struct History
    previous::String
    recent::Vector{Binding}
    local_roles::Dict{Tuple{Command,Role},Binding}
    atoms::Vector{NamedTuple}
end
History()=History("",Binding[],Dict(),NamedTuple[])

function cut!(h::History)
    h.previous=""
    empty!(h.local_roles)
    h.recent=Binding[]
    nothing
end

function readings(grid,member::Binding)
    dx,dy=member.delta
    sample(x,y)=checkbounds(Bool,grid,y+1,x+1) ? Int(grid[y+1,x+1]) : -1
    # No answer colour is part of an input question. Off-image and public
    # colour zero are separate values on every orientation.
    [(sample(x,y),sample(x+dx,y+dy),sample(x-dy,y+dx),sample(x-dx,y-dy),sample(x+dy,y-dx))
        for (x,y) in member.members]
end

function bind(member::Binding,witness::Binding,frame;table=Row[],live=true)
    command=witness.command
    header=(Int(command[1]==6),Int(command==member.command),member.delta...,witness.delta...,
            member.u,member.v,witness.u,witness.v,Int(live),length(table))
    inputs=[(p...,q...,r...) for (p,q,r) in zip(member.members,witness.members,readings(frame,member))]
    length(inputs)==length(member.members)==length(witness.members) || error("Incomplete member binding")
    reply=ask(2,inputs;head=header,table)
    status,wrong,blank,turn,mask,value,agreement=reply[1:7]
    wrong==6 && blank in (2,6,7,8) && status in 1:9 &&
        length(reply)==7+(status==1 ? 8*length(inputs) : 0) || error("Invalid native transfer controls")
    key=(header[1],header[2],turn,mask)
    changes=sort!(Edit[ntuple(i->reply[j+i],4) for j in 7:4:length(reply)-4])
    (;key,status,wrong,blank,value,agreement,changes)
end

function answer(member::Binding,mask,frame)
    only(ask(3,readings(frame,member);head=(mask,member.u,member.v)))
end

function observations(h::History,frame,command)
    readings=NamedTuple[]
    for member in h.recent
        witness=get(h.local_roles,(command,member.role),nothing)
        isnothing(witness) && continue
        query=bind(member,witness,frame)
        query.status==2 || continue
        push!(readings,(;member,witness,query.key))
    end
    readings
end

# Read the entire question before the response. A boundary discards the
# temporary correspondence, but never rewrites a sealed earlier observation.
function advance!(h::History,original,result,before,event,command;sequence=nothing)
    h.previous==before || cut!(h)
    frozen=observations(h,original,command)
    for (;member,witness,key) in frozen
        row=(key...,answer(member,key[4],result))
        push!(h.atoms,(;start=member.before,before,event,command,origin=witness.before,
            witness=witness.event,u=member.u,v=member.v,members=member.members,row))
    end
    changes=AdjacentEffects.edits(original,result)
    h.recent=discover(original,result,before,event,command,changes)
    isnothing(sequence) || observe_sequence!(sequence,changes,before,event,command)
    for member in h.recent
        h.local_roles[(command,member.role)]=member
    end
    h.previous=event
    nothing
end

function fit(rows::Vector{Row})
    isempty(rows) && return (;table=Row[],conflicts=Int[])
    verdict=ask(1,rows)
    length(verdict)==2*length(rows) || error("Lost source rows")
    table=Set{Row}()
    conflicts=Int[]
    for (i,r) in pairs(rows)
        value,peer=verdict[2*i-1:2*i]
        (peer==0 ? value==r[5] : value==0 && 1<=peer<=length(rows) &&
            rows[peer][1:4]==r[1:4] && rows[peer][5]!=r[5]) || error("Invalid source obstruction")
        push!(conflicts,peer)
        push!(table,(r[1:4]...,value))
    end
    frozen=sort!(collect(table))
    allunique(x->x[1:4],frozen) || error("Inconsistent source image")
    (;table=frozen,conflicts)
end

family(game)=content_hash(first(split(game,'-')))
digest(rows)=content_hash(JSON.json(rows))

# The solver receives only this finite prior and a commitment to each original
# supplier. Its own family must be absent, including other revisions of it.
function seal(target,games,records;arm)
    arm in ("cold","sealed") || error("Unknown transfer comparison")
    rows=Row[]
    sources=NamedTuple[]
    if arm=="sealed"
        for game in games
            family(game)==family(target) && continue
            cases=records[game]
            proof=[[r.start,r.before,r.event,r.command,r.origin,r.witness,r.u,r.v,r.members,r.row] for r in cases]
            push!(sources,(;family=family(game),evidence=digest(proof),size=length(cases)))
            append!(rows,(r.row for r in cases))
        end
        isempty(sources) && error("Transfer requires an independent source")
    end
    allunique(s->s.family,sources) || error("Duplicate source family")
    plan=fit(rows)
    packet=(;version=1,arm,target=family(target),sources,plan.table)
    (;packet,plan.conflicts)
end

function validate(packet,game)
    Set(keys(packet))==Set(["version","arm","target","sources","table"]) &&
        packet["version"]===1 && packet["arm"] in ("cold","sealed") &&
        packet["target"]==family(game) || error("Changed target identity or transfer protocol")
    sources=packet["sources"]
    table=packet["table"]
    cold=packet["arm"]=="cold"
    sources isa Vector && table isa Vector && length(table)<=240 &&
        isempty(sources)==cold && (!cold || isempty(table)) || error("Invalid transfer experiment arm")
    for s in sources
        Set(keys(s))==Set(["family","size","evidence"]) &&
            s["size"] isa Int && s["size"]>=0 && s["family"]!=family(game) &&
            all(k->s[k] isa String && occursin(r"^[0-9a-f]{64}\z",s[k]),("family","evidence")) ||
            error("Unsealed or leaked transfer source")
    end
    allunique(s->s["family"],sources) || error("Duplicate transfer supplier")
    rows=Row[]
    for r in table
        r isa Vector && length(r)==5 && all(x->x isa Int,r) &&
            r[1] in 0:1 && r[2] in 0:1 && r[3] in 0:3 && r[4] in 1:15 && r[5] in 0:6 &&
            (!(r[5] in 1:4) || !iszero(r[4] & (1<<(r[5]-1)))) || error("Invalid transfer signature")
        push!(rows,Tuple(r))
    end
    issorted(rows) && allunique(r->r[1:4],rows) || error("Unbound transfer class")
    rows
end

function load_prior(path,seal,game)
    isabspath(path) && isfile(path) && !islink(path) || error("Missing transfer source")
    bytes=read(path)
    content_hash(bytes)==seal || error("Changed transfer source")
    packet=parse_json(String(bytes))
    table=validate(packet,game)
    contract=Dict("version"=>2,"library"=>seal,"arm"=>packet["arm"],"target"=>packet["target"])
    (;contract,table)
end
include("V22TransferRuntime.jl")
end
