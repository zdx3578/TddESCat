# Only the owning task can reuse this memory. It retains a single learned
# reader, a source directory and bounded finite deletion templates.
const ReceiptRank=Tuple{Int,String,String}
struct ReceiptDirectory
    owners::Dict{String,NamedTuple}
    left::Vector{ReceiptRank}
    right::Vector{ReceiptRank}
end
struct RoleCountTemplate
    status::Symbol
    selected::Vector{Int}
    columns::Vector{Vector{Int}}
    deletion::Vector{Tuple{Int,Int}}
end
mutable struct RoleCoverMemory
    owner::Task
    last::Union{Nothing,NamedTuple}
    pairing::Union{Nothing,NamedTuple}
    directory::Union{Nothing,ReceiptDirectory}
    templates::Dict{NTuple{3,UInt8},RoleCountTemplate}
    covers::Dict{UInt128,RoleCountTemplate}
    rebound::Int
    guard::Union{Nothing,NamedTuple}
end
RoleCoverMemory()=RoleCoverMemory(current_task(),nothing,nothing,nothing,Dict(),Dict(),0,nothing)
const ROLE_COVER_MEMORY=Base.ScopedValues.ScopedValue{Union{Nothing,RoleCoverMemory}}(nothing)
function role_memory()
    memo=ROLE_COVER_MEMORY[]
    return isnothing(memo) || memo.owner!==current_task() ? nothing : memo
end

# Cache the pure capability path, never a pair or authorization. Its
# producer and verifier still run over today's live, ordered candidates.
function role_pairing_plan()
    memory=role_memory()
    !isnothing(memory) && !isnothing(memory.pairing) && return memory.pairing
    plan=resolve_capability(calculation_methods(),:source_pair,(:left,:right);requirements=(:source_pair=>SOURCE_PAIR_MEANING,))
    isnothing(memory) || (memory.pairing=plan)
    return plan
end

# Two physical coordinates are the only features of a receipt row.
struct ReceiptPoint
    x::Int
    y::Int
end
Base.haskey(p::ReceiptPoint,k)=k=="x" || k=="y"
Base.getindex(p::ReceiptPoint,k)=k=="x" ? p.x : k=="y" ? p.y : throw(KeyError(k))

# Serialize the fixed, integer-only receipt schema directly in compute_wire
# order, preserving exactly response_digest's JSON tuple and symbol rules.
struct FrozenRoleCall
    wire::String
end
function freeze_role_call(call)
    io=IOBuffer()
    compute_wire(io,call)
    return FrozenRoleCall(String(take!(io)))
end
role_wire(io,v::FrozenRoleCall)=write(io,v.wire)
role_wire(io,v)=compute_wire(io,v)
function role_wire(io,v::AbstractDict)
    write(io,'{')
    for k in sort!(collect(keys(v)))
        role_wire(io,k)
        role_wire(io,v[k])
    end
    write(io,'}')
end
function role_decimal(io,n)
    if n>=10
        q,n=divrem(n,10)
        role_decimal(io,q)
    end
    write(io,UInt8('0')+UInt8(n))
end
function role_wire(io,v::Int)
    write(io,'i')
    v>=0 ? role_decimal(io,v) : print(io,v)
    write(io,';')
end
function role_wire(io,v::String)
    write(io,'s')
    role_decimal(io,ncodeunits(v))
    write(io,':',v)
end
role_wire(io,s::Symbol)=role_wire(io,String(s))
role_wire(io,v::Bool)=write(io,v ? 't' : 'f')
function role_wire(io,v::Union{Tuple,AbstractVector})
    write(io,'[')
    for x in v
        role_wire(io,x)
    end
    write(io,']')
end
@generated function role_wire(io,v::NamedTuple{names}) where names
    fields=[:(begin
        write(io,$("s"*string(ncodeunits(String(k)))*":"*String(k)))
        role_wire(io,getproperty(v,$(QuoteNode(k))))
    end) for k in sort!(collect(names);by=string)]
    return quote
        write(io,'{')
        $(fields...)
        write(io,'}')
    end
