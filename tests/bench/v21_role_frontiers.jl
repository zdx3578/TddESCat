# Project a new reader onto the real sequence without replaying the solver.
include("v21_order_knowledge.jl")

function frontier_capture(io,public,limit)
    game=pinned_source(public)
    index=T.DependencyIndex()
    groups=Dict{String,Union{Nothing,String}}()
    prior=fronts=nothing
    calls=roles=0
    function send(kind,payload)
        println(io,T.JSON.json((;kind,game,payload)))
        flush(io)
    end
    send(:game,(;limit))
    function before(q)
        q.action["id"]==0 && return
        fronts=T.frontier_forecast(index,prior,q.before,q.action)
        reads=isnothing(fronts) ? String[] : T.frontier_reads(fronts)
        send(:before,(;q.before,q.action,fronts,reads))
    end
    each_receipt(public,limit;before_action=before) do entry
        event=entry.event
        obs=entry.observation
        obs.game_id==game || error("Other game")
        if obs.action["id"]==0
            prior=obs
            return
        end
        e=event["event_id"]
        path=joinpath(public,"checks",event["command_ref"]*".json")
        coverage=isfile(path) ? get(T.read_json(path),"coverage",nothing) : nothing
        group=isnothing(coverage) ? nothing : get(coverage,"confirmation_group",nothing)
        groups[e]=group
        paid=T.settle_frontiers!(index,prior,obs,event,groups,fronts;
            parts=T.frame_regions(last(prior.frames)),next_parts=T.frame_regions(last(obs.frames)))
        paid==T.settle_frontiers!(index,prior,obs,event,groups,fronts) || error("Frontier replay differed")
        calls+=1
        roles+=length(paid.answers)
        send(:after,(;event=e,paid))
        prior=obs
        fronts=nothing
    end
    println(T.JSON.json((;game,calls,roles)))
    flush(stdout)
end

function frontier_captures(out,spec)
    !ispath(out) || error("Refusing to overwrite observations")
    plan=T.read_json(spec)
    open(out,"w") do io
        println(io,T.JSON.json((;kind=:inputs,spec=T.content_hash(read(spec)))))
        for public in plan["targets"]
            frontier_capture(io,public,plan["limit"])
        end
    end
end

abspath(PROGRAM_FILE)==(@__FILE__) && frontier_captures(ARGS...)
