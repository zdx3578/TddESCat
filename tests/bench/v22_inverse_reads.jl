# Independent scalar solver. Only shifts from an actual positive
# witness and a matching source cell can survive the first equation.
module InverseReads
import CodecZlib, JSON
const Point=Tuple{Int,Int}
const Command=NTuple{3,Int}
struct Snapshot
    frame::Matrix{UInt8}
    sites::Dict{Int,Vector{Point}}
end

function snapshot(raw)
    h=length(raw)
    1<=h<=64 || error("Bad height")
    w=length(first(raw))
    1<=w<=64 && all(r->length(r)==w,raw) || error("Bad width")
    data=Matrix{UInt8}(undef,h,w)
    for y in 1:h,x in 1:w
        v=raw[y][x]
        v isa Integer && !(v isa Bool) || error("Bad value")
        data[y,x]=v
    end
    Snapshot(data,Dict{Int,Vector{Point}}())
end

function positions(a::Snapshot,role::Int)
    get!(a.sites,role) do
        Point[(x,y) for y in axes(a.frame,1) for x in axes(a.frame,2) if a.frame[y,x]==role]
    end
end
struct Receipt
    event::String
    before::Snapshot
    after::Snapshot
end
site(a,p)=size(a.frame,2)*(p[2]-1)+p[1]
function coord(a,n)
    1<=n<=length(a.frame) || error("Missing site")
    y,x=divrem(n-1,size(a.frame,2))
    (x+1,y+1)
end
function readat(a,p)
    x,y=p
    checkbounds(Bool,a.frame,y,x) ? Int(a.frame[y,x]) : -1
end

function valid(row,offset,old,value)
    for p in positions(row.before,old)
        (readat(row.before,p.+offset)==value)==(readat(row.after,p)==value) || return false
    end
    true
end

function fit(rows,shape,old,value)
    old!=value && 0<=old<=255 && 0<=value<=255 || error("Missing typed change")
    choices=Point[]
    positive=negative=third=created=split=rechecked=rejected=nothing
    for (t,r) in pairs(rows)
        size(r.before.frame)==size(r.after.frame)==shape || error("Changed interval")
        points=positions(r.before,old)
        hit=other=false
        fresh=isnothing(positive)
        for p in points
            result=readat(r.after,p)
            if result==value
                if isnothing(positive)
                    positive=(r.event,site(r.before,p),result)
                    # Enumerating source cells in row order also orders the
                    # signed displacement vectors by vertical then horizontal.
                    append!(choices,(q.-p for q in positions(r.before,value)))
                end
                hit=true
            else
                other=true
                isnothing(negative) && (negative=(r.event,site(r.before,p),result))
                if result!=old && isnothing(third)
                    third=(r.event,site(r.before,p),result)
                end
            end
        end
        if isnothing(split) && !isnothing(positive) && !isnothing(negative)
            split=r.event
        end
        isnothing(positive) && continue
        count=length(choices)
        if fresh
            filter!(offset->all(i->valid(rows[i],offset,old,value),1:t),choices)
        else
            filter!(offset->valid(r,offset,old,value),choices)
        end
        if fresh || length(choices)!=count
            created=r.event
            rechecked=nothing
        elseif !isempty(choices) && hit && other && split!=r.event && isnothing(third) && isnothing(rechecked)
            rechecked=r.event
        end
        isempty(choices) && isnothing(rejected) && (rejected=r.event)
    end
    count=isnothing(positive) ? nothing : length(choices)
    (;prior=old,target=value,observed=length(rows),positive,negative,third,created,split,rechecked,rejected,
        count,offsets=isnothing(positive) ? nothing : choices,shape)
end

function decide(proof,frame,n)
    !isnothing(proof.rejected) && return "inconsistent"
    isnothing(proof.split) && return "no_split"
    p=coord(frame,n)
    agrees=opposes=false
    for offset in proof.offsets
        found=readat(frame,p.+offset)
        found<0 && return "outside"
        if found==proof.target
            agrees=true
        else
            opposes=true
        end
    end
    !opposes && return "agrees"
    agrees && return "ambiguous"
    !isnothing(proof.third) ? "other_values" : "restore"
end

realint(v)=v isa Integer && !(v isa Bool)
function freeze(rows,frame,requests)
    answers=NamedTuple[]
    proofs=NamedTuple[]
    active=Dict{Point,Int}()
    claimed=BitSet()
    for item in requests
        length(item)==2 && all(realint,item) || error("Bad target")
        n,target=Int.(item)
        0<=target<=255 || error("Out of range")
        n in claimed && error("Duplicate request")
        push!(claimed,n)
        prior=readat(frame,coord(frame,n))
        prior==target && continue
        index=get!(active,(prior,target)) do
            push!(proofs,fit(rows,size(frame.frame),prior,target))
            length(proofs)
        end
        proof=proofs[index]
        reason=decide(proof,frame,n)
        rechecked=reason=="restore" && !isnothing(proof.rechecked)
        push!(answers,(;site=n,prior,target,reason,rechecked))
    end
    (;answers,proofs,authority=false)
end

function solve(stream,sink)
    history=Dict{Command,Vector{Receipt}}()
    known=Set{String}()
    pending=picture=nothing
    paid=0
    for line in eachline(stream)
        msg=JSON.parse(line)
        op=msg["op"]
        if op=="start"
            isnothing(pending) || error("Truncated interval")
            empty!(history)
            picture=snapshot(msg["frame"])
        elseif op=="issue"
            isnothing(pending) && !isnothing(picture) || error("Unbound issuance")
            length(msg["command"])==3 && all(realint,msg["command"]) || error("Bad command type")
            pending=Tuple(Int.(msg["command"]))
            targets=msg["targets"]
            1<=pending[1]<=7 && (pending[1]!=7 || isempty(targets)) &&
                (pending[1]==6 ? all(i->0<=i<64,pending[2:3]) : pending[2:3]==(-1,-1)) || error("Bad command")
            verdict=isempty(targets) ? nothing : freeze(get(history,pending,Receipt[]),picture,targets)
            println(sink,JSON.json((;step=paid+1,command=pending,verdict)))
        elseif op=="close"
            !isnothing(pending) || error("No open command")
            id=msg["event"]
            id isa AbstractString && !isempty(id) || error("Missing receipt")
            id in known && error("Reused event")
            push!(known,id)
            actual=snapshot(msg["frame"])
            if msg["continuous"]
                pending[1]!=7 && size(picture.frame)==size(actual.frame) || error("Boundary in observations")
                push!(get!(Vector{Receipt},history,pending),Receipt(id,picture,actual))
            else
                empty!(history)
            end
            paid+=1
            pending=nothing
            picture=actual
        else
            error("Unknown study message")
        end
    end
    isnothing(pending) || error("No final receipt")
    paid
end

function run(input,output)
    ispath(output) && error("Use a fresh output")
    stream=CodecZlib.GzipDecompressorStream(open(input))
    try
        open(output,"w") do sink
            println("verified input actions ",solve(stream,sink))
        end
    finally
        close(stream)
    end
end
end

if abspath(PROGRAM_FILE)==@__FILE__
    InverseReads.run(ARGS...)
end
