import Galley

const GALLEY_QUERY_LOCK = ReentrantLock()
const GALLEY_JOIN_SCHEDULER = Galley.galley_scheduler(;cache=true)
const EXACT_RELATION_JOIN_SCHEDULER = Galley.default_scheduler()
const EXACT_JOIN_VERSION = "exact-row-pairs/v2"
const INDEXED_PAIR_VERSION=3
const JOIN_PAIR_PROTOCOL=Base.ScopedValues.ScopedValue(2)

# Standalone callers and earlier sessions keep their original schedulers.
# Include the physical contract in request and proof identities.
function join_pair_protocol(session)
    version=get(session,"join_pair_version",0)
    version===0 && return 2
    version===INDEXED_PAIR_VERSION || error("Unsupported binary join contract")
    return version
end
function exact_join_version()
    version=JOIN_PAIR_PROTOCOL[]
    version==2 && return EXACT_JOIN_VERSION
    version==INDEXED_PAIR_VERSION || error("Unsupported exact pair method")
    return "exact-row-pairs/v3"
end
const SMALL_JOIN_PAIR_LIMIT = 4096
const THREE_JOIN_VERSION = "exact-row-triples/v3"
const JOIN_DEFINITION_CONTEXT = Base.ScopedValues.ScopedValue{Tuple}(())
const GALLEY_JOIN_WAIT = Base.ScopedValues.ScopedValue{Union{Nothing,Ref{Int}}}(nothing)

join_backend_version()=string(Base.pkgversion(Galley))

# Bound the entire candidate rectangle, including the cost of a second
# physical trial. Division also works for dimensions whose product overflows.
function exact_join_routes(left::Int,right::Int)
    (iszero(left) || iszero(right)) && return ("empty_input",nothing)
    left<=div(SMALL_JOIN_PAIR_LIMIT,right) && return ("index","scan")
    return JOIN_PAIR_PROTOCOL[]==INDEXED_PAIR_VERSION ? ("left_index","index") : ("galley","index")
end

function ordered_join_result(result,left,right)
    # The old sparse contraction enumerates by right row, then left row.
    # Preserve that order on the small domains moving to an index or scan.
    if result.backend in ("index","scan") && max(left,right)>32 &&
            (JOIN_PAIR_PROTOCOL[]==INDEXED_PAIR_VERSION || first(exact_join_routes(left,right))=="index")
        sort!(result.pairs;by=reverse)
    end
    return result
end

function exact_join_digests(consumer,galley,schedule,types,layout,left_keys,right_keys)
    scope=semantic_hash([consumer,exact_join_version(),galley,schedule,types,compression_wire(layout)])
    return (;left=semantic_hash(compression_wire(left_keys)),right=semantic_hash(compression_wire(right_keys)),scope)
end

struct ExactJoinPairResult
    pairs::Vector{Tuple{Int,Int}}
    backend::String
end

function compression_operand(store,kind,result::ExactJoinPairResult;shared=false)
    kind==:relation || throw(ArgumentError("Exact row pairs need a relation certificate"))
    return compression_operand(store,:join_pair_material,sort(result.pairs);shared)
end

# Read each left key once, preserving every original row number in
# ascending order. A right row probes only its own fibre. The emitted
# order is already (right row, left row), including duplicate keys.
function left_indexed_join_pairs(left_keys,right_keys)
    postings=Dict{Tuple,Vector{Int}}()
    for (i,key) in enumerate(left_keys)
        push!(get!(Vector{Int},postings,key),i)
    end
    pairs=Tuple{Int,Int}[]
    for (j,key) in enumerate(right_keys)
        entries=get(postings,key,nothing)
        isnothing(entries) && continue
        for i in entries
            push!(pairs,(i,j))
        end
    end
    return pairs
end

function indexed_join_pairs(left_keys,right_keys)
    postings = Dict{Tuple,Vector{Int}}()
    for (index,key) in enumerate(right_keys)
        push!(get!(Vector{Int},postings,key),index)
    end
    return joined_postings(left_keys,postings)
end

joined_postings(left_keys,postings) =
    Tuple{Int,Int}[(i,j) for (i,key) in enumerate(left_keys) for j in get(postings,key,())]

