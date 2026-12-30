# These are the built-in views, not a list of all admissible dimensions.
const ASSOCIATION_VIEWS = (
    set=DimensionDefinition(:set,:support,"pixel";comparison=:subset),
    attribute=DimensionDefinition(:attribute,:satisfier,"location";comparison=:extension),
    condition=DimensionDefinition(:condition,:satisfier,"public-color";comparison=:implies),
    object=DimensionDefinition(:object,:member,"incidence";comparison=:submap),
    mechanism=DimensionDefinition(:mechanism,:endpoint,"witnessed-transition";version=2,comparison=:transition_subset),
    time=DimensionDefinition(:time,:history,"command";version=2,comparison=:prefix))
const ASSOCIATION_AXES = keys(ASSOCIATION_VIEWS)
const MEMBER_ATTRIBUTE = DimensionDefinition(:attribute,:member,"relative-component-color";
    comparison=:extension,version=2)

"""A finite lower/upper approximation with an explicit semantic universe.

Object members are declared part/role incidence pairs. Mechanism members are
typed input, intervention and output tuples after the declared substitutions.
Attribute and condition members are the instances satisfying their queries.
Temporal members are ordered public symbols in a witnessed prefix.
"""
struct OrderValue
    axis::Symbol
    domain::String
    known::Vector{String}
    possible::Union{Nothing,Vector{String}}
    definition::DimensionDefinition
    OrderValue(d::DimensionDefinition,domain,known,possible) = new(d.name,domain,known,possible,d)
end

function order_value(axis::Symbol,domain,known;possible=known)
    definition=get(ASSOCIATION_VIEWS,axis,nothing)
    isnothing(definition) && (definition=DimensionDefinition(axis,:unresolved,"undeclared"))
    return order_value(definition,domain,known;possible)
end

function order_value(d::DimensionDefinition,domain,known;possible=known)
    temporal=d.comparison in (:prefix,:subsequence)
    encode(xs) = temporal ? canonical_bytes.(collect(xs)) : sort!(unique!(canonical_bytes.(collect(xs))))
    positive = String[encode(known)...]
    upper = isnothing(possible) ? nothing : String[encode(possible)...]
    valid = isnothing(upper) || (temporal ? ordered_within(positive,upper,d.comparison) :
        issubset(positive,upper))
    valid || throw(ArgumentError("Witness escaped possible association domain"))
    return OrderValue(d,domain,positive,upper)
end

function ordered_within(a,b,mode)
    if mode == :prefix
        return length(a)<=length(b) && a==first(b,length(a))
    elseif mode == :subsequence
        i = 1
        for x in b
            i>length(a) && break
            x == a[i] && (i+=1)
        end
        return i>length(a)
    end
    throw(ArgumentError("Unknown temporal order"))
end

function dimension_comparator(d,mode)
    op=d.comparison
    op in (:subset,:extension,:implies,:submap,:transition_subset,:simulates,:prefix,:subsequence,:refines) || return nothing
    mode==:subsequence && op==:prefix && return mode
    return mode in (:default,op) ? op : nothing
end

order_proof(truth,reason,witness=nothing) = (;truth,reason,witness)

# Members are (input, answer) pairs. Only witnessed disagreements can refute
# a refinement. Proving it requires complete, coincident input universes.
function partition_refinement(a,b)
    function assignments(value)
        result=Dict{String,String}()
        for member in value.known
            row=parse_json(member)
            row isa AbstractVector && length(row)==2 || throw(ArgumentError("Expected (input, answer)"))
            key=canonical_bytes(first(row))
            haskey(result,key) && throw(ArgumentError("Partition is not a function"))
            result[key]=canonical_bytes(last(row))
        end
        return result
    end
    left,right=assignments(a),assignments(b)
    representative=Dict{String,String}()
    for input in sort!(collect(keys(left)))
        haskey(right,input) || continue
        other=get!(representative,left[input],input)
        right[input]==right[other] || return order_proof(disproven,:split_class,(other,input))
    end
    order_finite(a) && order_finite(b) && keys(left)==keys(right) ||
        return order_proof(unknown_truth,:incomplete_partition)
    return order_proof(proven,:refinement)
end

include("OrderRelations.jl")
include("OrderDomains.jl")
include("OrderPrograms.jl")
include("LocalRefinements.jl")

function dimension_order(a::OrderValue,b::OrderValue,mode=:default;mapping=nothing,use=:recall)
    use in a.definition.uses && use in b.definition.uses || return order_proof(unknown_truth,:unsupported_use)
    !isnothing(mapping) && return mapped_dimension_order(a,b,mode,mapping;use)
    a.domain==b.domain || return order_proof(unknown_truth,:missing_domain_map)
    a.definition==b.definition || return order_proof(unknown_truth,:incompatible_definition)
    op=dimension_comparator(a.definition,mode)
    isnothing(op) && return order_proof(unknown_truth,:undeclared_comparison)
    op==:refines && return partition_refinement(a,b)
    op==:simulates && return simulation_order(a,b;use)
    temporal=op in (:prefix,:subsequence)
    within(x,y) = temporal ? ordered_within(x,y,op) : issubset(x,y)
    if !isnothing(b.possible) && !within(a.known,b.possible)
        outside=temporal ? a.known : a.known[findfirst(x->x ∉ b.possible,a.known)]
        return order_proof(disproven,:outside_bound,outside)
    end
    if op==:prefix
        n = min(length(a.known),length(b.known))
        mismatch=findfirst(i->a.known[i]!=b.known[i],1:n)
        isnothing(mismatch) || return order_proof(disproven,:different_prefix,mismatch)
    end
    !isnothing(a.possible) && within(a.possible,b.known) && return order_proof(proven,op)
    return order_proof(unknown_truth,:open_bounds)
end

order_truth(a::OrderValue,b::OrderValue;mode=:default,kwargs...) = dimension_order(a,b,mode;kwargs...).truth

function compare_dimension_scopes(a::OrderValue,b::OrderValue;mode=:default,mapping=nothing,use=:recall)
    forward=dimension_order(a,b,mode;mapping,use)
    backward=dimension_order(b,a,mode;mapping=reverse_order_mapping(mapping),use)
    relation=if unknown_truth in (forward.truth,backward.truth)
        :unknown
    elseif forward.truth==proven
        backward.truth==proven ? :equivalent : :strictly_finer
    else
        backward.truth==proven ? :strictly_coarser : :incomparable
    end
    return (;forward,backward,relation)
