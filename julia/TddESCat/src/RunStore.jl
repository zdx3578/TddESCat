struct RunStore
    public_dir::String
end

store_path(store, parts...) = joinpath(store.public_dir, parts...)

# SHA.update! copies one 64-byte block at a time. With String code units,
# Julia 1.12 checks aliases by hashing the backing string on each copy.
# Give a multi-block message one contiguous byte buffer.
sha_input(bytes) = bytes
sha_input(bytes::Base.CodeUnits{UInt8}) = length(bytes)>64 ? Vector{UInt8}(bytes) : bytes
sha_input(text::AbstractString) = sha_input(codeunits(String(text)))
content_hash(bytes) = bytes2hex(sha256(sha_input(bytes)))
content_hash(text::AbstractString) = content_hash(codeunits(String(text)))

function content_hash(bytes::Union{Vector{UInt8},Base.CodeUnits{UInt8,String}})
    # Larger evidence buffers use the same host SHA-256 implementation as file seals.
    length(bytes)<1024 && return bytes2hex(sha256(sha_input(bytes)))
    digest=Vector{UInt8}(undef,32)
    result=GC.@preserve bytes digest ccall((:SHA256,libcrypto),Ptr{UInt8},
        (Ptr{UInt8},Csize_t,Ptr{UInt8}),pointer(bytes),length(bytes),pointer(digest))
    result==C_NULL && error("Could not hash the evidence buffer")
    return bytes2hex(digest)
end

content_hash_file(path) = open(content_hash_io, path, "r")

function content_hash_io(io)
    # OpenSSL uses the host's SHA-256 instructions when available. Keep the
    # same content address as the ordinary in-memory SHA-256 path.
    ctx = ccall((:EVP_MD_CTX_new, libcrypto), Ptr{Cvoid}, ())
    ctx == C_NULL && error("Could not initialize a SHA-256 file digest")
    try
        method = ccall((:EVP_sha256, libcrypto), Ptr{Cvoid}, ())
        ccall((:EVP_DigestInit_ex, libcrypto), Cint, (Ptr{Cvoid},Ptr{Cvoid},Ptr{Cvoid}),
            ctx,method,C_NULL)==1 || error("Could not initialize a SHA-256 file digest")
        buffer = Vector{UInt8}(undef, 64 * 1024)
        while !eof(io)
            count = readbytes!(io, buffer)
            ccall((:EVP_DigestUpdate, libcrypto), Cint, (Ptr{Cvoid},Ptr{UInt8},Csize_t),
                ctx,buffer,count)==1 || error("Could not update a SHA-256 file digest")
        end
        digest = Vector{UInt8}(undef, 32)
        output_size = Ref{Cuint}(0)
        ccall((:EVP_DigestFinal_ex, libcrypto), Cint, (Ptr{Cvoid},Ptr{UInt8},Ref{Cuint}),
            ctx,digest,output_size)==1 && output_size[]==length(digest) || error("Could not finish a SHA-256 file digest")
        return bytes2hex(digest)
    finally
        ccall((:EVP_MD_CTX_free, libcrypto), Cvoid, (Ptr{Cvoid},), ctx)
    end
end
utc_timestamp() = string(now(UTC)) * "Z"

function sync_directory(directory)
    handle = ccall(:open, Cint, (Cstring, Cint), directory, 0)
    systemerror("open directory", handle < 0)
    try
        systemerror("fsync directory", ccall(:fsync, Cint, (Cint,), handle) != 0)
    finally
        ccall(:close, Cint, (Cint,), handle)
    end
end

function atomic_write(write_content::Function, path)
    directory = dirname(path)
    mkpath(directory)
    temp, io = mktemp(directory)
    try
        result = write_content(io)
        flush(io)
        systemerror("fsync file", ccall(:fsync, Cint, (Cint,), fd(io)) != 0)
        close(io)
        systemerror("rename", ccall(:rename, Cint, (Cstring, Cstring), temp, path) != 0)
        sync_directory(directory)
        return result
    finally
        isopen(io) && close(io)
        isfile(temp) && rm(temp)
    end
end

function atomic_write(path, bytes)
    return atomic_write(path) do io
        write(io, bytes)
        nothing
    end
end