function refresh_join_right_index(previous,right_keys)
    prior=isnothing(previous) ? Tuple[] : previous.keys
    isequal(prior,right_keys) && !isnothing(previous) && return previous
    postings=isnothing(previous) ? Dict{Tuple,BitSet}() : copy(previous.postings)
    changed=Set{Tuple}()
    function writable(key)
        if key ∉ changed
            postings[key]=copy(get(BitSet,postings,key))
            push!(changed,key)
        end
        return postings[key]
    end
    for position in 1:max(length(prior),length(right_keys))
        old=position<=length(prior) ? prior[position] : nothing
        new=position<=length(right_keys) ? right_keys[position] : nothing
        isequal(old,new) && continue
        isnothing(old) || delete!(writable(old),position)
        isnothing(new) || push!(writable(new),position)
    end
    for key in changed
        isempty(postings[key]) && delete!(postings,key)
    end
    return (;keys=copy(right_keys),postings)
end

function incrementally_indexed_pairs(ledger,layout,left_keys,right_keys,waiting)
    start=time_ns()
    index=lock(ledger.lock) do
        delay=Int(time_ns()-start)
        waiting[]+=delay
        stage=PHYSICAL_STAGE[]
        isnothing(stage) || (stage.bridge+=delay)
        stored=ledger.exact_joins.right_index
        previous=!isnothing(stored) && isequal(stored.layout,layout) ? stored.index : nothing
        updated=refresh_join_right_index(previous,right_keys)
        ledger.exact_joins.right_index=(;layout,index=updated)
        updated
    end
    return ExactJoinPairResult(joined_postings(left_keys,index.postings),"index")
end

function expected_join_pair_count(left_keys,right_keys)
    frequency=Dict{Tuple,Int}()
    for key in right_keys
        frequency[key]=get(frequency,key,0)+1
    end
    return sum((BigInt(get(frequency,key,0)) for key in left_keys);init=BigInt(0))
end

function exact_join_pair_certificate(left_keys,right_keys,direct,alternative)
    expected=expected_join_pair_count(left_keys,right_keys)
    function verified(result)
        pairs=result.pairs
        length(pairs)==expected && allunique(pairs) || return false
        return all(1<=l<=length(left_keys) && 1<=r<=length(right_keys) && isequal(left_keys[l],right_keys[r]) for (l,r) in pairs)
    end
    verified(direct) || return false
    if JOIN_PAIR_PROTOCOL[]==INDEXED_PAIR_VERSION
        # Equality to a verified sequence certifies membership, multiplicity
        # and position without building another two sets of all witnesses.
        big=max(length(left_keys),length(right_keys))>32
        return direct.pairs==alternative.pairs && (big ? issorted(direct.pairs;by=reverse) : issorted(direct.pairs))
    end
    return verified(alternative) && Set(direct.pairs)==Set(alternative.pairs)
end

function execute_join_backend(left_keys,right_keys,backend,schedule)
    if backend=="empty_input"
        return ExactJoinPairResult(Tuple{Int,Int}[],backend)
    end
    if backend=="left_index"
        first(exact_join_routes(length(left_keys),length(right_keys)))=="left_index" ||
            throw(ArgumentError("Unavailable left posting contract"))
        return ExactJoinPairResult(left_indexed_join_pairs(left_keys,right_keys),backend)
    end
    backend=="index" && return ExactJoinPairResult(indexed_join_pairs(left_keys,right_keys),backend)
    if backend=="scan"
        last(exact_join_routes(length(left_keys),length(right_keys)))=="scan" ||
            throw(ArgumentError("Unbounded pair scan"))
        pairs=Tuple{Int,Int}[(i,j) for (i,l) in enumerate(left_keys)
                                  for (j,r) in enumerate(right_keys) if isequal(l,r)]
        return ExactJoinPairResult(pairs,backend)
    end
    backend=="galley" && JOIN_PAIR_PROTOCOL[]==2 ||
        throw(ArgumentError("Unsupported exact join backend: $backend"))
    scheduler=schedule=="default" ? EXACT_RELATION_JOIN_SCHEDULER : GALLEY_JOIN_SCHEDULER
    # Keep tensor lowering outside the compilation of a first index/scan.
    pairs=Base.invokelatest(galley_join_pairs,left_keys,right_keys;scheduler)::Vector{Tuple{Int,Int}}
    return ExactJoinPairResult(pairs,backend)
