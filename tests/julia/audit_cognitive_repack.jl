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

# Re-read the actual factored rows, including the independently mutable
# dictionaries, after the last measured pass. This work is not timed as packing.
function check_columns(epoch, store)
    tables=Any[x for (x,i) in epoch.objects if epoch.nodes[i][1] in ("scalar_work","scalar_claims")]
    isempty(tables) && return
    fresh=T.CognitiveEpoch()
    root=T.pack_cognition(tables;store,epoch=fresh).root
    encoded=T.JSON.json((;schema_version=1,types=fresh.types,nodes=fresh.nodes,root))
    restored=T.unpack_cognition(T.parse_json(encoded);store)
    @assert tables==restored
    observed=IdDict{Any,Any}()
    rows=work=claims=0
    for (table,other) in zip(tables,restored)
        if table isa AbstractVector
            work+=length(table)
            continue
        end
        claims+=1
        for (k,value) in table
            rows+=1
            @assert get!(observed,value.answers,other[k].answers)===other[k].answers
        end
    end
    @assert length(observed)==length(IdDict(v=>nothing for v in values(observed)))
    snapshots=Set(row[2][2] for row in fresh.nodes if row[1]=="answer_map")
    println(T.JSON.json((;claims,rows,work,mutable_maps=length(observed),patterns=length(snapshots))))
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
        check_columns(epoch, target)
    end
end

profile(ARGS...)
