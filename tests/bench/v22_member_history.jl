# Every continuous prefix including empty cases. This checks the already
# observed endpoints only. No answer from this job can authorize an action.
using TddESCat
const T=TddESCat
const M=T.MotionRevisions
const N=T.NativeActionCategory
const G=T.GeneratedRoutes

frame(v)=permutedims(reduce(hcat,UInt8.(r) for r in last(v["frame"])))

function equations(output,path,limit)
    game=basename(path)[1:4]
    io=T.CodecZlib.GzipDecompressorStream(open(path))
    previous=before=nothing
    serial=clock=eligible=windows=attempts=submitted=classes=multi=0
    cache=Dict{String,N.MemberProof}()
    try
        while !eof(io)
            line=T.parse_json(readline(io))
            if line["kind"]=="window"
                @assert serial==line["number"]
                continue
            end
            reset=line["kind"]=="reset"
            @assert reset || line["kind"]=="dispatch"
            serial+=!reset
            response,paid=(T.parse_json(readline(io)) for _ in 1:2)
            @assert serial==line["number"]==response["number"]==paid["number"]
            @assert clock<line["time_ns"]<response["time_ns"]<paid["time_ns"]
            @assert response["kind"]=="receipt" && paid["kind"]=="settlement"
            clock=paid["time_ns"]
            current=response["value"]
            after=frame(current)
            @assert size(after)==(64,64)
            if !reset
                command=Tuple(Int.(line["value"]["action"]))
                @assert first(command) in previous["available_actions"]
                echo=current["action_input"]
                @assert echo["id"]==first(command) && echo["data"]==filter(x->first(x)!="id",G.action(command))
                ok=first(command)!=7 && !current["full_reset"] &&
                    previous["levels_completed"]==current["levels_completed"] &&
                    previous["state"]==current["state"]=="NOT_FINISHED"
                if haskey(paid["value"],"continuous")
                    @assert paid["value"]["continuous"]===ok
                end
                if ok
                    evidence=NamedTuple[]
                    audits=NamedTuple[]
                    event=string(game,'/',serial)
                    seeds=M.discover(before,after;event,cache,evidence,audit=audits)
                    (;stats,records)=only(audits)
                    origins=[(;s.kind,s.colors,evidence=e) for (s,e) in zip(seeds,evidence)]
                    @assert length(origins)==length(seeds)==length(evidence)
                    @assert allunique(M.support_id.(seeds))
                    println(output,T.JSON.json((;game,serial,command,stats,records,origins)))
                    eligible+=1
                    windows+=length(current["frame"])
                    attempts+=stats.examined
                    submitted+=stats.submitted
                    for r in records
                        classes+=length(r.classes)
                        multi+=count(x->length(x)>1,r.classes)
                    end
                else
                    empty!(cache)
                end
            else
                empty!(cache)
            end
            previous,before=current,after
        end
    finally
        close(io)
    end
    @assert serial==limit
    (;game,serial,eligible,windows,attempts,submitted,classes,multi)
end

function run(root,dest,limit)
    paths=sort(filter(f->endswith(f,".jsonl.gz"),readdir(root;join=true)))
    @assert length(paths)==25 && !ispath(dest)
    io=T.CodecZlib.GzipCompressorStream(open(dest,"w"))
    try
        for path in paths
            stat=@timed equations(io,path,limit)
            println(T.JSON.json((;stat.value...,stat.time,stat.bytes)))
            flush(stdout)
        end
    finally
        close(io)
    end
end

if abspath(PROGRAM_FILE)==@__FILE__
    N.with_backend(N.contract()) do
        run(ARGS[1],ARGS[3],300)
        run(ARGS[2],ARGS[4],50)
    end
end
