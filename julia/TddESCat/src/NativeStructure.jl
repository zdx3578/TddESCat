# A structural proof is scoped to the supplied rows. A local answer in a
# single fibre cannot certify a map on the whole image of the observations.
const FibreConflict=Union{Nothing,NTuple{2,Int}}
const FibreRequest=NamedTuple{(:columns,:answers,:query),Tuple{Vector{Vector{Int}},Vector{Int},Vector{Int}}}

function structure_label(x)
    x isa Integer && !(x isa Bool) && typemin(Int)<=x<=typemax(Int) ||
        throw(ArgumentError("Invalid finite scalar"))
    Int(x)
end

function structure_request(r)
    all(k->hasproperty(r,k),(:columns,:answers,:query)) || throw(ArgumentError("Incomplete finite request"))
    all(x->x isa Union{Tuple,AbstractVector},(r.columns,r.answers,r.query)) &&
        all(x->x isa Union{Tuple,AbstractVector},r.columns) || throw(ArgumentError("Invalid reading domain"))
    columns=Vector{Int}[Int[structure_label(x) for x in c] for c in r.columns]
    answers=Int[structure_label(x) for x in r.answers]
    query=Int[structure_label(x) for x in r.query]
    length(columns)==length(query) && all(c->length(c)==length(answers),columns) ||
        throw(ArgumentError("Misaligned finite request"))
    (;columns,answers,query)
end

# Independent finite verification. Prefix and suffix partitions permit
# checking every dropped coordinate without a product of the row domain.
function fibre_classes(a,b)
    image=Dict{Tuple{Int,Int},Int}()
    Int[get!(image,(a[i],b[i]),length(image)+1) for i in eachindex(a)]
end

function fibre_conflict(ids,answers)
    representatives=zeros(Int,length(ids))
    for j in eachindex(ids)
        i=representatives[ids[j]]
        if i==0
            representatives[ids[j]]=j
        elseif answers[i]!=answers[j]
            return (i,j)
        end
    end
    nothing
end

function structure_factor(r::FibreRequest)
    (;columns,answers,query)=r
    n=length(answers)
    initial=ones(Int,n)
    # Preserve every caller index. Equal partitions can share the historical
    # scan even when the added query breaks their equality.
    owners=Dict{Vector{Int},Int}()
    ids=Int[]
    partitions=Vector{Int}[]
    counts=Int[]
    for col in columns
        code=fibre_classes(initial,col)
        j=get!(owners,code) do
            push!(partitions,code)
            push!(counts,0)
            length(partitions)
        end
        push!(ids,j)
        counts[j]+=1
    end
    prefixes=[initial]
    for part in partitions
        push!(prefixes,fibre_classes(last(prefixes),part))
    end
    projection=last(prefixes)
    representatives=Int[]
    for i in eachindex(projection)
        projection[i]>length(representatives) && push!(representatives,i)
    end
    support=Int[i for i in eachindex(answers) if all(k->columns[k][i]==query[k],eachindex(columns))]
    index=isempty(support) ? 0 : projection[first(support)]
    local_value=index!=0 && all(i->answers[i]==answers[first(support)],support) ?
        answers[first(support)] : nothing
    conflict=fibre_conflict(projection,answers)
    factor=isnothing(conflict) ? answers[representatives] : Int[]
    status=n==0 ? :empty : !isnothing(conflict) ? :conflict : index==0 ? :outside : :defined
    value=status==:defined ? factor[index] : nothing

    suffix=initial
    proofs=Vector{FibreConflict}(nothing,length(partitions))
    if !isempty(answers) && !allequal(answers)
        for k in reverse(eachindex(partitions))
            proofs[k]=counts[k]>1 ? conflict : fibre_conflict(fibre_classes(prefixes[k],suffix),answers)
            suffix=fibre_classes(partitions[k],suffix)
        end
    end
    deletions=proofs[ids]
    (;status,projection,representatives,factor,index,support,value,local_value,conflict,deletions)
end

function structure_reply(raw,requests)
    offset=0
    function take(n)
        0<=n<=length(raw)-offset || error("Truncated native structure certificate")
        block=raw[offset+1:offset+n]
        offset+=n
        block
    end
    function obstruction(n)
        i,j=take(2)
        i==j==0 && return nothing
        1<=i<j<=n || error("Unbound finite obstruction")
        (i,j)
    end
    results=map(requests) do r
        n=length(r.answers)
        m,index,count=take(3)
        0<=index<=m<=n && 0<=count<=n || error("Invalid finite image size")
        conflict=obstruction(n)
        has,answer=take(2)
        has==1 || (has==0 && answer==0) || error("Invalid local factor")
        local_value=has==1 ? answer : nothing
        projection=take(n)
        representatives=take(m)
        factor=isnothing(conflict) ? take(m) : Int[]
        support=take(count)
        deletions=FibreConflict[obstruction(n) for _ in r.columns]
        status=n==0 ? :empty : !isnothing(conflict) ? :conflict : index==0 ? :outside : :defined
        value=status==:defined ? factor[index] : nothing
        received=(;status,projection,representatives,factor,index,support,value,local_value,conflict,deletions)
        received==structure_factor(r) || error("Native structure disagrees with original observations")
        received
    end
    offset==length(raw) || error("Unbound native structure fields")
    results
end

