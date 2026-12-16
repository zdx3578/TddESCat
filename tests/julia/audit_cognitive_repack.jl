# Check a real snapshot against the independent export from v19_digest_pairs.py.
# Repack using a temporary blob store and encode pages in memory.
# Run separate processes with and without an explicit --heap-size-hint.
using TddESCat
const T = TddESCat

function check_feedback(data, feedback)
    @assert !isempty(data)
    seen = Set{keytype(data)}()
    for line in eachline(feedback)
        a, b, s, event = T.parse_json(line)
        @assert !in((a, b), seen)
        push!(seen, (a, b))
        @assert data[(a, b)] == (; status=Symbol(s), event)
    end
    @assert length(seen) == length(data)
    length(seen)
end

function profile(p, journal, feedback)
    store = T.RunStore(p)
    digest = T.read_json(journal)["manifest"]
    graph = T.parse_json(String(T.read_blob(store, digest)))["graph"]
    result = @timed T.unpack_epoch_graph(store, graph)
    owner = result.value
    run = owner isa AbstractDict ? owner["run"] : owner.run
    restored = check_feedback(run.state.knowledge.query_feedback, feedback)
    summary = (; digest, nodes=graph["nodes"], restored, read_s=result.time,
               read_gc=result.gctime, read_bytes=result.bytes)
    println(T.JSON.json(summary))
    flush(stdout)
    mktempdir() do dir
        target = T.RunStore(dir)
        epoch = T.CognitiveEpoch()
        for pass in 1:3
            walk = @timed T.pack_cognition(owner; store=target, epoch)
            io = @timed begin
                size = 0
                for i in 1:epoch.page_nodes:length(epoch.nodes)
                    page = @view epoch.nodes[i:min(end, i+epoch.page_nodes-1)]
                    size += sizeof(T.JSON.json(page))
                end
                size
            end
            println(T.JSON.json((; pass, walk_s=walk.time, walk_gc=walk.gctime,
                walk_bytes=walk.bytes, walk.value.examined, walk.value.reachable,
                encode_s=io.time, encode_gc=io.gctime, encode_bytes=io.bytes, size=io.value)))
            flush(stdout)
        end
    end
end

profile(ARGS...)