end

function measured_join_backend(ledger,workload,left_keys,right_keys,backend,lane;index_layout=nothing)
    started=time_ns()
    workload=merge(workload,(cold=exact_join_cold!(ledger,workload.consumer,backend),))
    parent=PHYSICAL_STAGE[]
    waiting=Ref(0)
    measured=try
        measure_physical() do
            physical=if backend=="index" && lane=="ordinary" && !isnothing(index_layout)
                incrementally_indexed_pairs(ledger,index_layout,left_keys,right_keys,waiting)
            else
                Base.ScopedValues.with(() -> execute_join_backend(left_keys,right_keys,backend,workload.schedule),GALLEY_JOIN_WAIT=>waiting)
            end
            ordered_join_result(physical,length(left_keys),length(right_keys))
        end
    catch
        elapsed=Int(time_ns()-started)
        charge_join!(ledger,workload,backend,lane;attempts=1,failures=1,wall_ns=elapsed,
            exclusive_ns=max(0,elapsed-waiting[]),bridge_ns=waiting[],lock_wait_ns=waiting[])
        rethrow()
    end
    isnothing(parent) || begin
        parent.bridge+=measured.bridge
        parent.nested+=measured.nested
    end
    charge_join!(ledger,workload,backend,lane;attempts=1,pairs=length(measured.value.pairs),wall_ns=compression_ns(measured),
        allocated=measured.bytes,exclusive_ns=measured.exclusive,bridge_ns=measured.bridge,nested_ns=measured.nested,
        lock_wait_ns=waiting[])
    return measured.value
end

function join_key_frequency(keys)
    counts=Dict{Tuple,Int}()
    for key in keys
        counts[key]=get(counts,key,0)+1
    end
    return (distinct=length(counts),maximum=maximum(values(counts);init=0))
end

function note_join_suggestions!(ledger,context,request,identity,scope,distribution,operands)
    definitions=get(context,:definitions,())
    expressions=get(context,:attribute_columns,())
    (isempty(definitions) || isempty(expressions)) && return
    dist=distribution.value
    max(dist.left.maximum,dist.right.maximum)>1 || return
    library=current_learning_library(store_path(ledger.store,"publication"))
    entries=Set(e["stable_id"] for e in library.snapshot.entries)
    all(in(entries),definitions) || return
    before=get(context,:before,nothing)
    isnothing(before) && return
    for column in expressions
        column.definition in entries || continue
        id=semantic_hash([column,definitions,identity,before,library.snapshot.version])
        suggestion=(;id,request,identity,column,definitions,library=library.snapshot.version,cutoff=get(context,:cutoff,nothing),
            before,reads=get(context,:reads,String[]),proof=(;scope,operands))
        lock(ledger.lock) do
            joins=ledger.exact_joins
            if !haskey(joins.suggestions,id)
                joins.suggestions[id]=suggestion
                push!(get!(Set{String},joins.by_predecessor,before),id)
                push!(joins.pending_predecessors,before)
            end
        end
    end
end

