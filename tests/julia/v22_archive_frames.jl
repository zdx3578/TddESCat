module PublicArchiveFrames
using Test, Libdl
include(joinpath(@__DIR__, "../bench/v22_archive_frames.jl"))

function check_member(folder, codec, raw, packed; sizes=[length(packed)])
    gzip = codec == "gzip"
    entry = Dict{String,Any}("path"=>"file", "offset"=>0, "packed"=>length(packed), "size"=>length(raw),
                             "sha256"=>bytes2hex(sha256(raw)), "packed_sha256"=>bytes2hex(sha256(packed)))
    gzip || (entry["frames"] = sizes)
    write(joinpath(folder, gzip ? "records.gz" : "records.zst"), packed)
    index = JSON.json((; format="public-files/$codec-v1", entries=[entry], bytes=length(packed)))
    write(joinpath(folder, "records.seal.json"), index)
    return check_archive_frames(folder, bytes2hex(sha256(index)))
end

function check_damage(codec, original, empty, changed)
    mktempdir() do dir
        raw = Vector{UInt8}(codeunits("foo"))
        report = check_member(dir, codec, raw, original)
        @test report.original_bytes == 3 && !report.formal_acceptance
        @test_throws ErrorException check_archive_frames(dir, "0"^64)
        @test check_member(dir, codec, UInt8[], empty).original_bytes == 0
        # Pin the newly changed bytes too. Member boundaries and the digest of
        # the original must still reject a second stream, loss or substitution.
        for damaged in (vcat(original, empty), original[1:end-1], vcat(original, 0x00), changed)
            @test_throws Exception check_member(dir, codec, raw, damaged)
        end
        @test_throws Exception check_member(dir, codec, raw[2:end], original)
        @test_throws Exception check_member(dir, codec, vcat(raw, 0x00), original)
    end
end

@testset "gzip members and indexed Zstd frames" begin
    gzip(s) = transcode(GzipCompressor, Vector{UInt8}(codeunits(s)))
    check_damage("gzip", gzip("foo"), gzip(""), gzip("bar"))
    if !isempty(Libdl.find_library(["libzstd.so.1"]))
        foo = hex2bytes("28b52ffd2003190000666f6f")
        check_damage("zstd", foo, hex2bytes("28b52ffd2000010000"), hex2bytes("28b52ffd2003190000626172"))
        full = hex2bytes("28b52ffda0000010005400001041410100fbff39c00202001041020010410200104102001041020010410200104103001041")
        mktempdir() do dir
            raw = vcat(fill(0x41, BLOCK_BYTES), codeunits("foo"))
            packed = vcat(full, foo)
            valid = [length(full), length(foo)]
            @test check_member(dir, "zstd", raw, packed; sizes=valid).original_bytes == BLOCK_BYTES + 3
            for sizes in ([true, 12], [length(packed)], valid .+ [1, -1], valid .+ [-1, 1])
                @test_throws Exception check_member(dir, "zstd", raw, packed; sizes)
            end
        end
    end
end
end
