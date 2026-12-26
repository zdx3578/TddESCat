# Input is the projection from v21_probe_projection.py --current-tasks.
# An offline reconstruction of the ordered catalog queues. No control,
# witness, use count or withdrawal is inherited between problems.
using TddESCat, Test
const T=TddESCat

function literal(x)
    x isa AbstractVector && return map(literal,x)
    x isa AbstractDict || return x
    haskey(x,"__tuple__") && return Tuple(map(literal,only(values(x))))
    Dict{String,Any}(k=>literal(v) for (k,v) in x)
end

function queue_problems(data)
    parent=Dict{String,NamedTuple}()
    for (key,value) in data["catalogs"]
        record=literal(value)
        front=(signature=record["signature"],library=Dict{String,Any}[record["library"]...],
               output=Tuple{String,String}[record["output"]...])
        parent[key]=(;front,family=Symbol(record["family"]))
    end
    images=Dict{String,NamedTuple}()
    for (key,value) in data["images"]
        r=literal(value)
        images[key]=(signature=r["signature"],library=Dict{String,Any}[r["library"]...],
                     program=r["program"],prediction_probe=r["prediction_probe"])
    end
    result=NamedTuple[]
    for row in data["queues"]
        task=parent[row["catalog"]]
        expected=T.output_construction_seeds(task.front,task.family)
        # Check the entire ordered projection, not only the program names.
        probes=filter(s->hasproperty(s,:prediction_probe),expected)
        @test probes==[images[id] for id in row["images"]]
        push!(result,(;task,expected,n=row["count"],probes=length(probes)))
    end
    stats=data["summary"]["counts"]
    @test sum(p->p.n,result)==stats["queues"]==stats["initial_queues"]
    @test sum(p->p.n*p.probes,result)==stats["probes"]
    return result
end

function prepare(problems,compact)
    seed_batch=IdDict{Any,Any}()
    drafts=NamedTuple[]
    for problem in problems
        (;front,family)=problem.task
        for _ in 1:problem.n
            seeds=compact ? T.initial_output_seeds(front,family;seed_batch) :
                T.output_construction_seeds(front,family)
            push!(drafts,(;front,family,seeds))
        end
    end
    return (;drafts,catalogs=compact ? length(seed_batch) : length(drafts))
end

stamp(r)=(;r.time,r.bytes,r.gctime,r.compile_time)

function measure(problems,compact,work)
    mktempdir() do scratch
        trace=T.ExecutionTrace(T.RunStore(scratch))
        Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
            measure(problems,compact,work,trace)
        end
    end
end

function measure(problems,compact,work,trace)
    GC.gc()
    prepared=@timed prepare(problems,compact)
    drafts=prepared.value.drafts
    @test length(Base.IdSet{Any}(t.seeds for t in drafts))==length(drafts)
    epoch=T.CognitiveEpoch()
    first=@timed T.pack_cognition(drafts;epoch)
    follow=@timed T.pack_cognition(drafts;epoch)
    @test follow.value.incremental.changed_slots==follow.value.incremental.new_slots==0
    @test first.value.reachable==follow.value.reachable
    # Force every queue to completion, even if a real rollout would never
    # ask for those candidates. Report that cost separately.
    current=0
    reads=0
    batches=0
    checked=work==0 ? nothing : IdDict{Any,Any}()
    review=@timed for p in problems
        for _ in 1:p.n
            current+=1
            task=drafts[current]
            for target in p.expected
                if !isnothing(checked) && reads%work==0
                    batches+=length(checked)
                    empty!(checked)
                end
                image=T.take_output_seed!(task,checked)
                @test image==target
                reads+=1
            end
            @test isempty(task.seeds)
        end
    end
    probes=compact ? sum(p->p.n*p.probes,problems) : 0
    registries=get(trace.counters,"prediction_registry_builds",0)
    reuses=get(trace.counters,"prediction_registry_reuses",0)
    @test registries==(isnothing(checked) ? probes : batches+length(checked))
    @test registries+reuses==probes
    if compact
        @test trace.counters["initial_output_predictions_deferred"]==probes
        @test trace.counters["initial_output_catalog_builds"]==prepared.value.catalogs
        @test get(trace.counters,"initial_output_catalog_reuses",0)+prepared.value.catalogs==length(drafts)
    end
    return (;work,registries,reuses,queues=length(drafts),prepared.value.catalogs,prepared=stamp(prepared),initial=stamp(first),
        repeated=stamp(follow),follow.value.examined,follow.value.reachable,consumed=reads,review=stamp(review))
end

function main(source,output,argument="0")
    # Zero is the individual check for every item. Positive numbers cap
    # consecutive take calls per batch, without cutting a candidate.
    work=parse(Int,argument)
    work>=0 || error("Negative batch size")
    ispath(output) && error("Existing measurement")
    data=T.read_json(source)
    problems=queue_problems(data)
    sample=[merge(first(problems),(n=2,))]
    for compact in (false,true)
        measure(sample,compact,work)
    end
    before=measure(problems,false,work)
    @show before
    flush(stdout)
    after=measure(problems,true,work)
    @show after
    @test before.queues==after.queues && before.consumed==after.consumed
    @test work<=1 || after.registries<data["summary"]["counts"]["probes"]
    @test before.reachable>after.reachable && before.examined>after.examined
    T.atomic_json(output,(;source=data["summary"],before,after))
end

@testset "已封存的首发预测队列原件与延迟重建" begin
    main(ARGS...)
end
