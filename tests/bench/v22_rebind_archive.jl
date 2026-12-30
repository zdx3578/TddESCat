"""Replay secondary readers. Accept no game identity, score, action rank or next observation at issue."""
module RebindArchive
include("v22_domain_trials.jl")
const D=DomainTrial
const P=D.P
const T=D.T
const N=D.N
const G=D.G
const A=D.A

function frames(raw)
    h,w=Int.(raw["extent"])
    n=h*w
    data=hex2bytes(raw["pixels"])
    n>0 && length(data)>0 && length(data)%n==0 || error("Incomplete public windows")
    Matrix{UInt8}[permutedims(reshape(data[k:k+n-1],w,h)) for k in 1:n:length(data)]
end

function old_input(raw,c)
    rows=NamedTuple[]
    for r in raw["rows"]
        push!(rows,(;id=r["id"],prior=Int(r["prior"]),sites=Int.(r["sites"]),value=r["value"],
            status=r["status"],path=G.Guard[Tuple(Int.(p)) for p in r["path"]],
            support=Int[r["support"]...],projection=r["projection"],causes=String[r["causes"]...],
            withdrawn=String[get(r,"withdrawn",[])...]))
    end
    (;before=raw["before"],anchor=raw["anchor"],image=raw["image"],extent=Tuple(Int.(raw["extent"])),
        reads=String[raw["reads"]...],seal=raw["seal"],command=c,rows)
end

function revoked(index,claim,result)
    isempty(result.uses) && return String[]
    active=first(result.uses).status!="unknown"
    haskey(index.owners,claim.id)==active || error("Unconfirmed terminal use")
    active || return String[]
    sources=String[result.event]
    for r in claim.rows
        append!(sources,(r.caller,r.program))
        append!(sources,(claim.reads[i+1] for i in r.support))
    end
    sort!(unique!(sources))
    for ref in sources
        other=deepcopy(index)
        T.invalidate_dependents!(other,[ref])
        claim.id in other.invalid && claim.id ∉ index.invalid || error("Binding survived withdrawal")
    end
    sources
end

function serve(native)
    d=G.History()
    pending=nothing
    steps=0
    for line in eachline(stdin)
        q=T.parse_json(line)
        if q["op"]=="open"
            P.matching(q,("op","event","surface"))
            isnothing(pending) || error("Reset over an unanswered issue")
            G.begin!(d,q["event"],last(frames(q["surface"])))
            P.emit((;d.anchor,native))
        elseif q["op"]=="ask"
            P.matching(q,("op","command","source"))
            !isempty(d.before) && isnothing(pending) || error("Out-of-order issue")
            c=Tuple(Int.(q["command"]))
            N.begin_dispatch!()
            if isnothing(q["source"])
                first(c)==7 || error("Undeclared original issue")
                pending=(;c,claim=nothing)
                P.emit((;claim=nothing,cost=nothing))
                continue
            end
            old=old_input(q["source"],c)
            cost,claim=D.measure(()->G.rebind_terminal(d,old,()))
            pending=(;c,claim)
            P.emit((;claim,cost))
        elseif q["op"]=="close"
            P.matching(q,("op","event","surface","continuous"))
            !isnothing(pending) || error("Unissued terminal response")
            event=q["event"]
            windows=frames(q["surface"])
            active=q["continuous"]===true
            claim=pending.claim
            if isnothing(claim)
                !active || error("Missing active claim")
                P.emit((;result=nothing,cost=nothing,probe=nothing,revoked=String[]))
            else
                image=active ? last(windows) : nothing
                index=T.DependencyIndex()
                cost,result=D.measure(()->G.close_rebindings!(index,claim,image,event))
                probe,refs=D.measure(()->revoked(index,claim,result))
                P.emit((;result,cost,probe,revoked=refs))
            end
            if active
                G.advance!(d,A.action_frame_diff(event,d.before,pending.c,d.frame,windows))
            else
                G.begin!(d,event,last(windows))
            end
            pending=nothing
            steps+=1
        elseif q["op"]=="done"
            P.matching(q,("op",))
            isnothing(pending) && steps>0 || error("Unfinished terminal trial")
            P.emit((;steps,))
            return
        else
            error("Unexpected request")
        end
    end
    error("Missing trial end")
end

if abspath(PROGRAM_FILE)==@__FILE__
    native=N.contract()
    N.with_backend(native) do
        serve(native)
    end
end
end
