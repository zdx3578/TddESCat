# The original gear codec chooses its small-input parameters from the total
# length. No large-input boundary can occur before the choice becomes known.
# Keep that prefix and the current partial chunk, never the whole JSON string.
mutable struct CognitiveStream <: IO
    store::RunStore
    digest::Ptr{Cvoid}
    chunks::Vector{String}
    raw_chunks::Vector{Int}
    buffer::Vector{UInt8}
    rolling::UInt64
    bytes::Int
end

function publish_pending_chunk!(sink)
    feed_content_hash!(sink.digest,sink.buffer)
    publish_cognitive_chunk!(sink.store,sink.chunks,sink.raw_chunks,sink.buffer,false,nothing)
    empty!(sink.buffer)
    sink.rolling=zero(UInt64)
end

function Base.unsafe_write(sink::CognitiveStream,ptr::Ptr{UInt8},n::UInt)
    # The pointer is only borrowed for the duration of write. Copy into the
    # pending buffer at chunk boundaries or at the end of the caller's slice.
    sink.digest==C_NULL && error("Cognitive stream already closed")
    n==0 && return 0
    bytes=unsafe_wrap(Vector{UInt8},ptr,Int(n);own=false)
    first=1
    initial=length(sink.buffer)
    rolling=sink.rolling
    @inbounds for i in eachindex(bytes)
        rolling=(rolling<<1)+COGNITIVE_GEAR[Int(bytes[i])+1]
        count=initial+i-first+1
        if count>=COGNITIVE_LARGE_MAX || (count>=COGNITIVE_LARGE_MIN && iszero(rolling & COGNITIVE_LARGE_MASK))
            resize!(sink.buffer,count)
            copyto!(sink.buffer,initial+1,bytes,first,i-first+1)
            publish_pending_chunk!(sink)
            rolling=zero(UInt64)
            first=i+1
            initial=0
        end
    end
    if first<=n
        resize!(sink.buffer,initial+Int(n)-first+1)
        copyto!(sink.buffer,initial+1,bytes,first,Int(n)-first+1)
    end
    sink.rolling=rolling
    sink.bytes+=Int(n)
    return Int(n)
end

function write_cognitive_stream(feed,store)
    sink=CognitiveStream(store,C_NULL,String[],Int[],UInt8[],zero(UInt64),0)
    digest=stream_content_hash() do ctx
        sink.digest=ctx
        try
            feed(sink)
            if !isempty(sink.chunks) && !isempty(sink.buffer)
                publish_pending_chunk!(sink)
            end
        finally
            sink.digest=C_NULL
        end
    end
    # The uncut prefix could still be a small input. Apply exactly its old
    # chunking rule, including the empty and the one-chunk cases.
    isempty(sink.chunks) && return write_cognitive_owner(store,sink.buffer)
    return cognitive_chunk_owner(sink.chunks,sink.raw_chunks,sink.bytes,digest)
end

function write_cognitive_json(store,value)
    return write_cognitive_stream(store) do io
        JSON.json(io,value;bufsize=64*1024)
    end
end
