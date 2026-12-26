# The executable library is shared across proofs but all values and the
# learned set of reusable ports belong to a single frozen receipt.
const PriorOrigins=Dict{String,Tuple{Int,Union{Nothing,String}}}

struct OriginAccess
    sealed::Dict{String,Union{String,Nothing}}
    observed::Vector{Tuple{String,Int,Union{String,Nothing}}}
end

function confirmation_group(access::OriginAccess,ref)
    value=confirmation_group(access.sealed,ref)
    push!(access.observed,(ref,0,value))
    return value
end

function reuse_verified_origins(access,event,sources,retained)
    function read(ref)
        prior=get(retained,ref,nothing)
        isnothing(prior) && return confirmation_group(access,ref)
        push!(access.observed,(ref,prior...))
        return last(prior)
    end
    origins=Dict{String,Union{Nothing,String}}(event=>read(event))
    for ref in sources
        ref==event || (origins[ref]=read(ref))
    end
    return origins
end

# Even a hit for an unknown origin is compared with the original public
# mapping, not the cached value. These verification accesses are charged.
verify_reused_origins(origins,access,event,sources,retained)=check_confirmation_origins(origins,access,event,sources)

mutable struct OriginDerivations
    catalog::Union{ComputeCapabilities,Nothing}
    base::Union{NamedTuple,Nothing}
    reuse::Union{NamedTuple,Nothing}
    observed_reuse::Union{NamedTuple,Nothing}
    retained::PriorOrigins
    calls::Vector{NamedTuple}
    pricing::Union{Nothing,OriginPricing}
    report::Union{Nothing,NamedTuple}
end

OriginDerivations(catalog;pricing=nothing)=OriginDerivations(catalog,nothing,nothing,nothing,PriorOrigins(),NamedTuple[],pricing,nothing)

# Most receipts have no consumer. Register no catalogue and do no
# reachability work until a demand actually arrives. Only an overlapping
# request can depend on a second plan. Its construction is part of selection.
function origin_program!(service,reuse;passive=false)
    if isnothing(service.base)
        book=isnothing(service.catalog) ? compute_capabilities(;retained=true) : service.catalog
        base=resolve_capability(book,:source_independence,(:groups,:event,:sources);requirements=ORIGIN_REQUIREMENTS)
        base.ready || error("Source assessment unavailable: $(base.missing)")
        service.base=base
    end
    reuse || return service.base
    if isnothing(service.reuse)
        base=service.base
        expanded=resolve_capability(base.catalog,base.goal,(base.inputs...,:retained);requirements=ORIGIN_REQUIREMENTS)
        chosen=rebind_capability(expanded,:origins,:reuse_verified_origins,1)
        isnothing(chosen) && error("Unproved origin reuse path")
        # An observational branch may report the precise programme it
        # ran. It must not warm the next real lookup or supply the cache.
        if passive
            service.observed_reuse=chosen
            return chosen
        end
        service.reuse=chosen
    end
    return service.reuse
end

# A reference is a key only within the current immutable receipt. Its
# position in a previous proof or equality of two returned groups is not.
function origin_prefix(retained,event,sources)
    refs=String[event]
    append!(refs,(s for s in sources if s!=event))
    return (;refs,prefix=[first(get(retained,key,(0,nothing))) for key in refs])
end

function native_origin_route(prefix,allow,history)
    # Keep the individual slots for producer and verifier. Only their
    # coverage matters for the routing rule.
    covered=0
    for slot in prefix
        0<=slot<=history || error("Uncommitted origin slot")
        covered+=!iszero(slot)
    end
    row=(length(prefix),covered,Int(allow))
    w=NativeActionCategory.CHANNEL[]
    answer=lock(w.kernel.guard) do
        process_running(w.kernel.process) || error("Missing native origin worker")
        get!(w.ledger.origin_routes,row) do
            result=authority_request(30,(row,)).reply
            length(result)==3 && result[1]==30 && result[2] in 1:3 && 0<=result[3]<=row[1] ||
                error("Invalid origin route")
            result
        end
    end
    return (answer[2]==2,(:no_prior,:fewer_source_reads,:observe_only)[answer[2]],answer[3])
end

function origin_route_plan(service,retained,event,sources;allow=true,reason_override=nothing,
                           binding=origin_prefix(retained,event,sources),passive=false)
    (;refs,prefix)=binding
    enabled,reason,raw=if goal_authority_active()
        native_origin_route(prefix,allow,length(service.calls))
    else
        prior=any(!iszero,prefix)
        route=allow && prior
        (route,!prior ? :no_prior : allow ? :fewer_source_reads : :observe_only,
            route ? count(iszero,prefix) : length(refs))
    end
    isnothing(reason_override) || (reason=reason_override)
    plan=origin_program!(service,enabled;passive)
    return (;refs,prefix,plan,frozen=(;reason,path=enabled ? :reuse : :base,
        raw,verification=1+length(sources)))
end