end

order_material(v::OrderValue) = Dict("axis"=>String(v.axis),"domain"=>v.domain,"known"=>v.known,"possible"=>v.possible,
    "definition"=>Dict(String(k)=>x for (k,x) in pairs(dimension_material(v.definition))))
order_group(v::OrderValue) = (v.axis,v.domain)
order_finite(v) = !isnothing(v.possible) && v.possible==v.known

# A domain stamp must depend on the witnesses, even on two branches with
# identical generation numbers. A treap ordered by id with deterministic
# priorities gives the same root after checkpoint restore in any row order.
# Updating an observation rehashes only the path to its leaf. Never use the
# caller's lossy posting digest for this stamp.
mutable struct OrderStamp
    id::String
    priority::String
    leaf::String
    root::String
    left::Union{Nothing,OrderStamp}
    right::Union{Nothing,OrderStamp}
end

# Domain trees update many short internal nodes. Use the host SHA-256
# routine already used by RunStore for larger evidence buffers.
order_stamp_hash(text)=native_content_hash(codeunits(text))
order_root(t) = isnothing(t) ? "" : t.root
order_precedes(a,b) = (a.priority,a.id)<(b.priority,b.id)
function refresh_order_stamp!(t)
    t.root=order_stamp_hash(string(order_root(t.left),"/",t.leaf,"/",order_root(t.right)))
    return t
end

function join_order_stamps!(left,right)
    isnothing(left) && return right
    isnothing(right) && return left
    if order_precedes(left,right)
        left.right=join_order_stamps!(left.right,right)
        return refresh_order_stamp!(left)
    end
    right.left=join_order_stamps!(left,right.left)
    return refresh_order_stamp!(right)
end

function update_order_stamp!(t,id,leaf)
    if isnothing(t)
        isnothing(leaf) && error("Missing association stamp")
        return refresh_order_stamp!(OrderStamp(id,order_stamp_hash(id),leaf,"",nothing,nothing))
    elseif id==t.id
        isnothing(leaf) && return join_order_stamps!(t.left,t.right)
        t.leaf=leaf
    elseif id<t.id
        child=t.left=update_order_stamp!(t.left,id,leaf)
        if !isnothing(child) && order_precedes(child,t)
            t.left=child.right
            child.right=refresh_order_stamp!(t)
            return refresh_order_stamp!(child)
        end
    else
        child=t.right=update_order_stamp!(t.right,id,leaf)
        if !isnothing(child) && order_precedes(child,t)
            t.right=child.left
            child.left=refresh_order_stamp!(t)
            return refresh_order_stamp!(child)
        end
    end
    return refresh_order_stamp!(t)
end

mutable struct AssociationOrders
    records::Dict{String,NamedTuple}
    domains::Dict{Tuple{Symbol,String},Set{String}}
    postings::Dict{Tuple{Symbol,String,String},Set{String}}
    endpoints::Dict{Tuple{Symbol,String,String},Dict{String,Set{String}}}
    partial::Dict{Tuple{Symbol,String},Set{String}}
    generations::Dict{Tuple{Symbol,String},Int}
    stamps::Dict{Tuple{Symbol,String},OrderStamp}
    definitions::Dict{Tuple{Symbol,String},Dict{DimensionDefinition,Set{String}}}
    readers::Dict{String,Set{String}}
    closed::Set{Tuple{Symbol,String}}
    digest::Function
    lock::ReentrantLock
end
association_bucket(value) = content_hash(codeunits(value))
order_epochs(index) = [(String(axis),domain,n) for ((axis,domain),n) in sort!(collect(index.generations);by=first)]
AssociationOrders(;digest=association_bucket) = AssociationOrders(Dict(),Dict(),Dict(),Dict(),Dict(),Dict(),Dict(),Dict(),Dict(),Set(),digest,ReentrantLock())

# Encoded JSON atoms are never the empty string.
posting_atoms(value)=isempty(value.known) ? ("",) : value.known
function drop_order_posting!(table,key,id)
    bucket=get(table,key,nothing)
    isnothing(bucket) && return # repeated atom or digest collision
    delete!(bucket,id)
    isempty(bucket) && delete!(table,key)
end

# A finite nonempty subobject must admit both terminal atoms in the
# upper bound. The inner posting groups observed pairs only. A common
# first (or last) atom no longer forces enumeration of its entire bucket.
function update_order_postings!(index,id,value,add)
    group=order_group(value)
    head=tail=nothing
    for atom in posting_atoms(value)
        tail=index.digest(atom)
        isnothing(head) && (head=tail)
        key=(group...,tail)
        if add
            push!(get!(Set{String},index.postings,key),id)
        else
            drop_order_posting!(index.postings,key,id)
        end
    end
    if !isempty(value.known) && order_finite(value)
        key=(group...,head)
        if add
            tails=get!(Dict{String,Set{String}},index.endpoints,key)
            push!(get!(Set{String},tails,tail),id)
        else
            tails=index.endpoints[key]
            drop_order_posting!(tails,tail,id)
            isempty(tails) && delete!(index.endpoints,key)
        end
    end
    return nothing
end

function lower_order_candidates(index,g,possible)
    # The empty object has no atom but is a valid subobject.
    ids=copy(get(index.postings,(g...,index.digest("")),Set{String}()))
    allowed=Set(index.digest(x) for x in possible)
    for atom in allowed
        tails=get(index.endpoints,(g...,atom),nothing)
        isnothing(tails) && continue
        if length(tails)<length(allowed)
            for (other,hits) in tails
                other in allowed && union!(ids,hits)
            end
        else
            for other in allowed
                union!(ids,get(tails,other,()))
            end
        end
    end
    return ids
end

function withdraw_order_record!(index,id,existing)
    g = order_group(existing.value)
    for read in existing.reads
        drop_order_posting!(index.readers,read,id)
    end
    drop_order_posting!(index.domains,g,id)
    existing.indexed && update_order_postings!(index,id,existing.value,false)
    if existing.indexed && order_finite(existing.value)
        definitions=index.definitions[g]
        drop_order_posting!(definitions,existing.value.definition,id)
        isempty(definitions) && delete!(index.definitions,g)
    else
        drop_order_posting!(index.partial,g,id)
    end
    stamp=update_order_stamp!(index.stamps[g],id,nothing)
    isnothing(stamp) ? delete!(index.stamps,g) : (index.stamps[g]=stamp)
    index.generations[g] = get(index.generations,g,0)+1
    delete!(index.records,id)
