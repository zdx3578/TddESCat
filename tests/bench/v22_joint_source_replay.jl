# Compare two checkouts on exactly the same captured construction evidence.
# No governor, authority, new training or game action is exercised here.
using Test, TddESCat
const T=TddESCat

function check_release(packet,directory)
    release=packet["publication"]
    rows=release["evidence"]
    joint=[row for row in rows if haskey(row,"joint_evidence")]
    ids=[row["joint_evidence"]["certificate"] for row in joint]
    @test allunique(ids)
    @test all(ref->haskey(packet["certificates"],ref),ids)
    function input(row)
        value=copy(row)
        value["joint_evidence"]=copy(row["joint_evidence"])
        delete!(value["joint_evidence"],"certificate")
        T.semantic_hash(value)
    end
    # Count independently by the serialized original mathematical inputs.
    unique_inputs=length(Set(input(row) for row in joint))
    verify()=T.verify_constructed_sources(rows,release["signature"],release["entries"])
    trace=T.ExecutionTrace(T.RunStore(directory))
    @test Base.ScopedValues.with(verify,T.ACTIVE_EXECUTION=>trace)
    replays=get(trace.counters,"joint_source_replays",nothing)
    reuses=get(trace.counters,"joint_source_reuses",0)
    if !isnothing(replays)
        @test replays==unique_inputs
        @test replays+reuses==length(joint)
    end
    runs=NamedTuple[]
    for _ in 1:3
        GC.gc()
        execution=@timed verify()
        @test execution.value
        push!(runs,(;execution.time,execution.gctime,execution.bytes))
    end
    (;evidence=length(rows),certificates=length(ids),unique_inputs,replays,reuses,runs)
end

@testset "冻结多端口材料的独立重读成本" begin
    source,destination=ARGS
    isfile(destination) && error("Choose a new destination")
    packets=T.read_json(source)
    report=(;input=T.content_hash_file(source),cases=Dict(key=>check_release(packets[key],dirname(destination))
        for key in ("three","four")))
    T.atomic_json(destination,report)
    println(T.JSON.json(report))
end
