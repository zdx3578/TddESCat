# Hold event, all pages (including stale slots), dictionary enumeration
# and order fixed. Compare the byte digests across separate frozen builds.
using TddESCat, SHA
const T=TddESCat
function rows_at(store,i)
    journal=T.store_path(store,"learning","cognitive-journal")
    file=only(filter(p->endswith(p,"c"*lpad(i,9,"0")*"-settled.json"),readdir(journal)))
    digest=T.read_json(joinpath(journal,file))["manifest"]
    m=T.parse_json(String(T.read_blob(store,digest)))
    @assert m["sequence"]==i && m["event"]==m["cognitive_progress"]["completed"]
    g=m["graph"]
    types=T.parse_json(String(T.read_blob(store,g["types"])))
    selected=findall(t->t==Any["apply","Dict",Any[["type","String"],["type","Int64"]]],types)
    @assert !isempty(selected)
    blocks=Dict{Tuple{String,Bool},Vector{UInt8}}()
    data=Dict{String,Int}[]
    raw=SHA.SHA2_256_CTX()
    for page in g["pages"]
        for entry in T.read_cognitive_page(store,page;blocks)
            (isnothing(entry) || entry[1]!="dict" || !(entry[2] in selected)) && continue
            isempty(entry[3]) && continue
            SHA.update!(raw,T.JSON.json(Vector{UInt8},entry[3]))
            push!(data,Dict{String,Int}(k=>v for (k,v) in entry[3]))
        end
        empty!(blocks)
    end
    println("input ",digest," count ",length(data)," cells ",sum(length,data)," raw ",bytes2hex(SHA.digest!(raw)))
    flush(stdout)
    data
end

function check(data)
    e=T.CognitiveEpoch()
    t=@timed T.pack_cognition(data;epoch=e)
    ids=IdDict{Any,Nothing}()
    proof=SHA.SHA2_256_CTX()
    for table in data
        slot=e.objects[table]
        @assert e.by_slot[slot]===table && isempty(e.edges[slot])
        cells=e.nodes[slot][3]
        ids[cells]=nothing
        bytes=T.JSON.json(Vector{UInt8},cells)
        @assert bytes==T.JSON.json(Vector{UInt8},[[k,v] for (k,v) in table])
        SHA.update!(proof,bytes)
    end
    GC.gc(true)
    before=Base.gc_live_bytes()
    runs=Float64[]
    sizes=Int[]
    for _ in 1:6
        empty!(e.dirty)
        c=@timed T.pack_cognition(data;epoch=e)
        @assert c.value.incremental.changed_slots==0 && isempty(e.dirty)
        push!(runs,c.time)
        push!(sizes,c.bytes)
    end
    println("repack ",bytes2hex(SHA.digest!(proof))," images ",length(ids)," rows ",sum(length,keys(ids)),
        " first ",t.bytes," live ",before," seconds ",runs," allocated ",sizes)
    flush(stdout)
    wire=(;schema_version=1,e.types,e.nodes,root=t.value.root)
    serialized=T.JSON.json(Vector{UInt8},wire)
    e2=T.CognitiveEpoch()
    restored=T.unpack_cognition(T.parse_json(String(copy(serialized)));epoch=e2)
    @assert restored==data
    for (encoded,owner) in zip(data,restored)
        old=Dict{String,Int}()
        for (name,value) in encoded
            old[name]=value
        end
        @assert collect(old)==collect(owner)
    end
    @assert length(IdDict(x=>nothing for x in restored))==length(data)
    @assert T.JSON.json(Vector{UInt8},(;schema_version=1,e2.types,e2.nodes,wire.root))==serialized
    println("restore bytes ",length(serialized)," digest ",bytes2hex(sha256(serialized)))
end
data=rows_at(T.RunStore(ARGS[1]),parse(Int,ARGS[3]))
check(data[1:min(end,10)])
check(data)