end

function revise_order!(index,id,value,bindings;reads=String[],indexed=true)
    lock(index.lock) do
        existing = get(index.records,id,nothing)
        row = (;value=deepcopy(value),material=canonical_bytes(order_material(value)),bindings=deepcopy(Dict{String,Any}(bindings)),reads=sort!(unique(String[reads...])),indexed)
        if !isnothing(existing)
            if order_material(existing.value)==order_material(value) && order_binding_equal(existing.bindings,row.bindings) &&
                    existing.reads==row.reads && existing.indexed==indexed
                return index
            end
            withdraw_order_record!(index,id,existing)
        end
        group = order_group(value)
        index.records[id] = row
        for read in row.reads
            push!(get!(Set{String},index.readers,read),id)
        end
        push!(get!(Set{String},index.domains,group),id)
        indexed && update_order_postings!(index,id,value,true)
        if indexed && order_finite(value)
            definitions=get!(Dict{DimensionDefinition,Set{String}},index.definitions,group)
            push!(get!(Set{String},definitions,value.definition),id)
        else
            push!(get!(Set{String},index.partial,group),id)
        end
        leaf=order_stamp_hash(canonical_bytes((id,row.material,row.bindings,row.reads,row.indexed)))
        index.stamps[group]=update_order_stamp!(get(index.stamps,group,nothing),id,leaf)
        index.generations[group] = get(index.generations,group,0)+1
        return index
    end
end

function invalidate_order_read!(index,read)
    lock(index.lock) do
        affected = copy(get(index.readers,read,Set{String}()))
        for id in affected
            row = index.records[id]
            value = order_value(row.value.definition,row.value.domain,[];possible=nothing)
            revise_order!(index,id,value,row.bindings;reads=row.reads,indexed=false)
        end
        return affected
    end
end

function order_fingerprint(index,g)
    root=order_root(get(index.stamps,g,nothing))
    return content_hash(string(g in index.closed ? "closed/" : "open/",root))
end

orders_current(index,result) = lock(index.lock) do
    dependencies=get(result,:dependencies,nothing)
    fingerprints=get(result,:fingerprints,nothing)
    (isnothing(dependencies) || isempty(dependencies) || isnothing(fingerprints)) && return false
    keys(dependencies)==keys(fingerprints) || return false
    all(get(index.generations,g,0)==n && order_fingerprint(index,g)==fingerprints[g]
        for (g,n) in dependencies)
end

function close_order_domain!(index,axis,domain)
    lock(index.lock) do
        g = (axis,domain)
        if g ∉ index.closed
            push!(index.closed,g)
            index.generations[g] = get(index.generations,g,0)+1
        end
    end
    return index
end

function posting_comparison(d)
    return d.comparison in (:subset,:extension,:implies,:submap,:transition_subset,:prefix,:subsequence)
end

function order_candidates(index,request,indexed)
    value=request.value
    g=order_group(value)
    direction=get(request,:direction,:above)
    supported=indexed && posting_comparison(value.definition) &&
        get(request,:use,:recall) in value.definition.uses &&
        !isnothing(dimension_comparator(value.definition,get(request,:mode,:default)))
    posting(x)=get(index.postings,(g...,index.digest(x)),Set{String}())
    if supported && direction==:above && !isempty(value.known)
        # A finite superobject must include every witnessed atom.
        lists=sort!(posting.(value.known);by=length)
        ids=copy(first(lists))
        for list in Iterators.drop(lists,1)
            isempty(ids) && break
            intersect!(ids,list)
        end
    elseif supported && direction==:below && !isnothing(value.possible)
        # Recheck interior atoms, order, multiplicity and digest collisions.
        ids=lower_order_candidates(index,g,value.possible)
    else
        return sort!(collect(get(index.domains,g,Set{String}())))
    end
    # Open bounds, absent indexes and incompatible declarations all need
    # semantic checks. Never enumerate the query's own definition bucket.
    union!(ids,get(index.partial,g,()))
    for (definition,other) in get(index.definitions,g,())
        definition==value.definition || union!(ids,other)
    end
    return sort!(collect(ids))
end

include("OrderRetrieval.jl")

function summarize_order_matches(index,matches,groups;finished,rules=Tuple[])
    function factors(which)
        return [(ref=string(i),complete=true,rows=[index.records[id].bindings for (id,t) in sort!(collect(m);by=first)
            if which==:possible || t==string(proven) && bound_row(index.records[id].bindings)]) for (i,m) in pairs(matches)]
    end
    function join_scope(factors)
        isempty(rules) || return order_join(factors,rules)
        first_row=findfirst(f->!isempty(f.rows),factors)
        isnothing(first_row) && return (;rows=Dict{String,Any}[],failed=1)
        schema = keys(first(factors[first_row].rows))
        if all(keys(row)==schema && all(x->x isa String,values(row)) for f in factors for row in f.rows)
            common = Set(first(factors).rows)
            isempty(common) && return (;rows=collect(common),failed=1)
            for i in 2:length(factors)
                intersect!(common,factors[i].rows)
                isempty(common) && return (;rows=collect(common),failed=i)
            end
            return (;rows=collect(common),failed=nothing)
        end
        return order_join(factors,rules)
    end
    rows = join_scope(factors(:known)).rows
    isempty(rules) || filter!(r->assignment_truth(r,rules)==proven,rows)
    possible_factors = factors(:possible)
    possible = join_scope(possible_factors)
    confirmed = Set(order_binding_key(r) for r in rows)
    unknown = filter(r->order_binding_key(r) ∉ confirmed,possible.rows)
    missing = [g for g in groups if g ∉ index.closed]
    conflict = if finished && isempty(missing) && !isnothing(possible.failed)
        i=possible.failed
        prefix=possible_factors[1:i]
        axes=[(;axis,domain,candidates=length(f.rows)) for ((axis,domain),f) in zip(groups[1:i],prefix)]
        variables=sort!(unique!([String(k) for f in prefix for r in f.rows for k in keys(r)]))
        (;failed=i,axes,variables,reason=isempty(last(prefix).rows) ? :empty_dimension : :no_shared_assignment)
    end
    reads = unique([r for m in matches for id in keys(m) for r in index.records[id].reads])
    dependencies = Dict(g=>get(index.generations,g,0) for g in groups)
    fingerprints = Dict(g=>order_fingerprint(index,g) for g in keys(dependencies))
    return (;rows=deepcopy(rows),unknown=deepcopy(unknown),missing,conflict,reads,dependencies,fingerprints)
