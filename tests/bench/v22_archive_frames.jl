# Check codec interoperability directly from a pinned archive. This reads no
# file named by the publisher and issues no solver, restore or acceptance call.
using CodecZlib, JSON, SHA

const BLOCK_BYTES = 1 << 20

function member_size(n)
    n isa Int && n >= 0 || error("Invalid member size")
    return n
end

function gzip_digest(io, row, n)
    haskey(row, "frames") && error("Unexpected gzip frame index")
    packed = member_size(row["packed"])
    # Consume the first gzip stream only, including its trailer. Readahead
    # can include the next file, so use the actual input count from the codec.
    start = position(io)
    stream = GzipDecompressorStream(io; gziponly=true, stop_on_end=true)
    plain = SHA256_CTX()
    try
        left = n
        while left > 0
            part = read(stream, min(left, BLOCK_BYTES))
            isempty(part) && error("Truncated gzip")
            SHA.update!(plain, part)
            left -= length(part)
        end
        eof(stream) || error("Excess gzip output")
        CodecZlib.TranscodingStreams.stats(stream).transcoded_in == packed || error("Wrong gzip boundary")
    finally
        close(stream)
    end
    seek(io, start)
    coded = SHA256_CTX()
    left = packed
    while left > 0
        part = read(io, min(left, BLOCK_BYTES))
        isempty(part) && error("Truncated payload")
        SHA.update!(coded, part)
        left -= length(part)
    end
    return bytes2hex(SHA.digest!(plain)), bytes2hex(SHA.digest!(coded))
end

function zstd_digest(io, row, n)
    sizes = row["frames"]
    sizes isa Vector && length(sizes) == max(1, cld(n, BLOCK_BYTES)) || error("Wrong number of Zstd frames")
    coded, plain = SHA256_CTX(), SHA256_CTX()
    for count in sizes
        size = min(n, BLOCK_BYTES)
        bound = ccall((:ZSTD_compressBound, "libzstd.so.1"), Csize_t, (Csize_t,), size)
        0 < member_size(count) <= bound || error("Invalid Zstd frame length")
        frame = read(io, count)
        length(frame) == count && count >= 4 && frame[1:4] == UInt8[0x28, 0xb5, 0x2f, 0xfd] ||
            error("Missing Zstd frame")
        ccall((:ZSTD_findFrameCompressedSize, "libzstd.so.1"), Csize_t,
              (Ptr{UInt8}, Csize_t), frame, count) == count || error("Wrong Zstd boundary")
        ccall((:ZSTD_getFrameContentSize, "libzstd.so.1"), Culonglong,
              (Ptr{UInt8}, Csize_t), frame, count) == size || error("Wrong Zstd content size")
        block = Vector{UInt8}(undef, size)
        ccall((:ZSTD_decompress, "libzstd.so.1"), Csize_t,
              (Ptr{UInt8}, Csize_t, Ptr{UInt8}, Csize_t), block, size, frame, count) == size ||
            error("Invalid Zstd frame")
        SHA.update!(coded, frame)
        SHA.update!(plain, block)
        n -= size
    end
    return bytes2hex(SHA.digest!(plain)), bytes2hex(SHA.digest!(coded))
end

function check_archive_frames(folder, index_sha256)
    file = joinpath(folder, "records.seal.json")
    isfile(file) && !islink(file) || error("Missing index")
    index = read(file)
    bytes2hex(sha256(index)) == index_sha256 || error("Index changed")
    info = JSON.parse(index; dicttype=Dict{String,Any}, allownan=false)
    format = info["format"]
    format in ("public-files/gzip-v1", "public-files/zstd-v1") || error("Unknown archive format")
    gzip = format == "public-files/gzip-v1"
    data = joinpath(folder, gzip ? "records.gz" : "records.zst")
    other = joinpath(folder, gzip ? "records.zst" : "records.gz")
    isfile(data) && !islink(data) && !ispath(other) && !islink(other) || error("Ambiguous payload")
    bytes = member_size(info["bytes"])
    files = length(info["entries"])
    files > 0 && filesize(data) == bytes || error("Truncated payload")
    original_bytes = open(data, "r") do io
        total = 0
        last = ""
        for row in info["entries"]
            row["path"] > last || error("Duplicate or reordered member")
            last = row["path"]
            start = member_size(row["offset"])
            start == position(io) || error("Noncontiguous member")
            size = member_size(row["size"])
            plain, coded = gzip ? gzip_digest(io, row, size) : zstd_digest(io, row, size)
            position(io) - start == member_size(row["packed"]) || error("Wrong member boundary")
            plain == row["sha256"] && coded == row["packed_sha256"] || error("Wrong member digest")
            total = Base.checked_add(total, size)
        end
        eof(io) && position(io) == bytes || error("Unexpected payload tail")
        total
    end
    return (; format, index_sha256, files, original_bytes, packed_bytes=bytes, formal_acceptance=false)
end

abspath(PROGRAM_FILE) == (@__FILE__) && println(JSON.json(check_archive_frames(ARGS...)))
