"""Rebuild only the admitted historical position reads, before each new receipt."""
module PositionSources

include(joinpath(@__DIR__,"../julia/audit_partial_public_queries.jl"))
const A=T.AdjacentEffects

function replay(public)
    game=pinned_source(public)
    cache=Ref{Any}(nothing)
    events=Dict{String,NamedTuple}()
    incremental=Ref(0)
    rebuild=Ref(0)
    counts=Dict{String,Int}()
    count!(key,n=1)=(counts[key]=get(counts,key,0)+n)
    function record(id)
        item=events[id]
        before=item.event["before_ref"]
        prior=events[before].observation
        frame=last(prior.frames)
        c=A.concrete(id,before,T.action_key(item.observation.action),frame,item.observation.frames)
        return (;change=c,prior=frame,menu=prior.available_actions,dependencies=[before,id])
    end
    function inspect(q)
        if q.action["id"]==0
            cache[]=nothing
            return
        end
        count!("actions")
        raw=read(joinpath(public,"decisions",q.id*".json"),String)
        occursin("\"position_recovery\"",raw) || return
        decision=T.JSON.parse(raw;dicttype=Dict{String,Any})
        domain=decision["operational_domain"]
        entry=events[q.before]
        s=domain["stamp"]
        s["before"]==decision["before_ref"]==q.before && q.action==decision["action"] ||
            error("Different signed position decision")
        stamp=(;before=s["before"],locked=s["locked"],menu=s["menu"],frame=s["frame"])
        allowed=[(;row=(;command=r["command"])) for r in domain["offers"] if r["admitted"]]
        admission=(;allowed,report=(;stamp,events=domain["events"]))
        records=record.(domain["events"])
        read!(n,id)=(n[]+=1;events[id])
        hot=T.position_backoff!(id->read!(incremental,id),cache,entry,admission,records)
        cold=T.position_backoff!(id->read!(rebuild,id),Ref{Any}(nothing),entry,admission,records)
        ask(bank)=T.position_readout(bank,T.position_reviews(bank,entry.observation,q.before;method=:direct))
        result=ask(hot)
        result==ask(cold) && T.JSON.parse(T.JSON.json(result);dicttype=Dict{String,Any})==decision["position_recovery"] ||
            error("Position outcome changed at "*q.id)
        T.position_backoff!(id->error("Unexpected reread of "*id),cache,entry,admission,records)===hot ||
            error("Unchanged position prefix was rebuilt")
        count!("checked")
        count!("scopes",length(result.reviews))
        count!("proposals",count(r->!isnothing(r.action),result.reviews))
        # A held-out in-place phase fault must be refused despite unchanged
        # event IDs and identical final pixels. Never edit the journal.
        trial=Ref{Any}(cache[])
        push!(last(records).change.windows,A.Edit[])
        try
            T.position_backoff!(id->events[id],trial,entry,admission,records)
            error("stale position source")
        catch err
            err isa ErrorException && err.msg=="Unbound public position evidence" && isnothing(trial[]) || rethrow()
            count!("rejected_counterexample")
        end
    end
    each_receipt(public,typemax(Int);before_action=inspect) do item
        events[item.event["event_id"]]=item
    end
    return (;public,game,counts,incremental=incremental[],rebuild=rebuild[])
end

for path in ARGS
    println("actual ",T.JSON.json(replay(path)))
    flush(stdout)
end
end
