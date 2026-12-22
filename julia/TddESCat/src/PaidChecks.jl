# A crash can separate the last public receipt from the first cognitive
# checkpoint. Publish exactly one check in that interval. A small durable
# seal authorizes moving the staged bytes, never a second measurement.
const PAID_CHECK_VERSION=1

function paid_paths(store,id)
    occursin(r"^c[0-9]+\z",id) || error("Invalid paid command")
    root=store_path(store,"learning","paid-checks")
    return (;check=store_path(store,"checks",id*".json"),seal=joinpath(root,id*".json"),
        staged=joinpath(root,id*".pending"))
end

function payment_identity(event,decision,digest)
    decision==event["dispatch"]["decision_sha256"] || error("Payment changed the frozen decision")
    return Dict{String,Any}("version"=>PAID_CHECK_VERSION,"command"=>event["command_ref"],
        "event"=>event["event_id"],"before"=>event["before_ref"],"response"=>event["response_blob"],
        "decision"=>decision,"check"=>digest)
end

function verify_payment(path,event,decision,digest)
    row=read_json(path)
    get(row,"version",nothing)===PAID_CHECK_VERSION &&
        isequal(row,payment_identity(event,decision,digest)) || error("Changed payment or public ancestry")
    return digest
end

function prepare_payment(paths,event,decision,wire)
    !ispath(paths.check) && !ispath(paths.seal) || error("Duplicate receipt payment")
    if !isdir(dirname(paths.seal))
        mkpath(dirname(paths.seal))
        sync_directory(dirname(dirname(paths.seal)))
    end
    digest=atomic_json(paths.staged,wire;digest=true)
    atomic_json(paths.seal,payment_identity(event,decision,digest))
    return digest
end

function publish_payment(paths)
    # The run lock excludes concurrent publishers. The two directories are
    # in the same run. Never copy or expose a partially written payload.
    !ispath(paths.check) && isfile(paths.staged) || error("Ambiguous payment publication")
    directory=dirname(paths.check)
    if !isdir(directory)
        mkpath(directory)
        sync_directory(dirname(directory))
    end
    systemerror("publish check",ccall(:rename,Cint,(Cstring,Cstring),paths.staged,paths.check)!=0)
    sync_directory(directory)
    sync_directory(dirname(paths.staged))
end

function paid_check(store,event,ticket)
    version=get(ticket.decision_record,"paid_check_version",0)
    version===0 || version===PAID_CHECK_VERSION || error("Unknown payment protocol")
    paths=paid_paths(store,event["command_ref"])
    prior=ispath(paths.check)
    sealed=ispath(paths.seal)
    version===0 && sealed && error("Payment outside the dispatch contract")
    if !prior && !sealed
        # A staging file without a seal was never committed or published.
        return nothing
    end
    version===0 || sealed || error("Unsealed public check")
    prior && ispath(paths.staged) && error("Competing staged and public checks")
    raw=read(prior ? paths.check : paths.staged)
    digest=content_hash(raw)
    sealed && verify_payment(paths.seal,event,ticket.decision_sha256,digest)
    row=parse_json(String(raw))
    row["event_ref"]==event["event_id"] || error("Payment from another event")
    elapsed=row["round_trip_seconds"]
    isnothing(elapsed) || elapsed isa Real && !(elapsed isa Bool) && isfinite(elapsed) && elapsed>=0 ||
        error("Invalid transport time")
    return (;row,digest,staged=!prior)
end

# JSON objects may use different traversal orders after restoring a Dict.
# Array order, exact number types, nulls, omissions and all witnesses matter.
function same_paid_value(a,b)
    typeof(a)===typeof(b) || return false
    if a isa AbstractDict
        return length(a)==length(b) && all(k->haskey(b,k) && same_paid_value(a[k],b[k]),keys(a))
    elseif a isa AbstractVector
        return length(a)==length(b) && all(i->same_paid_value(a[i],b[i]),eachindex(a))
    end
    return isequal(a,b)
end

