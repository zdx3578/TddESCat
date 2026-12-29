"""Read only a supplied public prefix, replay paid stages and freeze one new proposal.

The reference action is supplied by the archive (or a separate coverage rule
after the archive fork). Neither endpoint of a new comparison reaches Julia
until its precommitment has been written and both HTTP probes have run.
"""
module GeneratedPrefix
using TddESCat
const T=TddESCat
const G=T.GeneratedRoutes
const D=T.GeneratedReads
const A=T.AdjacentEffects
const N=T.NativeActionCategory

function observation(row)
    frames=[permutedims(reshape(hex2bytes(frame),64,64)) for frame in row["frames"]]
    T.PublicObservation("anonymous","episode",frames,row["state"],row["levels"],row["win"],
        G.action(Tuple(Int.(row["command"]))),Int.(row["menu"]),row["reset"])
end

function offer(d,book,before,obs,base)
    N.begin_dispatch!()
    G.align!(book,d.anchor)
    commands=G.Command[(a,-1,-1) for a in obs.available_actions if 1<=a<=5]
    if 6 in obs.available_actions
        append!(commands,(s.command for s in d.samples if first(s.command)==6))
        first(base)==6 && push!(commands,base)
        unique!(commands)
    end
    base in commands || error("Reference is outside the legal prefix")
    predictions=T.discovery_forecasts(d,obs,before,commands)
    needs=T.discovery_requirements(d,obs,before)
    route=G.prepare(book,obs,before,commands,predictions,needs,3;observations=d.samples)
    baseline=(;action=G.action(base),reason="coverage")
    ar=T.task_arbitration(baseline,nothing,nothing,nothing,nothing;program=false,
        conditional=false,continuing_contact=false,object_probes=false,
        generated_offers=route.offers,compatible_service_votes=true,source_routes=true)
    issue=G.freeze(route,ar)
    item=(;ar.choice.action)
    contracts=T.freeze_question_contracts(ar,item,before,(),nothing)
    arb=(;ar.choice,ar.candidates,ar.source_replay,ar.served,contracts)
    (;item.action,before_ref=before,generated_route=issue,
        candidates=[(;action=G.action(c)) for c in commands],task_arbitration=arb,
        generated_reads=(;anchor=d.anchor,reads=T.discovery_reads(d)))
end

function replay(request)
    inputs=request["prefix"]
    d=D.History()
    book=G.Memory()
    current=observation(first(inputs))
    D.begin!(d,"e0",last(current.frames))
    results=NamedTuple[]
    pending=nothing
    ablation=nothing
    function advance!(next)
        event="e$(length(d.samples)+1)"
        diff=A.action_frame_diff(event,d.before,T.action_key(next.action),last(current.frames),next.frames)
        D.advance!(d,diff)
        current=next
    end
    for row in Iterators.drop(inputs,1)
        advance!(observation(row))
    end
    for stage in request["branch"]
        prefix=d.before
        decision=offer(d,book,prefix,current,Tuple(Int.(stage["reference"])))
        if !haskey(stage,"issued")
            stage===last(request["branch"]) || error("An unissued stage has no successor")
            pending=decision
            if get(stage,"ablate_returns",false)
                without=deepcopy(book)
                empty!(without.returned)
                ablation=offer(d,without,prefix,current,Tuple(Int.(stage["reference"])))
            end
            break
        end
        next=observation(stage["issued"])
        event=Dict("event_id"=>"e$(length(d.samples)+1)","before_ref"=>prefix,
            "action"=>next.action,"completion"=>"confirmed")
        before=(;event=Dict("event_id"=>prefix),observation=current)
        result=G.settle!(book,decision.generated_route,before,(;event,observation=next))
        check=(;generated_route=result,read_events=decision.generated_route.reads)
        push!(results,(;decision,check))
        advance!(next)
    end
    (;results,pending,ablation)
end

N.with_backend(N.contract()) do
    for line in eachline(stdin)
        println(T.JSON.json(replay(T.parse_json(line))))
        flush(stdout)
    end
end
end