end
function role_digest(v)
    io=IOBuffer()
    role_wire(io,v)
    return native_content_hash(take!(io))
end

# The key already contains every finite clause. On a cold lookup use it
# directly, retaining duplicates in the original order for deletion checks.
# Numeric bit order alone would not match guard_clause_less.
function packed_role_template(matrix::UInt128)
    masks=UInt16[]
    while !iszero(matrix)
        row=UInt16(matrix & typemax(UInt16))
        iszero(row) && error("Empty packed distinction")
        push!(masks,row)
        matrix>>=16
    end
    function earlier(a,b)
        x,y=count_ones(a),count_ones(b)
        x==y || return x<y
        diff=a⊻b
        return !iszero(a & diff & -diff)
    end
    keep=zero(UInt16)
    for row in sort(masks;lt=earlier)
        iszero(row & keep) && (keep |= row & -row)
    end
    # Reverse deletion in physical column order. The lowest surviving bit
    # in any private row is sufficient only when no other chosen bit occurs.
    bits=keep
    while !iszero(bits)
        bit=UInt16(1)<<(15-leading_zeros(bits))
        bits &= ~bit
        reduced=keep & ~bit
        all(row->!iszero(row & reduced),masks) && (keep=reduced)
    end
    columns(mask)=Int[k for k in 1:16 if !iszero(mask & (UInt16(1)<<(k-1)))]
    selected=columns(keep)
    deletion=Tuple{Int,Int}[]
    for k in selected
        bit=UInt16(1)<<(k-1)
        i=findfirst(row->(row & keep)==bit,masks)
        isnothing(i) && error("Missing packed deletion witness")
        push!(deletion,(k,i))
    end
    all(row->!iszero(row & keep),masks) || error("Incomplete packed distinction")
    return RoleCountTemplate(isempty(masks) ? :no_conflict : :covered,selected,columns.(masks),deletion)
end

# A lookup may need several rounds of refinement. Keep the next choice
# available, but reify the current requirements only at the reader boundary.
bind_role_template(proof::NamedTuple,sources)=proof
function bind_role_template(template::RoleCountTemplate,sources)
    length(template.columns)==length(sources) || throw(DimensionMismatch("One source per clause"))
    requirements=[(;source=sources[i],columns=copy(v)) for (i,v) in pairs(template.columns)]
    deletion=[(;column,source=sources[i]) for (column,i) in template.deletion]
    return (;template.status,selected=copy(template.selected),requirements,deletion,unresolved=Tuple{Int,Int}[])
end

# Only the finite all-of-any inequality calculation can cross sorts.
# A cache key encodes the exact matrix, never a hash of the sample. An
# unresolved row, wider request or full directory falls back to the
# original solver. Neither a method nor a fact is inferred from reuse.
function solve_distinction_cover(memory,clauses,sources)
    if isnothing(memory) || length(clauses)>8
        return minimal_distinction_cover(clauses;sources)
    end
    matrix=zero(UInt128)
    for (i,row) in pairs(clauses)
        mask=zero(UInt16)
        for k in row
            1<=k<=16 || return minimal_distinction_cover(clauses;sources)
            mask |= UInt16(1)<<(k-1)
        end
        iszero(mask) && return minimal_distinction_cover(clauses;sources)
        matrix |= UInt128(mask)<<(16*(i-1))
    end
    if length(clauses)<=3 && iszero(matrix & ~UInt128(0x000300030003))
        code=(UInt8(matrix & 3),UInt8((matrix>>16) & 3),UInt8((matrix>>32) & 3))
        template=get(memory.templates,code,nothing)
        if isnothing(template)
            template=packed_role_template(matrix)
            memory.templates[code]=template
        elseif !isempty(clauses)
            memory.rebound+=1
        end
    else
        template=get(memory.covers,matrix,nothing)
        if isnothing(template)
            length(memory.covers)<64 || return minimal_distinction_cover(clauses;sources)
            template=packed_role_template(matrix)
            memory.covers[matrix]=template
        else
            memory.rebound+=1
        end
    end
    return template
