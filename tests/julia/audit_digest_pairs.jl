# Compare one real feedback table in isolation. Input rows are the two keys,
# verdict status and source event extracted from a verified cognitive graph.
using TddESCat
const T=TddESCat

function measure_pairs(table,store)
    epoch=T.CognitiveEpoch()
    first=@timed T.pack_cognition(table;store,epoch)
    second=@timed T.pack_cognition(table;store,epoch)
    wire=T.parse_json(T.JSON.json((;schema_version=1,types=epoch.types,nodes=epoch.nodes,root=second.value.root)))
    restored=T.unpack_cognition(wire;store)
    @assert restored==table
    @assert all(isequal(restored[k],v) for (k,v) in table)
    return (;rows=length(table),layout=first_entry(epoch,table),nodes=length(epoch.nodes),
        cold=(;first.time,first.bytes,first.value.examined,first.value.reachable),
        repeated=(;second.time,second.bytes,second.value.examined,second.value.sealed))
end
first_entry(epoch,table)=epoch.nodes[epoch.objects[table]][1]

function audit(path)
    table=T.DigestPairTable()
    for line in eachline(path)
        a,b,status,event=T.parse_json(line)
        @assert !haskey(table,(a,b))
        table[(a,b)]=(;status=Symbol(status),event)
    end
    mktempdir() do dir
        store=T.RunStore(dir)
        seed=T.DigestPairTable(Iterators.take(table,256))
        measure_pairs(seed,nothing)
        measure_pairs(seed,store)
        GC.gc()
        ordinary=measure_pairs(table,nothing)
        GC.gc()
        packed=measure_pairs(table,store)
        @assert ordinary.layout=="dict" && packed.layout=="digest_pairs"
        @assert packed.nodes < ordinary.nodes
        println(T.JSON.json((;input=T.content_hash(read(path)),ordinary,packed)))
    end
end
audit(only(ARGS))
