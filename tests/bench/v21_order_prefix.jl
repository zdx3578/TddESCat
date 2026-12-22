# Reads paid public prefixes only. The callback declared below runs on the
# request body, before checked_receipt opens its response.
include(joinpath(@__DIR__,"..","julia","audit_partial_public_queries.jl"))

function visit_order_prefix(public,limit;propose=identity,receive=(p,r)->nothing)
    game=pinned_source(public)
    history=previous=pending=proposal=nothing
    function before(q)
        pending=proposal=nothing
        T.guard_command(q.action["id"]) || return
        pending=T.preaction_orders(history,previous.observation,q.action,q.before)
        proposal=propose(pending)
    end
    actions=boundaries=roles=0
    each_receipt(public,limit;before_action=before) do entry
        obs=entry.observation
        obs.game_id==game || error("Unpinned game in receipt")
        if isnothing(history)
            obs.action["id"]==0 || error("Missing initialization")
            history=T.RebindingHistory(game,entry.event["event_id"])
        else
            rows=T.settle_role_orders!(history,pending,previous.observation,entry)
            if !isnothing(pending)
                actions+=1
                roles+=length(rows)
                receive(proposal,rows)
            else
                boundaries+=1
            end
        end
        previous=entry
    end
    return (;game,actions,roles,boundaries)
end

function role_prefix(limit,paths)
    for public in paths
        measured=@timed visit_order_prefix(public,limit)
        println(T.JSON.json((;measured.value...,measured.time,measured.bytes)))
        flush(stdout)
    end
end
abspath(PROGRAM_FILE)==(@__FILE__) && role_prefix(parse(Int,ARGS[1]),ARGS[2:end])
