# Pages share a physical chunk, never an object identity. A directory entry
# selects one authenticated span. A sparse entry names one complete base, so
# reading a page never needs the parent manifest or an unbounded history.
const COGNITIVE_PACK = "cognitive-pages-v1"
const COGNITIVE_BLOCK_BYTES = 1_048_576

# Dictionaries stay distinct and mutable in the object graph. Only their
# ordered names are shared within a single authenticated physical payload.
# Replacement positions belong to the replacement list, never the base.
function integer_page_columns!(axes,index,type_id,cells::IntegerCells)
    key=UInt(length(cells))
    for (name,_) in cells
        key=hash(name,key)
    end
    old=get(axes,key,nothing)
    if !isnothing(old) && old.type_id==type_id && length(old.cells)==length(cells) &&
            all(i->old.cells[i][1]===cells[i][1],eachindex(cells))
        names=old.index
    else
        names=String[k for (k,_) in cells]
        axes[key]=(;index,type_id,cells)
    end
    Any["integer_columns_v1",type_id,names,Int[v for (_,v) in cells]]
end

function cognitive_page_columns(rows)
    data=nothing
    axes=nothing
    for (i,row) in enumerate(rows)
        row isa AbstractVector && !isempty(row) || continue
        if row[1]=="dict" && length(row)==3 && row[3] isa IntegerCells && length(row[3])>=16
            isnothing(data) && (data=collect(rows))
            isnothing(axes) && (axes=Dict{UInt,NamedTuple}())
            data[i]=integer_page_columns!(axes,i,row[2],row[3])
        elseif row[1]=="scalar_work" && length(row)==2 && row[2] isa Vector{ScalarWirePair}
            isnothing(data) && (data=collect(rows))
            # Each operand already has a checked graph slot. Preserve the
            # order, multiplicity and both slots of every queue entry.
            data[i]=Any["scalar_work_slots_v1",[(a.slot,b.slot) for (a,b) in row[2]]]
        end
    end
    isnothing(data) ? rows : data
end

function restore_integer_page!(axes,index,row)
    length(row)==4 && row[2] isa Int && row[2]>0 && row[4] isa AbstractVector ||
        error("Invalid integer page columns")
    _,type_id,names,values=row
    if names isa Int
        source=get(axes,names,nothing)
        !isnothing(source) && source.type_id==type_id || error("Invalid integer page name source")
        names=source.names
    else
        names isa AbstractVector && all(k->k isa String,names) && allunique(names) ||
            error("Invalid integer page names")
        axes[index]=(;type_id,names)
    end
    length(names)==length(values) && all(v->v isa Int,values) || error("Invalid integer page values")
    Any["dict",type_id,Tuple{String,Int}[(names[j],values[j]) for j in eachindex(names)]]
end

function restore_page_columns!(rows)
    rows isa AbstractVector || error("Invalid cognitive page payload")
    axes=nothing
    for (i,row) in enumerate(rows)
        row isa AbstractVector && !isempty(row) || continue
        if row[1]=="integer_columns_v1"
            isnothing(axes) && (axes=Dict{Int,NamedTuple}())
            rows[i]=restore_integer_page!(axes,i,row)
        elseif row[1]=="scalar_work_slots_v1"
            length(row)==2 && row[2] isa AbstractVector || error("Invalid scalar work slots")
            pairs=Vector{ScalarWirePair}(undef,length(row[2]))
            for (j,pair) in enumerate(row[2])
                pair isa AbstractVector && length(pair)==2 && all(k->k isa Int && k>0,pair) ||
                    error("Invalid scalar work pair")
                pairs[j]=(ScalarWireRef(pair[1]),ScalarWireRef(pair[2]))
            end
            rows[i]=Any["scalar_work",pairs]
        end
    end
    rows
end

