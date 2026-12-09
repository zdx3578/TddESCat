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
    end
end
