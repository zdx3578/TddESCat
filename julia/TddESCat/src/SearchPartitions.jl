# A refinement consumer retains ordered blocks, a predecessor history and
# the new code at *every* occurrence. Observation IDs and the verification
# projection are not admissible inputs to a proposed shared implementation.
const READ_COLUMN=CapabilityMeaning(:map,:equivalence,:occurrences,:total,:reject,
                                    :coordinate_equality,:observed_projection)
const READ_PRODUCT=CapabilityMeaning(:kernel_pair,:equivalence,:occurrences,:total,:reject,
                                     :commuting_square,:preserve_partition)

function search_parents(blocks,n)
    parents=zeros(Int,n)
    for (i,b) in pairs(blocks)
        !isempty(b.sites) && issorted(b.sites) || throw(ArgumentError("Invalid observed group"))
        for p in b.sites
            p in 1:n && parents[p]==0 || throw(ArgumentError("Duplicate or foreign occurrence"))
            parents[p]=i
        end
    end
    all(!iszero,parents) || throw(ArgumentError("Incomplete observed group"))
    parents
end

# A product is generated from the arity of the actually consumed records.
# Empty streams have an observed empty projection, never a missing one.
projection_arity(::Dict{Int,Vector{T}}) where T<:Tuple=fieldcount(T)
function read_coordinate(streams,field,n)
    groups=Dict{Vector{Int},Int}()
    column=ones(Int,n)
    for (i,stream) in streams
        isempty(stream) && continue
        key=Int[getfield(record,field) for record in stream]
        column[i]=get!(groups,key,length(groups)+2)
    end
    NativeActionCategory.labels(column)
end

function partition_column(parent,extra...)
    labels=copy(parent)
    for col in extra
        length(labels)==length(col) || throw(DimensionMismatch("Unaligned search input"))
        table=Dict{Tuple{Int,Int},Int}()
        for i in eachindex(labels)
            labels[i]=get!(table,(labels[i],col[i]),length(table)+1)
        end
    end
    labels
end

# Verify both directions. A map that merely separates every occurrence
# would otherwise pass the forward check and silently split an old block.
function same_partition(labels,columns...)
    all(col->length(col)==length(labels),columns) || return false
    seen=Dict{Tuple,Int}()
    for i in eachindex(labels)
        key=map(col->col[i],columns)
        get!(seen,key,length(seen)+1)==labels[i] || return false
    end
    true
end

# This is the executable DAG. It has no port for a target answer, member
# ordinal or expected class. The verifier is a separate consumer.
function coordinate_program(k,s,streams,parent,paid,fields)
    book=ComputeCapabilities()
    roles=Symbol[:parent]
    args=(;parent)
    if !isnothing(paid)
        push!(roles,:shared)
        args=merge(args,(;shared=paid))
    end
    if !isempty(fields)
        args=merge(args,(;streams,size=length(parent)))
    end
    required=Pair{Symbol,CapabilityMeaning}[]
    for field in fields
        role=Symbol(:projection_,field)
        push!(roles,role)
        push!(required,role=>READ_COLUMN)
        register_capability!(book,role,role,(:streams,:size),
            (source,n)->read_coordinate(source,field,n),
            (col,source,n)->length(col)==n && same_partition(col,
                [Tuple(x[field] for x in get(source,i,())) for i in 1:n]);meaning=READ_COLUMN)
    end
    register_capability!(book,:product,:image,Tuple(roles),partition_column,same_partition;
                         meaning=READ_PRODUCT,kind=:derived_method)
    answer=advance_search!(k,s,SearchBinding(s.prefix,book,READ_PRODUCT,args;requirements=required))
    answer.status==:ready || error("Unusable grounded projection: $(answer.reason)")
    (;labels=answer.value,steps=map(c->(;role=String(c.output),inputs=String.(c.inputs),c.version),answer.plan.steps))
end

function local_search_factor(labels,target)
    table=zeros(Int,maximum(labels))
    firsts=similar(table)
    for (i,key) in pairs(labels)
        if table[key]==0
            table[key]=target[i]
            firsts[key]=i
        elseif table[key]!=target[i]
            return (;classes=labels,table=Int[],witness=(firsts[key],i))
        end
    end
    (;classes=labels,table,witness=(0,0))
end

