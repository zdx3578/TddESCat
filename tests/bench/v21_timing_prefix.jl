# Project the three hypotheses on a pre-existing public prefix. The
# predictor receives the request before this receipt is made available.
include(joinpath(@__DIR__,"..","julia","audit_partial_public_queries.jl"))

function timing_prefix(public,limit;initial=false)
    game=pinned_source(public)
    trials=NamedTuple[]
    rows=NamedTuple[]
    groups=Dict{String,Union{Nothing,String}}()
    before=nothing
    index=IdDict()
    pending=Ref{Any}()
    store=T.RunStore(public)
    initial_reader=initial ? s->T.timing_initial(store,s.before_id,s.event_id;frame=s.before) : nothing
    function prepare(q)
        q.action["id"]==0 && return
        T.freeze_response_operator(trials,q.before,last(before.observation.frames),q.action;index,timing=pending,initial_reader)
    end
    each_receipt(public,limit;before_action=prepare) do entry
        (;event,observation)=entry
        game==observation.game_id || error("Changed game")
        if event["action"]["id"]==0
            empty!(trials)
            empty!(index)
        else
            ref=event["event_id"]
            check=T.read_json(joinpath(public,"checks",event["command_ref"]*".json"))
            check["event_ref"]==ref || error("Wrong receipt")
            groups[ref]=check["coverage"]["confirmation_group"]
            pattern=T.receipt_pattern(before,entry)
            initial && T.verify_timing_initial(store,pending[])
            judgment=T.settle_timing_effects(pending[],before,entry,pattern,groups)
            push!(rows,(;event=ref,contract=pending[],judgment))
            sample=(;event_id=ref,before_id=event["before_ref"],action=event["action"]["id"],
                before=last(before.observation.frames),after=last(observation.frames))
            push!(trials,(;sample,action=event["action"],effects=(;pattern)))
        end
        before=entry
    end
    return (;game,rows)
end

function replay_timing(args)
    initial=first(args)=="--check-reset"
    initial && popfirst!(args)
    destination,limit,paths=args[1],parse(Int,args[2]),args[3:end]
    !ispath(destination) && !isempty(paths) || error("Choose a fresh report and source directories")
    images=map(p->timing_prefix(p,limit;initial),paths)
    T.atomic_json(destination,images)
    for x in images
        println((;x.game,rows=length(x.rows),lag=count(r->!isnothing(r.contract.lag.endpoint),x.rows)))
    end
end

abspath(PROGRAM_FILE)==abspath(@__FILE__) && replay_timing(ARGS)
