# Audit every distinct pending program and its exact parent vocabulary.
# Only the queues are measured. They do not include solver execution.
using Test,TddESCat
const T=TddESCat

function restore(x)
    x isa AbstractVector && return map(restore,x)
    x isa AbstractDict || return x
    haskey(x,"__tuple__") && return Tuple(map(restore,only(values(x))))
    Dict{String,Any}(key=>restore(v) for (key,v) in x)
end

function audited(source)
    parent=Dict{String,NamedTuple}()
    seen=Set{Tuple{String,String}}()
    images=Dict{String,NamedTuple}()
    for (id,entry) in source["catalogs"]
        d=restore(entry)
        front=(signature=d["signature"],library=Dict{String,Any}[d["library"]...])
        parent[id]=(;front,family=Symbol(d["family"]))
    end
    for (id,entry) in source["images"]
        d=restore(entry)
        images[id]=(signature=d["signature"],library=Dict{String,Any}[d["library"]...],
                    program=d["program"],prediction_probe=d["prediction_probe"])
    end
    queues=map(source["queues"]) do group
        catalog=group["catalog"]
        task=parent[catalog]
        probes=NamedTuple[]
        pending=NamedTuple[]
        for name in group["images"]
            original=images[name]
            seed=T.pending_prediction(task.family,original)
            if !((catalog,name) in seen)
                @test T.expand_prediction(task,seed)==original
                push!(seen,(catalog,name))
            end
            push!(probes,original)
            push!(pending,seed)
        end
        (;probes,pending,n=group["count"])
    end
    summary=source["summary"]
    @test sum(q->length(q.probes)*q.n,queues)==summary["counts"]["probes"]
    @test sum(q->q.n,queues)==summary["counts"]["queues"]
    @test length(Set(last.(collect(seen))))==length(images)
    queues,length(seen)
end

function project(queues,limit,defer)
    outputs=Vector{NamedTuple}[]
    for q in queues
        for _ in 1:min(q.n,limit)
            seed=defer ? copy(q.pending) : NamedTuple[deepcopy(probe) for probe in q.probes]
            push!(outputs,seed)
        end
    end
    outputs
end

function measure(queues,limit,defer)
    GC.gc()
    build=@timed project(queues,limit,defer)
    queue=build.value
    epoch=T.CognitiveEpoch()
    initial=@timed T.pack_cognition(queue;epoch)
    warm=T.pack_cognition(queue;epoch)
    @test warm.incremental.changed_slots==0 && warm.incremental.new_slots==0
    samples=map(1:3) do _
        GC.gc()
        result=@timed T.pack_cognition(queue;epoch)
        @test result.value.incremental==warm.incremental
        (;result.time,result.bytes,result.gctime)
    end
    stamp(v)=(;v.time,v.bytes,v.gctime)
    (;queues=length(queue),entries=sum(length,queue),build=stamp(build),initial=stamp(initial),
      warm.reachable,warm.examined,samples)
end

function audit(path,out,limit)
    limit>0 || error("sample size")
    source=T.read_json(path)
    queues,pairs=audited(source)
    for defer in (false,true)
        measure(queues[1:1],1,defer)
    end
    before=measure(queues,limit,false)
    after=measure(queues,limit,true)
    @test before.entries==after.entries && before.queues==after.queues
    @test before.reachable>after.reachable && before.examined>after.examined
    result=(;summary=source["summary"],pairs,limit,before,after)
    @show pairs before.entries before.examined after.examined
    ispath(out) && error("output already present")
    T.atomic_json(out,result)
end

@testset "公开前缀中每类待用预测的目录还原及队列开销" begin
    audit(ARGS[1],ARGS[2],parse(Int,ARGS[3]))
end