function publish_cognitive_pages!(pages,epoch,store,changed,metrics)
    buffer=UInt8[]
    pending=Int[]
    blocks=0
    function seal!()
        isempty(pending) && return
        owner=write_cognitive_chunks(store,buffer,true;metrics)
        for page in pending
            pages[page]["chunks"]=owner.chunks
            haskey(owner,:raw_chunks) && (pages[page]["raw_chunks"]=owner.raw_chunks)
        end
        blocks+=1
        empty!(pending)
        empty!(buffer)
    end
    encoded=retained=payload_bytes=deltas=0
    for page in changed
        start=1+(page-1)*epoch.page_nodes
        stop=min(page*epoch.page_nodes,length(epoch.nodes))
        n=stop-start+1
        old=get(pages,page,nothing)
        slots=get(epoch.replacements,page,nothing)
        # Charge a complete base descriptor and the row positions against
        # the guaranteed space saved even if all omitted rows are null.
        base=old isa AbstractDict && get(old,"codec",nothing)==COGNITIVE_PACK ?
            get(old,"base",old) : nothing
        if !isnothing(base) && !isnothing(slots) && n==base["rows"] &&
                5(n-length(slots))>ncodeunits(JSON.json(base))+80+(ndigits(n)+1)*length(slots)
            data=cognitive_duration(metrics,"encode_nodes_ns") do
                positions=collect(slots)
                rows=Any[epoch.nodes[start+i-1] for i in positions]
                JSON.json(Vector{UInt8},(base["sha256"],positions,cognitive_page_columns(rows)))
            end
            length(data)>COGNITIVE_BLOCK_BYTES && (base=nothing)
        else
            base=nothing
        end
        if isnothing(base)
            data=cognitive_duration(()->JSON.json(Vector{UInt8},cognitive_page_columns(@view(epoch.nodes[start:stop]))),metrics,"encode_nodes_ns")
            encoded+=n
        else
            encoded+=length(slots)
            retained+=n-length(slots)
            deltas+=1
        end
        payload_bytes+=length(data)
        if length(data)>COGNITIVE_BLOCK_BYTES
            owner=write_cognitive_owner(store,data;metrics)
            pages[page]=owner
            blocks+=length(owner.chunks)
            continue
        end
        length(buffer)+length(data)>COGNITIVE_BLOCK_BYTES && seal!()
        digest=cognitive_duration(()->content_hash(data),metrics,"raw_hash_ns")
        row=Dict{String,Any}("codec"=>COGNITIVE_PACK,"offset"=>length(buffer),
            "rows"=>n,"bytes"=>length(data),"sha256"=>digest)
        isnothing(base) || (row["base"]=base)
        pages[page]=row
        append!(buffer,data)
        push!(pending,page)
    end
    seal!()
    return (;encoded_rows=encoded,retained_rows=retained,payload_bytes,delta_pages=deltas,blocks)
end

function read_cognitive_page(store,page;blocks=Dict{Tuple{String,Bool},Vector{UInt8}}(),
        epoch=nothing,page_number=nothing)
    if page isa String || page["codec"]!=COGNITIVE_PACK
        return restore_page_columns!(parse_json(String(read_cognitive_owner(store,page))))
    end
    offset,n,count=page["offset"],page["bytes"],page["rows"]
    raw=get(page,"raw_chunks",Any[])
    strict_integer(offset) && offset>=0 && strict_integer(n) && 1<=n<=COGNITIVE_BLOCK_BYTES &&
        strict_integer(count) && 1<=count<=COGNITIVE_PAGE_NODES &&
        page["chunks"] isa AbstractVector && length(page["chunks"])==1 && raw isa AbstractVector &&
        (isempty(raw) || length(raw)==1 && strict_integer(only(raw)) && only(raw)==1) ||
        error("Invalid cognitive page span")
    key=only(page["chunks"])
    block=get!(blocks,(key,!isempty(raw))) do
        bytes=read_blob(store,key)
        isempty(raw) ? transcode(CodecZlib.ZlibDecompressor,bytes) : bytes
    end
    offset<=length(block)-n && length(block)<=COGNITIVE_BLOCK_BYTES || error("Invalid cognitive block length")
    data=block[offset+1:offset+n]
    content_hash(data)==page["sha256"] || error("Cognitive page span digest mismatch")
    payload=parse_json(String(data))
    payload isa AbstractVector || error("Invalid cognitive page payload")
    if !haskey(page,"base")
        length(payload)==count || error("Incomplete cognitive page")
        return restore_page_columns!(payload)
    end
    base=page["base"]
    base isa AbstractDict && base["codec"]==COGNITIVE_PACK && !haskey(base,"base") &&
        length(payload)==3 && payload[1]==base["sha256"] && base["rows"]==count ||
        error("Cognitive replacements have lost their original base")
    _,positions,rows=payload
    positions isa AbstractVector && rows isa AbstractVector && 0<length(positions)==length(rows)<=count ||
        error("Invalid cognitive replacement count")
    restore_page_columns!(rows)
    full=read_cognitive_page(store,base;blocks)
    last=0
    for (index,row) in zip(positions,rows)
        strict_integer(index) && last<index<=count || error("Invalid cognitive replacement position")
        full[index]=row
        last=index
    end
    isnothing(epoch) || (epoch.replacements[page_number]=BitSet(positions))
    return full
end
