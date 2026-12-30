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

# A slot keeps its original sorted key by reference. An origin reader can
# inherit other origin readers, never a previous eligibility judgment.
struct OriginSupply
    reads::Vector{String}
    readers::Vector{ComputeCapability}
    steps::Vector{ComputeCapability}
end

function origin_definition(plan)
    owner=Dict(c.output=>c for c in plan.steps)
    readers=capability_steps!(ComputeCapability[],owner,:origins)
    # A single operation can implement the entire contract without
    # exporting an :origins port. In that case the ordered reads are
    # inseparable from its full dependency slice. Retain only those reads.
    fused=isempty(readers)
    fused && (readers=plan.steps)
    material=(;frontier=capability_derivations(plan),steps=map(capability_description,plan.steps))
    merge(plan,(;readers,material,fused))
end

mutable struct OriginDerivations
    catalog::Union{ComputeCapabilities,Nothing}
    base::Union{NamedTuple,Nothing}
    reuse::Union{NamedTuple,Nothing}
    observed_reuse::Union{NamedTuple,Nothing}
    retained::PriorOrigins
    calls::Vector{NamedTuple}
    published::Vector{OriginSupply}
    pricing::Union{Nothing,OriginPricing}
    report::Union{Nothing,NamedTuple}
end

OriginDerivations(catalog;pricing=nothing)=OriginDerivations(catalog,nothing,nothing,nothing,PriorOrigins(),NamedTuple[],OriginSupply[],pricing,nothing)

# Most receipts have no consumer. Register no catalogue and do no
# reachability work until a demand actually arrives. Only an overlapping
# request can depend on a second plan. Its construction is part of selection.
function origin_program!(service,reuse;passive=false,event="source-reader")
    if isnothing(service.base)
        book=isnothing(service.catalog) ? compute_capabilities(;retained=true) : service.catalog
        base=source_search_plan(book,false,event)
        base.ready || error("Source assessment unavailable: $(base.missing)")
        service.catalog=book
        service.base=origin_definition(base)
    end
    reuse || return service.base
    if isnothing(service.reuse)
        base=service.base
        chosen=source_search_plan(base.catalog,true,event)
        chosen=origin_definition(chosen)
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
    prefix=map(refs) do ref
        prior=get(retained,ref,nothing)
        isnothing(prior) && return 0
        first(prior)>0 || error("Invalid origin slot")
        return first(prior)
    end
    return (;refs,prefix)
end

# Check the original slot and the exact reference, including a missing
# origin. Equal group values and a legal ordinal alone are insufficient.
function origin_supply(service,plan,event,sources,refs,prefix,reuse)
    readers=plan.readers
    steps=plan.steps
    for (ref,slot) in zip(refs,prefix)
        iszero(slot) && continue
        slot in eachindex(service.published) || error("Unpublished origin slot")
        issued=service.published[slot]
        ordinal=1
        if ref!=event
            pos=searchsortedfirst(issued.reads,ref)
            pos<=length(issued.reads) && issued.reads[pos]==ref || error("Unrelated origin slot")
            # The event comes first even when it was also a source.
            ordinal=pos+1-Int(event<ref && insorted(event,issued.reads))
        end
        iszero(service.calls[slot].prefix[ordinal]) || error("Origin slot did not supply this reference")
        reuse || continue
        for producer in issued.readers
            any(c->c===producer,readers) && continue
            readers===plan.readers && (readers=copy(readers))
            push!(readers,producer)
            any(c->c===producer,steps) && continue
            steps===plan.steps && (steps=copy(steps))
            push!(steps,producer)
        end
    end
    steps===plan.steps || require_capability_delivery(service.catalog,steps)
    return OriginSupply(sources,readers,steps)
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
    plan=origin_program!(service,enabled;passive,event)
    supply=origin_supply(service,plan,event,sources,refs,prefix,enabled)
    return (;refs,prefix,plan,supply,frozen=(;reason,path=enabled ? :reuse : :base,
        raw,verification=1+length(sources)))
end

function origin_arm(request,sealed,event,sources,retained)
    access=OriginAccess(sealed,Tuple{String,Int,Union{String,Nothing}}[])
    binding=(;groups=access,event,sources)
    args=request.frozen.path===:reuse ? merge(binding,(;retained)) : binding
    result=execute_capability(request.plan,args)
    request.supply.steps===request.plan.steps || require_capability_delivery(request.plan.catalog,request.supply.steps)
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
    if request.plan.fused
        # Validate the verdict again from the independently observed raw
        # projection. A fused provider's own boolean checker is insufficient.
        origins=Dict{String,Union{String,Nothing}}(ref=>value for (ref,_,value) in produced)
        all(t->origins[first(t)]==last(t),verified) &&
            check_independence_witness(result,origins,event,sources) ||
            error("Invalid fused origin witness")
    end
    return (;result,produced,log=(;request.frozen,by_slot,checked))
end

origin_price(m)=(;elapsed_ns=compression_ns(m),allocated=m.bytes)
origin_record(m)=merge(m.value.log,origin_price(m))

# The comparisons also execute producers. Recheck the active slice at
# publication and never publish a passive result, even if it agreed.
function retain_origins!(service,selected,primary,slot)
    require_capability_delivery(service.catalog,selected.supply.steps)
    for (ref,prior,value) in primary.value.produced
        iszero(prior) && get!(service.retained,ref,(slot,value))
    end
end

function resolve_origins!(service,sealed,event,sources)
    # A failed lookup cannot publish a program or warm a later price quote.
    # The catalogue itself keeps every withdrawal made during the attempt.
    base,reuse,passive=service.base,service.reuse,service.observed_reuse
    try
        isnothing(service.pricing) || return priced_origins!(service,sealed,event,sources)
        return unpriced_origins!(service,sealed,event,sources)
    catch
        service.base,service.reuse,service.observed_reuse=base,reuse,passive
        rethrow()
    end
end

function unpriced_origins!(service,sealed,event,sources)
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
    maintenance=@timed retain_origins!(service,selected,primary,slot)
    push!(service.calls,(;slot,selected.prefix,selection=origin_price(lookup),active=origin_record(primary),
        comparison,maintenance=origin_price(maintenance)))
    push!(service.published,selected.supply)
    return result
end

function origin_derivations_record(service)
    material(plan)=isnothing(plan) ? nothing : plan.material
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
    maintenance=@timed retain_origins!(service,selected,primary,slot)
    quote_record.probe===:measure && push!(service.pricing.probes,quote_record.key)
    push!(service.calls,(;slot,selected.prefix,estimate=quote_record,monitor=origin_price(decision),
        selection=origin_price(lookup),active=origin_record(primary),comparison,maintenance=origin_price(maintenance)))
    push!(service.published,selected.supply)
    return result
end
