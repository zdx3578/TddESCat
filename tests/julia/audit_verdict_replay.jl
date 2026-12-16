# Re-encode indexed checks and recover each public verdict from the original
# dispatch chunks. Keep the historical input directory read-only.
using TddESCat
const T=TddESCat
const FIELDS=(T.VERDICT_INPUTS...,T.VERDICT_OUTPUTS...)

function replay(store,inventory,name,output)
    function read_indexed(folder)
        path=joinpath(store.public_dir,folder,name)
        T.content_hash_file(path)==inventory["public/$folder/$name"] || error("Source digest mismatch")
        return T.read_json(path)
    end
    decision=read_indexed("decisions")
    digest=read_indexed("commands")["dispatch"]["decision_sha256"]
    @assert digest==inventory["public/decisions/$name"]
    check=read_indexed("checks")
    original=check["effect_query_checks"]
    fields=Set(string.(FIELDS))
    @assert all(c->keys(c)==fields,original)
    checks=NamedTuple[NamedTuple{FIELDS}(Tuple(c[string(k)] for k in FIELDS)) for c in original]
    view=(;format="sealed-effect-coverage/v1",decision_sha256=digest,count=length(checks))
    function encode()
        table=T.pack_effect_verdicts(checks,view)
        @assert table isa NamedTuple
        return T.JSON.json(Vector{UInt8},(;event_ref=check["event_ref"],coverage=(queries=view,),effect_query_checks=table))
    end
    function baseline()
        length(T.JSON.json(Vector{UInt8},checks))
    end
    runs=NamedTuple[]
    for (i,compact) in enumerate((false,true,true,false,false,true))
        measure=@timed compact ? encode() : baseline()
        compact && write(joinpath(output,name),measure.value)
        push!(runs,(;warm=i>2,compact,measure.time,measure.bytes,encoded=compact ? length(measure.value) : measure.value))
    end
    claims=Dict{String,Any}[]
    for chunk in T.effect_declarations_storage(decision)["chunks"]
        bytes=transcode(T.CodecZlib.ZlibDecompressor,T.read_blob(store,chunk["sha256"]))
        @assert length(bytes)==chunk["bytes"]
        rows=T.decode_declarations(bytes,chunk)
        @assert length(rows)==chunk["count"]
        append!(claims,[Dict{String,Any}(string(k)=>r[string(k)] for k in T.VERDICT_INPUTS) for r in rows])
    end
    stored=T.read_json(joinpath(output,name))
    table=stored["effect_query_checks"]
    measured=@timed T.expand_effect_verdicts!(stored,claims,digest)
    @assert measured.value["effect_query_checks"]==original
    println(T.JSON.json((;name,matched=length(original),templates=length(table["templates"]),
        order=table["query_sha256"],results=table["output_sha256"],runs,read_seconds=measured.time)))
    flush(stdout)
end
store=T.RunStore(ARGS[1])
inventory=Dict(f["path"]=>f["sha256"] for f in T.read_json(joinpath(ARGS[1],"artifact-index.json"))["files"])
for name in ARGS[3:end]
    replay(store,inventory,name,ARGS[2])
end
