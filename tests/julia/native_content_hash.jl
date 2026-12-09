using SHA, Test, TddESCat
const T = TddESCat

@testset "Native evidence buffers retain their original SHA-256 identities" begin
    for size in (0, 63, 64, 65, 1023, 1024, 1025, 16384, 262145)
        bytes = [UInt8(mod(17i, 256)) for i in 1:size]
        expected = bytes2hex(sha256(bytes))
        @test T.content_hash(bytes) == expected
        @test T.content_hash(codeunits(String(copy(bytes)))) == expected
    end
    text = repeat("原始证据α\n", 350)
    expected = bytes2hex(sha256(codeunits(text)))
    @test T.content_hash(text) == expected
    @test T.content_hash(SubString(text, firstindex(text), lastindex(text))) == expected
    raw = collect(codeunits(text))
    subset = @view raw[1:2:end]
    @test T.content_hash(subset) == bytes2hex(sha256(collect(subset)))
    mktemp() do file, io
        write(io, raw)
        flush(io)
        @test T.content_hash_file(file) == expected
    end
end
