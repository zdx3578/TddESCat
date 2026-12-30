"""One-step, prefix-only proposal experiment. Only the historic vote is paid."""
module PurposeReplay
using TddESCat
const T=TddESCat
const N=T.NativeActionCategory
const G=T.GeneratedRoutes
const D=T.GeneratedReads
const A=T.AdjacentEffects
include("v22_conditional_ballot.jl")

function observation(row)
    frames=[permutedims(reshape(hex2bytes(frame),64,64)) for frame in row["frames"]]
    T.PublicObservation("anonymous","episode",frames,row["state"],row["levels"],row["win"],
        G.action(Tuple(Int.(row["command"]))),Int.(row["menu"]),row["reset"])
end

function emit(result)
    println(T.JSON.json(result))
    flush(stdout)
end

# The single-row native construction only serializes the offer. Its ballot
# and winner are discarded. The member rejoins the full historical round in
# the independent auditor before measuring the counterfactual command.
function ballot_row(route,commands)
    isnothing(route.offer) && return nothing
    base=(;action=G.action(first(commands)),reason="coverage")
    ar=T.task_arbitration(base,nothing,nothing,nothing,nothing;program=false,conditional=false,
        continuing_contact=false,object_probes=false,generated_offers=route.offers,
        compatible_service_votes=true,source_routes=true)
    only(p for p in ar.candidates if hasproperty(p,:generated_probe))
end

function episode(initial)
    book=G.Memory()
    d=D.History()
    groups=Dict{String,String}()
    obs=observation(initial["initial"])
    D.begin!(d,initial["event"],last(obs.frames))
    for line in eachline(stdin)
        request=T.parse_json(line)
        haskey(request,"end") && return
        N.begin_dispatch!()
        before=d.before
        G.align!(book,d.anchor)
        version=request["version"]
        version in (1,2,3) || error("Unsupported historical ballot")
        version<3 && empty!(book.opportunities)
        version<2 && empty!(book.returned)
        commands=G.Command[Tuple(Int.(a)) for a in request["commands"]]
        remaining=Int(request["remaining"])
        forecasts=T.discovery_forecasts(d,obs,before,commands)
        needs=remaining>1 ? T.discovery_requirements(d,obs,before) : ()
        build(;kwargs...)=G.prepare(book,obs,before,commands,forecasts,needs,remaining;
            observations=d.samples,kwargs...)
        old=build()
        alternate=nothing
        if !isnothing(old.offer) && old.offer.kind=="prepare"
            mode=get(request,"conditional",false) ? G.conditional_context : G.purpose_context
            context=mode(groups,[Tuple(Int.(h)) for h in request["protected"]])
            trial=build(;purpose=context)
            trial.reads==old.reads || error("Used a different prefix")
            alternate=(;trial.purpose,trial.offer,row=ballot_row(trial,commands))
        end
        output=(;before,anchor=d.anchor,old.offer,old.rebind,old.joins,old.reads,
                 plans=length(old.plans),experiments=length(old.experiments),alternate,
                 row=ballot_row(old,commands))
        if get(request,"coverage",false)
            output=merge(output,(;ballot=coverage_ballot(old,commands,remaining)))
        end
        emit(output)
        payment=T.parse_json(readline())
        while haskey(payment,"exclude")
            !isnothing(alternate) && !isnothing(alternate.offer) || error("No qualification to withdraw")
            removed=Set{String}(payment["exclude"])
            issubset(removed,keys(groups)) || error("Future or unrelated qualification")
            admitted=Dict(k=>v for (k,v) in groups if k ∉ removed)
            revised=build(;purpose=mode(admitted,context.holds))
            old.reads==revised.reads || error("Withdrawal changed M2's prefix")
            emit((;revised.purpose,revised.offer,row=ballot_row(revised,commands)))
            payment=T.parse_json(readline())
        end
        next=observation(payment["response"])
        selected=T.action_key(next.action)
        event=payment["event"]
        arrived=Dict("event_id"=>event,"before_ref"=>before,"action"=>next.action,"completion"=>"confirmed")
        entered=(;event=Dict("event_id"=>before),observation=obs)
        rows=selected in commands ? forecasts : T.discovery_forecasts(d,obs,before,[selected])
        projections=[(;command=r.command,r.before,r.effects) for r in rows if r.command==selected]
        length(projections)==1 || error("Original action lost its projection")
        order=(;version,before,selected,served=payment["served"],question=payment["question"],
            old.offer,predictions=projections)
        result=G.settle!(book,order,entered,(;event=arrived,observation=next))
        if result.boundary=="continuous"
            delta=A.action_frame_diff(event,before,selected,last(obs.frames),next.frames)
            D.advance!(d,delta)
            group=payment["confirmation"]
            isnothing(group) || (groups[event]=group)
        else
            empty!(groups)
            D.begin!(d,event,last(next.frames))
        end
        obs=next
        emit(result)
    end
end

function replay()
    for line in eachline(stdin)
        episode(T.parse_json(line))
    end
end

N.with_backend(replay,N.contract())
end
