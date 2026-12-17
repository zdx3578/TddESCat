# Optional read-only study. Use the pinned TddESCat project followed by an
# isolated Salsa 2.5.3 project on the deployment's native shared depot.
# julia --project=julia/TddESCat tests/julia/audit_salsa_sources.jl SALSA_PROJECT PUBLIC REPORT.json
using TddESCat
const T=TddESCat
length(ARGS)==3 || error("Expected a Salsa project, a reviewed public capture and an output file")
push!(LOAD_PATH,abspath(ARGS[1]))
using Salsa
pkgversion(Salsa)==v"2.5.3" || error("Use Salsa 2.5.3")
const Traces=Salsa.TraceLogging

struct SourceKey
    refs::Tuple{Vararg{String}}
end
Base.isequal(x::SourceKey,y::SourceKey)=isequal(x.refs,y.refs)
Base.hash(x::SourceKey,h::UInt)=hash(x.refs,h)

@declare_input current_receipt(rt)::String
@declare_input assigned_group(rt,ref::String)::Union{Nothing,String}

# No permissions, counters, or mutable return values in derived queries.
# Mapped receipts can share a confirmation group. When unassigned, the
# missing witness itself is a required part of the consumer's projection.
@derived function current_context(rt)
    event=current_receipt(rt)
    group=assigned_group(rt,event)
    return (;group,unassigned=isnothing(group) ? event : nothing)
end

@derived function source_map(rt,key::SourceKey)
    return Tuple(assigned_group(rt,ref) for ref in key.refs)
end

function source_result(context,key,origins)
    group=context.group
    known=Set{String}()
    missing=String[]
    overlap=String[]
    isnothing(group) && push!(missing,context.unassigned)
    for (ref,origin) in zip(key.refs,origins)
        isnothing(origin) ? push!(missing,ref) : push!(known,origin)
        !isnothing(group) && origin==group && push!(overlap,ref)
    end
    status=!isempty(overlap) ? :overlap : !isempty(missing) ? :unknown : :separate
    return (;status,group,source_groups=Tuple(sort!(collect(known))),missing=Tuple(sort!(missing)),overlap=Tuple(overlap))
end

@derived function source_status(rt,key::SourceKey)
    # Pre-action declarations are checked for strict precedence in load_requests.
    return source_result(current_context(rt),key,source_map(rt,key))
end

struct SourceTraces <: Traces.AbstractTraceReceiver
    executions::Dict{String,Int}
end
function Traces.receive_span(receiver::SourceTraces,span::Traces.TraceSpan)
    d=receiver.executions
    d[span.name]=get(d,span.name,0)+1
    return nothing
end

function load_requests(public)
    store=T.RunStore(public)
    batches=NamedTuple[]
    known=Set{String}()
    for e in sort!(T.records(store,"events");by=x->x["sequence"])
        get(e,"action",nothing) isa AbstractDict || continue
        @assert e["completion"]=="confirmed"
        event=e["event_id"]
        @assert event ∉ known
        if e["action"]["id"]==0
            push!(known,event)
            push!(batches,(;event,group=nothing,reset=true,requests=0,keys=SourceKey[]))
            continue
        end
        file=e["command_ref"]*".json"
        @assert T.content_hash_file(T.store_path(store,"decisions",file))==e["dispatch"]["decision_sha256"]
        d=T.read_public_decision(store,file)
        check=T.read_json(T.store_path(store,"checks",file))
        claims=get(d,"effect_declarations",())
        T.expand_stored_verdicts!(store,file,check,claims)
        group=check["coverage"]["confirmation_group"]
        observation=get(check,"repeat_confirmation",nothing)
        @assert group==(isnothing(observation) ? nothing : observation["origin"])
        @assert d["before_ref"]==e["before_ref"] && d["action"]==e["action"]==check["action"]
        @assert check["event_ref"]==event && length(check["effect_query_checks"])==length(claims)
        keys=SourceKey[]
        seen=Set{SourceKey}()
        for (q,c) in zip(claims,check["effect_query_checks"])
            @assert q["query_ref"]==c["query_ref"] && all(in(known),q["reads"])
            key=SourceKey(Tuple(sort!(unique!(String[q["reads"]...]))))
            key in seen || push!(keys,key)
            push!(seen,key)
        end
        push!(batches,(;event,group,reset=false,requests=length(claims),keys))
        push!(known,event)
    end
    return batches
end

# Both implementations receive the same pre-grouped, strictly prior read sets.
function source_trace(batches,incremental)
    ledger=incremental ? Salsa.Runtime() : Dict{String,Union{Nothing,String}}()
    outputs=NamedTuple[]
    for batch in batches
        (;event,group,keys)=batch
        if incremental
            set_assigned_group!(ledger,event,group)
            set_current_receipt!(ledger,event)
            for key in keys
                push!(outputs,source_status(ledger,key))
            end
        else
            ledger[event]=group
            context=(;group,unassigned=isnothing(group) ? event : nothing)
            for key in keys
                push!(outputs,source_result(context,key,Tuple(ledger[ref] for ref in key.refs)))
            end
        end
    end
    return outputs