"""Deliver one result from the physical route that actually computed these exact public row pairs."""
function execute_exact_join(left_keys,right_keys;consumer,request_context=(;))
    ledger=COMPRESSION_RUN[]
    required=JOIN_PAIR_PROTOCOL[]==INDEXED_PAIR_VERSION ? exact_join_version() : nothing
    get(request_context,:pair_version,required)==required || error("Join request changed its physical protocol")
    if !isnothing(required) && !haskey(request_context,:pair_version)
        request_context=(;request_context...,pair_version=required)
    end
    empty_input=isempty(left_keys) || isempty(right_keys)
    direct,alternative=exact_join_routes(length(left_keys),length(right_keys))
    schedule=consumer=="exact-relation-join" ? "default" : "adaptive"
    if isnothing(ledger)
        result=ordered_join_result(execute_join_backend(left_keys,right_keys,direct,schedule),
            length(left_keys),length(right_keys))
        return (;result.pairs,result.backend,request=nothing)
    end
    started=time_ns()
    types=get(request_context,:types,(;left=(),right=()))
    columns=isempty(left_keys) ? (isempty(right_keys) ? length(types.left) : length(first(right_keys))) : length(first(left_keys))
    dimensions=(;consumer,left=length(left_keys),right=length(right_keys),columns,types,schedule)
    JOIN_PAIR_PROTOCOL[]==INDEXED_PAIR_VERSION && (dimensions=(;dimensions...,pair_version=exact_join_version()))
    if !isnothing(COMPRESSION_TRIAL[])
        result=measured_join_backend(ledger,merge(dimensions,(first=false,)),left_keys,right_keys,direct,"outer_trial")
        return (;result.pairs,result.backend,request=nothing)
    end

    adaptive=consumer=="exact-relation-join" && !empty_input
    layout=get(request_context,:layout,())
    galley=join_backend_version()
    key_material=adaptive ? @timed(exact_join_digests(consumer,galley,schedule,types,layout,left_keys,right_keys)) : nothing
    keys_digest=isnothing(key_material) ? nothing : key_material.value
    exact_identity=isnothing(keys_digest) ? nothing : semantic_hash(keys_digest)
    request=next_join_request!(ledger,exact_identity)
    workload=merge(dimensions,(;request.first))
    index_layout=(;consumer,types,layout)
    paired=Ref(false)
    carried=false
    window_review=nothing
    result=try
        if !adaptive || request.first
            measured_join_backend(ledger,workload,left_keys,right_keys,direct,"ordinary";index_layout)
        else
            function backend(name)
                stage=COMPRESSION_TRIAL[]
                paired[] |= !isnothing(stage)
                lane=isnothing(stage) ? "ordinary" : stage==:direct ? "paired_direct" : "paired_alternative"
                return measured_join_backend(ledger,workload,left_keys,right_keys,name,lane;index_layout)
            end
            distribution=Ref{Any}(nothing)
            concepts=!isempty(get(request_context,:definitions,())) && !isempty(get(request_context,:attribute_columns,()))
            operands=concepts ? Ref{Any}(nothing) : nothing
            function certificate(a,b)
                valid=exact_join_pair_certificate(left_keys,right_keys,a,b)
                distribution[]=@timed (;left=join_key_frequency(left_keys),right=join_key_frequency(right_keys))
                return valid
            end
            reads=[keys_digest.left,keys_digest.right,exact_identity]
            selected=compression_choice(:relation,keys_digest.scope,reads,()->backend(direct),()->backend(alternative),
                certificate;consumer,default_alternative=false,lookup_ns=compression_ns(key_material),lookup_allocated=key_material.bytes,
                shared_output_material=true,certified_operands=operands,join_request=request.id,
                validation_context=()->(;left_keys,right_keys,types,layout,request_context,request=request.id,
                    identity=exact_identity,consumer,direct,alternative,version=exact_join_version(),galley,schedule,
                    frequency=isnothing(distribution[]) ? nothing : distribution[].value,
                    frequency_ns=isnothing(distribution[]) ? 0 : compression_ns(distribution[])))
            if !isnothing(operands) && !isnothing(operands[])
                note_join_suggestions!(ledger,request_context,request.id,exact_identity,keys_digest.scope,distribution[],operands[])
            end
            carried=selected.alternate && !paired[]
            window_review=get(selected,:window_review,nothing)
            selected.value
        end
    catch
        charge_join!(ledger,workload,"failed","request";requests=1,failures=1,repeated=Int(!request.first),
            wall_ns=Int(time_ns()-started),identity_ns=isnothing(key_material) ? 0 : compression_ns(key_material),
            identity_allocated=isnothing(key_material) ? 0 : key_material.bytes)
        rethrow()
    end
    charge_join!(ledger,workload,result.backend,"request";requests=1,deliveries=1,pairs=length(result.pairs),
        repeated=Int(!request.first),verified_reuses=Int(carried),wall_ns=Int(time_ns()-started),
        identity_ns=isnothing(key_material) ? 0 : compression_ns(key_material),
        identity_allocated=isnothing(key_material) ? 0 : key_material.bytes)
    delivered=(;result.pairs,result.backend,request=request.id)
    return isnothing(window_review) ? delivered : merge(delivered,(;window_review))
end

function exact_join_pairs(left_keys,right_keys)
    if isnothing(COMPRESSION_RUN[])
        return execute_exact_join(left_keys,right_keys;consumer="role-binding").pairs
    end
    keys=isempty(left_keys) ? right_keys : left_keys
    shape=isempty(keys) ? () : map(v->string(typeof(v)),first(keys))
    return execute_exact_join(left_keys,right_keys;consumer="role-binding",request_context=(types=(left=shape,right=shape),)).pairs