end

"""Join arbitrary typed order queries on shared role, state and event variables.

The indexed search only changes which candidates require semantic comparison.
Compressed search shares comparison results for exactly equal canonical values.
Alternative memberships keep their original bindings and source references.
"""
function query_orders(index,requests;indexed=true,compressed=true,max_work=typemax(Int),cursor=nothing,
                      distinct=(),constraints=(),explain=false,retain_matches=false)
    rules=order_constraints(distinct,constraints)
    all(r->get(r,:direction,:above) in (:above,:below),requests) || throw(ArgumentError("Unknown order direction"))
    positive_integer(max_work) && !isempty(requests) || throw(ArgumentError("Empty order request or work budget"))
    return lock(index.lock) do
        groups = [order_group(r.value) for r in requests]
        identity = [(String(g[1]),g[2],get(index.generations,g,0),order_material(r.value),
            string(get(r,:direction,:above)),string(get(r,:mode,:default)),string(get(r,:use,:recall))) for (g,r) in zip(groups,requests)]
        candidates=if !isnothing(cursor) || max_work<typemax(Int)
            [order_candidates(index,r,indexed) for r in requests]
        end
        readset = if !isnothing(candidates)
            fingerprints = [order_fingerprint(index,g) for g in groups]
            semantic_hash([identity,fingerprints,indexed,compressed,explain,[string.(r) for r in rules],candidates])
        end
        matches = [Dict{String,String}() for _ in requests]
        proofs = [Dict{String,Any}() for _ in requests]
        i0,j0 = 1,1
        if !isnothing(cursor)
            c = cursor["state"]
            if cursor["stamp"]!=semantic_hash(c) || c["reads"]!=readset
                return (;status=:invalidated,rows=Dict[],unknown=Dict[],complete=false,conflict=nothing,cursor=nothing,work=0)
            end
            if haskey(c,"epochs") && !isnothing(OPERATION_RECEIPTS[])
                epochs=order_epochs(index)
                if semantic_hash(epochs)!=semantic_hash(c["epochs"])
                    record_operation!("orders","resumed_scan",length(epochs)+length(c["epochs"])) do
                        (;previous=c["epochs"],current=epochs,scope=[(String(a),d) for (a,d) in groups],
                            actual_reads=readset,frozen_reads=c["reads"],cursor=cursor["stamp"])
                    end
                end
            end
            i0,j0 = c["request"],c["candidate"]
            matches = [Dict{String,String}(r) for r in c["matches"]]
            explain && (proofs=[Dict{String,Any}(r) for r in c["proofs"]])
        end
        work = 0
        for i in i0:length(requests)
            r = requests[i]
            ids = isnothing(candidates) ? order_candidates(index,r,indexed) : candidates[i]
            cache = Dict{String,NamedTuple}()
            page=(i==i0 ? j0 : 1):length(ids)
            offset=work
            native=order_page(index,ids,page,r,compressed,max_work-work)
            for j in page
                id = ids[j]
                record = index.records[id]
                candidate = record.value
                key = compressed ? record.material : id
                proof = get(cache,key,nothing)
                if isnothing(proof)
                    if work==max_work
                        c = Dict("request"=>i,"candidate"=>j,"matches"=>matches,"reads"=>readset)
                        explain && (c["proofs"]=proofs)
                        isnothing(OPERATION_RECEIPTS[]) || (c["epochs"]=order_epochs(index))
                        result = summarize_order_matches(index,matches,groups;rules,finished=false)
                        return (;result...,proofs,status=:partial,complete=false,work,
                            cursor=Dict("state"=>c,"stamp"=>semantic_hash(c)))
                    end
                    work+=1
                    direction = get(r,:direction,:above)
                    direction in (:above,:below) || throw(ArgumentError("Unknown order direction"))
                    left,right = direction==:above ? (r.value,candidate) : (candidate,r.value)
                    proof=isnothing(native) ? dimension_order(left,right,get(r,:mode,:default);use=get(r,:use,:recall)) :
                        native[work-offset]
                    compressed && (cache[key]=proof)
                end
                if explain
                    proofs[i][id]=Dict("truth"=>string(proof.truth),"reason"=>string(proof.reason),
                        "witness"=>proof.witness,"reads"=>copy(record.reads))
                end
                proof.truth==disproven || (matches[i][id] = string(proof.truth))
            end
        end
        result = summarize_order_matches(index,matches,groups;rules,finished=true)
        retain_matches && (result=merge(result,(;matches)))
        return (;result...,proofs,status=:completed,complete=isempty(result.unknown) && isempty(result.missing),work,cursor=nothing)
    end
end

function order_checkpoint(index)
    lock(index.lock) do
        rows = [Dict("id"=>id,"value"=>order_material(r.value),"bindings"=>r.bindings,
            "reads"=>r.reads,"indexed"=>r.indexed) for (id,r) in sort!(collect(index.records);by=first)]
        versions = [(string(axis),domain,g) for ((axis,domain),g) in sort!(collect(index.generations);by=repr)]
        closed = [(string(a),d) for (a,d) in sort!(collect(index.closed);by=repr)]
        data = Dict("rows"=>rows,"versions"=>versions,"closed"=>closed)
        return Dict("contents"=>deepcopy(data),"stamp"=>semantic_hash(data))
    end
end