function settle_payment(store,event,ticket,wire,paid,compact)
    paths=paid_paths(store,event["command_ref"])
    version=get(ticket.decision_record,"paid_check_version",0)
    if !isnothing(paid)
        rebuilt=parse_json(JSON.json(wire))
        keys(paid.row)==keys(rebuilt) || error("Paid check coverage changed")
        for (field,value) in rebuilt
            same_paid_value(value,paid.row[field]) || error("Rebuilt paid check differs at $field")
        end
        if version===PAID_CHECK_VERSION
            verify_payment(paths.seal,event,ticket.decision_sha256,paid.digest)
        end
        content_hash_file(paid.staged ? paths.staged : paths.check)==paid.digest ||
            error("Paid check changed during replay")
        paid.staged && publish_payment(paths)
        return paid.digest
    end
    version===0 && return atomic_json(paths.check,wire;digest=compact)
    version===PAID_CHECK_VERSION && compact || error("Payment requires the compact receipt contract")
    digest=prepare_payment(paths,event,ticket.decision_sha256,wire)
    publish_payment(paths)
    return digest
end

function recorded_amount(row,key)
    n=row[key]
    n isa Int && n>=0 || error("Invalid recorded charge for $key")
    return n
end

# Only these leaf measurements are imported. The timed operations themselves,
# their results, slot identities, predictions and subsequent totals are rebuilt.
recorded_cost(x,row)=merge(x,(elapsed_ns=recorded_amount(row,"elapsed_ns"),
    allocated=recorded_amount(row,"allocated")))

function recorded_call(call,row)
    comparison=call.comparison
    if comparison.status===:same_witness
        old=row["comparison"]
        comparison=merge(comparison,(;passive=recorded_cost(comparison.passive,old["passive"]),
            passive_lookup=recorded_cost(comparison.passive_lookup,old["passive_lookup"]),
            removed=recorded_cost(comparison.removed,old["removed"]),
            removed_lookup=recorded_cost(comparison.removed_lookup,old["removed_lookup"])))
    end
    active=recorded_cost(call.active,row["active"])
    selection=recorded_cost(call.selection,row["selection"])
    maintenance=recorded_cost(call.maintenance,row["maintenance"])
    terms=merge(call,(;selection,active,comparison,maintenance))
    return hasproperty(call,:monitor) ? merge(terms,(monitor=recorded_cost(call.monitor,row["monitor"]),)) : terms
end

function recorded_source_charges!(service,old)
    stages=old["stages"]
    service.setup_ns=recorded_amount(old,"setup_ns")
    service.service_ns=recorded_amount(old,"service_ns")
    service.execution_ns=recorded_amount(old,"execution_ns")
    service.construction_ns=recorded_amount(stages["construction"],"ns")
    service.recovery_ns=recorded_amount(stages["recovery"],"ns")
    UInt128(service.execution_ns)+service.construction_ns+service.recovery_ns+
        recorded_amount(stages["probe"],"ns")==service.service_ns || error("Source timers do not reconcile")
    routing=service.routing
    isnothing(routing) && return
    isnothing(routing.report) || error("Cannot reopen a closed price window")
    rows=old["derivations"]["calls"]
    length(rows)==length(routing.calls) || error("Paid origin call count changed")
    for (i,call) in enumerate(routing.calls)
        routing.calls[i]=recorded_call(call,rows[i])
    end
end

function receipt_pricing(history,group,version,paid)
    isnothing(paid) && return origin_context(history,group;version)
    m=paid.row["source_independence"]["derivations"]["pricing"]["machine"]
    machine=(;machine=m["machine"],cpu=m["cpu"],julia=m["julia"],threads=m["threads"],
        optimization=m["optimization"],word=m["word"])
    # Reproduce the original stratum, even when the recovery reader runs
    # with different thread/optimization settings. Later quotes use the live host.
    return origin_context(deepcopy(history),group;version,machine)
end

function accept_paid_prices!(history,replayed)
    for k in keys(history)
        dest,source=history[k],replayed[k]
        empty!(dest)
        dest isa AbstractSet ? union!(dest,source) : merge!(dest,source)
    end
end
