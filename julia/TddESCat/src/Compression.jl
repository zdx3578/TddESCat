mutable struct ExactJoinMeasurements
    generation::String
    ordinal::Int
    census::Dict{String,Int}
    warmed::Set{Tuple{String,String}}
    totals::Dict{Tuple,NamedTuple}
    resumable::Dict{Tuple,NamedTuple}
    delivery_samples::Dict{String,NamedTuple}
    suggestions::Dict{String,NamedTuple}
    routed_suggestions::Set{Tuple{String,String}}
    by_predecessor::Dict{String,Set{String}}
    pending_predecessors::Set{String}
    subscriber_index::WeakRef
    subscriber_generation::Int
    window_reviews::Dict{Tuple{String,String},NamedTuple}
    window_feedback::Dict{String,NamedTuple}
    right_index::Union{Nothing,NamedTuple}
end

ExactJoinMeasurements() = ExactJoinMeasurements(string(getpid(),"-",time_ns()),0,Dict(),Set(),
    Dict(),Dict(),Dict(),Dict(),Set(),Dict(),Set(),WeakRef(nothing),-1,Dict(),Dict(),nothing)

const EMPTY_JOIN_ACCOUNT=(requests=0,attempts=0,deliveries=0,failures=0,pairs=0,repeated=0,verified_reuses=0,
    fragments=0,cache_hits=0,invalidations=0,wall_ns=0,allocated=0,exclusive_ns=0,bridge_ns=0,nested_ns=0,
    lock_wait_ns=0,identity_ns=0,identity_allocated=0)

# Costs must never enter the identities of a semantic result or a voted
# proposal. Commit the ordinary call sequence separately, including repeats.
mutable struct QueryCosts
    lock::ReentrantLock
    trials::Dict{Symbol,Int}
    key_plans::Dict{String,NamedTuple}
    calls::Int
    root::String
    publication_ns::Int
    publication_allocated::Int
end
QueryCosts()=QueryCosts(ReentrantLock(),Dict(),Dict(),0,"",0,0)

"""Physical choices share the run transaction. The source and all epistemic
qualifications remain owned by their ordinary producers, including after restart."""
mutable struct CompressionDecisions
    store::RunStore
    choices::Dict{Tuple{Symbol,String,String},Any}
    owners::Dict{Tuple{Symbol,String,String},ReentrantLock}
    views::Dict{String,NamedTuple}
    monitoring::Dict{Symbol,NamedTuple}
    maintenance::Dict{Tuple{Symbol,String},Int}
    preparations::Set{String}
    certified_zlib::Dict{Tuple{String,String,Int,Int},String}
    exact_joins::ExactJoinMeasurements
    query_costs::QueryCosts
    lock::ReentrantLock
end

const COMPRESSION_RUN = Base.ScopedValues.ScopedValue{Union{Nothing,CompressionDecisions}}(nothing)
const MEASURE_COMPRESSION = Base.ScopedValues.ScopedValue(true)
const COMPRESSION_TRIAL = Base.ScopedValues.ScopedValue{Union{Nothing,Symbol}}(nothing)

mutable struct QueryMeter
    start_ns::UInt64
    mark_ns::UInt64
    bytes::Base.RefValue{Int64}
    phases::Vector{NamedTuple}
end

function query_meter()
    bytes=Ref{Int64}(0)
    phases=NamedTuple[]
    Base.gc_bytes(bytes)
    start=time_ns()
    return QueryMeter(start,start,bytes,phases)
end

function ordinary_query_meter(cutoff)
    capture=OPERATION_RECEIPTS[]
    (isnothing(capture) || isnothing(cutoff) || capture.recorder.before_ref!=cutoff ||
        isnothing(COMPRESSION_RUN[]) || !isnothing(COMPRESSION_TRIAL[])) && return nothing
    return query_meter()
end

