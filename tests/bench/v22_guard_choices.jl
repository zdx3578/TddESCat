# Restore the support and each native factor from its public prefix.
# A supplied menu is an evaluation domain, never an action authorization.
include("v22_motion_replay.jl")

function verify_menu(d,request,prior)
    commands=M.Command[Tuple(Int.(c)) for c in request["commands"]]
    @assert issorted(commands) && allunique(commands)
    @assert all(c->D.legal(c) && first(c) in prior["available_actions"],commands)
    model=only(m for m in M.history!(d).models if m.id==request["model"])
    source=M.bind(model.seed,d.frame,M.layers(d.frame))
    @assert model.seed.kind=="anchor" && !isnothing(source)
    seen=Set(r.command for r in model.rows if !isnothing(r.step) && r.step!=M.ZERO &&
        first(r.command) in prior["available_actions"])
    @assert issetequal(seen,commands)
    calls=NamedTuple[]
    for c in commands
        call=M.predict(d,model,model.rows,source,c,"full")
        isnothing(call) || push!(calls,call)
    end
    guards=[(c.command,c.guard) for c in calls if isempty(c.outside)]
    score=M.guard_choices(calls)
    proof=(;model=model.id,seed=model.seed,origin=source.origin,guards,score)
    for f in propertynames(proof)
        T.semantic_hash(getproperty(proof,f))==T.semantic_hash(request[string(f)]) ||
            error("Different $f at $(request["game"]) / $(request["number"])")
    end
    (;game=request["game"],horizon=request["horizon"],index=request["index"],number=request["number"],proof...)
end

function check_prefixes(path,queries,sink;visit=verify_menu)
    d=D.History()
    prior=nothing
    limit=maximum(keys(queries))
    i=serial=0
    io=T.CodecZlib.GzipDecompressorStream(open(path))
    try
        while i<=limit
            for request in get(queries,i,())
                @assert !isnothing(prior) && prior["state"]=="NOT_FINISHED" && request["number"]==serial+1
                answer=visit(d,request,prior)
                println(sink,T.JSON.json(answer))
                flush(sink)
            end
            i==limit && break
            dispatch=T.parse_json(readline(io))
            while dispatch["kind"]=="window"
                dispatch=T.parse_json(readline(io))
            end
            reset=dispatch["kind"]=="reset"
            @assert reset || dispatch["kind"]=="dispatch"
            command=reset ? (0,-1,-1) : Tuple(Int.(dispatch["value"]["action"]))
            serial+=!reset
            reply=T.parse_json(readline(io))
            close_event=T.parse_json(readline(io))
            @assert reply["kind"]=="receipt" && close_event["kind"]=="settlement"
            @assert serial==dispatch["number"]==reply["number"]==close_event["number"]
            current=reply["value"]
            frames=Matrix{UInt8}[permutedims(reduce(hcat,UInt8.(r) for r in f)) for f in current["frame"]]
            event=string(serial,reset ? "/reset" : "")
            if !reset && first(command)!=7 && !current["full_reset"] &&
                    prior["levels_completed"]==current["levels_completed"] &&
                    prior["state"]==current["state"]=="NOT_FINISHED"
                D.advance!(d,T.AdjacentEffects.action_frame_diff(event,d.before,command,d.frame,frames))
            else
                D.begin!(d,event,last(frames))
            end
            prior=current
            i+=1
        end
    finally
        close(io)
    end
end

function check_menus(long,short,discovery,output)
    entries=T.parse_json(read(discovery,String))["entries"]
    bygame=Dict{Tuple{Int,String},Dict{Int,Vector{Any}}}()
    for r in entries
        index=get!(bygame,(r["horizon"],r["game"]),Dict{Int,Vector{Any}}())
        push!(get!(index,r["index"],Any[]),r)
    end
    !ispath(output) || error("Output already present")
    open(output,"w") do sink
        for (horizon,game) in sort!(collect(keys(bygame)))
            @assert horizon in (50,300)
            check_prefixes(joinpath(horizon==50 ? short : long,game*".jsonl.gz"),bygame[horizon,game],sink)
            println(game," ",horizon)
        end
    end
    println("verified ",length(entries)," public menus")
end

if abspath(PROGRAM_FILE)==@__FILE__
    N.with_backend(N.contract()) do
        check_menus(ARGS...)
    end
end
