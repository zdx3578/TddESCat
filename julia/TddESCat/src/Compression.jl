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
                            default_alternative=true,setup_ns=0,setup_allocated=0,lookup_ns=0,lookup_allocated=0)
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
            size_cost,current,setup_ns,setup_allocated,lookup_ns,lookup_allocated)
    end
    elapsed = Int(time_ns()-started)
    lock(ledger.lock) do
        m = get(ledger.monitoring,kind,(;requests=0,inclusive_ns=0,inclusive_allocated=0))
        ledger.monitoring[kind] = (;requests=m.requests+1,inclusive_ns=m.inclusive_ns+elapsed,
            inclusive_allocated=m.inclusive_allocated+attempt.bytes)
    end
    return attempt.value
end

function measured_compression!(ledger,key,reads,direct,alternative,certificate,consumer,objective,
                              size_cost,current,setup_ns,setup_allocated,lookup_ns,lookup_allocated)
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
            ledger.choices[key] = merge(row,(;uses=row.uses+1,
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
        row = (;kind=String(kind),consumer,scope=scope_id,dependency,reads,objective=String(objective),
            history,baseline=nothing,alternative=nothing,status="pending",baseline_ns=compression_ns(base),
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
    row = (;kind=String(kind),consumer,scope=scope_id,dependency,reads,objective=String(objective),history,
        baseline=base_cost,alternative=opt_cost,status=decision,baseline_ns=bs,alternative_ns=os,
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