"""
    structure_factors!(worker, requests)

For each `(;columns,answers,query)` return the joint projection and its
factor on the observed image. The query is never an answer row. Conflicts
are original row pairs, including the result of omitting each reading.
Only `:defined` supplies a global value. Set worker to nothing for a local
finite cross-check without a native session.
"""
function structure_factors!(worker,requests)
    unique_rows=FibreRequest[]
    seen=Dict{FibreRequest,Int}()
    order=Int[]
    for request in requests
        row=structure_request(request)
        j=get!(seen,row) do
            push!(unique_rows,row)
            length(unique_rows)
        end
        push!(order,j)
    end
    isempty(order) && return NamedTuple[]
    answers=if isnothing(worker)
        structure_factor.(unique_rows)
    else
        message=IOBuffer()
        println(message,length(unique_rows))
        println(message,"-1 0 0 0 0 0")
        for r in unique_rows
            println(message,length(r.answers),' ',length(r.columns))
            isempty(r.answers) || println(message,join(r.answers,' '))
            for (col,x) in zip(r.columns,r.query)
                isempty(col) || print(message,join(col,' '),' ')
                println(message,x)
            end
        end
        structure_reply(exchange(worker,message,"finite_terms"),unique_rows)
    end
    length(order)==length(answers) ? answers : [deepcopy(answers[i]) for i in order]
end

function checked_order(n,edges)
    n isa Int && n>=0 || throw(ArgumentError("Invalid order size"))
    pairs=Match[]
    for edge in edges
        (edge isa Tuple || edge isa AbstractVector || edge isa Pair) && length(edge)==2 ||
            throw(ArgumentError("Missing comparison endpoint"))
        i,j=structure_label(first(edge)),structure_label(last(edge))
        1<=i<=n && 1<=j<=n && i!=j || throw(ArgumentError("Invalid strict comparison"))
        push!(pairs,(i,j))
    end
    allunique(pairs) || throw(ArgumentError("Repeated strict comparison"))
    sort!(pairs)
end

function chain_domain(n,pairs,out)
    length(pairs)==n-1 && all(x->length(x)<=1,out) || return false
    targets=BitSet(last.(pairs))
    length(targets)==n-1 || return false
    cursor=only(i for i in 1:n if i ∉ targets)
    for _ in 1:n-1
        isempty(out[cursor]) && return false
        cursor=only(out[cursor])
    end
    isempty(out[cursor])
end

function relation_image(n,pairs)
    out=[Int[] for _ in 1:n]
    for (a,b) in pairs
        push!(out[a],b)
    end
    chain=chain_domain(n,pairs,out)
    chain || all(e->length(out[first(e)])>length(out[last(e)]),pairs) ||
        throw(ArgumentError("Not a strict transitive order"))
    composite=Match[]
    membership=zeros(Int,n)
    reached=zeros(Int,n)
    for i in 1:n
        for j in out[i]
            membership[j]=i
        end
        # Successors of an already reached middle point are included in
        # its predecessor's cone. An edge of the sparse chain has one leg.
        for j in sort!(out[i];by=x->-length(out[x]))
            reached[j]==i && continue
            for k in out[j]
                chain || membership[k]==i || throw(ArgumentError("Incomplete transitive order"))
                reached[k]==i && continue
                reached[k]=i
                push!(composite,(i,k))
            end
        end
    end
    sort!(composite)
    (;composite,direct=setdiff(pairs,composite))
end

"""
    relation_covers!(worker, n, pairs)

Compute the image of the given strict relation composed with itself, and
its difference from the relation. A sparse generator of one total chain
is also accepted. In that case the image contains only its two-hop pairs.
"""
function relation_covers!(worker,n,pairs)
    edges=checked_order(n,pairs)
    expected=relation_image(n,edges)
    isnothing(worker) && return expected
    message=IOBuffer()
    println(message,"1\n-1 ",n)
    println(message,length(edges))
    isempty(edges) || println(message,join(Iterators.flatten(edges),' '))
    raw=exchange(worker,message,"order_covers")
    isodd(length(raw)) && 0<=first(raw)<=(length(raw)-1)÷2 || error("Invalid relation image size")
    cut=1+2first(raw)
    composite=Match[(raw[i],raw[i+1]) for i in 2:2:cut]
    direct=Match[(raw[i],raw[i+1]) for i in cut+1:2:length(raw)]
    (;composite,direct)==expected || error("Native composition disagrees with original relation")
    (;composite,direct)
end

"""The numbered generating chain of a known strict total order, without its dense closure."""
function ordered_covers!(worker,n)
    n isa Int && n>=0 || throw(ArgumentError("Invalid order size"))
    direct=Match[(i,i+1) for i in 1:n-1]
    isnothing(worker) && return direct
    # Only the geometry of this numbered skeleton is reusable. No event,
    # address, answer or caller-owned vector survives in the cache.
    lock(worker.kernel.guard) do
        if n ∉ worker.ordered_lengths
            request=IOBuffer()
            println(request,"1\n-2 ",n)
            raw=exchange(worker,request,"order_covers")
            length(raw)==1+2length(direct) && first(raw)==0 &&
                all(i->(raw[2i],raw[2i+1])==direct[i],eachindex(direct)) ||
                error("Unproved total-order generator")
            push!(worker.ordered_lengths,n)
        end
    end
    direct
end
