# Inspect every available position question before opening the command's
# reply. Any unissued experiment stays a proposal, even on a matching role.
include(joinpath(@__DIR__,"..","julia","audit_partial_public_queries.jl"))
const POSITION_CONFIG=TOML.parsefile(joinpath(ROOT,"config/v21_role_vectors.toml"))["functions"]

function position_prefix(public,limit)
    game=pinned_source(public)
    println(T.JSON.json((;kind="prefix",game,public,limit)))
    bank=baseline=prior=nothing
    actions=opportunities=initialized=0
    function propose(q)
        (isnothing(prior) || !T.guard_command(q.action["id"])) && return
        actions+=1
        obs=prior.observation
        6 in obs.available_actions || return
        opportunities+=1
        # Both routes see the entire public menu. Neither gets the chosen
        # click, the confirmed outcome or the next event reference.
        # Alternate call order. The direct control never maintains a spectrum.
        if isodd(opportunities)
            a=@timed T.position_reviews(bank,obs,q.before;method=:spectral)
            b=@timed T.position_reviews(baseline,obs,q.before;method=:direct)
        else
            b=@timed T.position_reviews(baseline,obs,q.before;method=:direct)
            a=@timed T.position_reviews(bank,obs,q.before;method=:spectral)
        end
        length(a.value)==length(b.value) || error("Different source populations")
        trace=NamedTuple[]
        for (left,right) in zip(a.value,b.value)
            (;scope,origin,training,proposal,action,reads,legal)=left
            left.scope==right.scope && left.training==right.training && left.legal==right.legal && left.evaluated==right.evaluated &&
                left.action==right.action && reads==right.reads || error("Frequency proposal differs from the direct kernel")
            isnothing(proposal) || isapprox(proposal.lower,right.proposal.lower,atol=1e-9) ||
                error("Position gap changed")
            # The exact prediction is queried only after every position
            # proposal has been made. The prior grid still excludes this event.
            exact=if q.action["id"]==6
                point=(q.action["x"],q.action["y"]) .- origin
                T.exact_position(bank.fields[scope],point)
            end
            push!(trace,(;scope,origin,training,proposal,action,reads,legal,left.evaluated,left.collapsed,exact))
        end
        cost(t)=(;t.time,t.bytes,t.gctime)
        println(T.JSON.json((;kind="trial",q.before,trace,spectral=cost(a),direct=cost(b))))
    end
    maintenance=reference_time=0.0
    allocated=reference_bytes=0
    each_receipt(public,limit;before_action=propose) do entry
        current=entry.observation
        current.game_id==game || error("Position source changed")
        if isnothing(prior)
            current.action["id"]==0 || error("Uninitialized position source")
            bank=T.PositionBank(game,entry.event["event_id"],POSITION_CONFIG)
            baseline=T.PositionBank(game,entry.event["event_id"],POSITION_CONFIG)
        else
            if isodd(actions)
                t=@timed T.update_positions!(bank,prior.observation,entry)
                d=@timed T.update_positions!(baseline,prior.observation,entry)
            else
                d=@timed T.update_positions!(baseline,prior.observation,entry)
                t=@timed T.update_positions!(bank,prior.observation,entry)
            end
            d.value==t.value && isempty(baseline.fields) || error("Reference changed")
            reference_time+=d.time
            reference_bytes+=d.bytes
            maintenance+=t.time
            allocated+=t.bytes
        end
        prior=entry
    end
    bank.records==baseline.records && bank.witnesses==baseline.witnesses || error("Divergent inputs")
    initialized=length(bank.fields)
    println(T.JSON.json((;kind="end",game,actions,opportunities,initialized,maintenance,allocated,reference_time,reference_bytes)))
    flush(stdout)
end

if abspath(PROGRAM_FILE)==(@__FILE__)
    for p in ARGS[2:end]
        position_prefix(p,parse(Int,ARGS[1]))
    end
end
