# Pages share a physical chunk, never an object identity. A directory entry
# selects one authenticated span. A sparse entry names one complete base, so
# reading a page never needs the parent manifest or an unbounded history.
const COGNITIVE_PACK = "cognitive-pages-v1"
const COGNITIVE_BLOCK_BYTES = 1_048_576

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
                JSON.json(Vector{UInt8},(base["sha256"],positions,Any[epoch.nodes[start+i-1] for i in positions]))
            end
            length(data)>COGNITIVE_BLOCK_BYTES && (base=nothing)
        else
            base=nothing
        end
        if isnothing(base)
            data=cognitive_duration(()->JSON.json(Vector{UInt8},@view(epoch.nodes[start:stop])),metrics,"encode_nodes_ns")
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
        return parse_json(String(read_cognitive_owner(store,page)))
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
        return payload
    end
    base=page["base"]
    base isa AbstractDict && base["codec"]==COGNITIVE_PACK && !haskey(base,"base") &&
        length(payload)==3 && payload[1]==base["sha256"] && base["rows"]==count ||
        error("Cognitive replacements have lost their original base")
    _,positions,rows=payload
    positions isa AbstractVector && rows isa AbstractVector && 0<length(positions)==length(rows)<=count ||
        error("Invalid cognitive replacement count")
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