end

# A policy solver may run in a child task. It gets a private cache for
# the duration of this search, without access to the parent's live owners.
function with_policy_covers(f)
    if !isnothing(ROLE_COVER_MEMORY[]) && isnothing(role_memory())
        return Base.ScopedValues.with(f,ROLE_COVER_MEMORY=>RoleCoverMemory())
    end
    return f()
end

# A phase can expose at most two candidate columns. A first counterexample
# forces a nonempty key. A second can rule out the chosen singleton. If
# the first clause was flexible, a third can rule out the other singleton.
# Never reuse sampled values, row indexes, or the previous phase's witnesses.
function role_count_template(memory,code)
    function create()
        matrix=UInt128(code[1]) | (UInt128(code[2])<<16) | (UInt128(code[3])<<32)
        return packed_role_template(matrix)
    end
    isnothing(memory) && return create()
    template=get(memory.templates,code,nothing)
    if isnothing(template)
        template=create()
        memory.templates[code]=template
    elseif !iszero(first(code))
        memory.rebound+=1
    end
    return template
end

function sparse_count_cover(rows,rule,memory,ports=(1,2))
    seen=Dict{eltype(rows),Int}()
    origins=Tuple{Int,Int}[]
    masks=(0x00,0x00,0x00)
    work=0
    while true
        template=role_count_template(memory,masks)
        columns=template.selected
        collision=nothing
        empty!(seen)
        keep1,keep2=1 in columns,2 in columns
        a,b=ports
        for (j,r) in pairs(rows)
            work+=1
            # A constant of the current column's own sort masks an unused
            # port. The full fixed context stays in the key in physical order.
            key=ntuple(length(r)) do k
                (k==a && !keep1 || k==b && !keep2) ? rows[1][k] : r[k]
            end
            i=get!(seen,key,j)
            if i!=j && (rows[i][a]!=r[a] || rows[i][b]!=r[b])
                collision=(i,j)
                break
            end
        end
        if isnothing(collision)
            return (;proof=bind_role_template(template,origins),work)
        end
        i,j=collision
        mask=0x00
        for k in 1:2
            compare_ports(rule.op,rows[i][ports[k]],rows[j][ports[k]]) && (mask |= 0x01<<(k-1))
        end
        !iszero(mask) && length(origins)<3 || error("Unexpected count-key collision")
        push!(origins,collision)
        masks=Base.setindex(masks,mask,length(origins))
        work+=2
    end
end

# Preserve exactly the count input wire, including row order, repeats
# and both source references. Stream it once without copying the table.
function receipt_input_digest(rows,event,before)
    hint=2+length(rows)*(96+ncodeunits(event)+ncodeunits(before))
    io=IOBuffer(sizehint=hint)
    write(io,'[')
    for (x,y,a,b) in rows
        role_wire(io,(;event,before,context=(a,b),inputs=(;x,y),answer=(x,y)))
    end
    write(io,']')
    return native_content_hash(take!(io))
end

# Lower only the verified representative-to-current-row projection. The
# finite proof and its digest are identical to the generic interpreter.
function receipt_role_projection(source,rows,groups,event,before)
    (;call,rule)=source
    (;proof,work)=sparse_count_cover(rows,rule,role_memory())
    refs=sort!(unique([event,before]))
    origins=[groups[r] for r in refs]
    input=receipt_input_digest(rows,event,before)
    material=(;method=source.definition,call,paths=[["x"],["y"]],cover=proof,reads=refs,
        groups=sort!(unique(origins)),origins,input)
    return (;proof,definition=role_digest(material),work)
