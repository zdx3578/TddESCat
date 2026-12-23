# Project a new reader onto the real sequence without replaying the solver.
include("v21_order_knowledge.jl")

function response_capture(io,public,limit)
    game=pinned_source(public)
    index=T.DependencyIndex()
    groups=Dict{String,Union{Nothing,String}}()
    prior=contract=nothing
    calls=samples=0
    function send(kind,payload)
        println(io,T.JSON.json((;kind,game,payload)))
        flush(io)
    end
    send(:game,(;limit))
    function before(q)
        q.action["id"]==0 && return
        contract=T.freeze_exact_response(index,prior,q.before,q.action)
        send(:before,(;q.before,q.action,contract))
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
        forecast=isnothing(contract) ? nothing : contract.prediction
        paid=T.settle_exact_response!(index,prior,obs,event,groups,forecast;
            parts=T.frame_regions(last(prior.frames)))
        paid==T.settle_exact_response!(index,prior,obs,event,groups,forecast) || error("Response replay differed")
        calls+=1
        samples+=hasproperty(paid,:id)
        send(:after,(;event=e,paid))
        prior=obs
        contract=nothing
    end
    println(T.JSON.json((;game,calls,samples)))
    flush(stdout)
end

function response_captures(out,spec)
    !ispath(out) || error("Refusing to overwrite observations")
    plan=T.read_json(spec)
    open(out,"w") do io
        println(io,T.JSON.json((;kind=:inputs,spec=T.content_hash(read(spec)))))
        for public in plan["targets"]
            response_capture(io,public,plan["limit"])
        end
    end
end

abspath(PROGRAM_FILE)==(@__FILE__) && response_captures(ARGS...)