function restore_orders(snapshot;digest=association_bucket)
    data = snapshot["contents"]
    snapshot["stamp"]==semantic_hash(data) || throw(ArgumentError("Association checkpoint changed"))
    index = AssociationOrders(;digest)
    for r in data["rows"]
        p = r["value"]
        d=get(p,"definition",nothing)
        !isnothing(d) && d["name"]==p["axis"] || throw(ArgumentError("Missing association definition"))
        definition=restore_dimension(d)
        haskey(index.records,r["id"]) && throw(ArgumentError("Repeated order record"))
        val=order_value(definition,p["domain"],parse_json.(p["known"]);
            possible=isnothing(p["possible"]) ? nothing : parse_json.(p["possible"]))
        order_material(val)==p || throw(ArgumentError("Noncanonical order value"))
        revise_order!(index,r["id"],val,r["bindings"];reads=r["reads"],indexed=r["indexed"])
    end
    index.generations = Dict((Symbol(a),d)=>g for (a,d,g) in data["versions"])
    union!(index.closed,((Symbol(a),d) for (a,d) in data["closed"]))
    length(index.generations)==length(data["versions"]) && all(positive_integer,values(index.generations)) &&
        length(index.closed)==length(data["closed"]) && issubset(index.closed,keys(index.generations)) &&
        issubset(keys(index.domains),keys(index.generations)) || throw(ArgumentError("Invalid order generations"))
    for (id,row) in index.records
        if isnothing(row.value.definition.program)
            startswith(string(row.value.axis),"projection_") && throw(ArgumentError("Missing projection program"))
            continue
        end
        incidence_columns(row.value.definition)
        instance=get(row.bindings,"instance",nothing)
        instance isa String && id==instance*"/"*String(row.value.axis) ||
            throw(ArgumentError("Invalid projected record identity"))
        base=get(index.records,instance*"/object",nothing)
        !isnothing(base) && order_binding_equal(base.bindings,row.bindings) && base.reads==row.reads &&
            base.indexed==row.indexed || throw(ArgumentError("Unlinked projected record"))
        check=evaluate_dimension(row.value.definition,base.value;bindings=base.bindings,reads=base.reads,
            observed_at=0,cutoff=0)
        !isnothing(check.value) && order_material(check.value)==order_material(row.value) ||
            throw(ArgumentError("Projected record disagrees with the original incidence"))
    end
    return index
end

struct AssociationExample
    sample::MotionExample
    binding::Union{MotionBinding,CountRelationBinding}
    verdict::Truth
end

mutable struct AssociationIndex
    entries::Dict{String,AssociationExample}
    ports::Dict{Tuple{Int,String},Vector{String}}
    inverse_features::Dict{String,Set{String}}
    orders::AssociationOrders
    next_path_depth::Int
    guard_bindings::Dict{String,Tuple{String,Int}}
end

AssociationIndex(entries,ports,inverse_features,orders,depth) =
    AssociationIndex(entries,ports,inverse_features,orders,depth,Dict{String,Tuple{String,Int}}())
AssociationIndex(entries,ports,inverse_features,orders) = AssociationIndex(entries,ports,inverse_features,orders,2)
AssociationIndex() = AssociationIndex(Dict(),Dict(),Dict(),AssociationOrders())

function guard_binding_checkpoint(positions)
    return Dict("version"=>1,"rows"=>[(method,positions[method]...) for method in sort!(collect(keys(positions)))])
end

function restore_guard_bindings!(positions,checkpoint)
    checkpoint["version"]===1 || error("Unknown guard binding frontier version")
    for row in checkpoint["rows"]
        length(row)==3 || error("Invalid guard binding frontier")
        method,identity,position=row
        occursin(r"^method_[a-f0-9]{64}\z",method) && occursin(r"^[a-f0-9]{64}\z",identity) &&
            !haskey(positions,method) && strict_integer(position) && position>0 ||
            error("Invalid guard binding frontier position")
        positions[method]=(identity,position)
    end
    return positions
end

function full_region_members(frame,subject,groups,owner)
    allunique(subject) || return nothing
    members = BitSet()
    for (x,y,color) in subject
        checkbounds(Bool,frame,y+1,x+1) && frame[y+1,x+1] == color || return nothing
        push!(members,owner[y+1,x+1])
    end
    isempty(members) && return nothing
    sum(i->length(groups[i]),members) == length(subject) || return nothing
    return members
end

support_features(frame,binding::MotionBinding;connectivity=4,orders=true) =
    support_features(frame,binding.support;connectivity,orders,grouping=binding.grouping)
support_features(frame,binding::CountRelationBinding;connectivity=4,orders=true) =
    support_features(frame,binding.support;connectivity,orders,domain=binding.instance,members=binding.members)

function member_incidence(frame,subject,pieces,cells,directions)
    membership=Tuple{String,String}[]
    pigments=Tuple{String,Int}[]
    contacts=Set{Tuple{String,Int}}()
    occupied=effect_points(cells)
    for part in pieces
        member="member-"*semantic_hash(part)
        push!(membership,(subject,member))
        for ink in unique(last.(part))
            push!(pigments,(member,Int(ink)))
        end
        for (x,y,_) in part, (dx,dy) in directions
            p=(x+dx,y+dy)
            p in occupied && continue
            checkbounds(Bool,frame,p[2]+1,p[1]+1) || continue
            push!(contacts,(member,Int(frame[p[2]+1,p[1]+1])))
        end
    end
    return (;membership,member_colors=pigments,member_contacts=sort!(collect(contacts)))
end

