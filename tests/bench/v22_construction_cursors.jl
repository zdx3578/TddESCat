# Offline migration cost only. Read every committed ancestor, including the
# intermediate roots no longer named in the cognitive journal. Never publish a
# replacement manifest, checkpoint pointer or scientific verdict.
using Test, TddESCat
const T=TddESCat

function replay_cursors(source,output)
    public_store=T.RunStore(source)
    root=T.read_json(joinpath(source,"learning","cognitive-current.json"))["manifest"]
    chain=String[]
    while !isnothing(root)
        root in chain && error("Cycle in committed checkpoints")
        push!(chain,root)
        root=T.parse_json(String(T.read_blob(public_store,root)))["parent"]
    end
    mkpath(output)
    store=T.RunStore(output)
    trace=T.ExecutionTrace(store)
    counts=Dict{String,Int}()
    inputs=Ref{Any}(nothing)
    open(joinpath(output,"observations.jsonl"),"w") do log
        Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
            T.with_compression_run(store) do writer
                for digest in reverse(chain)
                    text=String(T.read_blob(public_store,digest))
                    data=T.JSON.parse(text)
                    release=data["knowledge_release"]
                    cursors=release["pending"]["open_construction"]["cursors"]
                    rows=T.JSON.json(cursors)
                    @test occursin("\"cursors\":"*rows,text)
                    descriptor=(pending=(open_construction=(;cursors),),)
                    captured=@timed T.store_construction_cursors(writer,descriptor,inputs[])
                    # Emit the writer's original field order, including small
                    # queues kept inline. The unordered readback is test input only.
                    marker=captured.value.pending.open_construction.cursors
                    marker_bytes=ncodeunits(T.JSON.json(marker))
                    record=T.parse_json(T.JSON.json(captured.value))
                    inputs[]=Dict("knowledge_release"=>record)
                    verified=T.checked_cursor_release(store,descriptor,record)
                    @test T.parse_json(T.JSON.json(verified))==record
                    logical=T.read_construction_cursors(store,record)
                    @test logical["pending"]["open_construction"]["cursors"]==cursors
                    owner=record["pending"]["open_construction"]["cursors"]
                    if owner isa AbstractDict
                        @test T.read_cognitive_owner(store,owner["source"])==codeunits(rows)
                        @test owner["source"]["sha256"]==T.content_hash(rows)
                    end
                    sample=(;digest,committed_bytes=ncodeunits(text),rows=length(cursors),
                        prior_bytes=ncodeunits(rows),marker_bytes,owner=marker,
                        sha256=T.content_hash(rows),captured.time,captured.bytes,captured.compile_time)
                    println(log,T.JSON.json(sample))
                    for (k,v) in (("manifests",1),("rows",length(cursors)),("committed_bytes",ncodeunits(text)),
                            ("prior_bytes",ncodeunits(rows)),("marker_bytes",marker_bytes))
                        counts[k]=get(counts,k,0)+v
                    end
                end
            end
        end
    end
    counts["reuses"]=get(trace.counters,"construction_cursor_owner_reuses",0)
    for folder in ("blobs","learning")
        base=joinpath(output,folder)
        counts[folder]=isdir(base) ? sum(filesize(joinpath(root,name)) for
            (root,_,files) in walkdir(base) for name in files;init=0) : 0
    end
    T.atomic_json(joinpath(output,"summary.json"),counts)
    return counts
end

@testset "按公开根逐份验证构造队列的物理编码" begin
    base,output=ARGS[1:2]
    ispath(output) && error("Existing output")
    startswith(relpath(abspath(output),abspath(base)),".."*Base.Filesystem.path_separator) ||
        error("Write the review outside the original public tree")
    for game in T.read_json(joinpath(base,"manifest.json"))["launch"]["games"]
        length(ARGS)>2 && !(game in ARGS[3:end]) && continue
        source=joinpath(base,"captures",game,game,"public")
        @show game replay_cursors(source,joinpath(output,game))
        flush(stdout)
    end
end
