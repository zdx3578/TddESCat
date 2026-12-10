using Test, TddESCat
const T = TddESCat

@testset "Cognitive owners round-trip current and historical Zlib blocks" begin
    mktempdir() do directory
        T.with_run(directory) do store
            raw = collect(codeunits(repeat("verified cognitive owner\n", 200)))
            metrics = Dict{String,Int}()
            written = T.parse_json(T.JSON.json(T.write_cognitive_owner(store, raw;metrics)))
            fast = transcode(T.CodecZlib.ZlibCompressor(;level=1), raw)
            operands = only(values(T.COMPRESSION_RUN[].choices)).operands
            @test written["codec"] == "zlib-gear-v1"
            @test only(written["chunks"]) == operands.alternative.sha256
            @test operands.alternative.storage == "blobs"
            @test !haskey(metrics,"content_write_and_verify_ns")
            @test T.read_blob(store, only(written["chunks"])) == fast
            @test T.read_cognitive_owner(store, written) == raw

            encoded = transcode(T.CodecZlib.ZlibCompressor, raw)
            historical = Dict("codec" => "zlib-gear-v1", "bytes" => length(raw),
                "sha256" => T.content_hash(raw), "chunks" => [T.write_blob(store, encoded)])
            @test T.read_cognitive_owner(store, historical) == raw
        end
        store = T.RunStore(directory)
        raw = collect(codeunits("no active compression ledger"))
        metrics = Dict{String,Int}()
        written = T.parse_json(T.JSON.json(T.write_cognitive_owner(store, raw;metrics)))
        @test haskey(metrics,"content_write_and_verify_ns")
        @test T.read_cognitive_owner(store, written) == raw

        page = collect(codeunits(repeat("bound cognitive page\n", 20_000)))
        owner = T.parse_json(T.JSON.json(T.write_cognitive_owner(store,page)))
        @test length(owner["chunks"]) <= cld(length(page),131_072)
        @test T.read_cognitive_owner(store,owner) == page
    end
end

@testset "An older page layout stays valid through resumed writes" begin
    mktempdir() do directory
        store=T.RunStore(directory)
        epoch=T.CognitiveEpoch(page_nodes=128)
        event=Dict("event_id"=>"legacy", "sequence"=>1, "response_blob"=>"raw")
        T.atomic_json(T.store_path(store,"events","legacy.json"),event)
        build=(;kind="legacy-page-width")
        rows=[[i] for i in 1:300]
        first=T.checkpoint_cognition!(store,event,(;rows),build;epoch)
        old=T.parse_json(String(T.read_blob(store,first)))["graph"]
        @test old["page_size"] == 128 && length(old["pages"]) > 1
        recovered=T.recover_cognition(store,[(;event)];build,reuse_epoch=true)
        @test recovered.epoch.page_nodes == 128
        @test recovered.owners["rows"] == rows
        push!(recovered.owners["rows"],[301])
        next=T.checkpoint_cognition!(store,event,(;rows=recovered.owners["rows"]),build;epoch=recovered.epoch)
        manifest=T.parse_json(String(T.read_blob(store,next)))
        @test manifest["graph"]["page_size"]==128 && manifest["parent"]==first
        @test T.unpack_epoch_graph(store,manifest["graph"])["rows"]==[rows;[[301]]]
        @test T.unpack_epoch_graph(store,old)["rows"]==rows
    end
end

@testset "Root retirement reuses pages and safely recycles slots after recovery" begin
    mktempdir() do directory
        store,epoch = T.RunStore(directory),T.CognitiveEpoch()
        width = T.COGNITIVE_PAGE_NODES
        event = Dict("event_id"=>"original", "sequence"=>1, "response_blob"=>"raw")
        events = [(;event)]
        T.atomic_json(T.store_path(store,"events","original.json"),event)
        build = (;kind="page-retirement")
        save(owners,writer=epoch) = T.checkpoint_cognition!(store,event,owners,build;epoch=writer)
        recover() = T.recover_cognition(store,events;build,reuse_epoch=true)
        manifest(ref) = T.parse_json(String(T.read_blob(store,ref)))

        kept = [1000]
        retired = [[i] for i in 1:4width]
        first = save((;kept,retired))
        original = manifest(first)["graph"]
        retired_slot = epoch.objects[retired[width+1]]
        retired_page = cld(retired_slot,width)
        original_page = original["pages"][retired_page]
        @test !isnothing(T.parse_json(String(T.read_cognitive_owner(store,original_page)))[mod1(retired_slot,width)])

        second = save((;kept,retired=nothing))
        after = manifest(second)
        @test retired_page ∉ after["changes"]["changed_pages"]
        @test after["graph"]["pages"][retired_page] == original_page
        @test isnothing(epoch.nodes[retired_slot]) && retired_slot ∈ epoch.free
        restored = recover()
        @test restored.owners == Dict("kept"=>kept,"retired"=>nothing)
        @test isnothing(restored.epoch.nodes[retired_slot]) && retired_slot ∈ restored.epoch.free
        @test restored.epoch.pages[retired_page] == original_page
        @test T.unpack_epoch_graph(store,original)["retired"] == retired

        previously_free = Set(restored.epoch.free)
        replacement = [[-i] for i in 1:4width]
        kept = restored.owners["kept"]
        third = manifest(save((;kept,retired=replacement),restored.epoch))
        @test any(x->restored.epoch.objects[x] in previously_free,replacement)
        @test retired_page ∈ third["changes"]["changed_pages"]
        @test recover().owners == Dict("kept"=>kept,"retired"=>replacement)
        @test T.unpack_epoch_graph(store,original)["retired"] == retired
    end
end