function origin_arm(request,sealed,event,sources,retained)
    access=OriginAccess(sealed,Tuple{String,Int,Union{String,Nothing}}[])
    binding=(;groups=access,event,sources)
    args=request.frozen.path===:reuse ? merge(binding,(;retained)) : binding
    result=execute_capability(request.plan,args)
    trace=access.observed
    n=length(request.refs)
    length(trace)==n+request.frozen.verification || error("Missing source access")
    produced=@view trace[1:n]
    verified=@view trace[n+1:end]
    first.(produced)==request.refs && first.(verified)==[event;sources] &&
        all(t->iszero(t[2]),verified) || error("Lost ordered read or independent verification")
    by_slot=[x[2] for x in produced]
    expected=request.frozen.path===:reuse ? request.prefix : zeros(Int,n)
    by_slot==expected && count(iszero,by_slot)==request.frozen.raw || error("Origin invocation diverged from frozen route")
    # Ordinals address [event, sorted sources excluding event]. Verifying a
    # self-read accesses the event twice, and both reads are retained.
    checked=Int[1]
    next=1
    for ref in sources
        ref==event || (next+=1)
        push!(checked,ref==event ? 1 : next)
    end
    return (;result,produced,log=(;request.frozen,by_slot,checked))
end

origin_price(m)=(;elapsed_ns=compression_ns(m),allocated=m.bytes)
origin_record(m)=merge(m.value.log,origin_price(m))

function resolve_origins!(service,sealed,event,sources)
    isnothing(service.pricing) || return priced_origins!(service,sealed,event,sources)
    lookup=@timed origin_route_plan(service,service.retained,event,sources)
    selected=lookup.value
    primary=@timed origin_arm(selected,sealed,event,sources,service.retained)
    result=primary.value.result

    # The main answer is now immutable. Preserve an independent comparison
    # under the same source map. The passive reader observes but cannot
    # substitute. Rebuilding actually drops the derived index before routing.
    comparison=if selected.frozen.path===:reuse
        passive_plan=@timed origin_route_plan(service,service.retained,event,sources;allow=false)
        passive=@timed origin_arm(passive_plan.value,sealed,event,sources,service.retained)
        removed=PriorOrigins()
        cold_plan=@timed origin_route_plan(service,removed,event,sources)
        cold=@timed origin_arm(cold_plan.value,sealed,event,sources,removed)
        isequal(result,passive.value.result) && isequal(result,cold.value.result) ||
            error("Origin reuse changed a protected witness")
        (;status=:same_witness,passive=origin_record(passive),removed=origin_record(cold),
            passive_lookup=origin_price(passive_plan),removed_lookup=origin_price(cold_plan))
    else
        (;status=:no_earlier_read)
    end
    slot=length(service.calls)+1
    maintenance=@timed begin
        for (ref,prior,value) in primary.value.produced
            iszero(prior) && (service.retained[ref]=(slot,value))
        end
    end
    push!(service.calls,(;slot,selected.prefix,selection=origin_price(lookup),active=origin_record(primary),
        comparison,maintenance=origin_price(maintenance)))
    return result
end

function origin_derivations_record(service)
    material(plan)=isnothing(plan) ? nothing : (;frontier=capability_derivations(plan),steps=map(capability_description,plan.steps))
    if isnothing(service.pricing)
        return (;version=1,base=material(service.base),reuse=material(service.reuse),service.calls)
    end
    if isnothing(service.report)
        service.report=close_origin_prices!(service.pricing,service.calls)
    end
    witness=isnothing(service.reuse) ? service.observed_reuse : service.reuse
    return (;version=service.pricing.version,base=material(service.base),reuse=material(witness),service.calls,pricing=service.report)
end

# Select before reading any current answer. The second execution is an
# isolated price probe and the empty index is a withdrawal experiment.
function priced_origins!(service,sealed,event,sources)
    isnothing(service.report) || error("The origin price window is already sealed")
    retained=service.retained
    decision=@timed begin
        binding=origin_prefix(retained,event,sources)
        shape=origin_shape(binding.prefix,event in sources,isnothing(service.reuse))
        (binding,origin_quote(service.pricing,shape))
    end
    binding,quote_record=decision.value
    slot=length(service.calls)+1
    enabled=quote_record.path===:reuse
    reason=quote_record.status==:stable ? :closed_windows : nothing
    lookup=@timed origin_route_plan(service,retained,event,sources;allow=enabled,reason_override=reason,binding)
    selected=lookup.value
    selected.frozen.path==quote_record.path || error("Selected origin path changed")
    primary=@timed origin_arm(selected,sealed,event,sources,retained)
    result=primary.value.result
    comparison=if quote_record.probe===:measure
        passive_plan=@timed origin_route_plan(service,retained,event,sources;allow=!enabled,reason_override=:observe_only,
            binding,passive=service.pricing.version==ORIGIN_FORECAST_VERSION)
        passive=@timed origin_arm(passive_plan.value,sealed,event,sources,retained)
        removed=PriorOrigins()
        cold_plan=@timed origin_route_plan(service,removed,event,sources)
        cold=@timed origin_arm(cold_plan.value,sealed,event,sources,removed)
        isequal(result,passive.value.result) && isequal(result,cold.value.result) ||
            error("A measured origin path changed a protected witness")
        (;status=:same_witness,passive=origin_record(passive),removed=origin_record(cold),
            passive_lookup=origin_price(passive_plan),removed_lookup=origin_price(cold_plan))
    else
        (;status=quote_record.probe)
    end
    quote_record.probe===:measure && push!(service.pricing.probes,quote_record.key)
    maintenance=@timed begin
        for (ref,_,value) in primary.value.produced
            get!(retained,ref,(slot,value))
        end
    end
    push!(service.calls,(;slot,selected.prefix,estimate=quote_record,monitor=origin_price(decision),
        selection=origin_price(lookup),active=origin_record(primary),comparison,maintenance=origin_price(maintenance)))
    return result
end
