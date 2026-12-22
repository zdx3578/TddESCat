# Project only intact pending catalog entries from a pinned historical graph.
# No solver, worker, checkpoint publication or interaction is started here.
using TddESCat, Test
const T=TddESCat

function measure(bank,passes)
    epoch=T.CognitiveEpoch()
    T.pack_cognition(bank;epoch)
    warm=T.pack_cognition(bank;epoch)
    @test warm.incremental.changed_slots==0 && warm.incremental.new_slots==0
    samples=map(1:passes) do _
        GC.gc()
        result=@timed T.pack_cognition(bank;epoch)
        @test result.value.incremental==warm.incremental
        (;result.time,result.bytes,result.gctime)
    end
    return (;warm.reachable,warm.examined,warm.unchanged_vectors,samples)
end

function reopen(bank)
    # Match a fresh compiler result by the whole image and original occurrence,
    # retaining all other seed forms byte-for-byte in the original order.
    batch=IdDict{Any,Any}()
    rows=0
    changed=0
    touched=0
    distinct=IdDict{Any,Nothing}()
    changed_bank=T.RelationConstructionBank(copy(bank.tasks),copy(bank.queue),bank.role_problems,bank.evaluations,
        bank.scenes,bank.joint_problems,bank.output_observations,bank.residual_omission_observations)
    for key in bank.queue
        task=bank.tasks[key]
        rows+=length(task.seeds)
        isempty(task.inherited) && continue
        isempty(task.seeds) && continue
        current=T.staged_output_seeds!(batch,task.front,task.family,task.inherited)
        images=filter(x->hasproperty(x,:catalog_template),current)
        isempty(images) && continue
        seeds=copy(task.seeds)
        count=0
        for (i,image) in enumerate(task.seeds)
            hasproperty(image,:catalog_template) && error("Use a pre-sharing original")
            fields=Base.structdiff(image,(;generation_paths=nothing))
            match=findfirst(images) do candidate
                fields==Base.structdiff(candidate,(;catalog_template=nothing))
            end
            isnothing(match) && continue
            template=images[match]
            seed=hasproperty(image,:generation_paths) ? merge(template,(;image.generation_paths)) : template
            actual=T.take_output_seed!(merge(task,(;seeds=NamedTuple[seed])))
            @test actual==image && actual.signature!==seed.signature
            seeds[i]=seed
            distinct[seed.signature]=nothing
            count+=1
        end
        if count>0
            touched+=1
            changed+=count
            changed_bank.tasks[key]=merge(task,(;seeds))
        end
    end
    @test T.construction_release(changed_bank)==T.construction_release(bank)
    return changed_bank,(;tasks=length(bank.queue),rows,touched,changed,distinct=length(distinct),catalogs=length(batch))
end

function audit(public,output,expectation="shared")
    expectation in ("shared","unavailable") || error("Expected shared or unavailable")
    ispath(output) && error("Require a new output path")
    startswith(relpath(output,public),".."*Base.Filesystem.path_separator) || error("Write outside original evidence")
    store=T.RunStore(public)
    pointer=joinpath(public,"learning","cognitive-current.json")
    head=T.read_json(pointer)["manifest"]
    m=T.parse_json(String(T.read_blob(store,head)))
    @show head m["sequence"]
    bank=T.unpack_epoch_graph(store,m["graph"])["run"].state.knowledge.constructions
    @show length(bank.tasks)
    flush(stdout)
    candidate,work=reopen(bank)
    @show work
    if expectation=="shared"
        work.changed>work.distinct>0 || error("No repeated catalog template in this prefix")
    else
        work.changed==work.distinct==0 && work.touched==0 || error("Unexpected projection on negative control")
    end
    flush(stdout)
    before=measure(bank,3)
    after=measure(candidate,3)
    if expectation=="shared"
        @test before.examined>after.examined
        @test before.reachable>after.reachable
    else
        @test before.examined==after.examined
        @test before.reachable==after.reachable
        @test before.unchanged_vectors==after.unchanged_vectors
    end
    @test T.read_json(pointer)["manifest"]==head
    result=(;head,sequence=m["sequence"],expectation,work,before,after,issued=0)
    T.atomic_json(output,result)
    println(T.JSON.json(result))
end

@testset "在原检查点逐个取用共享前后的待执行程序并测量整个构造目录" begin
    audit(ARGS...)
end
