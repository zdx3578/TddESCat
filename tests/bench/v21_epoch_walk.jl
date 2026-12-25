# Run this benchmark on a copy of an already committed public checkpoint.
# Only manifest identity, counts and costs leave the experiment directory.
using TddESCat,SHA
const T=TddESCat

function benchmark_epoch_walk(root,key,output)
    ispath(output) && error("refuse to replace an earlier walk")
    store=T.RunStore(root)
    journal=joinpath(root,"learning","cognitive-journal")
    name=only(filter(endswith(key),readdir(journal;join=true)))
    rid=T.read_json(name)["manifest"]
    m=T.parse_json(String(T.read_blob(store,rid)))
    epoch=T.CognitiveEpoch()
    run=T.unpack_epoch_graph(store,m["graph"];epoch)["run"]
    owners=(;run)
    samples=NamedTuple[]
    for k in 1:4
        GC.gc(false)
        t=@timed T.pack_cognition(owners;store,epoch)
        packed=t.value
        inc=packed.incremental
        if k>1
            iszero(inc.new_slots) && iszero(inc.changed_slots) || error("unstable checkpoint")
            length(epoch.live)==packed.reachable || error("incomplete traversal")
        end
        push!(samples,(;round=k,wall_seconds=t.time,allocated_bytes=t.bytes,
            gc_seconds=t.gctime,compile_seconds=t.compile_time,examined=packed.examined,
            reachable=packed.reachable,changed=inc.changed_slots,added=inc.new_slots))
    end
    # Confirm the serialized state and slot ownership with reuse disabled.
    full=T.pack_cognition(owners;store,epoch,full_walk=true)
    iszero(full.incremental.new_slots) && iszero(full.incremental.changed_slots) ||
        error("graph differs under full traversal")
    full.reachable==last(samples).reachable || error("full traversal differs")
    code=joinpath(dirname(pathof(T)),"CognitiveStore.jl")
    record=(;source=bytes2hex(sha256(read(code))),manifest=rid,sequence=m["sequence"],
        nodes=m["graph"]["nodes"],version=string(VERSION),samples,
        full=(;examined=full.examined,reachable=full.reachable))
    write(output,T.JSON.json(record)*"\n")
    println(T.JSON.json(last(samples)))
end
abspath(PROGRAM_FILE)==abspath(@__FILE__) && benchmark_epoch_walk(ARGS...)