end

"""Return exact row pairs for an equality join over externally encoded keys."""
function galley_join_pairs(left_keys::AbstractVector{<:Tuple}, right_keys::AbstractVector{<:Tuple};scheduler=GALLEY_JOIN_SCHEDULER)
    (isempty(left_keys) || isempty(right_keys)) && return Tuple{Int,Int}[]
    keys = Dict{Tuple,Int}()
    code(key) = get!(() -> length(keys)+1,keys,key)
    left_codes, right_codes = code.(left_keys), code.(right_keys)
    function indicator(codes)
        return Galley.fsparse(collect(eachindex(codes)),codes,fill(true,length(codes)),
            (length(codes),length(keys)),|;fill_value=false)
    end
    left = Galley.lazy(indicator(left_codes))
    right = Galley.lazy(indicator(right_codes))
    contraction = Galley.tensordot(left,right,((2,),(2,));mult_op=(&),add_op=(|),init=false)
    start=time_ns()
    tensor = lock(GALLEY_QUERY_LOCK) do
        wait=Int(time_ns()-start)
        counter=GALLEY_JOIN_WAIT[]
        isnothing(counter) || (counter[]+=wait)
        stage=PHYSICAL_STAGE[]
        isnothing(stage) || (stage.bridge+=wait)
        Galley.compute(contraction;ctx=scheduler)
    end
    size(tensor) == (length(left_keys),length(right_keys)) || error("Galley returned an invalid join domain")
    left_rows,right_rows,data = Galley.ffindnz(tensor)
    pairs = Tuple{Int,Int}[]
    for (l,r,matched) in zip(left_rows,right_rows,data)
        matched || continue
        left_keys[l] == right_keys[r] || error("Galley returned an invalid join witness")
        push!(pairs,(l,r))
    end
    return pairs
end

# For (A ⋈ B) ⋈ C the second key must originate entirely in A or entirely
# in B. The corresponding input is the middle tensor in a two-key path.
function three_join_keys(rows,inner,outer)
    (isempty(inner["shared"]) || isempty(outer["shared"]) || any(isempty,rows)) && return nothing
    width=length(first(rows[1]))
    origins=[inner["output"][a+1] for (a,_) in outer["shared"]]
    middle=all(i->i<width,origins) ? 1 : all(i->i>=width,origins) ? 2 : 0
    middle==0 && return nothing
    first_key=ntuple(side->[Tuple(row[p[side]+1] for p in inner["shared"]) for row in rows[side]],2)
    offset=middle==1 ? 0 : width
    next_key=[Tuple(row[i-offset+1] for i in origins) for row in rows[middle]]
    last_key=[Tuple(row[b+1] for (_,b) in outer["shared"]) for row in rows[3]]
    return (;middle,first_key,next_key,last_key)
end

function three_join_size(path)
    function frequencies(keys)
        counts=Dict{Tuple,Int}()
        for key in keys
            counts[key]=get(counts,key,0)+1
        end
        return counts
    end
    left=frequencies(path.first_key[3-path.middle])
    right=frequencies(path.last_key)
    # Production bounds the combined operands before computing the cardinality.
    inner=triples=0
    for (i,key) in pairs(path.first_key[path.middle])
        degree=get(left,key,0)
        inner+=degree
        triples+=degree*get(right,path.next_key[i],0)
    end
    return (;inner,triples)
end

# Counts are already needed to admit a three-way comparison. Reuse the
# residual support of those reads. Positions, including equal rows, are
# part of the output contract. Only a missing key can stop its path.
function selective_join_plan(path)
    function counts(keys)
        totals=Dict{Tuple,Int}()
        for x in keys
            totals[x]=get(totals,x,0)+1
        end
        return totals
    end
    left=counts(path.first_key[3-path.middle])
    right=counts(path.last_key)
    stopped=Int[]
    excluded=Int[]
    live=NTuple{3,Int}[]
    inner=triples=0
    for (i,key) in pairs(path.first_key[path.middle])
        l=get(left,key,0)
        if iszero(l)
            push!(stopped,i)
            continue
        end
        inner+=l
        r=get(right,path.next_key[i],0)
        if iszero(r)
            push!(excluded,i)
            continue
        end
        triples+=l*r
        push!(live,(i,l,r))
    end
    return (;sizes=(;inner,triples),support=(;stopped,excluded,live))
