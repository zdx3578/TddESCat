"""Physical choices share the run transaction. The source and all epistemic
qualifications remain owned by their ordinary producers, including after restart."""
mutable struct CompressionDecisions
    store::RunStore
    choices::Dict{Tuple{Symbol,String,String},Any}
    lock::ReentrantLock
end

const COMPRESSION_RUN = Base.ScopedValues.ScopedValue{Union{Nothing,CompressionDecisions}}(nothing)

function with_compression_run(f,store)
    !isnothing(COMPRESSION_RUN[]) && return f(store)
    ledger = CompressionDecisions(store,Dict(),ReentrantLock())
    return Base.ScopedValues.with(COMPRESSION_RUN=>ledger) do
        try
            f(store)
        finally
            lock(ledger.lock) do
                if !isempty(ledger.choices)
                    # Recovery never trusts an earlier process's performance
                    # choice or handle. Persist the measured attempts by content.
                    directory = store_path(store,"learning","compression")
                    rows = sort!(collect(values(ledger.choices));by=row->(row.kind,row.consumer,row.scope,row.dependency))
                    id = content_hash(codeunits(JSON.json(rows)))
                    path = joinpath(directory,id * ".json")
                    isfile(path) || atomic_json(path,(;schema_version=1,decisions=rows))
                end
            end
        end
    end
end

"""Compare two physical implementations on the same frozen logical request.
`certificate` returns true, false, or nothing for an unfinished check. A
negative cost decision changes the representation only. Each family uses one
declared objective and preserves all other measured units separately."""
function compression_choice(kind::Symbol,scope,dependencies,direct,alternative,certificate;
                            consumer,objective=:elapsed_ns,size_cost=nothing,current=()->true,
                            default_alternative=true)
    ledger = COMPRESSION_RUN[]
    if isnothing(ledger)
        return (;value=default_alternative ? alternative() : direct(),alternate=default_alternative)
    end
    kind in (:raw,:relation,:algebra,:semantic,:program,:state,:search) ||
        throw(ArgumentError("Unknown compression category"))
    scope_id = String(scope)
    reads = sort!(unique!(collect(String,dependencies)))
    dependency = semantic_hash(reads)
    key = (kind,scope_id,dependency)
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
    if !isnothing(prior) && live && prior.status in ("materialized","retained_source")
        chosen = prior.status == "materialized"
        measured = @timed (chosen ? alternative() : direct())
        lock(ledger.lock) do
            row = ledger.choices[key]
            ledger.choices[key] = merge(row,(;uses=row.uses+1,
                reuse_ns=row.reuse_ns+round(Int,1e9*measured.time),
                reuse_allocated=row.reuse_allocated+measured.bytes))
        end
        return (;value=measured.value,alternate=chosen)
    end
    base = @timed direct()
    opt = @timed alternative()
    check = @timed (live && current() ? certificate(base.value,opt.value) : nothing)
    check.value isa Union{Nothing,Bool} || throw(ArgumentError("Invalid compression certificate result"))
    measured_cost = @timed (isnothing(size_cost) ? nothing : size_cost(base.value,opt.value))
    bs = round(Int,1e9*base.time)
    os = round(Int,1e9*opt.time)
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
    row = (;kind=String(kind),consumer,scope=scope_id,dependency,reads,objective=String(objective),
        baseline=base_cost,alternative=opt_cost,status=decision,baseline_ns=bs,alternative_ns=os,
        verification_ns=verification,baseline_allocated=base.bytes,alternative_allocated=opt.bytes,
        verification_allocated=check.bytes+measured_cost.bytes,uses=1,reuse_ns=0,reuse_allocated=0)
    lock(ledger.lock) do
        ledger.choices[key] = row
    end
    return (;value=chosen ? opt.value : base.value,alternate=chosen)
end
