"""Physical choices share the run transaction. The source and all epistemic
qualifications remain owned by their ordinary producers, including after restart."""
mutable struct CompressionDecisions
    store::RunStore
    choices::Dict{Tuple{Symbol,String,String},Any}
    owners::Dict{Tuple{Symbol,String,String},ReentrantLock}
    views::Dict{String,NamedTuple}
    monitoring::Dict{Symbol,NamedTuple}
    lock::ReentrantLock
end

const COMPRESSION_RUN = Base.ScopedValues.ScopedValue{Union{Nothing,CompressionDecisions}}(nothing)
const MEASURE_COMPRESSION = Base.ScopedValues.ScopedValue(true)

function with_compression_run(f,store)
    (!MEASURE_COMPRESSION[] || !isnothing(COMPRESSION_RUN[])) && return f(store)
    ledger = CompressionDecisions(store,Dict(),Dict(),Dict(),Dict(),ReentrantLock())
    return Base.ScopedValues.with(COMPRESSION_RUN=>ledger) do
        try
            f(store)
        finally
            lock(ledger.lock) do
                if !isempty(ledger.choices)
                    # Recovery never trusts an earlier process's performance
                    # choice or handle. Persist the measured attempts by content.
                    directory = store_path(store,"learning","compression")
                    publication = @timed begin
                        rows = sort!(collect(values(ledger.choices));by=row->(row.kind,row.consumer,row.scope,row.dependency))
                        monitoring = Dict(String(k)=>v for (k,v) in ledger.monitoring)
                        record = (;schema_version=1,decisions=rows,monitoring)
                        id = semantic_hash(record)
                        path = joinpath(directory,id * ".json")
                        isfile(path) || atomic_json(path,record)
                        (;id,stored_bytes=filesize(path))
                    end
                    atomic_json(store_path(store,"learning","compression-publication",publication.value.id*".json"),
                        (;publication.value...,elapsed_ns=compression_ns(publication),allocated=publication.bytes))
                end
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
                            default_alternative=true,setup_ns=0,setup_allocated=0,lookup_ns=0,lookup_allocated=0,validation_context=nothing)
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
    owner = lock(ledger.lock) do
        get!(ReentrantLock,ledger.owners,key)
    end
    attempt = @timed lock(owner) do
        measured_compression!(ledger,key,reads,direct,alternative,certificate,consumer,objective,
            size_cost,current,setup_ns,setup_allocated,lookup_ns,lookup_allocated,validation_context)
    end
    elapsed = Int(time_ns()-started)
    lock(ledger.lock) do
        m = get(ledger.monitoring,kind,(;requests=0,inclusive_ns=0,inclusive_allocated=0))
        ledger.monitoring[kind] = (;requests=m.requests+1,inclusive_ns=m.inclusive_ns+elapsed,
            inclusive_allocated=m.inclusive_allocated+attempt.bytes)
    end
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
                              size_cost,current,setup_ns,setup_allocated,lookup_ns,lookup_allocated,validation_context)
    kind,scope_id,dependency = key
    prior = lock(ledger.lock) do
        get(ledger.choices,key,nothing)
    end
    if !isnothing(prior)
        prior.reads == reads && prior.consumer == consumer && prior.objective == String(objective) ||
            error("Compression scope identity collision")
    end
    live = current()
    # No precomputed value crosses a call, worker generation or source owner.
    # An unfinished certificate can become decidable even with unchanged reads.
    resample = !isnothing(prior) && objective==:elapsed_ns && prior.status!="refuted" && ispow2(prior.uses+1)
    if !isnothing(prior) && live && !resample && prior.status in ("materialized","retained_source","refuted")
        chosen = prior.status == "materialized"
        measured = @timed (chosen ? alternative() : direct())
        lock(ledger.lock) do
            row = ledger.choices[key]
            total=charge_costs(row;reuse_ns=compression_ns(measured),reuse_allocated=measured.bytes,
                lookup_ns,lookup_allocated)
            ledger.choices[key] = merge(row,(;uses=row.uses+1,total,
                reuse_ns=row.reuse_ns+compression_ns(measured)+lookup_ns,
                reuse_allocated=row.reuse_allocated+measured.bytes+lookup_allocated))
        end
        return (;value=measured.value,alternate=chosen)
    end
    base = @timed direct()
    history = isnothing(prior) ? String[] : [prior.history;prior.status]
    uses = isnothing(prior) ? 1 : prior.uses+1
    reuse_ns = isnothing(prior) ? 0 : prior.reuse_ns
    reuse_allocated = isnothing(prior) ? 0 : prior.reuse_allocated
    if !live || !current()
        total=charge_costs(prior;direct_ns=compression_ns(base),direct_allocated=base.bytes,setup_ns,setup_allocated,lookup_ns,lookup_allocated)
        row = (;kind=String(kind),consumer,scope=scope_id,dependency,reads,objective=String(objective),
            history,total,operands=nothing,baseline=nothing,alternative=nothing,status="pending",baseline_ns=compression_ns(base),
            alternative_ns=nothing,verification_ns=0,setup_ns,lookup_ns,baseline_allocated=base.bytes,
            alternative_allocated=nothing,verification_allocated=0,uses,reuse_ns,reuse_allocated,
            paired_trials=isnothing(prior) ? 0 : prior.paired_trials)
        lock(() -> (ledger.choices[key]=row),ledger.lock)
        return (;value=base.value,alternate=false)
    end
    opt = @timed alternative()
    check = @timed (live && current() ? certificate(base.value,opt.value) : nothing)
    check.value isa Union{Nothing,Bool} || throw(ArgumentError("Invalid compression certificate result"))
    measured_cost = @timed (isnothing(size_cost) ? nothing : size_cost(base.value,opt.value))
    bs = round(Int,1e9*base.time)
    os = round(Int,1e9*opt.time) + setup_ns + lookup_ns
    verification = round(Int,1e9*(check.time+measured_cost.time))
    base_cost,opt_cost = if objective == :elapsed_ns
        bs,os+verification
    elseif objective in (:stored_bytes,:work)
        costs = measured_cost.value
        costs isa Tuple && length(costs)==2 && all(n->n isa Integer && n>=0,costs) ||
            throw(ArgumentError("Missing measured physical costs"))
        costs
    else
        throw(ArgumentError("Unsupported physical cost unit"))
    end
    decision = isnothing(check.value) || !current() ? "pending" : !check.value ? "refuted" :
        opt_cost < base_cost ? "materialized" : "retained_source"
    chosen = decision == "materialized"
    record=@timed begin
        reversible = kind==:raw && consumer=="cognitive-owner-reader" && check.value===true
        alternative = compression_operand(ledger.store,kind,opt.value;shared=reversible)
        direct = if reversible
            (;sha256=content_hash(base.value),bytes=length(base.value),storage="zlib-decoded",created_bytes=0)
        else
            compression_operand(ledger.store,kind,base.value)
        end
        context = isnothing(validation_context) ? nothing : compression_operand(ledger.store,:context,validation_context())
        (;direct,alternative,context)
    end
    total=charge_costs(prior;direct_ns=bs,direct_allocated=base.bytes,alternative_ns=compression_ns(opt),
        alternative_allocated=opt.bytes,verification_ns=verification,verification_allocated=check.bytes+measured_cost.bytes,
        setup_ns,setup_allocated,lookup_ns,lookup_allocated,record_ns=compression_ns(record),record_allocated=record.bytes,
        record_storage_bytes=sum(x.created_bytes for x in record.value if !isnothing(x)))
    row = (;kind=String(kind),consumer,scope=scope_id,dependency,reads,objective=String(objective),history,
        total,operands=record.value,baseline=base_cost,alternative=opt_cost,status=decision,baseline_ns=bs,alternative_ns=os,
        verification_ns=verification,setup_ns,lookup_ns,baseline_allocated=base.bytes,
        alternative_allocated=opt.bytes+setup_allocated+lookup_allocated,
        verification_allocated=check.bytes+measured_cost.bytes,uses,reuse_ns,reuse_allocated,
        paired_trials=isnothing(prior) ? 1 : prior.paired_trials+1)
    lock(ledger.lock) do
        ledger.choices[key] = row
    end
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