function support_features(frame, subject; connectivity=4,domain=nothing,members=(),grouping=nothing,orders=true)
    components = color_components(frame,isnothing(domain) ? connectivity : 4)
    groups, owner = components.groups, components.owner
    role(i) = "role-" * string(i)
    separate_members = !isnothing(domain)
    subject_index = separate_members ? nothing : findfirst(==(subject),groups)
    region_roles = collect(eachindex(groups))
    pieces=MotionShape[]
    if isnothing(subject_index) && !separate_members && isnothing(grouping)
        members = full_region_members(frame,subject,groups,owner)
        if !isnothing(members)
            if length(members) == 1
                subject_index = only(members)
            else
                pieces=groups[collect(members)]
                push!(groups, sort!(copy(subject)))
                subject_index = length(groups)
                for member in members
                    region_roles[member] = subject_index
                end
            end
        end
    end
    pairs = Set{Tuple{Int,Int}}()
    directions = connectivity == 4 ? FOUR_NEIGHBORS : EIGHT_NEIGHBORS
    for y in axes(frame,1), x in axes(frame,2), (dx,dy) in directions
        xx, yy = x+dx,y+dy
        checkbounds(Bool,frame,yy,xx) || continue
        first, second = region_roles[owner[y,x]], region_roles[owner[yy,xx]]
        first != second && push!(pairs,(first,second))
    end
    adjacency = sort!(collect(pairs))
    # Relative coordinates and the two rounds of neighbourhood hashes
    # belong to association ranking. A relation query consumes only the
    # witnessed tables. Signal an omitted index separately from an empty one.
    hints = if !orders
        count_work!("guard_order_labels_skipped",3length(groups))
        nothing
    elseif isnothing(subject_index)
        String[]
    else
        labels = [semantic_hash(["support",connectivity,shape_template(shape)]) for shape in groups]
        previous = labels
        for _ in 1:2
            links = [String[] for _ in groups]
            for (source,target) in adjacency
                push!(links[source],previous[target])
            end
            previous = [semantic_hash([current,sort!(links[index])]) for (index,current) in enumerate(previous)]
        end
        [labels[subject_index],previous[subject_index]]
    end
    composite = !isnothing(subject_index) && subject_index > length(region_roles)
    colors = Tuple{String,Int}[]
    roles = sort!(unique(region_roles))
    for i in roles
        pigments = i > length(region_roles) ? sort!(unique(last.(groups[i]))) : (groups[i][1][3],)
        append!(colors,((role(i),Int(color)) for color in pigments))
    end
    locations = if orders
        x0,y0 = isempty(subject) ? (0,0) : anchor(subject)
        Dict(role(i)=>let cell = minimum(groups[i])
            (cell[1]-x0,cell[2]-y0)
        end for i in roles)
    end
    neighbors = [(role(a),role(b)) for (a,b) in adjacency]
    if separate_members
        members_by_role = [findfirst(==(member),groups) for member in members]
        if any(isnothing,members_by_role) || !allunique(members_by_role) ||
                sort!(reduce(vcat,members;init=ColorCell[]))!=sort(subject)
            return (;subject=nothing,composite=false,hints,locations,neighbor=neighbors,colors,
                membership=Tuple{String,String}[])
        end
        subject_role = "count-domain-" * domain
        ids = Set(members_by_role)
        external = unique([(subject_role,role(b)) for (a,b) in adjacency if a in ids && b ∉ ids])
        append!(neighbors,external)
        return (;subject=subject_role,composite=false,hints,locations,neighbor=neighbors,colors,
            membership=[(subject_role,role(i)) for i in members_by_role])
    end
    if !isnothing(grouping)
        verified=member_binding(frame,grouping.members,grouping.event;phase=grouping.phase)
        if isnothing(verified) || verified.support!=sort(subject)
            return (;subject=nothing,composite=false,hints=(orders ? String[] : nothing),locations,neighbor=neighbors,colors)
        end
        name="group-"*semantic_hash(grouping)
        orders && (locations[name]=(0,0))
        append!(colors,[(name,Int(c)) for c in unique(last.(subject))])
        cells=effect_points(subject)
        boundary=Set{Tuple{String,String}}()
        for (x,y) in cells, (dx,dy) in directions
            a,b=x+dx,y+dy
            (a,b) in cells && continue
            checkbounds(Bool,frame,b+1,a+1) || continue
            push!(boundary,(name,role(owner[b+1,a+1])))
        end
        append!(neighbors,sort!(collect(boundary)))
        return (;subject=name,composite=true,hints,locations,neighbor=neighbors,colors,
            member_incidence(frame,name,grouping.members,subject,directions)...)
    end
    name=isnothing(subject_index) ? nothing : role(subject_index)
    result=(;subject=name,composite,hints,locations,neighbor=neighbors,colors)
    return composite ? merge(result,member_incidence(frame,name,pieces,subject,directions)) : result
end

function association_port(example)
    binding = example.binding
    role = binding isa CountRelationBinding ? ["count-domain",binding.instance] :
        ["color-support",isempty(binding.support) ? [] : shape_template(binding.support)]
    return (example.sample.action,semantic_hash(role))
end

function association_domain_port(example)
    domain=example.binding isa CountRelationBinding ? example.binding.instance : nothing
    return (example.sample.action,"domain/"*semantic_hash(domain))
end

function restore_association_domain_ports!(index)
    any(k->startswith(last(k),"domain/"),keys(index.ports)) && return index
    for (id,entry) in index.entries
        push!(get!(Vector{String},index.ports,association_domain_port(entry)),id)
    end
    return index
end

function observed_orders(example,support)
    sample,shape = example.sample,example.binding.support
    domain(axis) = "public-association/v1/" * string(sample.action) * "/" * string(axis)
    cmp(axis,x;complete=true) = order_value(axis,domain(axis),x;possible=complete ? x : nothing)
    template = isempty(shape) ? ColorCell[] : shape_template(shape)
    pixels = [(x,y) for (x,y,_) in template]
    subject = support.subject
    attribute = if example.binding isa CountRelationBinding
        # One witnessed, relative location per component. Equal pigments on
        # different members remain distinct. Empty and unbound differ.
        members=Set(v for (u,v) in support.membership if u==subject)
        extent=[(support.locations[v]...,c) for (v,c) in support.colors if v in members]
        order_value(MEMBER_ATTRIBUTE,domain(:attribute),extent;
            possible=isnothing(subject) ? nothing : extent)
    else
        colors=Set(c for (role,c) in support.colors if role==subject)
        extent=Set(support.locations[role] for (role,c) in support.colors if c in colors)
        cmp(:attribute,extent;complete=!isnothing(subject))
    end
    adjacent = Set(v for (u,v) in support.neighbor if u==subject)
    admitted = Set(c for (v,c) in support.colors if v in adjacent)
    incidence = [("selected","contains",x,y,c) for (x,y,c) in template]
    comparable = !isempty(shape) && size(sample.before)==size(sample.after)
    # The finite graph is the public color endpoint relation on the selected
    # support of this intervention. Its subgraph order makes no claim outside
    # these witnessed inputs. A changed observation scope remains open.
    images = comparable ? [(sample.action,c,sample.after[y+1,x+1]) for (x,y,c) in shape] : []
    return (set=cmp(:set,pixels),attribute=attribute,
        condition=cmp(:condition,admitted;complete=!isnothing(subject)),object=cmp(:object,incidence),
        mechanism=cmp(:mechanism,images;complete=comparable),time=cmp(:time,sample.previous_actions))