# Search a shared implementation only on the true domain. A failed
# compression refutes the key, never the world or the original consumer.
function search_factor(labels,target)
    # Deduplicate only inside the verifier, AFTER full-domain execution.
    # A failed row maps back to two original occurrences. Recheck the
    # returned arrow at every slot even when native proofs hit the cache.
    distinct=Set{Tuple{Int,Int}}()
    slots=Int[]
    for i in eachindex(labels,target)
        pair=(labels[i],target[i])
        pair in distinct && continue
        push!(distinct,pair)
        push!(slots,i)
    end
    domain=labels[slots]
    image=target[slots]
    native=goal_authority_active()
    proof=native ? AdjacentEffects.quotient_factor!(NativeActionCategory.CHANNEL[].kernel,[domain],image) :
        local_search_factor(domain,image)
    if proof.witness!=(0,0)
        i,j=map(k->slots[k],proof.witness)
        labels[i]==labels[j] && target[i]!=target[j] || error("Changed conflict")
        return (i,j)
    end
    proof.classes==domain && proof.table[labels]==target || error("Changed finite factor")
    components=[(;size=maximum(domain),image=domain),(;size=maximum(image),image)]
    graph=GeneratedRoutes.transport(components,[(1,2)],[(;slot=1,left=eachindex(image),right=proof.table)])
    graph.status==:natural || error("Failed independently composed square")
    proof.witness
end

function differing_coordinates(streams,(i,j),width)
    x,y=get(streams,i,()),get(streams,j,())
    length(x)!=length(y) && return collect(1:width)
    Int[f for f in 1:width if any(t->x[t][f]!=y[t][f],eachindex(x))]
end

function search_minima(k,s,streams,parent,paid,target;limit=4096,resume=nothing)
    n=length(parent)
    width=projection_arity(streams)
    n>0 && length(target)==n || throw(ArgumentError("Unknown preservation domain"))
    all(i->i in 1:n,keys(streams)) || throw(ArgumentError("Unbound observation"))
    domain=semantic_hash((s.prefix,s.anchor,s.build,s.catalog,s.permissions,parent,paid,target,
        [(i,streams[i]) for i in sort!(collect(keys(streams)))]))
    if isnothing(resume)
        queue=[Int[]]
        at=1
        conflicts=NamedTuple[]
        good=NamedTuple[]
    else
        resume.body.domain==domain && resume.body.generation==s.generation && semantic_hash(resume.body)==resume.seal ||
            throw(ArgumentError("Search cursor lost its source"))
        (;queue,at,conflicts,good)=deepcopy(resume.body)
    end
    seen=Set(queue)
    steps=0
    limit>0 || throw(ArgumentError("Missing search allowance"))
    while at<=length(queue)
        fields=queue[at]
        !isempty(good) && length(fields)>length(first(good).fields) && break
        if steps==limit
            body=(;domain,s.generation,queue,at,conflicts,good)
            return (;status=:pending,cursor=(;body,seal=semantic_hash(body)))
        end
        steps+=1
        at+=1
        candidate=coordinate_program(k,s,streams,parent,paid,fields)
        witness=search_factor(candidate.labels,target)
        if witness==(0,0)
            push!(good,(;fields,candidate.steps,image=semantic_hash(candidate.labels)))
            continue
        end
        split=differing_coordinates(streams,witness,width)
        push!(conflicts,(;fields,witness,split))
        isempty(split) && return (;status=:exhausted,domain,conflicts,good)
        isempty(good) || continue
        for field in split
            field in fields && error("Inconsistent coordinate projection")
            next=sort!([fields;field])
            next in seen && continue
            push!(seen,next)
            push!(queue,next)
        end
    end
    sort!(good;by=x->x.fields)
    (;status=isempty(good) ? :exhausted : :ready,domain,conflicts,good)
end

# Materialise the candidate from the bound inputs. Only once its partition
# has been computed may a representative supply the class's output code.
function apply_partition(blocks,parent,paid,streams,fields,actual)
    n=length(parent)
    columns=[read_coordinate(streams,i,n) for i in fields]
    labels=partition_column(parent,paid,columns...)
    groups=GeneratedReads.Fiber[]
    representatives=Int[]
    inverse=Dict{Tuple{Int,Int},Int}()
    for (i,id) in pairs(labels)
        b=parent[i]
        value=get(actual,i,0)
        if id>length(groups)
            push!(groups,GeneratedReads.Fiber([i],[blocks[b].answers;value]))
            push!(representatives,i)
        else
            r=representatives[id]
            parent[r]==b || error("Changed predecessor in the shared product")
            last(groups[id].answers)==value || return (;status=:conflict,witness=(r,i))
            push!(groups[id].sites,i)
        end
        get!(inverse,(b,value),id)==id || return (;status=:overrefined,witness=(i,i))
    end
    (;status=:verified,groups,labels,representatives)
end

function check_partition(groups,reference)
    length(groups)==length(reference) && all(i->groups[i].sites==reference[i].sites &&
        groups[i].answers==reference[i].answers,eachindex(reference)) ||
        error("Shared use lost an occurrence, value or predecessor")
    true
end
