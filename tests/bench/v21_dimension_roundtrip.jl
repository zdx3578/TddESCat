# The Julia runtime and the sealed Python library must refer to identical programs.
using TddESCat, Test
const T = TddESCat

function audit_dimensions(path)
    data = T.parse_json(read(path, String))
    material = data["material"]
    restored = map(d -> T.dimension_material(T.restore_dimension(d)), material)
    @testset "维度定义、参数次序、回执用途与生产标识" begin
        known = Set{String}()
        for (d, r) in zip(material, restored)
            @test T.canonical_bytes(d) == T.canonical_bytes(r)
            @test all(in(known), get(r.program, "inputs", []))
            push!(known, T.semantic_hash(r))
        end
        @test length(known) == length(material) == data["storage"]["definition"]
        @test T.semantic_hash(restored) == data["digest"]
        @test T.RESPONSE_SCHEMA == data["response"]
        @test all(in(known), T.semantic_hash.(T.RESPONSE_SIGNATURES))
        @test data["verified"] == data["storage"]["reading"]
    end
end
audit_dimensions(only(ARGS))
