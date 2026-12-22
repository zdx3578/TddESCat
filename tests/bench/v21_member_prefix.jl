# Read-only, causal-order test of a new reader on original public requests.
# A projection on a prior build is never a dispatch or a control permission.
include(joinpath(@__DIR__,"..","julia","audit_partial_public_queries.jl"))

function member_prefix(public,limit;revise=false,challenge=nothing,reuse=false)
    game=pinned_source(public)
    prev=forecast=nothing
    index=T.DependencyIndex()
    groups=Dict{String,Union{String,Nothing}}()
    known=Set{String}()
    rows=NamedTuple[]
    function prepare(q)
        forecast=nothing
        q.action["id"]==0 && return
        forecast=T.member_forecast(index,known,prev,q.before,q.action;revise,reuse)
        if !isnothing(challenge) && !isnothing(forecast) && hasproperty(forecast,:reopenings)
            challenge(index,known,prev,q.before,q.action,forecast)
        end
    end
    each_receipt(public,limit;before_action=prepare) do entry
        obs=entry.observation
        event=entry.event
        obs.game_id==game || error("Another game")
        if obs.action["id"]!=0
            check=T.read_json(joinpath(public,"checks",event["command_ref"]*".json"))
            check["event_ref"]==event["event_id"] || error("Not the paid check")
            groups[event["event_id"]]=check["coverage"]["confirmation_group"]
            receipt=T.settle_members!(index,prev,obs,event,groups,forecast;revise,reuse)
            for row in get(check,"phase_partitions",())
                union!(known,row["members"])
            end
            push!(rows,(;event=event["event_id"],forecast,receipt))
        end
        prev=obs
    end
    return (;game,rows)
end

function replay_members(args)
    file,limit,paths=args[1],parse(Int,args[2]),args[3:end]
    isfile(file) && error("Preserve original report")
    reuse=first(paths)=="--reuse"
    revise=reuse || first(paths)=="--revise"
    revise && popfirst!(paths)
    results=[member_prefix(path,limit;revise,reuse) for path in paths]
    for r in results
        paid=[a for x in r.rows for a in x.receipt.answers]
        println((game=r.game,actions=length(r.rows),mixed=sum(x.receipt.mixed for x in r.rows),
            learned=sum(length(x.receipt.records) for x in r.rows),paid=length(paid),
            supported=count(a->a.result=="supported",paid),distinct=count(a->a.independent,paid)))
    end
    T.atomic_json(file,results)
end

abspath(PROGRAM_FILE)==abspath(@__FILE__) && replay_members(ARGS)
