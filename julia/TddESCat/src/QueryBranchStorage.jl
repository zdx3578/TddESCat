# Only the ordered numeric alternatives of a rejected query can be shared.
# The binding, action, rejection, provenance and plan remain local. The
# dispatch signs the physical record. Readers restore the original tree
# before checking any semantic hash (including the version of each query).
const QUERY_BRANCH_CODEC="public-query-branches/zlib-hex-v1"

function map_query_branches(rewrite,record)
    batch=get(record,"query_batch",nothing)
    isnothing(batch) && return record
    # Keep the original vector if no child changed. Payloads can be live
    # named tuples or dictionaries from an older decision.
    function update(f,row,key)
        values=response_field(row,key)
        isnothing(values) && return row
        out=nothing
        for (i,value) in enumerate(values)
            next=f(value)
            next===value && continue
            isnothing(out) && (out=collect(Any,values))
            out[i]=next
        end
        isnothing(out) ? row : decision_field(row,key,out)
    end
    function effect(port)
        rows=response_field(port,:branches)
        isnothing(rows) && return port
        changed=rewrite(rows)
        changed===rows ? port : decision_field(port,:branches,changed)
    end
    function rejection(row)
        evidence=response_field(row,:evidence)
        isnothing(evidence) && return row
        next=update(effect,evidence,:effects)
        next===evidence ? row : decision_field(row,:evidence,next)
    end
    binding(row)=update(rejection,row,:rejections)
    attempt(row)=update(binding,row,:bindings)
    saved=update(attempt,batch,:attempts)
    saved===batch ? record : decision_field(record,:query_batch,saved)
end

function pack_query_branches(record)
    haskey(record,"query_branch_storage") && error("Expected logical query branches")
    entries=Dict{String,NamedTuple}()
    # Identity only avoids repeating a serialization inside a single write.
    # Distinct vectors are shared only after hashing their exact wire content.
    memo=IdDict{Any,Any}()
    saved=map_query_branches(record) do rows
        rows isa Union{Tuple,AbstractVector} || error("Expected a query branch list")
        length(rows)>=4 || return rows
        get!(memo,rows) do
            raw=JSON.json(Vector{UInt8},rows)
            length(raw)>=2048 || return rows
            key=content_hash(raw)
            if !haskey(entries,key)
                payload=transcode(CodecZlib.ZlibCompressor(;level=1),raw)
                # Include the reference, both keys and the first inventory.
                2*length(payload)+320<length(raw) || return rows
                entries[key]=(;bytes=length(raw),payload=bytes2hex(payload))
            end
            (;query_branch_list=key)
        end
    end
    isempty(entries) && return record
    return decision_field(saved,:query_branch_storage,(;codec=QUERY_BRANCH_CODEC,entries))
end

function expand_query_branches(record)
    entries=if haskey(record,"query_branch_storage")
        storage=record["query_branch_storage"]
        storage isa AbstractDict && length(storage)==2 && get(storage,"codec",nothing)==QUERY_BRANCH_CODEC &&
            get(storage,"entries",nothing) isa AbstractDict && !isempty(storage["entries"]) ||
            error("Invalid query branch storage")
        storage["entries"]
    else
        nothing
    end
    decoded=Dict{String,Vector{UInt8}}()
    expanded=map_query_branches(record) do rows
        rows isa AbstractVector && return rows
        key=rows isa AbstractDict && length(rows)==1 ? get(rows,"query_branch_list",nothing) : nothing
        effect_question_digest(key) && !isnothing(entries) && haskey(entries,key) ||
            error("Invalid query branch reference")
        raw=get!(decoded,key) do
            data=entries[key]
            data isa AbstractDict && length(data)==2 && get(data,"bytes",nothing) isa Int &&
                get(data,"payload",nothing) isa String && 0<ncodeunits(data["payload"])<data["bytes"] ||
                error("Invalid query branch encoding")
            bytes=transcode(CodecZlib.ZlibDecompressor,hex2bytes(data["payload"]))
            length(bytes)==data["bytes"] && content_hash(bytes)==key || error("Changed query branches")
            bytes
        end
        # Return independently editable rows for each caller, as with plain JSON.
        values=parse_json(raw)
        values isa AbstractVector && !isempty(values) || error("Invalid query branches")
        values
    end
    isnothing(entries) && return record
    length(decoded)==length(entries) || error("Unreferenced query branches")
    delete!(expanded,"query_branch_storage")
    expanded
end
