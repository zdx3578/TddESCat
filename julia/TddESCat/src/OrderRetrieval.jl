# The index remains the keeper of original bindings and generations. Only
# material actually reached by this page is encoded, once per comparator.
order_kind(op) = op==:prefix ? 1 : op==:subsequence ? 2 : 0

function order_page(index,ids,page,r,compressed,limit)
    (isempty(page) || limit==0) && return nothing
    worker=NativeActionCategory.CHANNEL[]
    if isnothing(worker)
        isnothing(LIVE_AUTHORITY[]) || error("Missing order solver")
        return nothing
    end
    request=r.value
    op=dimension_comparator(request.definition,get(r,:mode,:default))
    # Relation simulation and equivalence-class refinement have different
    # proof types. Their own witnesses cannot be encoded as order bounds.
    (isnothing(op) || op in (:refines,:simulates)) && return nothing
    seen=Set{String}()
    values=OrderValue[request]
    for j in page
        record=index.records[ids[j]]
        compressed && in!(record.material,seen) && continue
        push!(values,record.value)
        length(values)-1==limit && break
    end
    native_order_bounds(worker,values,op,get(r,:direction,:above)==:below,get(r,:use,:recall))
end

function native_order_bounds(worker,values,op,reverse,use)
    request=first(values)
    tags=Int[!(use in v.definition.uses) ? 2 : v.definition!=request.definition ? 1 : 0 for v in values]
    kind=order_kind(op)
    # Integer labels on sets follow canonical order so a negative proof cites
    # exactly the first original atom, even in the reverse direction.
    atoms=Set{String}()
    for (tag,v) in zip(tags,values)
        tag==0 || continue
        union!(atoms,v.known)
        isnothing(v.possible) || union!(atoms,v.possible)
    end
    labels=sort!(collect(atoms))
    label=Dict(a=>i for (i,a) in pairs(labels))
    buf=IOBuffer()
    println(buf,"66 ",length(values)-1)
    println(buf,kind,' ',Int(reverse))
    for (tag,v) in zip(tags,values)
        if tag!=0
            println(buf,"0 -1 ",tag,"\n")
            continue
        end
        n=isnothing(v.possible) ? -1 : v.possible==v.known ? -2 : length(v.possible)
        println(buf,length(v.known),' ',n," 0")
        println(buf,join((label[a] for a in v.known),' '))
        n>=0 && println(buf,join((label[a] for a in v.possible),' '))
    end
    raw=NativeActionCategory.exchange(worker,buf,"order_bounds")
    length(raw)==2*(length(values)-1) || error("Wrong number of indexed results")
    answers=NamedTuple[]
    for i in 1:length(values)-1
        left,right=reverse ? (values[i+1],request) : (request,values[i+1])
        code,witness=raw[2i-1],raw[2i]
        (code==1 && kind==0 ? 1<=witness<=length(labels) : code==2 ? witness>0 : witness==0) ||
            error("Invalid order witness")
        code<0 ? -code==max(tags[1],tags[i+1]) || error("Wrong order declaration") :
            max(tags[1],tags[i+1])==0 || error("Unbound order confirmation")
        proof=if code==-2
            order_proof(unknown_truth,:unsupported_use)
        elseif code==-1
            order_proof(unknown_truth,:incompatible_definition)
        elseif code==0
            order_proof(unknown_truth,:open_bounds)
        elseif code==1
            isnothing(right.possible) && error("Unbounded negative proof")
            if kind==0
                x=labels[witness]
                x in left.known && x ∉ right.possible || error("Unwitnessed negative result")
                order_proof(disproven,:outside_bound,x)
            else
                order_proof(disproven,:outside_bound,left.known)
            end
        elseif code==2 && kind==1
            witness<=min(length(left.known),length(right.known)) &&
                left.known[witness]!=right.known[witness] &&
                all(j->left.known[j]==right.known[j],1:witness-1) || error("Unwitnessed temporal difference")
            order_proof(disproven,:different_prefix,witness)
        elseif code==3 && !isnothing(left.possible)
            order_proof(proven,op)
        else
            error("Invalid indexed comparison")
        end
        push!(answers,proof)
    end
    answers
end

"""Request a generating graph from a real, possibly colliding posting index.

A vertex stands for equal closed readings only. Keep every associated record
id, and report incomplete or incompatible members separately. This optional
audit never supplies a negative result for a missing or open domain.
"""
function order_generators(index,request)
    worker=NativeActionCategory.CHANNEL[]
    isnothing(worker) && error("A native order service is required")
    v=request.value
    op=dimension_comparator(v.definition,get(request,:mode,:default))
    (isnothing(op) || !posting_comparison(v.definition)) && throw(ArgumentError("Unsupported generating order"))
    b=lock(index.lock) do
        group=order_group(v)
        ids=sort!(collect(get(index.domains,group,Set{String}())))
        vertices=Dict{Vector{String},Vector{String}}()
        open=String[]
        for id in ids
            x=index.records[id].value
            if x.definition==v.definition && order_finite(x) && get(request,:use,:recall) in x.definition.uses
                push!(get!(Vector{String},vertices,x.known),id)
            else
                push!(open,id)
            end
        end
        keys_sorted=sort!(collect(keys(vertices)))
        (;readings=deepcopy(keys_sorted),sources=[vertices[k] for k in keys_sorted],open,
           closed=group in index.closed,scope=group,fingerprint=order_fingerprint(index,group))
    end
    n=length(b.readings)
    n<=1 && return (;b...,edges=Tuple{Int,Int}[])
    atoms=Dict{String,Int}()
    buf=IOBuffer()
    println(buf,"67 ",n)
    println(buf,order_kind(op),' ',join(length.(b.readings),' '))
    for row in b.readings
        println(buf,join((get!(atoms,a,length(atoms)+1) for a in row),' '))
    end
    raw=NativeActionCategory.exchange(worker,buf,"order_covers")
    iseven(length(raw)) || error("Incomplete generating edge")
    edges=Tuple{Int,Int}[]
    for i in 1:2:length(raw)
        a,c=raw[i],raw[i+1]
        1<=a<=n && 1<=c<=n && length(b.readings[a])<length(b.readings[c]) ||
            error("Non-strict generating edge")
        push!(edges,(a,c))
    end
    allunique(edges) || error("Duplicate generating edge")
    (;b...,edges=sort!(edges))
end