end

# Install one inverse image per needed key. Never enumerate a partially
# matching Cartesian product; visit exactly the admitted triples.
function indexed_join_triples(path,plan)
    function restrict(keys,needed)
        index=Dict{Tuple,Vector{Int}}()
        for key in needed
            get!(Vector{Int},index,key)
        end
        kept=Int[]
        for (i,key) in pairs(keys)
            ids=get(index,key,nothing)
            isnothing(ids) && continue
            push!(ids,i)
            push!(kept,i)
        end
        return (;index,kept)
    end
    m=path.middle
    live=plan.support.live
    left=restrict(path.first_key[3-m],(path.first_key[m][i] for (i,_,_) in live))
    right=restrict(path.last_key,(path.next_key[i] for (i,_,_) in live))
    triples=NTuple{3,Int}[]
    sizehint!(triples,plan.sizes.triples)
    for (i,n,k) in live
        l=left.index[path.first_key[m][i]]
        r=right.index[path.next_key[i]]
        length(l)==n && length(r)==k || return nothing
        for a in l, b in r
            push!(triples,m==1 ? (i,a,b) : (a,i,b))
        end
    end
    # Use an independent pass over all degrees and check every original
    # position. A wrong pruning trace cannot grant a valid result.
    length(triples)==plan.sizes.triples && verified_join_triples(path,triples) || return nothing
    return (;triples=sort!(triples),index=(;first=left.kept,last=right.kept))
end

function bounded_three_join(path)
    # Bound all three possible intermediate modes even if a sparse
    # physical schedule chooses a dense temporary representation.
    middle=length(path.next_key)
    left=length(path.first_key[3-path.middle])
    right=length(path.last_key)
    x=length(union(path.first_key...))
    y=length(union(path.next_key,path.last_key))
    return maximum((middle*left*right,middle*x*y,left*middle*y,x*middle*right))<=2^22
end

function verified_join_triples(path,triples)
    length(triples)==three_join_size(path).triples && allunique(triples) || return false
    left,right=path.first_key
    return all(triples) do indices
        a,b,c=indices
        checkbounds(Bool,left,a) && checkbounds(Bool,right,b) && checkbounds(Bool,path.last_key,c) &&
            left[a]==right[b] && path.next_key[indices[path.middle]]==path.last_key[c]
    end
end

"""Contract both key axes together, retaining all three original row identities."""
function galley_join_triples(path)
    m=path.middle
    x,y=Dict{Tuple,Int}(),Dict{Tuple,Int}()
    encode(dictionary,keys)=[get!(dictionary,k,length(dictionary)+1) for k in keys]
    a,b=encode(x,path.first_key[3-m]),encode(x,path.first_key[m])
    d,c=encode(y,path.next_key),encode(y,path.last_key)
    function indicator(shape,indices...)
        n=first(shape)
        return Galley.lazy(Galley.fsparse(collect(1:n),indices...,fill(true,n),shape,|;fill_value=false))
    end
    left=indicator((length(a),length(x)),a)
    middle=indicator((length(b),length(x),length(y)),b,d)
    right=indicator((length(c),length(y)),c)
    ab=Galley.tensordot(left,middle,((2,),(2,));mult_op=(&),add_op=(|),init=false)
    abc=Galley.tensordot(ab,right,((3,),(2,));mult_op=(&),add_op=(|),init=false)
    started=time_ns()
    tensor=lock(GALLEY_QUERY_LOCK) do
        stage=PHYSICAL_STAGE[]
        isnothing(stage) || (stage.bridge+=Int(time_ns()-started))
        Galley.compute(abc;ctx=GALLEY_JOIN_SCHEDULER)
    end
    size(tensor)==(length(a),length(b),length(c)) || return nothing
    firsts,seconds,lasts,present=Galley.ffindnz(tensor)
    triples=NTuple{3,Int}[(m==2 ? (i,j,k) : (j,i,k)) for (i,j,k,v) in zip(firsts,seconds,lasts,present) if v]
    return verified_join_triples(path,triples) ? sort!(triples) : nothing
end
