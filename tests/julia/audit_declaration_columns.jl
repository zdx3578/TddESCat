# Replay a sealed stream one chunk at a time. Both encoders see the same rows.
# Verify the full payload after encoding and leave it for a second Python reader.
using TddESCat
const T=TddESCat

function declarations(store,chunk)
    bytes=transcode(T.CodecZlib.ZlibDecompressor,T.read_blob(store,chunk["sha256"]))
    source=T.decode_declarations(bytes,chunk)
    fields=sort!(collect(keys(first(source))))
    schema=Tuple(Symbol.(fields))
    @assert all(q->keys(q)==Set(fields),source)
    return source,NamedTuple[NamedTuple{schema}(Tuple(q[k] for k in fields)) for q in source]
end

function run(input,output,name)
    original=T.read_json(T.store_path(input,"decisions",name))
    sha=T.content_hash_file(T.store_path(input,"decisions",name))
    @assert sha==T.read_json(T.store_path(input,"commands",name))["dispatch"]["decision_sha256"]
    storage=T.effect_declarations_storage(original)
    _,warm=declarations(input,first(storage["chunks"]))
    T.encode_declarations(warm,Dict{Tuple,Bool}())
    T.compressed_declarations(warm)
    paired=NamedTuple[]
    plans=Dict{Tuple,Bool}()
    chunks=map(enumerate(storage["chunks"])) do (i,chunk)
        source,rows=declarations(input,chunk)
        if isodd(i)
            plain=@timed T.compressed_declarations(rows)
            proposed=@timed T.encode_declarations(rows,plans)
        else
            proposed=@timed T.encode_declarations(rows,plans)
            plain=@timed T.compressed_declarations(rows)
        end
        data=proposed.value
        @assert T.parse_json(String(transcode(T.CodecZlib.ZlibDecompressor,plain.value.payload)))==source
        record=Dict{String,Any}("sha256"=>T.write_blob(output,data.payload),"bytes"=>data.bytes,"count"=>length(rows))
        hasproperty(data,:layout) && (record["layout"]=data.layout)
        @assert T.decode_declarations(transcode(T.CodecZlib.ZlibDecompressor,data.payload),record)==source
        for (label,t) in (("raw",plain),("learned",proposed))
            push!(paired,(;chunk=i,label,t.time,t.bytes,plain=t.value.bytes,stored=length(t.value.payload)))
        end
        record
    end
    learned=count(c->haskey(c,"layout"),chunks)
    codec=learned>0 ? T.DECLARATION_COLUMN_CODEC : T.EFFECT_DECLARATIONS_CODEC
    result=(;effect_declarations_storage=(;codec,count=storage["count"],chunks))
    T.atomic_json(T.store_path(output,"decisions",name),result)
    T.atomic_json(T.store_path(output,"profile",name),paired)
    summary(label)=(; (k=>sum(getproperty(r,k) for r in paired if r.label==label) for k in (:time,:bytes,:plain,:stored))...)
    println(T.JSON.json((;name,sha,matched=storage["count"],chunks=length(chunks),learned,
        layouts=length(plans),raw=summary("raw"),proposed=summary("learned"))))
    flush(stdout)
end
ispath(ARGS[2]) && error("Choose a fresh output directory")
for name in ARGS[3:end]
    run(T.RunStore(ARGS[1]),T.RunStore(ARGS[2]),name)
end
