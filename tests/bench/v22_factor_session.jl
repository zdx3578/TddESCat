# Fixed-command diagnostics on the original archive. There is no new
# dispatch, publication of control, or reconstructed identity of a repeat
# confirmation. The only available source roots here are physical events.
using TddESCat, SHA
const T=TddESCat
const F=T.FactorUses
const N=T.NativeActionCategory
const D=T.GeneratedReads
const G=T.GeneratedRoutes
const X=T.ExperimentSearch

function public_entry(raw,i,name,action)
    frames=Matrix{UInt8}[permutedims(reduce(hcat,UInt8.(r) for r in f)) for f in raw["frame"]]
    event=Dict{String,Any}("event_id"=>"$name/$i","before_ref"=>"$name/$(i-1)","sequence"=>i+1,
        "action"=>action,"response_blob"=>T.semantic_hash(raw["frame"]),"completion"=>"confirmed")
    observation=T.PublicObservation("opaque","segment",frames,raw["state"],raw["levels_completed"],
        raw["win_levels"],action,Int.(raw["available_actions"]),raw["full_reset"])
    (;event,observation)
end

function issue(k,d,book,a,dispatch,groups,remaining,compose)
    (;observation)=a
    raw=dispatch["forecast"]
    command=Tuple(Int.(dispatch["action"]))
    @assert collect(command)==raw["command"] && G.admissible(command,observation)
    forecast=(;command,edits=NTuple{5,Int}[Tuple(Int.(v)) for v in raw["edits"]],expects_empty=raw["expects_empty"])
    any(e->first(e)==0,forecast.edits) || forecast.expects_empty || return nothing
    commands=[command]
    forecasts=D.forecasts(d,observation,d.before,commands)
    route=(;before=d.before,offer=nothing)
    readers=Ref{Any}(nothing)
    plan=X.prepare(k,d,book,observation,commands,forecasts,route,remaining,groups,"archive";readers)
    # Keep the ordinary experimental reader's exclusions. No reconstructed
    # ballot is treated as paid on a previously signed command.
    predictions=X.extra_predictions(plan,command,readers[])
    order=(;plan.before,plan.anchor,plan.mode,plan.reads,plan.build,plan.catalog,plan.menu,
        plan.protection,served=false,selected=command)
    isnothing(predictions) || (order=merge(order,(;predictions)))
    if compose
        recursive=X.compose_predictions(plan,command,readers[],predictions,forecast)
        isnothing(recursive) || (order=merge(order,(;recursive)))
        placements=X.place_predictions(plan,command,readers[],predictions,recursive,forecast)
        isnothing(placements) || (order=merge(order,(;placements)))
    end
    order=merge(order,(;seal=T.semantic_hash(order)))
    record=Dict{String,Any}("search_experiment"=>order,"action"=>G.action(command),"adjacent_effect"=>(;forecast))
    # A proposal observed on a fixed command has no competition, service,
    # confirmation or authority. Leave the ordinary order unchanged.
    record["unissued"]=get(plan,:factor_trial,nothing)
    q=F.freeze(k,book,record,a;prefix=d)
    record["factor_uses"]=q
    record["step_review"]=(;factors=q.seal)
    F.authorize(k,book,record,a;prefix=d)
    record
end

function run_one(stream,name,output,limit,compose)
    k=T.OnlineKnowledge()
    d=D.History()
    book=G.Memory()
    groups=Dict{String,Union{Nothing,String}}()
    i=continuous=signed=checked=0
    a=nothing
    while !eof(stream)
        line=T.parse_json(readline(stream))
        line["kind"]=="window" && continue
        reset=line["kind"]=="reset"
        @assert reset || line["kind"]=="dispatch"
        if !reset
            i+=1
            cmd=Tuple(Int.(line["value"]["action"]))
        else
            cmd=(0,-1,-1)
        end
        @assert i==line["number"]
        request=reset || first(cmd)==7 ? nothing :
            issue(k,d,book,a,line["value"],groups,301-i,compose)
        # No read of the current receipt prior to freezing all three uses.
        receive=T.parse_json(readline(stream))
        settled=T.parse_json(readline(stream))
        @assert receive["kind"]=="receipt" && settled["kind"]=="settlement"
        @assert i==receive["number"]==settled["number"]
        @assert line["time_ns"]<receive["time_ns"]<settled["time_ns"]
        action=reset ? Dict("id"=>0) : G.action(cmd)
        b=public_entry(receive["value"],i,name,action)
        ref=b.event["event_id"]
        ok=!reset && settled["value"]["continuous"]
        if !reset
            echo=receive["value"]["action_input"]
            @assert echo["id"]==first(cmd)
            @assert echo["data"]==filter(p->first(p)!="id",action)
            @assert ok==(first(cmd)!=7 && !b.observation.full_reset &&
                a.observation.levels_completed==b.observation.levels_completed &&
                a.observation.state==b.observation.state=="NOT_FINISHED")
        end
        groups[ref]=ref
        if !isnothing(request)
            signed+=1
            order=request["search_experiment"]
            payment=(;order.before,order.selected,order.seal,event=ref,boundary=ok ? "continuous" : "boundary")
            receipt=F.settle!(k,book,request,Dict("search_experiment"=>payment),a,b,groups,nothing)
            checked+=receipt.state=="checked"
            println(output,T.JSON.json((;i,request,payment,receipt)))
        end
        if ok
            continuous+=1
            D.advance!(d,T.AdjacentEffects.action_frame_diff(ref,d.before,cmd,d.frame,b.observation.frames))
        else
            G.clear!(book)
            G.align!(book,ref)
            D.begin!(d,ref,last(b.observation.frames))
        end
        a=b
        book.last=ref
        i>=limit && break
    end
    @assert i==limit
    (;i,continuous,signed,checked)
end

function replay(root,destination,limit,variant;shard=1,total=1)
    compose=variant=="all"
    @assert compose || variant=="readers"
    files=sort!(filter(f->endswith(f,".jsonl.gz"),readdir(root)))
    @assert length(files)==25
    catalogue=join((f*":"*bytes2hex(sha256(read(joinpath(root,f))))*"\n" for f in files))
    @assert bytes2hex(sha256(catalogue))=="eb1c2b8fba189c265847c1c156a914e65a152f6a40f7ddb061eb00d17b48f2d9"
    @assert 1<=shard<=total<=length(files)
    total==1 ? mkdir(destination) : mkpath(destination)
    for file in files[shard:total:end]
        ispath(joinpath(destination,file)) && error("Duplicate shard")
        name=first(split(file,"-"))
        measured=@timed open(joinpath(root,file),"r") do raw
            stream=T.CodecZlib.GzipDecompressorStream(raw)
            open(joinpath(destination,file),"w") do out
                output=T.CodecZlib.GzipCompressorStream(out)
                try
                    run_one(stream,name,output,limit,compose)
                finally
                    close(output)
                    close(stream)
                end
            end
        end
        println(T.JSON.json((;name,measured.value...,measured.time,measured.bytes,variant)))
        flush(stdout)
    end
end

N.with_backend(N.contract()) do
    @assert length(ARGS) in (4,6)
    shard,total=length(ARGS)==4 ? (1,1) : parse.(Int,ARGS[5:6])
    replay(ARGS[1],ARGS[2],parse(Int,ARGS[3]),ARGS[4];shard,total)
end
