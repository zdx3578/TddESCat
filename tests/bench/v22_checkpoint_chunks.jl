# Compare storage decisions and every recovered byte with a pinned writer.
using TddESCat, SHA, Test
const T=TddESCat

function reference_writer()
    root=normpath(joinpath(@__DIR__,"../.."))
    file=read(`git -C $root show ce5d57e91360026e990467f9ac84e52dfb6ae4d0:julia/TddESCat/src/CognitiveStore.jl`,String)
    bytes2hex(sha256(file))=="a8c6937e3637e3b9004a6cbdc08d9e136258d173b64479dcbdad24df9db54d70" ||
        error("Incorrect reference source")
    a=first(findfirst("function write_cognitive_chunks(",file))
    b=first(findfirst("function read_cognitive_owner(",file))
    old=replace(file[a:prevind(file,b)],"write_cognitive_chunks"=>"old_benchmark_chunks")
    Base.include_string(T,old,"pinned_chunk_writer.jl")
end

function blocks(store,data)
    payloads=NamedTuple[]
    parts=Dict{Tuple{String,Bool},Vector{UInt8}}()
    for i in data["changes"]["changed_pages"]
        p=data["graph"]["pages"][i]
        if p["codec"]!=T.COGNITIVE_PACK
            push!(payloads,(bytes=T.read_cognitive_owner(store,p),single=false))
            continue
        end
        id=only(p["chunks"])
        raw=!isempty(get(p,"raw_chunks",[]))
        block=get!(parts,(id,raw)) do
            source=T.read_blob(store,id)
            bytes=raw ? source : transcode(T.CodecZlib.ZlibDecompressor,source)
            push!(payloads,(;bytes,single=true))
            bytes
        end
        start=p["offset"]
        @test T.content_hash(block[start+1:start+p["bytes"]])==p["sha256"]
    end
    @test sum(row->length(row.bytes),payloads)==data["changes"]["storage"]["payload_bytes"]
    return payloads
end

function compare(writer,sources)
    mktempdir() do scratch
        T.with_compression_run(T.RunStore(scratch)) do store
            results=NamedTuple[]
            owners=Any[]
            trace=T.ExecutionTrace(store)
            expected=map(row->T.content_hash(row.bytes),sources)
            for round in 1:5
                GC.gc()
                metrics=Dict{String,Int}()
                measured=@timed Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
                    [writer(store,row.bytes,row.single;metrics) for row in sources]
                end
                written=measured.value
                for (i,owner) in enumerate(written)
                    @test owner.sha256==expected[i]==T.content_hash(sources[i].bytes)
                    @test T.read_cognitive_owner(store,T.parse_json(T.JSON.json(owner)))==sources[i].bytes
                end
                push!(owners,written)
                push!(results,(;measured.time,measured.bytes,measured.compile_time,metrics,
                    chunks=sum(o->length(o.chunks),written)))
            end
            return (;results,owners,reuses=get(trace.counters,"chunk_encodes_skipped",0),
                source_hash_reuses=get(trace.counters,"checkpoint_source_hash_reuses",0),
                codec_hash_reuses=get(trace.counters,"checkpoint_codec_hash_reuses",0))
        end
    end
end

function run_check(source,manifest,output)
    ispath(output) && error("Existing result")
    store=T.RunStore(source)
    data=T.parse_json(String(T.read_blob(store,manifest)))
    inputs=blocks(store,data)
    old=compare(T.old_benchmark_chunks,inputs)
    new=compare(T.write_cognitive_chunks,inputs)
    @test old.owners==new.owners
    @test old.reuses==new.reuses==new.codec_hash_reuses
    @test new.source_hash_reuses==sum(length(owner.chunks)==1 for stage in new.owners for owner in stage)
    @test first(new.results).chunks==data["changes"]["storage"]["blocks"]
    @show new.reuses old.results[end] new.results[end]
    T.atomic_json(output,(;manifest,storage=data["changes"]["storage"],
        new.reuses,new.source_hash_reuses,new.codec_hash_reuses,reference=old.results,current=new.results))
end

reference_writer()
@testset "每个已提交的变更块原样解码与重新写入" begin
    Base.invokelatest(run_check,ARGS...)
end
