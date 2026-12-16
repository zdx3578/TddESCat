# Each field has an independently learned constant, indexed or literal
# representation. A new layout competes against the ordinary compressed bytes
# on its first use. Only its plan, never its values, can cross a chunk boundary.
const DECLARATION_COLUMN_CODEC="public-effect-declarations/zlib-columns-v1"
const DECLARATION_COLUMNS="columns-v1"

# Equal JSON containers can arrive as independent objects after a checkpoint.
# Do not conflate Bool, Int, strings or differently shaped arrays.
function same_declaration_cell(a,b)
    a===b && return true
    typeof(a)===typeof(b) || return false
    if a isa Vector
        length(a)==length(b) || return false
        for i in eachindex(a)
            same_declaration_cell(a[i],b[i]) || return false
        end
        return true
    elseif a isa Dict{String}
        length(a)==length(b) || return false
        for (k,v) in a
            haskey(b,k) && same_declaration_cell(v,b[k]) || return false
        end
        return true
    end
    return false
end

function declaration_column(inputs)
    values=Any[]
    slots=Int[]
    sizehint!(slots,length(inputs))
    positions=IdDict{Any,Int}()
    for x in inputs
        slot=!isempty(slots) && same_declaration_cell(values[last(slots)],x) ? last(slots) : get(positions,x,0)
        if slot==0
            if 2(length(values)+1)>length(inputs)
                return (kind=:literal,values=inputs)
            end
            push!(values,x)
            slot=length(values)
            positions[x]=slot
        end
        push!(slots,slot)
    end
    all(i->same_declaration_cell(values[slots[i]],inputs[i]),eachindex(slots)) ||
        error("A declaration column failed exact reconstruction")
    return length(values)==1 ? (kind=:constant,values=values) : (;kind=:indexed,values,slots)
end

function declaration_columns(rows)
    first(rows) isa NamedTuple || return nothing
    fields=keys(first(rows))
    :definition in fields && :query_ref in fields && :qualification in fields || return nothing
    all(r->r isa NamedTuple && keys(r)==fields,rows) || return nothing
    columns=NamedTuple[declaration_column(Any[getfield(r,i) for r in rows]) for i in eachindex(fields)]
    any(c->c.kind!=:literal,columns) || return nothing
    return (;fields,columns)
end

function compressed_declarations(value;fast=false)
    bytes=JSON.json(Vector{UInt8},value)
    payload=fast ? transcode(CodecZlib.ZlibCompressor(;level=1),bytes) : transcode(CodecZlib.ZlibCompressor,bytes)
    return (;bytes=length(bytes),payload)
end

function encode_declarations(chunk,plans)
    # Never expand a lazy alias once per field. Keep at most one chunk live.
    rows=chunk isa StridedVector ? chunk : collect(chunk)
    columns=length(rows)>1 ? declaration_columns(rows) : nothing
    isnothing(columns) && return compressed_declarations(rows)
    key=(columns.fields,Tuple(c.kind for c in columns.columns))
    decision=get(plans,key,nothing)
    decision===false && return compressed_declarations(rows)
    packed=compressed_declarations(columns;fast=true)
    if isnothing(decision)
        original=compressed_declarations(rows)
        # Include the extra header and codec metadata in the break-even test.
        plans[key]=length(packed.payload)+sizeof(JSON.json((layout=DECLARATION_COLUMNS,)))+
            sizeof(DECLARATION_COLUMN_CODEC)<length(original.payload)
        plans[key] || return original
    end
    return merge(packed,(layout=DECLARATION_COLUMNS,))
end

function decode_declarations(bytes,chunk)
    length(bytes)==chunk["bytes"] || error("Effect declaration chunk size mismatch")
    raw=parse_json(String(bytes))
    n=chunk["count"]
    if !haskey(chunk,"layout")
        raw isa AbstractVector && length(raw)==n && all(r->r isa AbstractDict,raw) ||
            error("Effect declaration chunk contents mismatch")
        return raw
    end
    chunk["layout"]==DECLARATION_COLUMNS && 1<n<=EFFECT_DECLARATIONS_CHUNK_ROWS &&
        raw isa AbstractDict && keys(raw)==Set(("fields","columns")) || error("Unknown declaration encoding")
    fields,columns=raw["fields"],raw["columns"]
    fields isa AbstractVector && columns isa AbstractVector && length(fields)==length(columns) &&
        all(k->k isa String,fields) && allunique(fields) &&
        all(k->k in fields,("definition","query_ref","qualification")) || error("Invalid declaration schema")
    rows=[Dict{String,Any}() for _ in 1:n]
    for (k,c) in zip(fields,columns)
        c isa AbstractDict && get(c,"values",nothing) isa AbstractVector || error("Missing declaration values")
        values=c["values"]
        kind=get(c,"kind",nothing)
        if kind=="literal" && length(c)==2 && length(values)==n
            for i in 1:n
                rows[i][k]=values[i]
            end
        elseif kind=="constant" && length(c)==2 && length(values)==1
            for row in rows
                row[k]=deepcopy(only(values))
            end
        elseif kind=="indexed" && length(c)==3 && 2<=length(values)<=n÷2 &&
                get(c,"slots",nothing) isa AbstractVector && length(c["slots"])==n
            used=0
            for (i,slot) in enumerate(c["slots"])
                slot isa Int && 1<=slot<=min(used+1,length(values)) || error("Invalid declaration slot")
                used=max(used,slot)
                rows[i][k]=deepcopy(values[slot])
            end
            used==length(values) || error("Unreferenced declaration value")
        else
            error("Invalid declaration column")
        end
    end
    return rows
end
