# Open a single authenticated, already committed graph. Write only into a
# private scratch directory. Run this file on each implementation separately.
using TddESCat, SHA
const T=TddESCat

function fingerprint(epoch,root)
    tags=String[]
    for start in 1:epoch.page_nodes:length(epoch.nodes)
        span=start:min(start+epoch.page_nodes-1,length(epoch.nodes))
        push!(tags,T.content_hash(T.JSON.json(Vector{UInt8},
            (@view(epoch.nodes[span]),@view(epoch.edges[span])))))
    end
    return T.content_hash(T.JSON.json((root,epoch.types,tags,collect(epoch.live))))
end

function walk(owners,epoch,store,expected)
    GC.gc()
    m=@timed T.pack_cognition(owners;store,epoch)
    x=m.value
    @assert x.root==expected.root && x.reachable==expected.reachable==length(epoch.live)
    @assert isempty(epoch.dirty)
    @assert x.incremental.new_slots==x.incremental.changed_slots==0
    return (;wall_seconds=m.time,allocated_bytes=m.bytes,gc_seconds=m.gctime,
        compile_seconds=m.compile_time,x.examined,x.sealed,x.unchanged_vectors,x.reachable)
end

function benchmark(source,manifest)
    code=joinpath(dirname(pathof(T)),"CognitiveStore.jl")
    writer_sha256=bytes2hex(sha256(read(code)))
    store=T.RunStore(source)
    data=T.parse_json(String(T.read_blob(store,manifest)))
    epoch=T.CognitiveEpoch()
    restore=@timed T.unpack_epoch_graph(store,data["graph"];epoch)
    owners=(run=restore.value["run"],)
    @show manifest data["sequence"] data["changes"]["phase"] restore.time
    flush(stdout)
    return mktempdir() do dir
        scratch=T.RunStore(dir)
        warm=@timed T.pack_cognition(owners;store=scratch,epoch)
        empty!(epoch.dirty)
        @show warm.time warm.bytes warm.value.examined
        flush(stdout)
        samples=NamedTuple[]
        for i in 1:3
            result=walk(owners,epoch,scratch,warm.value)
            push!(samples,result)
            @show result
            flush(stdout)
        end
        before=fingerprint(epoch,warm.value.root)
        full=@timed T.pack_cognition(owners;store=scratch,epoch,full_walk=true)
        @assert full.value.root==warm.value.root && full.value.reachable==warm.value.reachable
        @assert full.value.incremental.new_slots==full.value.incremental.changed_slots==0
        @assert isempty(epoch.dirty)
        @assert before==fingerprint(epoch,full.value.root)
        return (;manifest,sequence=data["sequence"],phase=data["changes"]["phase"],
            julia=string(VERSION),writer_sha256,
            graph_sha256=before,source_nodes=data["graph"]["nodes"],restore_seconds=restore.time,
            warm_seconds=warm.time,warm_bytes=warm.bytes,samples,
            complete=(;seconds=full.time,allocated_bytes=full.bytes,full.value.examined,full.value.reachable))
    end
end

function main(args)
    output,source,manifest=args
    ispath(output) && error("Existing result")
    write(output,T.JSON.json(benchmark(source,manifest))*"\n")
end

abspath(PROGRAM_FILE)==abspath(@__FILE__) && main(ARGS)