# Use consecutive monotonic boundaries. In particular, a bridge duration
# inside a worker call or a nested Galley call is a breakdown, not a charge.
function query_mark!(meter,name)
    isnothing(meter) && return
    mark=time_ns()
    before=meter.bytes[]
    Base.gc_bytes(meter.bytes)
    push!(meter.phases,(;name,ns=Int(mark-meter.mark_ns),allocated=max(0,meter.bytes[]-before)))
    meter.mark_ns=mark
end

function query_sample(meter)
    return (;start_ns=meter.start_ns,stop_ns=meter.mark_ns,wall_ns=Int(meter.mark_ns-meter.start_ns),
        allocated=sum(p->p.allocated,meter.phases;init=0),process_peak_bytes=Sys.maxrss(),meter.phases)
end

# Each execution family gets its own first call and then powers of two.
# Track a constant number of counters, not every public request identifier.
function next_query_trial!(costs,kind)
    return lock(costs.lock) do
        costs.trials[kind]=get(costs.trials,kind,0)+1
    end
end

function publish_query_cost!(meter,kind,detail;count_search=nothing)
    ledger=COMPRESSION_RUN[]
    costs=ledger.query_costs
    generation=ledger.exact_joins.generation
    query_mark!(meter,:seal)
    sample=query_sample(meter)
    lock(costs.lock) do
        publication=@timed begin
            publication_start_ns=time_ns()
            reference=Ref{Union{Nothing,String}}(nothing)
            ordinal=costs.calls+1
            record_operation!("query_cost",kind,1;required=true,reference) do
                (;version=1,generation,ordinal,publication_start_ns,sample,detail)
            end
            isnothing(reference[]) && error("Query cost lost its capture prefix")
            prior=ordinal==1 ? semantic_hash(["query-cost/v1",generation]) : costs.root
            costs.root=semantic_hash([prior,reference[]])
            costs.calls=ordinal
            # Publish a transferable encoding only after sealing its original
            # operation. Charge this maintenance to the same publication.
            isnothing(count_search) || remember_count_search!(costs,count_search,detail.operation)
        end
        costs.publication_ns+=compression_ns(publication)
        costs.publication_allocated+=publication.bytes
    end
    return nothing
end

function query_cost_snapshot(ledger)
    costs=ledger.query_costs
    return lock(costs.lock) do
        costs.calls==0 && return nothing
        (;version=1,count_key_version=3,ledger.exact_joins.generation,trials=Dict(String(k)=>n for (k,n) in costs.trials),
            costs.calls,costs.root,costs.publication_ns,
            costs.publication_allocated)
    end
end

function charge_join!(ledger,workload,backend,lane;charges...)
    lock(ledger.lock) do
        key=(workload,backend,lane)
        prior=get(ledger.exact_joins.totals,key,EMPTY_JOIN_ACCOUNT)
        ledger.exact_joins.totals[key]=plan_charge(prior;charges...)
    end
    return nothing
end

function next_join_request!(ledger,key)
    return lock(ledger.lock) do
        joins=ledger.exact_joins
        joins.ordinal+=1
        count=0
        if !isnothing(key)
            count=get(joins.census,key,0)
            joins.census[key]=count+1
        end
        (;id=string(joins.generation,"/",joins.ordinal),first=count==0)
    end
end

function exact_join_cold!(ledger,consumer,backend)
    return lock(ledger.lock) do
        key=(consumer,backend)
        seen=key in ledger.exact_joins.warmed
        push!(ledger.exact_joins.warmed,key)
        !seen
    end
end

function join_snapshot_inputs(joins)
    return (;joins.generation,joins.ordinal,distinct_exact_requests=length(joins.census),totals=copy(joins.totals),
        resumable=collect(values(joins.resumable)),suggestions=collect(values(joins.suggestions)),
        routed=collect(joins.routed_suggestions),delivered=collect(values(joins.delivery_samples)),
        window_feedback=collect(values(joins.window_feedback)))