end

function association_instance(index,example)
    shape = relation_binding_identity(example.binding)
    source = canonical_bytes(shape)
    ref = example.sample.event_id * "/" * semantic_hash(source)
    while haskey(index.entries,ref) && relation_binding_identity(index.entries[ref].binding)!=shape
        ref *= "/" * source
    end
    return ref
end

function index_association!(index,example;identity=nothing)
    lock(index.orders.lock) do
        if example.binding isa MotionBinding && !isnothing(example.binding.grouping)
            group=example.binding.grouping
            group.event==example.sample.before_id && group.phase=="before" ||
                throw(ArgumentError("Member interpretation escaped its before-frame"))
        end
        event = example.sample.event_id
        ref = isnothing(identity) ? association_instance(index,example) : identity
        if haskey(index.entries,ref)
            prior = index.entries[ref]
            prior.sample.before_id==example.sample.before_id && prior.sample.event_id==event &&
                prior.sample.before == example.sample.before && prior.sample.after == example.sample.after &&
                prior.sample.action == example.sample.action && prior.sample.click==example.sample.click ||
                error("Changed public event identity")
            prior.verdict==example.verdict && prior.sample.previous_actions==example.sample.previous_actions && return index
            # Retire this instance’s derived rows before replacing its base.
            # A checkpoint between the revision and the next recall must be valid.
            prune_projections!(index.orders,ref,())
            invalidate_order_read!(index.orders,ref)
        end
        support = support_features(example.sample.before,example.binding)
        measures = observed_orders(example,support)
        index.entries[ref] = example
        port = get!(Vector{String},index.ports,association_port(example))
        ref in port || push!(port,ref)
        domain=get!(Vector{String},index.ports,association_domain_port(example))
        ref in domain || push!(domain,ref)
        for hint in support.hints
            push!(get!(Set{String},index.inverse_features,hint),ref)
        end
        # The immutable event and subject binding occur in every local factor.
        binding = Dict("event"=>event,"instance"=>ref,"subject"=>support.subject)
        for m in measures
            revise_order!(index.orders,ref * "/" * string(m.axis),m,binding;reads=[event,example.sample.before_id,ref])
        end
        return index
    end
end

const ASSOCIATION_OWNERS_LOCK = ReentrantLock()

function scoped_association_index!(owners,scope,rule,slot)
    key = (scope,rule,slot)
    return lock(() -> get!(AssociationIndex,owners,key),ASSOCIATION_OWNERS_LOCK)
end

"""Update the authoritative current bindings for one effect query/role. A game
domain, another possible world or another output port cannot relabel an old
sample. Full public trials remain available for later interpretation."""
function scoped_associations!(owners,scope,rule,slot,examples)
    index = scoped_association_index!(owners,scope,rule,slot)
    lock(index.orders.lock) do
        live = Set{String}()
        for example in examples
            id = association_instance(index,example)
            index_association!(index,example;identity=id)
            push!(live,id)
        end
        for id in setdiff(keys(index.entries),live)
            delete!(index.entries,id)
            for refs in values(index.ports)
                filter!(!=(id),refs)
            end
            for refs in values(index.inverse_features)
                delete!(refs,id)
            end
            # Removing a binding withdraws its postings and their range
            # readers. An earlier negative is never treated as still live.
            for atom in copy(get(index.orders.readers,id,Set{String}()))
                withdraw_order_record!(index.orders,atom,index.orders.records[atom])
            end
        end
    end
    return index
end

"""Read the same complete action/role-domain population as the domain posting."""
function effect_port_guard_sources(examples)
    isempty(examples) && return examples
    domain = association_domain_port(last(examples))
    return filter(e->association_domain_port(e)==domain,examples)
end

"""Rank the complete local guard population without letting the index
discard occurrences, unknown observations or contradictory examples."""
function rank_guard_sources!(owners,scope,rule,slot,sources)
    index=scoped_association_index!(owners,scope,rule,slot)
    lock(index.orders.lock) do
        scoped_associations!(owners,scope,rule,slot,sources)
        for (axis,domain) in keys(index.orders.domains)
            close_order_domain!(index.orders,axis,domain)
        end
        return recall_associations(index,last(sources);guard=(;scope,rule,slot,sources))
    end
end

# Keep the same binding for the joint effect/condition answer. All
# projections reuse the verified axis comparisons from the complete join.
function association_priorities(orders,ids,views,matches)
    function accepted(axis)
        by_id=matches[findfirst(v->v.axis==axis,views)]
        return Set(orders.records[k].bindings for (k,t) in by_id if
            t==string(proven) && bound_row(orders.records[k].bindings))
    end
    functional=Set(b["instance"] for b in intersect!(accepted(:mechanism),accepted(:condition)))
    projections=length(ASSOCIATION_AXES)+1:length(views)
    votes=Dict(id=>fill(2,length(projections)) for id in ids)
    for (j,i) in enumerate(projections), (k,t) in matches[i]
        binding=orders.records[k].bindings
        row=get(votes,binding["instance"],nothing)
        isnothing(row) || (row[j]=t==string(proven) && bound_row(binding) ? 0 : 1)
    end
    return functional,votes
end

