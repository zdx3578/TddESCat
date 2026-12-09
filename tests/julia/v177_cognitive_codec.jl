using Test, TddESCat
const T = TddESCat

@testset "Cognitive owners round-trip current and historical Zlib blocks" begin
    mktempdir() do directory
        T.with_run(directory) do store
            raw = collect(codeunits(repeat("verified cognitive owner\n", 200)))
            written = T.parse_json(T.JSON.json(T.write_cognitive_owner(store, raw)))
            fast = transcode(T.CodecZlib.ZlibCompressor(;level=1), raw)
            @test written["codec"] == "zlib-gear-v1"
            @test T.read_blob(store, only(written["chunks"])) == fast
            @test T.read_cognitive_owner(store, written) == raw

            encoded = transcode(T.CodecZlib.ZlibCompressor, raw)
            historical = Dict("codec" => "zlib-gear-v1", "bytes" => length(raw),
                "sha256" => T.content_hash(raw), "chunks" => [T.write_blob(store, encoded)])
            @test T.read_cognitive_owner(store, historical) == raw
        end
    end
end