end

function exact_join_window_counts()
    ledger=COMPRESSION_RUN[]
    isnothing(ledger) && return nothing
    return lock(ledger.lock) do
        joins=ledger.exact_joins
        lanes=Dict{String,NamedTuple}()
        for ((_,_,lane),counts) in joins.totals
            lanes[lane]=plan_charge(get(lanes,lane,EMPTY_JOIN_ACCOUNT);counts...)
        end
        (;joins.generation,requests=joins.ordinal,distinct=length(joins.census),by_lane=lanes,
            unfinished=count(r->r.status=="open",values(joins.resumable)),elapsed_ns=time_ns())
    end
end

function join_measurement_snapshot(joins)
    isempty(joins.totals) && return nothing
    rows=[(;workload,backend,lane,counts) for ((workload,backend,lane),counts) in joins.totals]
    sort!(rows;by=r->canonical_bytes((r.workload,r.backend,r.lane)))
    open=[r for r in joins.resumable if r.status=="open"]
    sort!(open;by=r->r.id)
    suggestions=sort!(joins.suggestions;by=r->r.id)
    routed=sort!(joins.routed)
    delivered=sort!(joins.delivered;by=r->r.request)
    return (;joins.generation,host=Sys.MACHINE,cpu=Sys.CPU_NAME,julia=string(VERSION),galley=join_backend_version(),
        requests=joins.ordinal,joins.distinct_exact_requests,rows,open,delivered,suggestions,routed,
        window_feedback=sort!(joins.window_feedback;by=r->r.id))
end

function take_exact_join_window_review!(ledger,key,prior,request)
    isnothing(request) && return nothing
    return lock(ledger.lock) do
        joins=ledger.exact_joins
        review=pop!(joins.window_reviews,(key[2],key[3]),nothing)
        isnothing(review) && return nothing
        scope=(;review...,joins.generation,request,observed_use=prior.uses+1)
        verified=prior.status=="materialized" && prior.paired_trials==review.paired_trials &&
            prior.operands.context.sha256==review.certificate && scope.observed_use==review.next_paired_use
        if !verified
            joins.window_feedback[review.id]=merge(scope,(;status="superseded"))
            return nothing
        end
        return scope
    end
end

function sample_join_delivery!(request,backend,cutoff,pairs,consumer;window_review=nothing)
    ledger=COMPRESSION_RUN[]
    (!isnothing(ledger) && !isnothing(request)) || return
    record=(;request,backend,cutoff,pairs,consumer)
    isnothing(window_review) || (record=merge(record,(;window_review)))
    lock(ledger.lock) do
        get!(ledger.exact_joins.delivery_samples,request,record)==record || error("A join sample changed its physical delivery")
    end
end

mutable struct PhysicalStage
    nested::Int
    bridge::Int
end
const PHYSICAL_STAGE=Base.ScopedValues.ScopedValue{Union{Nothing,PhysicalStage}}(nothing)

function measure_physical(f)
    counter=PhysicalStage(0,0)
    sample=@timed Base.ScopedValues.with(f,PHYSICAL_STAGE=>counter)
    inclusive=compression_ns(sample)
    nested=min(counter.nested,inclusive)
    bridge=min(counter.bridge,inclusive-nested)
    return (;sample.value,sample.bytes,sample.time,exclusive=inclusive-nested-bridge,bridge,nested)
end

const EMPTY_PLAN_ACCOUNT=(direct_calls=0,alternative_calls=0,direct_served=0,alternative_served=0,
    direct_exclusive=0,alternative_exclusive=0,direct_bridge=0,alternative_bridge=0,direct_nested=0,alternative_nested=0,
    prepared=0,maintenance=0,lookups=0,proof=0,direct_storage=0,alternative_storage=0,common_storage=0,lock_wait=0,requests=0)

plan_charge(account;charges...)=(;(k=>v+get(charges,k,0) for (k,v) in pairs(account))...)