function recall_associations(index,current;guard=nothing)
    lock(index.orders.lock) do
        support = support_features(current.sample.before,current.binding)
        r = observed_orders(current,support)
        ids=copy(get(index.ports,association_domain_port(current),String[]))
        contrasts=Ref{NamedTuple}()
        projections=refresh_projections!(index.orders,ids,association_instance(index,current);report=contrasts)
        spatial=contextual_endpoints(index,ids,contrasts[])
        context=order_context(index,ids,contrasts[];spatial)
        views=OrderValue[values(r)...,projections...]
        all_axes=query_orders(index.orders,[(value=v,) for v in views];retain_matches=true)
        exact=Set(row["instance"] for row in all_axes.rows)
        functional,votes=association_priorities(index.orders,ids,views,all_axes.matches)
        score(id) = count(hint->id in get(index.inverse_features,hint,()),support.hints)
        context_order(id)=isnothing(context) ? 1 : get(context.ranks,id,1)
        sort!(ids;by=id->(id ∉ exact,id ∉ functional,consensus_rank(votes[id]),context_order(id),-score(id),id))
        # A guard can contain repeated observations. Reorder the supplied
        # list, never issue only one occurrence per posting.
        consumer=if !isnothing(guard)
            ranks=Dict(id=>i for (i,id) in pairs(ids))
            input=[association_instance(index,e) for e in guard.sources]
            order=sortperm(input;by=id->get(ranks,id,length(ranks)+1))
            (;guard.scope,guard.rule,guard.slot,input,order)
        end
        record_operation!("orders","recall",length(index.orders.records)+length(ids)) do
            checkpoint = order_checkpoint(index.orders)
            postings=NamedTuple[]
            for request in views, atom in request.known
                digest=index.orders.digest(atom)
                posting_ids=get(index.orders.postings,(request.axis,request.domain,digest),Set{String}())
                isempty(posting_ids) && continue
                push!(postings,(;axis=String(request.axis),request.domain,atom,digest,
                    records=sort!(collect(posting_ids))))
            end
            # Freeze the subordinate shape tie-break inputs, independently of
            # the issued ordering, for a same-request deletion comparison.
            population=sort(ids)
            shape_hints=[(;hint,positions=findall(in(get(index.inverse_features,hint,())),population))
                for hint in support.hints]
            (;order_schema=8,shape_hints,guard_use=consumer,role_semantics="present-or-unbound",contrasts=contrasts[],spatial,context,
                projection_votes=[votes[id] for id in ids],
                input=checkpoint,postings,requests=[order_material(v) for v in views],known=all_axes.rows,
                unknown=all_axes.unknown,missing=all_axes.missing,shared_conflict=all_axes.conflict,
                reads=sort!(all_axes.reads),
                ranked=ids,eligible=Dict(id=>index.entries[id].sample.event_id for id in ids),
                query_event=current.sample.event_id,consumer="recall_associations")
        end
        isnothing(consumer) || return guard.sources[consumer.order]
        return [index.entries[id] for id in ids]
    end
end

"""Semantic owner records linked by the same binding across order dimensions."""
mutable struct KnowledgeAccess
    orders::AssociationOrders
    definitions::Dict{String,Dict{String,Any}}
    roles::Set{String}
    producers::Dict{String,Int}
    active_owner::Any
    languages::Dict{Tuple{String,Symbol},NamedTuple}
    role_count::Int
    output_events::Dict{String,Vector{NamedTuple}}
    joint_output_events::Dict{String,Vector{NamedTuple}}
end
KnowledgeAccess()=KnowledgeAccess(AssociationOrders(),Dict(),Set(),Dict(),nothing,Dict(),-1,Dict(),Dict())

function typed_output_interface(effect)
    rel=effect.output_relation
    isnothing(rel) && return nothing
    structure=get(rel,:structure,nothing)
    isnothing(structure) && return nothing
    definition=get(structure,:definition,nothing)
    return isnothing(definition) ? nothing : get(definition,"stable_id",nothing)
end

function write_access!(access,kind,id,facets,reads)
    for (axis,members) in pairs(facets)
        universe="knowledge/"*kind*"/"*String(axis)
        value=members isa NamedTuple ? order_value(axis,universe,members.known;possible=members.possible) :
            order_value(axis,universe,members)
        revise_order!(access.orders,semantic_hash([kind,id,String(axis)]),value,Dict("binding"=>id);reads)
    end
end

function access_bindings(access,kind,facets;limit=typemax(Int),cursor=nothing)
    requests=[(value=order_value(axis,"knowledge/"*kind*"/"*String(axis),members),) for (axis,members) in pairs(facets)]
    result=query_orders(access.orders,requests;max_work=limit,cursor)
    return result
end

function access_ids(access,kind,facets)
    r=access_bindings(access,kind,facets)
    return sort!(unique([row["binding"] for row in [r.rows;r.unknown]]))
end

function index_definition_access!(access,entries)
    for e in entries
        id=e["stable_id"]
        haskey(access.definitions,id) && continue
        d=e["definition"]
        access.definitions[id]=e
        write_access!(access,"definition",id,(mechanism=[("result",d["result_sort"])],
            object=[(i-1,t) for (i,t) in enumerate(d["parameter_sorts"])],
            attribute=[("parameter",i) for i in d["parameter_reads"]],set=d["dependencies"]),[id;d["dependencies"]])
    end
end

function index_partition_access!(access,roles)
    for (id,definition) in roles
        startswith(id,"partition-role/") || continue
        push!(access.roles,id)
        for role in role_occurrences(definition)
            occurrence=semantic_hash([id,role.witness])
            facets=(object=[("parent",semantic_hash(role.template))],set=role.members,
                condition=[role.witness.event],time=[role.witness.before_ref,role.witness.event])
            for (axis,values) in pairs(facets)
                value=order_value(axis,"knowledge/role/"*String(axis),values)
                revise_order!(access.orders,semantic_hash(["role",occurrence,String(axis)]),value,
                    Dict("binding"=>id,"occurrence"=>occurrence);reads=role.reads)
            end
        end
    end
end

function producer_access!(knowledge)
    access=knowledge.access
    active=knowledge.active
    same=access.active_owner===active
    same && length(active)==length(access.producers) && return access
    if !same
        positions=Set(m.rule.id for m in active)
        for id in setdiff(keys(access.producers),positions)
            for axis in (:mechanism,:object,:set)
                key=semantic_hash(["producer",id,String(axis)])
                haskey(access.orders.records,key) && withdraw_order_record!(access.orders,key,access.orders.records[key])
            end
            delete!(access.producers,id)
        end
        access.active_owner=active
    end
    for i in (same ? length(access.producers)+1 : 1):length(active)
        rule=active[i].rule
        indexed=haskey(access.producers,rule.id)
        access.producers[rule.id]=i
        indexed && continue
        mechanisms=Any[("action",rule.action_id)]
        append!(mechanisms,[("effect",string(e.family)) for e in rule.effects])
        append!(mechanisms,[("interface",head) for head in typed_output_interface.(rule.effects) if !isnothing(head)])
        facets=(mechanism=mechanisms,object=[(i-1,string(e.family),semantic_hash(e.template)) for (i,e) in enumerate(rule.effects)],
            set=rule.references)
        write_access!(access,"producer",rule.id,facets,[rule.training_event;rule.references])
    end
    return access
end