function atomic_json(path, value; digest=false)
    return atomic_write(path) do io
        JSON.json(io, value)
        write(io, UInt8('\n'))
        digest || return nothing
        flush(io)
        seekstart(io)
        return content_hash_io(io)
    end
end
parse_json(text) = JSON.parse(text; dicttype=Dict{String,Any}, allownan=false)
read_json(path) = JSON.parsefile(path; dicttype=Dict{String,Any}, allownan=false)

function with_run(f, public_dir::AbstractString;wait=false)
    dir = abspath(public_dir)
    mkpath(dir)
    return open(joinpath(dir, ".writer.lock"), "a") do io
        # A run has a single owner. Independent scientific publications wait
        # for the shared atomic head before comparing dependencies and merging.
        flags=wait ? 2 : 6
        while ccall(:flock,Cint,(Cint,Cint),fd(io),flags)!=0
            Base.Libc.errno()==Base.Libc.EINTR && continue
            systemerror("run already has a writer",true)
        end
        with_compression_run(f,RunStore(dir))
    end
end

function write_blob(store, bytes)
    digest = content_hash(bytes)
    path = store_path(store, "blobs", digest)
    if isfile(path)
        read(path) == bytes || error("Existing blob digest mismatch")
    else
        atomic_write(path, bytes)
    end
    return digest
end

function read_blob(store, digest)
    digest isa String && occursin(r"^[a-f0-9]{64}\z", digest) || error("Invalid blob digest")
    bytes = read(store_path(store, "blobs", digest))
    content_hash(bytes) == digest || error("Blob digest mismatch")
    return bytes
end

function records(store, folder)
    directory = store_path(store, folder)
    isdir(directory) || return Dict{String,Any}[]
    field = folder == "events" ? "event_id" : "command_id"
    return map(filter(name -> endswith(name, ".json"), readdir(directory))) do name
        data = read_json(joinpath(directory, name))
        get(data, field, "") * ".json" == name || error("Mismatched record identity")
        data
    end
end

function save_command(store, command)
    atomic_json(store_path(store, "commands", command["command_id"] * ".json"), command)
end

function commit_event(store, event)
    path = store_path(store, "events", event["event_id"] * ".json")
    if isfile(path)
        read_json(path) == event || error("Conflicting event identity")
    else
        atomic_json(path, event)
    end
    return event
end

# Bind operation evidence to the active original recorder. Spawned reduction
# tasks inherit the same store and a synchronized bounded capture budget.
mutable struct OperationReceipts
    recorder
    lock::ReentrantLock
    counts::Dict{Tuple{String,String},Int}
    seen::Set{String}
end
const OPERATION_RECEIPTS = Base.ScopedValues.ScopedValue{Union{Nothing,OperationReceipts}}(nothing)

function record_operation!(contents,family,operation,work;limit=6,identified=false)
    capture = OPERATION_RECEIPTS[]
    isnothing(capture) && return
    lock(capture.lock) do
        key = (family,operation)
        count = get(capture.counts,key,0)
        !identified && count>limit && return
        cutoff = capture.recorder.before_ref
        isnothing(cutoff) && return
        directory = store_path(capture.recorder.store,"learning","operations")
        if !identified && count==limit
            capture.counts[key]=count+1
            skipped=joinpath(directory,content_hash(family * "/" * operation) * "-sampled.json")
            isfile(skipped) || atomic_json(skipped,(;family,operation,cutoff,status="sample_limit",limit))
            return
        end
        units = work isa Function ? work() : work
        if units>4096
            # A dropped capture conveys no finite result. A later smaller call
            # in this operation class is still eligible for inspection.
            omitted=family * "/" * operation * ":size"
            if omitted ∉ capture.seen
                skipped = joinpath(directory,content_hash(omitted) * "-omitted.json")
                isfile(skipped) || atomic_json(skipped,(;family,operation,cutoff,status="omitted_size",work=units))
                push!(capture.seen,omitted)
            end
            return
        end
        body = contents()
        identity = content_hash(JSON.json((;family,operation,body)))
        identity in capture.seen && return
        raw = JSON.json((;family,operation,cutoff,body))
        path = joinpath(directory,content_hash(raw) * ".json")
        isfile(path) || atomic_write(path,raw)
        push!(capture.seen,identity)
        identified || (capture.counts[key] = count+1)
    end
    return
end