function plan_cost(account)
    # Exclusive execution, native bridge and nested execution partition each observed call.
    # Divide a one-time cost only by uses actually delivered, never a forecast reuse count.
    direct=cld(account.direct_exclusive+account.direct_bridge+account.direct_nested,max(1,account.direct_calls))+
        cld(account.direct_storage,max(1,account.direct_served))
    alternative=cld(account.alternative_exclusive+account.alternative_bridge+account.alternative_nested,
        max(1,account.alternative_calls))+
        cld(account.prepared+account.maintenance+account.proof+account.alternative_storage,max(1,account.alternative_served))+
        cld(account.lookups,max(1,account.requests))
    common=cld(account.common_storage+account.lock_wait,max(1,account.requests))
    return (;direct,alternative,common)
end

function with_compression_run(f,store)
    (!MEASURE_COMPRESSION[] || !isnothing(COMPRESSION_RUN[])) && return f(store)
    ledger = CompressionDecisions(store,Dict(),Dict(),Dict(),Dict(),Dict(),Set(),Dict(),ExactJoinMeasurements(),QueryCosts(),ReentrantLock())
    return Base.ScopedValues.with(COMPRESSION_RUN=>ledger) do
        try
            f(store)
        finally
            snapshot=lock(ledger.lock) do
                (;decisions=collect(values(ledger.choices)),monitoring=Dict(String(k)=>v for (k,v) in ledger.monitoring),
                    join_inputs=join_snapshot_inputs(ledger.exact_joins))
            end
            exact_joins=join_measurement_snapshot(snapshot.join_inputs)
            query_costs=query_cost_snapshot(ledger)
            if !isempty(snapshot.decisions) || !isnothing(exact_joins) || !isnothing(query_costs)
                directory=store_path(store,"learning","compression")
                publication=@timed begin
                    sort!(snapshot.decisions;by=row->(row.kind,row.consumer,row.scope,row.dependency))
                    record=(;schema_version=1,snapshot.decisions,snapshot.monitoring)
                    isnothing(exact_joins) || (record=merge(record,(;exact_joins)))
                    isnothing(query_costs) || (record=merge(record,(;query_costs)))
                    id=semantic_hash(record)
                    path=joinpath(directory,id*".json")
                    isfile(path) || atomic_json(path,record)
                    (;id,stored_bytes=filesize(path))
                end
                atomic_json(store_path(store,"learning","compression-publication",publication.value.id*".json"),
                    (;publication.value...,elapsed_ns=compression_ns(publication),allocated=publication.bytes))
            end
        end
    end
end

compression_ns(t) = round(Int,1e9*t.time)

function compression_view(f,ledger,material)
    key = content_hash(material)
    owner = lock(ledger.lock) do
        get!(ReentrantLock,ledger.owners,(:state,"view",key))
    end
    return lock(owner) do
        saved = lock(() -> get(ledger.views,key,nothing),ledger.lock)
        if !isnothing(saved)
            saved.material==material || error("State projection content collision")
            return (;value=saved.value,ns=0,bytes=0)
        end
        built = @timed f()
        lock(ledger.lock) do
            ledger.views[key] = (;material,value=built.value)
        end
        return (;value=built.value,ns=compression_ns(built),bytes=built.bytes)
    end
end