end

# A directory stores ranks, never eligibility or material. Rebuild on a
# different graph (including restore), update on publication. A forgotten
# or re-registered owner at an older rank is ignored on every read.
function add_role_source!(directory,id,origin)
    material=origin.material
    hasproperty(material,:receipt) && !hasproperty(material.receipt,:role_cover) || return
    pool=material.family=="numeric_guard" ? directory.left : directory.right
    key=(get(origin,:published,0),origin.definition,id)
    i=searchsortedfirst(pool,key)
    (i>length(pool) || pool[i]!=key) && insert!(pool,i,key)
    return
end

function remember_role_source!(index,id,origin)
    memory=role_memory()
    isnothing(memory) && return
    directory=memory.directory
    !isnothing(directory) && directory.owners===index.owners && add_role_source!(directory,id,origin)
    return
end

function role_directory(index)
    memory=role_memory()
    if !isnothing(memory) && !isnothing(memory.directory) && memory.directory.owners===index.owners
        return memory.directory
    end
    directory=ReceiptDirectory(index.owners,ReceiptRank[],ReceiptRank[])
    for (id,row) in index.owners
        get(row.origin,:kind,nothing)==:discovery_source && add_role_source!(directory,id,row.origin)
    end
    isnothing(memory) || (memory.directory=directory)
    return directory
end

struct ReceiptSourceKey
    id::String
    used::Set{String}
end

function receipt_source_key(rank,row,invalid,groups,g1,g2)
    (published,definition,id)=rank
    origin=row.origin
    get(origin,:kind,nothing)==:discovery_source && get(origin,:published,0)==published &&
        origin.definition==definition && isdisjoint(row.reads,invalid) || return nothing
    used=Set{String}()
    for r in get(origin,:ancestry,row.reads)
        g=confirmation_group(groups,r)
        (isnothing(g) || g==g1 || g==g2) && return nothing
        push!(used,g)
    end
    return ReceiptSourceKey(id,used)
end

function first_role_keys(pool,index,groups,g1,g2,left=nothing)
    keys=ReceiptSourceKey[]
    for rank in pool
        id=last(rank)
        id in index.invalid && continue
        row=get(index.owners,id,nothing)
        isnothing(row) && continue
        key=receipt_source_key(rank,row,index.invalid,groups,g1,g2)
        isnothing(key) && continue
        push!(keys,key)
        isnothing(left) && break
        isdisjoint(key.used,left.used) && break
    end
    return keys
end

function receipt_source_entries(index,groups,event,before)
    g1,g2=confirmation_group(groups,event),confirmation_group(groups,before)
    (isnothing(g1) || isnothing(g2)) && return nothing
    directory=role_directory(index)
    (isempty(directory.left) || isempty(directory.right)) && return nothing
    left=first_role_keys(directory.left,index,groups,g1,g2)
    isempty(left) && return nothing
    right=first_role_keys(directory.right,index,groups,g1,g2,first(left))
    isempty(right) && return nothing
    # If even the last right item overlaps the first left, the complete
    # right pool was inspected. Later lefts can then supply the first pair.
    if !isdisjoint(last(right).used,first(left).used)
        for rank in directory.left
            id=last(rank)
            (id==first(left).id || id in index.invalid) && continue
            row=get(index.owners,id,nothing)
            isnothing(row) && continue
            key=receipt_source_key(rank,row,index.invalid,groups,g1,g2)
            isnothing(key) || push!(left,key)
        end
    end
    pair=execute_capability(role_pairing_plan(),(;left,right))
    isnothing(pair) && return nothing
    function original(row)
        (;material,definition)=row.origin
        role_digest(material)==definition || error("Discovery source changed after publication")
        return (;material,definition)
    end
    return original(index.owners[left[first(pair)].id]),original(index.owners[right[last(pair)].id])
end
