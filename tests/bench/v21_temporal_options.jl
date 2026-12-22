# Read all primitive opportunities before the actual response is opened.
include(joinpath(@__DIR__,"..","julia","audit_partial_public_queries.jl"))

function temporal_options(public,limit;initial=false)
    game=pinned_source(public)
    trials=NamedTuple[]
    rows=NamedTuple[]
    groups=Dict{String,Union{Nothing,String}}()
    before=nothing
    index=IdDict()
    pending=Ref{Any}(nothing)
    function prepare(q)
        pending[]=nothing
        q.action["id"]==0 && return
        decision=T.read_json(joinpath(public,"decisions",q.id*".json"))
        menu=get(decision,"primitive_menu",nothing)
        isnothing(menu) && return
        decision["before_ref"]==q.before || error("Changed predecessor")
        prefix=T.response_sources(trials,q.before,(1,-1,-1);all_commands=true)
        history=T.response_timeline(trials,prefix,index)
        frame=last(before.observation.frames)
        screen=T.response_index!(index,frame)
        options=T.timing_probes(history,frame,screen,menu["scheduled"])
        item=(;q.sequence,q.before,q.action,menu,options)
        if initial
            start=isempty(prefix) ? nothing : trials[first(prefix)].sample
            bound=isnothing(start) ? nothing :
                T.timing_initial(T.RunStore(public),start.before_id,start.event_id;frame=start.before)
            item=merge(item,(initial=bound,))
        end
        pending[]=item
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
            if !isnothing(pending[])
                issued=get(pending[].options,event["action"]["id"],nothing)
                judgment=isnothing(issued) ? nothing : T.settle_timing_experiment(
                    (;test=issued,primary=false,question="replay"),event,pattern,before.observation,observation,groups;
                    initial=get(pending[],:initial,missing))
                push!(rows,(;pending[]...,judgment))
            end
            sample=(;event_id=ref,before_id=event["before_ref"],action=event["action"]["id"],
                before=last(before.observation.frames),after=last(observation.frames))
            push!(trials,(;sample,action=event["action"],effects=(;pattern)))
        end
        before=entry
    end
    return (;game,rows)
end

function replay_temporal_options(args)
    initial=first(args)=="--check-reset"
    initial && popfirst!(args)
    destination,limit,paths=args[1],parse(Int,args[2]),args[3:end]
    !ispath(destination) && !isempty(paths) || error("Choose a fresh report and source directories")
    images=map(p->temporal_options(p,limit;initial),paths)
    T.atomic_json(destination,images)
    for x in images
        println((;x.game,rows=length(x.rows),opportunities=[(r.sequence,collect(keys(r.options)),
            r.action["id"],!isnothing(r.judgment)) for r in x.rows if !isempty(r.options)]))
    end
end

abspath(PROGRAM_FILE)==abspath(@__FILE__) && replay_temporal_options(ARGS)