"""Compare two physical implementations on the same frozen logical request.
`certificate` returns true, false, or nothing for an unfinished check. A
negative cost decision changes the representation only. Each family uses one
declared objective and preserves all other measured units separately."""
function compression_choice(kind::Symbol,scope,dependencies,direct,alternative,certificate;
                            consumer,objective=:elapsed_ns,size_cost=nothing,current=()->true,
                            default_alternative=true,setup_ns=0,setup_allocated=0,setup_token=nothing,lookup_ns=0,
                            lookup_allocated=0,validation_context=nothing,shared_output_material=false,
                            certified_operands=nothing,join_request=nothing)
    ledger = COMPRESSION_RUN[]
    if isnothing(ledger)
        return (;value=default_alternative ? alternative() : direct(),alternate=default_alternative)
    end
    started = time_ns()
    kind in (:raw,:relation,:algebra,:semantic,:program,:state,:search) ||
        throw(ArgumentError("Unknown compression category"))
    scope_id = String(scope)
    reads = sort!(unique!(collect(String,dependencies)))
    dependency = semantic_hash(reads)
    key = (kind,scope_id,dependency)
    waiting=time_ns()
    owner,first_wait=lock(ledger.lock) do
        (get!(ReentrantLock,ledger.owners,key),Int(time_ns()-waiting))
    end
    waiting=time_ns()
    attempt = @timed lock(owner) do
        wait_ns=first_wait+Int(time_ns()-waiting)
        maintenance=lock(ledger.lock) do
            pop!(ledger.maintenance,(kind,scope_id),0)
        end
        measured_compression!(ledger,key,reads,direct,alternative,certificate,consumer,objective,
            size_cost,current,setup_ns,setup_allocated,lookup_ns,lookup_allocated,validation_context,wait_ns,maintenance,setup_token,
            shared_output_material,certified_operands,join_request)
    end
    elapsed = Int(time_ns()-started)
    lock(ledger.lock) do
        m = get(ledger.monitoring,kind,(;requests=0,inclusive_ns=0,inclusive_allocated=0))
        ledger.monitoring[kind] = (;requests=m.requests+1,inclusive_ns=m.inclusive_ns+elapsed,
            inclusive_allocated=m.inclusive_allocated+attempt.bytes)
    end
    parent=PHYSICAL_STAGE[]
    isnothing(parent) || (parent.nested+=Int(time_ns()-started))
    return attempt.value
end

function compression_wire(value)
    if isnothing(value) || value isa Union{Bool,Integer,AbstractString}
        return value
    elseif value isa Union{Symbol,Enum}
        return string(value)
    elseif value isa NamedTuple
        return Dict(string(k)=>compression_wire(v) for (k,v) in pairs(value))
    elseif value isa AbstractDict
        return sort!([(key=compression_wire(k),value=compression_wire(v)) for (k,v) in value];by=x->canonical_bytes(x.key))
    elseif value isa AbstractSet
        return sort!(compression_wire.(collect(value));by=canonical_bytes)
    elseif value isa Union{Tuple,AbstractArray}
        return [compression_wire(x) for x in value]
    elseif value isa Rational
        return [string(numerator(value)),string(denominator(value))]
    elseif value isa AbstractFloat
        return string(value)
    end
    return Dict(string(k)=>compression_wire(getfield(value,k)) for k in fieldnames(typeof(value)))
end

function compression_operand(store,kind,value;shared=false)
    result=if kind==:raw
        value
    elseif kind==:relation
        canonical_bytes(compression_wire((;value.columns,value.rows,value.enumerated,value.domain_complete,
            value.witnesses_complete,value.completion_ref)))
    elseif kind==:algebra
        p=value.proof
        canonical_bytes(compression_wire((;p.execution_status,p.result_kind,p.value,p.semantic_status,p.completeness)))
    elseif kind==:state && !isnothing(value)
        canonical_bytes(compression_wire((;value.status,value.policy)))
    else
        canonical_bytes(compression_wire(value))
    end
    data=result isa AbstractString ? codeunits(result) : result
    key=content_hash(data)
    raw_path=store_path(store,"blobs",key)
    if isfile(raw_path)
        read(raw_path)==data || error("Source compression operand no longer matches its content")
        return (;sha256=key,bytes=length(data),storage="blobs",created_bytes=0)
    end
    if shared
        atomic_write(raw_path,data)
        return (;sha256=key,bytes=length(data),storage="blobs",created_bytes=length(data))
    end
    path=store_path(store,"learning","compression-operands",key)
    created_bytes=if isfile(path)
        read(path)==data || error("Compression witness content changed")
        0
    else
        atomic_write(path,data)
        length(data)
    end
    return (;sha256=key,bytes=length(data),storage="compression-operands",created_bytes)

