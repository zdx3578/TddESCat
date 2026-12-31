# Same public prefix and physical command as the original dispatch.
# This diagnostic has no authority to pick an action or earn a confirmation.
using TddESCat
const T=TddESCat
const M=T.MotionRevisions
const D=T.GeneratedReads
const N=T.NativeActionCategory
const G=T.GeneratedRoutes

function replay_motion(path,output;limit=300,mode="full",policy="consensus")
    d=D.History()
    total=continuous=windows=signed=claims=clock=0
    previous=nothing
    groups=Dict{String,String}()
    invalid=Set{String}()
    io=T.CodecZlib.GzipDecompressorStream(open(path))
    try
        while !eof(io)
            dispatch=T.parse_json(readline(io))
            if dispatch["kind"]=="window"
                @assert dispatch["number"]==total
                continue
            end
            reset=dispatch["kind"]=="reset"
            @assert reset || dispatch["kind"]=="dispatch"
            total+=!reset
            @assert dispatch["number"]==total
            command=reset ? (0,-1,-1) : Tuple(Int.(dispatch["value"]["action"]))
            if !reset
                @assert first(command) in previous["available_actions"]
                @assert D.legal(command) || command==(7,-1,-1)
            end
            plan=reset || first(command)==7 ? nothing :
                M.plan(d,[command],groups,invalid;mode,remaining=limit+1-total,clock=policy)
            image=isnothing(plan) ? nothing : M.commitment(plan,command)
            seal=isnothing(plan) ? nothing : T.semantic_hash((plan,image))
            # No access to receipt or outcome before the seal.
            receive=T.parse_json(readline(io))
            settlement=T.parse_json(readline(io))
            @assert receive["kind"]=="receipt" && settlement["kind"]=="settlement"
            @assert total==receive["number"]==settlement["number"]
            @assert clock<dispatch["time_ns"]<receive["time_ns"]<settlement["time_ns"]
            clock=settlement["time_ns"]
            current=receive["value"]
            frames=Matrix{UInt8}[permutedims(reduce(hcat,UInt8.(r) for r in f)) for f in current["frame"]]
            @assert !isempty(frames) && all(f->size(f)==(64,64),frames)
            event=string(total,reset ? "/reset" : "")
            ok=!reset && first(command)!=7 && !current["full_reset"] &&
                previous["levels_completed"]==current["levels_completed"] &&
                previous["state"]==current["state"]=="NOT_FINISHED"
            if !reset
                echo=current["action_input"]
                @assert echo["id"]==first(command) && echo["data"]==filter(x->first(x)!="id",G.action(command))
                if limit==300 || haskey(settlement["value"],"continuous")
                    @assert ok===settlement["value"]["continuous"]
                end
            end
            result=nothing
            if ok
                @assert !isnothing(plan) && isnothing(plan.trial) && !plan.control
                result=M.measure(plan,command,d.frame,frames)
                @assert seal==T.semantic_hash((plan,image))
                if !isnothing(image)
                    @assert all(w->any(r->r.id==w.id && r.composition.ref==w.ref &&
                        !isnothing(r.composition.complete),result.details),image.witnesses)
                end
                continuous+=1
                windows+=length(frames)
                signed+=any(r->!isempty(r.predictions),plan.models)
                claims+=count(x->hasproperty(x,:correct) && !isnothing(x.correct),result.details)
                D.advance!(d,T.AdjacentEffects.action_frame_diff(event,d.before,command,d.frame,frames))
            else
                D.begin!(d,event,last(frames))
            end
            !reset && println(output,T.JSON.json((;total,command,ok,seal,plan,image,result,
                measured=isnothing(result) ? nothing : T.semantic_hash(result))))
            previous=current
            total>=limit && break
        end
    finally
        close(io)
    end
    @assert total==limit
    (;total,continuous,windows,signed,claims)
end

function run_motion(root,destination,mode="full",limit=300,selected=String[];policy="consensus")
    policy in ("consensus","rate","period","removed") || error("Unknown clock policy")
    mkpath(destination)
    for name in sort(readdir(root))
        endswith(name,".jsonl.gz") && (isempty(selected) || name[1:4] in selected) || continue
        stats=@timed open(joinpath(destination,name),"w") do output
            stream=T.CodecZlib.GzipCompressorStream(output)
            try
                replay_motion(joinpath(root,name),stream;mode,limit,policy)
            finally
                close(stream)
            end
        end
        println(T.JSON.json((;name,mode,policy,stats.value...,stats.time,stats.bytes)))
        flush(stdout)
    end
end

if abspath(PROGRAM_FILE)==@__FILE__
    N.with_backend(N.contract()) do
        policy=get(ENV,"TDDE_REPLAY_CLOCK","consensus")
        run_motion(ARGS[1],ARGS[2],ARGS[3],parse(Int,ARGS[4]),ARGS[5:end];policy)
    end
end
