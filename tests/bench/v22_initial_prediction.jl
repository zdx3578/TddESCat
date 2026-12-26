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

function measure(problems,compact)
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
    review=@timed for p in problems
        for _ in 1:p.n
            current+=1
            task=drafts[current]
            for target in p.expected
                image=T.take_output_seed!(task)
                @test image==target
                reads+=1
            end
            @test isempty(task.seeds)
        end
    end
    return (;queues=length(drafts),prepared.value.catalogs,prepared=stamp(prepared),initial=stamp(first),
        repeated=stamp(follow),follow.value.examined,follow.value.reachable,consumed=reads,review=stamp(review))
end

function main(source,output)
    ispath(output) && error("Existing measurement")
    data=T.read_json(source)
    problems=queue_problems(data)
    sample=[merge(first(problems),(n=2,))]
    for compact in (false,true)
        measure(sample,compact)
    end
    before=measure(problems,false)
    @show before
    flush(stdout)
    after=measure(problems,true)
    @show after
    @test before.queues==after.queues && before.consumed==after.consumed
    @test before.reachable>after.reachable && before.examined>after.examined
    T.atomic_json(output,(;source=data["summary"],before,after))
end

@testset "已封存的首发预测队列原件与延迟重建" begin
    main(ARGS...)
end