end

const EMPTY_COMPRESSION_COSTS = (direct_ns=0,alternative_ns=0,verification_ns=0,setup_ns=0,lookup_ns=0,
    reuse_ns=0,direct_allocated=0,alternative_allocated=0,verification_allocated=0,
    setup_allocated=0,lookup_allocated=0,reuse_allocated=0,record_ns=0,record_allocated=0,record_storage_bytes=0)
function charge_costs(prior;charges...)
    totals=isnothing(prior) ? EMPTY_COMPRESSION_COSTS : prior.total
    return (;(k=>v+get(charges,k,0) for (k,v) in pairs(totals))...)
end

function measured_compression!(ledger,key,reads,direct,alternative,certificate,consumer,objective,
                              size_cost,current,setup_ns,setup_allocated,lookup_ns,lookup_allocated,validation_context,
                              wait_ns,maintenance,setup_token,shared_output_material,certified_operands,join_request)
    kind,scope_id,dependency = key
    prior = lock(ledger.lock) do
        get(ledger.choices,key,nothing)
    end
    if !isnothing(prior)
        prior.reads == reads && prior.consumer == consumer && prior.objective == String(objective) ||
            error("Compression scope identity collision")
    end
    prior_account=isnothing(prior) ? EMPTY_PLAN_ACCOUNT : get(prior,:account,EMPTY_PLAN_ACCOUNT)
    # A cached table/body hands the same creation cost to each reader of this immutable key.
    prepare=if isnothing(setup_token) || setup_ns==0
        setup_ns
    else
        lock(ledger.lock) do
            setup_token in ledger.preparations && return 0
            push!(ledger.preparations,setup_token)
            setup_ns
        end
    end
    account=plan_charge(prior_account;prepared=prepare,maintenance,lookups=lookup_ns,lock_wait=wait_ns,requests=1)
    live = current()
    # No precomputed value crosses a call, worker generation or source owner.
    # An unfinished certificate can become decidable even with unchanged reads.
    resample = !isnothing(prior) && objective==:elapsed_ns && prior.status!="refuted" && ispow2(prior.uses+1)
    review=resample && live && consumer=="exact-relation-join" ?
        take_exact_join_window_review!(ledger,key,prior,join_request) : nothing
    if !isnothing(prior) && live && (!resample || !isnothing(review)) && prior.status in ("materialized","retained_source","refuted")
        basis=account
        estimate=plan_cost(basis)
        elapsed=objective==:elapsed_ns
        bc,ac=elapsed ? (estimate.direct,estimate.alternative) : (prior.baseline,prior.alternative)
        chosen=prior.status!="refuted" && ac<bc
        measured=try
            measure_physical(chosen ? alternative : direct)
        catch
            if !isnothing(review)
                lock(() -> (ledger.exact_joins.window_feedback[review.id]=merge(review,(;status="execution_failed"))),ledger.lock)
            end
            rethrow()
        end
        status=prior.status=="refuted" ? "refuted" : chosen ? "materialized" : "retained_source"
        account=chosen ? plan_charge(account;alternative_served=1,alternative_calls=1,
            alternative_exclusive=measured.exclusive,alternative_bridge=measured.bridge,alternative_nested=measured.nested) :
            plan_charge(account;direct_served=1,direct_calls=1,direct_exclusive=measured.exclusive,
                direct_bridge=measured.bridge,direct_nested=measured.nested)
        lock(ledger.lock) do
            row = ledger.choices[key]
            total=charge_costs(row;reuse_ns=compression_ns(measured),reuse_allocated=measured.bytes,
                lookup_ns,lookup_allocated)
            ledger.choices[key] = merge(row,(;uses=row.uses+1,total,account,basis,estimate,setup_token,baseline=bc,alternative=ac,status,
                estimation_error_ns=elapsed ? compression_ns(measured)-(chosen ? ac : bc) : nothing,
                reuse_ns=row.reuse_ns+compression_ns(measured)+lookup_ns,
                reuse_allocated=row.reuse_allocated+measured.bytes+lookup_allocated))
            if !isnothing(review)
                ledger.exact_joins.window_feedback[review.id]=merge(review,(;status="one_certified_route",
                    route=measured.value.backend,alternate=chosen,execution_ns=compression_ns(measured)))
            end
        end
        answer=(;value=measured.value,alternate=chosen)
        return isnothing(review) ? answer : merge(answer,(window_review=review.id,))
    end
    base=live ? Base.ScopedValues.with(() -> measure_physical(direct),COMPRESSION_TRIAL=>:direct) : measure_physical(direct)
    account=plan_charge(account;direct_calls=1,direct_exclusive=base.exclusive,direct_bridge=base.bridge,direct_nested=base.nested)
    history = isnothing(prior) ? String[] : [prior.history;prior.status]
    uses = isnothing(prior) ? 1 : prior.uses+1
    reuse_ns = isnothing(prior) ? 0 : prior.reuse_ns
    reuse_allocated = isnothing(prior) ? 0 : prior.reuse_allocated
    if !live || !current()
        total=charge_costs(prior;direct_ns=compression_ns(base),direct_allocated=base.bytes,setup_ns=prepare,setup_allocated=iszero(prepare) ? 0 : setup_allocated,lookup_ns,lookup_allocated)
        row = (;kind=String(kind),consumer,scope=scope_id,dependency,reads,objective=String(objective),
            history,total,setup_token,account=plan_charge(account;direct_served=1),operands=nothing,baseline=nothing,alternative=nothing,status="pending",baseline_ns=compression_ns(base),
            alternative_ns=nothing,verification_ns=0,setup_ns,lookup_ns,baseline_allocated=base.bytes,
            alternative_allocated=nothing,verification_allocated=0,uses,reuse_ns,reuse_allocated,
            paired_trials=isnothing(prior) ? 0 : prior.paired_trials)
        lock(() -> (ledger.choices[key]=row),ledger.lock)
        return (;value=base.value,alternate=false)
    end
    opt=Base.ScopedValues.with(() -> measure_physical(alternative),COMPRESSION_TRIAL=>:alternative)
    check = @timed (live && current() ? certificate(base.value,opt.value) : nothing)
    check.value isa Union{Nothing,Bool} || throw(ArgumentError("Invalid compression certificate result"))
    measured_cost = @timed (isnothing(size_cost) ? nothing : size_cost(base.value,opt.value))
    bs = round(Int,1e9*base.time)
    os = round(Int,1e9*opt.time) + setup_ns + lookup_ns
    verification = round(Int,1e9*(check.time+measured_cost.time))
    account=plan_charge(account;alternative_calls=1,alternative_exclusive=opt.exclusive,
        alternative_bridge=opt.bridge,alternative_nested=opt.nested,proof=verification)
    record=@timed begin
        reversible = kind==:raw && consumer=="cognitive-owner-reader" && check.value===true
        alternative_write=@timed compression_operand(ledger.store,kind,opt.value;shared=reversible)
        source_write=@timed if reversible
            (;sha256=content_hash(base.value),bytes=length(base.value),storage="zlib-decoded",created_bytes=0)
        elseif shared_output_material && check.value===true
            # This caller's certificate establishes identical canonical material for the two arms.
            # Reuse the reference without sorting, encoding and hashing the same rows again.
            merge(alternative_write.value,(;created_bytes=0))
        else
            compression_operand(ledger.store,kind,base.value)
        end
        context_write=@timed isnothing(validation_context) ? nothing : compression_operand(ledger.store,:context,validation_context())
        (;operands=(direct=source_write.value,alternative=alternative_write.value,context=context_write.value),
            direct_ns=compression_ns(source_write),alternative_ns=compression_ns(alternative_write))
    end
    same_material=shared_output_material && check.value===true &&
        record.value.operands.direct.sha256==record.value.operands.alternative.sha256
    # When both routes certify identical serialized rows, the single stored
    # object serves the paired proof. Whichever arm writes it first is immaterial.
    direct_storage=same_material ? 0 : record.value.direct_ns
    alternative_storage=same_material ? 0 : record.value.alternative_ns
    shared_ns=max(0,compression_ns(record)-direct_storage-alternative_storage)
    account=plan_charge(account;direct_storage,alternative_storage,
        common_storage=shared_ns)
    basis=account
    estimate=plan_cost(basis)
    base_cost,opt_cost = if objective == :elapsed_ns
        estimate.direct,estimate.alternative
    elseif objective in (:stored_bytes,:work)
        costs=measured_cost.value
        costs isa Tuple && length(costs)==2 && all(n->n isa Integer && n>=0,costs) ||
            throw(ArgumentError("Missing measured physical costs"))
        costs
    else
        throw(ArgumentError("Unsupported physical cost unit"))
    end
    decision=isnothing(check.value) || !current() ? "pending" : !check.value ? "refuted" :
        opt_cost<base_cost ? "materialized" : "retained_source"
    chosen=decision=="materialized"
    account=chosen ? plan_charge(account;alternative_served=1) : plan_charge(account;direct_served=1)
    total=charge_costs(prior;direct_ns=bs,direct_allocated=base.bytes,alternative_ns=compression_ns(opt),
        alternative_allocated=opt.bytes,verification_ns=verification,verification_allocated=check.bytes+measured_cost.bytes,
        setup_ns=prepare,setup_allocated=iszero(prepare) ? 0 : setup_allocated,lookup_ns,lookup_allocated,record_ns=compression_ns(record),record_allocated=record.bytes,
        record_storage_bytes=sum(x.created_bytes for x in record.value.operands if !isnothing(x)))
    row = (;kind=String(kind),consumer,scope=scope_id,dependency,reads,objective=String(objective),history,
        total,account,basis,estimate,setup_token,estimation_error_ns=nothing,operands=record.value.operands,baseline=base_cost,alternative=opt_cost,status=decision,baseline_ns=bs,alternative_ns=os,
        verification_ns=verification,setup_ns,lookup_ns,baseline_allocated=base.bytes,
        alternative_allocated=opt.bytes+setup_allocated+lookup_allocated,
        verification_allocated=check.bytes+measured_cost.bytes,uses,reuse_ns,reuse_allocated,
        paired_trials=isnothing(prior) ? 1 : prior.paired_trials+1)
    shared_output_material && (row=merge(row,(;shared_output_material=same_material)))
    lock(ledger.lock) do
        ledger.choices[key] = row
    end
    check.value===true && !isnothing(certified_operands) && (certified_operands[]=record.value.operands)
    return (;value=chosen ? opt.value : base.value,alternate=chosen)
end

function read_compression_decisions(store)
    directory = store_path(store,"learning","compression")
    isdir(directory) || return Dict{String,Any}[]
    rows = Dict{String,Any}[]
    for path in sort(readdir(directory;join=true))
        endswith(path,".json") || continue
        raw = read(path,String)
        data = parse_json(raw)
        data["schema_version"]==1 || error("Unsupported compression record")
        # The outer JSON includes only a version and the exact serialized
        # decisions; dictionary iteration order after parsing is immaterial.
        records = data["decisions"]
        semantic_hash(data)*".json"==basename(path) || error("Compression record identity differs")
        append!(rows,records)
    end
    return rows
end
