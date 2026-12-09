using Test
using TddESCat

const T = TddESCat

@testset "effect declaration storage keeps the original logical decisions" begin
    mktempdir() do directory
        store = T.RunStore(directory)
        filename = "c000000003.json"
        rows = [Dict{String,Any}("query_ref" => string(i), "reads" => ["e-previous"])
            for i in 1:(T.EFFECT_DECLARATIONS_CHUNK_ROWS + 1)]
        rows[1]["expression"] = nothing
        record = Dict{String,Any}("command_id" => "c000000003", "action" => Dict("id" => 2),
            "before_ref" => "e-previous", "effect_declarations" => rows)
        path = T.store_path(store, "decisions", filename)
        inline = merge(record, Dict("effect_declarations" => rows[1:end-1]))
        inline_digest = T.write_public_decision(store, filename, inline)
        @test inline_digest == T.content_hash_file(path)
        @test T.read_json(path) == inline
        @test T.read_public_decision(store, filename) == inline
        @test !isdir(T.store_path(store, "blobs"))

        digest = T.write_public_decision(store, filename, record)
        stored = T.read_json(path)
        storage = stored["effect_declarations_storage"]
        chunks = storage["chunks"]
        @test digest == T.content_hash_file(path)
        @test !haskey(stored, "effect_declarations")
        @test getindex.(chunks, "count") == [T.EFFECT_DECLARATIONS_CHUNK_ROWS, 1]
        @test T.read_public_decision(store, filename) == record
        @test T.check_decision_blobs(store, stored) === nothing
        @test haskey(rows[1], "expression") && !haskey(rows[2], "expression")

        blob = T.blob_path(store, chunks[1]["sha256"])
        T.atomic_write(blob, UInt8[0x00])
        @test_throws ErrorException T.check_decision_blobs(store, stored)
        @test_throws ErrorException T.read_public_decision(store, filename)
        pop!(chunks)
        T.atomic_json(path, stored)
        @test_throws ErrorException T.read_public_decision(store, filename)

        T.atomic_json(path, record)
        @test T.read_public_decision(store, filename) == record
    end
end
