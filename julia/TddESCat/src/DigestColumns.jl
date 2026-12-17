# Published roots address immutable, flat segments. This writer-local index
# is disposable. Neither authorization, values nor mutable proof objects are
# shared by the key codec. Deleted keys force a new complete baseline.
const PAIR_COLUMN_VERSION = "ordered-digests/1"
const DigestPair = Tuple{String,String}
struct DigestColumnIndex
    root::String
    position::Dict{DigestPair,UInt32}
    blocks::Vector{String}
    digest::String
    order::Vector{UInt32}
    owner::Union{String,Dict{String,Any}}
end

function current_digest_order(saved,pairs)
    isnothing(saved) && return false
    length(pairs)==length(saved.position) || return false
    for (i,key) in enumerate(pairs)
        expected=isempty(saved.order) ? UInt32(i) : ltoh(saved.order[i])
        get(saved.position,key,UInt32(0))==expected || return false
    end
    return true
end

function write_digest_columns!(indexes,slot,store,pairs,bytes)
    n=length(pairs)
    length(bytes)==64n && n>=64 || error("Invalid writer key column")
    n<=typemax(UInt32) || return write_blob(store,bytes)
    saved=get(indexes,slot,nothing)
    digest=content_hash(bytes)
    if !isnothing(saved) && saved.root==store.public_dir
        if saved.digest==digest
            return saved.owner
        end
        used=length(saved.position)
        # A flat directory and one 32-bit position per key must fit within
        # the saved bytes. No recursive deltas or fixed prefix truncation.
        if n>=used && 64used>4n+68length(saved.blocks)+320
            order=Vector{UInt32}(undef,n)
            fresh=UInt8[]
            sizehint!(fresh,64(n-used))
            for (i,key) in enumerate(pairs)
                j=get(saved.position,key,UInt32(0))
                if iszero(j)
                    length(fresh)==64(n-used) && break
                    append!(fresh,@view bytes[64i-63:64i])
                    j=UInt32(used+length(fresh)÷64)
                end
                order[i]=htol(j)
                i==n || continue
                length(fresh)==64(n-used) || error("Duplicate key in dictionary")
                # One new blob for the entire revision. Earlier order tails
                # can be skipped. A reorder with no additions is never used as a base.
                blocks=copy(saved.blocks)
                append!(fresh,reinterpret(UInt8,order))
                push!(blocks,write_blob(store,fresh))
                owner=Dict{String,Any}("codec"=>PAIR_COLUMN_VERSION,"blocks"=>blocks,"sha256"=>digest)
                # Only extend after publishing the new immutable material.
                for (k,p) in zip(pairs,order)
                    ltoh(p)>used && (saved.position[k]=ltoh(p))
                end
                indexes[slot]=DigestColumnIndex(store.public_dir,saved.position,n==used ? saved.blocks : blocks,digest,order,owner)
                return owner
            end
        end
    end
    blob=write_blob(store,bytes)
    positions=Dict{DigestPair,UInt32}(x=>UInt32(i) for (i,x) in enumerate(pairs))
    indexes[slot]=DigestColumnIndex(store.public_dir,positions,[blob],digest,UInt32[],blob)
    return blob
end

function read_digest_column(store,owner,n)
    owner isa String && return read_blob(store,owner)
    owner isa AbstractDict && length(owner)==3 && get(owner,"codec",nothing)==PAIR_COLUMN_VERSION ||
        error("Unknown digest column format")
    blocks=owner["blocks"]
    blocks isa AbstractVector && 2<=length(blocks)<=n && allunique(blocks) ||
        error("Invalid key directory")
    pool=Vector{UInt8}(undef,64n)
    cursor=0
    order=UInt8[]
    for (i,block) in enumerate(blocks)
        part=read_blob(store,block)
        m=if i==1
            !isempty(part) && length(part)%64==0 || error("Invalid first key segment")
            length(part)÷64
        else
            # 64 bytes per added key and 4 bytes for every position.
            extra=length(part)-4cursor
            extra>=0 && extra%68==0 && (extra>0 || i==length(blocks)) ||
                error("Invalid digest segment")
            extra÷68
        end
        cursor+m<=n || error("Digest column overflow")
        copyto!(pool,64cursor+1,part,1,64m)
        cursor+=m
        i==length(blocks) && (order=part[64m+1:end])
    end
    cursor==n && length(order)==4n || error("Missing digest segment")
    bytes=similar(pool)
    seen=falses(n)
    for (i,v) in enumerate(reinterpret(UInt32,order))
        p=Int(ltoh(v))
        1<=p<=n && !seen[p] || error("Invalid key permutation")
        copyto!(bytes,64i-63,pool,64p-63,64)
        seen[p]=true
    end
    content_hash(bytes)==owner["sha256"] || error("Digest table changed order")
    return bytes
end