end

function scalar_oracle(groups,event,key)
    proof=T.assess_source_independence(groups,event,key.refs)
    return (;proof.status,proof.group,source_groups=Tuple(proof.source_groups),
            missing=Tuple(proof.missing),overlap=Tuple(proof.overlap))
end

# These are diagnostic withdrawals/restorations of actual input bindings. They
# never create new groups, public interventions, or independent evidence.
cost(t)=(;t.time,t.bytes,t.compile_time,t.gctime)

function corrected_answers!(rt,groups,batch,affected,original;withdraw)
    for r in affected
        groups[r]=withdraw ? nothing : original[r]
        set_assigned_group!(rt,r,groups[r])
    end
    for k in batch.keys
        @assert scalar_oracle(groups,batch.event,k)==source_status(rt,k)
    end
end

function check_updates(batches)
    groups=Dict{String,Union{Nothing,String}}()
    rt=Salsa.Runtime()
    known=Set{SourceKey}()
    expected=NamedTuple[]
    repeats=0
    for b in batches
        groups[b.event]=b.group
        set_current_receipt!(rt,b.event)
        set_assigned_group!(rt,b.event,b.group)
        for key in b.keys
            result=scalar_oracle(groups,b.event,key)
            @assert result==source_status(rt,key)
            push!(expected,result)
            repeats+=key in known
            push!(known,key)
        end
    end
    # Delete all readable mappings cited at the last observed query,
    # preserving unassigned identities. Compare every original reader on
    # the affected receipt against a full reconstruction at each cutoff.
    last_index=findlast(r->!isempty(r.keys),batches)
    if isnothing(last_index)
        return (;expected,repeats,corrected=0,withdrawn=0,restored=0,withdraw_cost=nothing,restore_cost=nothing)
    end
    last_batch=batches[last_index]
    set_current_receipt!(rt,last_batch.event)
    original=copy(groups)
    affected=unique([r for k in last_batch.keys for r in k.refs if !isnothing(groups[r])])
    removed=@timed corrected_answers!(rt,groups,last_batch,affected,original;withdraw=true)
    recovered=@timed corrected_answers!(rt,groups,last_batch,affected,original;withdraw=false)
    @assert groups==original
    n=isempty(affected) ? 0 : length(last_batch.keys)
    return (;expected,repeats,corrected=length(affected),withdrawn=n,restored=n,
            withdraw_cost=cost(removed),restore_cost=cost(recovered))
end

function salsa_report(public,output)
    ispath(output) && error("Output exists")
    input=@timed load_requests(public)
    batches=input.value
    requests=sum(b->b.requests,batches;init=0)
    unique_per_step=sum(b->length(b.keys),batches;init=0)
    initial=@timed source_trace(batches,true)
    reference=@timed source_trace(batches,false)
    @assert reference.value==initial.value
    verified=@timed check_updates(batches)
    (;expected,repeats,corrected,withdrawn,restored,withdraw_cost,restore_cost)=verified.value
    @assert expected==initial.value
    # No solver state or previous Salsa cache may be read on restart.
    # Hash the bound inputs together with their answers for process comparison.
    fingerprint=T.content_hash(T.JSON.json((;batches,answers=expected)))
    rebuild=@timed source_trace(batches,true)
    @assert expected==rebuild.value
    receiver=SourceTraces(Dict())
    trace=@timed Traces.with_tracing(receiver) do
        source_trace(batches,true)
    end
    @assert expected==trace.value
    # Alternate branch order. Each observation begins with an empty runtime
    # and replays actual inputs, including progressive group registration.
    timings=NamedTuple[]
    for order in ((false,true),(true,false))
        for incremental in order
            measured=@timed source_trace(batches,incremental)
            @assert measured.value==expected
            push!(timings,(;incremental,cost=cost(measured)))
        end
    end
    identity=T.read_json(joinpath(dirname(dirname(public)),"identity.json"))
    report=(;version=1,capture=identity["git_commit"],analyst=T.content_hash(read(@__FILE__)),
        salsa=string(pkgversion(Salsa)),julia=string(VERSION),
        receipts=count(b->!b.reset,batches),requests,unique_per_step,repeats,
        dynamic_opportunity=repeats>0,executions=receiver.executions,
        diagnostic=(;corrected,withdrawn,restored,withdraw_cost,restore_cost),
        fingerprint,rebuild=cost(rebuild),
        input=cost(input),initial=cost(initial),reference=cost(reference),verification=cost(verified),
        instrumented=cost(trace),timings)
    T.atomic_json(output,report)
    println(T.JSON.json(report))
end

salsa_report(ARGS[2],ARGS[3])
