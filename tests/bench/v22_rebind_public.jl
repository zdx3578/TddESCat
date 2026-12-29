"""Restore exactly the surviving signed suffix. No answer or game name is available at issue."""
module PublicRebinding
include("v22_rebind_archive.jl")
const R=RebindArchive
const D=R.D
const N=R.N
const T=R.T
const P=R.P
const A=R.A
const G=R.G

function restore!(d,q)
    G.begin!(d,q["event"],only(R.frames(q["surface"])))
    for item in q["samples"]
        P.matching(item,("event","command","surface"))
        c=Tuple(Int.(item["command"]))
        G.legal(c) || error("Invalid surviving command")
        windows=R.frames(item["surface"])
        G.advance!(d,A.action_frame_diff(item["event"],d.before,c,d.frame,windows))
    end
    reads=G.source_ids(d)
    allunique(reads) || error("Repeated public observation")
    reads
end

function serve(native)
    d=G.History()
    pending=nothing
    steps=0
    for line in eachline(stdin)
        q=T.parse_json(line)
        if q["op"]=="restore"
            P.matching(q,("op","event","surface","samples"))
            isnothing(pending) || error("Restore over an unanswered request")
            N.begin_dispatch!()
            cost,reads=D.measure(()->restore!(d,q))
            P.emit((;reads,native,cost))
        elseif q["op"]=="ask"
            P.matching(q,("op","command","source"))
            !isempty(d.before) && isnothing(pending) || error("Out-of-order request")
            N.begin_dispatch!()
            command=Tuple(Int.(q["command"]))
            plan=R.old_input(q["source"],command)
            cost,claim=D.measure(()->G.rebind_terminal(d,plan,()))
            pending=(;command,claim)
            P.emit((;claim,cost))
        elseif q["op"]=="close"
            P.matching(q,("op","event","surface","continuous"))
            !isnothing(pending) || error("Missing request")
            event=q["event"]
            windows=R.frames(q["surface"])
            active=q["continuous"]::Bool
            image=active ? last(windows) : nothing
            index=T.DependencyIndex()
            claim=pending.claim
            cost,result=D.measure(()->G.close_rebindings!(index,claim,image,event))
            probe,refs=D.measure(()->R.revoked(index,claim,result))
            P.emit((;result,cost,probe,revoked=refs))
            if active
                G.advance!(d,A.action_frame_diff(event,d.before,pending.command,d.frame,windows))
            else
                d=G.History()
            end
            pending=nothing
            steps+=1
        elseif q["op"]=="done"
            P.matching(q,("op",))
            isnothing(pending) || error("Unclosed public request")
            P.emit((;steps,))
            return
        else
            error("Unknown public request")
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
