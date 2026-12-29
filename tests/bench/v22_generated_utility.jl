"""Compare two proposal methods over exactly the same admitted, historical opportunities.

The next outcome and paid command enter only after the two candidates
have been printed. The branch that restores all repeated measurements
differs solely by removal of previous observed first-use receipts.
"""
module UtilityStudy
using TddESCat
const T=TddESCat
const N=T.NativeActionCategory
const G=T.GeneratedRoutes
const D=T.GeneratedReads
const A=T.AdjacentEffects

function observation(row)
    frames=[permutedims(reshape(hex2bytes(frame),64,64)) for frame in row["frames"]]
    T.PublicObservation("anonymous","episode",frames,row["state"],row["levels"],row["win"],
        G.action(Tuple(Int.(row["command"]))),Int.(row["menu"]),row["reset"])
end

function emit(result)
    println(T.JSON.json(result))
    flush(stdout)
end
function preview(route,commands,d,reference,remaining)
    base=(;action=G.action(reference),reason="coverage")
    ar=T.task_arbitration(base,nothing,nothing,nothing,nothing;program=false,conditional=false,
        continuing_contact=false,object_probes=false,generated_offers=route.offers,
        compatible_service_votes=true,source_routes=true)
    issue=G.freeze(route,ar)
    arb=(;ar.choice,ar.candidates,ar.source_replay,ar.served,ar.ranking_ready,ar.ready,
         remaining_actions=remaining,service_vote_version=1)
    (;ar.choice.action,before_ref=route.before,generated_route=issue,task_arbitration=arb,
        generated_reads=(;anchor=d.anchor,reads=T.discovery_reads(d)),
        candidates=[(;action=G.action(c)) for c in commands])
end
function replay()
    returns=ARGS==["handoffs"]
    first=T.parse_json(readline())
    book=G.Memory()
    d=D.History()
    obs=observation(first["initial"])
    D.begin!(d,first["event"],last(obs.frames))
    for line in eachline(stdin)
        request=T.parse_json(line)
        N.begin_dispatch!()
        before=d.before
        G.align!(book,d.anchor)
        commands=G.Command[Tuple(Int.(a)) for a in request["commands"]]
        remaining=Int(request["remaining"])
        standard=Tuple(Int.(request["base"]))
        standard in commands || error("Unadmitted reference action")
        forecasts=T.discovery_forecasts(d,obs,before,commands)
        needs=remaining>1 ? T.discovery_requirements(d,obs,before) : ()
        build(memory,assess=false)=G.prepare(memory,obs,before,commands,forecasts,needs,remaining;
            observations=d.samples,assess_returns=assess)
        active=build(book,returns)
        if returns
            nonempty=any(hasproperty(t,:result) for t in values(book.stats))
            compare=nonempty && !isnothing(active.offer) && active.offer.kind=="prepare"
            other=compare ? build(book) : active
            if request["version"]==3
                original=other
            else
                legacy=deepcopy(book)
                empty!(legacy.opportunities)
                request["version"]==1 && empty!(legacy.returned)
                original=build(legacy)
            end
        else
            ablated=deepcopy(book)
            empty!(ablated.opportunities)
            compare=!isempty(active.rested)
            other=compare ? build(ablated) : active
            original=other
            if request["version"]==1 && !isempty(ablated.returned)
                empty!(ablated.returned)
                original=build(ablated)
            end
        end
        branch=!compare ? nothing :
            (;with=preview(active,commands,d,standard,remaining),
              without=preview(other,commands,d,standard,remaining))
        scope=isnothing(original.offer) ? nothing : original.offer.scope
        emit((;before,scope,original.rebind,plans=length(original.plans),
              experiments=length(original.experiments),branch))
        # This payment is absent while the paired proposals above are constructed.
        payment=T.parse_json(readline())
        next=observation(payment["response"])
        selected=T.action_key(next.action)
        event=payment["event"]
        arrived=Dict("event_id"=>event,"before_ref"=>before,"action"=>next.action,"completion"=>"confirmed")
        entered=(;event=Dict("event_id"=>before),observation=obs)
        projections=[(;command=r.command,r.before,r.effects) for r in forecasts if r.command==selected]
        length(projections)==1 || error("Original action lost its projection")
        order=(;version=returns ? 4 : 3,before,selected,served=payment["served"],question=payment["question"],
            original.offer,predictions=projections)
        result=G.settle!(book,order,entered,(;event=arrived,observation=next))
        result.boundary=="continuous" || error("Opening study crossed an episode boundary")
        delta=A.action_frame_diff(event,before,selected,last(obs.frames),next.frames)
        D.advance!(d,delta)
        obs=next
        emit(result)
    end
end
N.with_backend(replay,N.contract())
end
