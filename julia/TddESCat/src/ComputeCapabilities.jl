"""An answer can be used only by a reader with the same interpretation."""
struct CapabilityMeaning
    algebra::Symbol
    unit::Symbol
    domain::Symbol
    quantifier::Symbol
    missing::Symbol
    proof::Symbol
    purpose::Symbol
end

"""A build-local catalogue of executable, checked producers. No observations or grants live here."""
struct ComputeCapability
    name::Symbol
    output::Symbol
    inputs::Tuple{Vararg{Symbol}}
    run::Function
    verify::Function
    version::Int
    effect::Symbol
    kind::Symbol
    meaning::Union{Nothing,CapabilityMeaning}
end
ComputeCapability(name,out,inputs,run,verify,version,effect,kind)=
    ComputeCapability(name,out,inputs,run,verify,version,effect,kind,nothing)

function capability_matches(c,requirements)
    return all(p->first(p)!=c.output || last(p)===c.meaning,requirements)
end

struct ComputeCapabilities
    producers::Dict{Symbol,Vector{ComputeCapability}}
    withdrawn::Set{Tuple{Symbol,Int}}
end
ComputeCapabilities()=ComputeCapabilities(Dict(),Set())

function register_capability!(catalog,name,output,inputs,run,verify;
                              version=1,effect=:pure,kind=:executable_algorithm,meaning=nothing)
    version isa Int && version>0 && allunique(inputs) || throw(ArgumentError("Invalid capability contract"))
    any(c->c.name==name && c.version==version,Iterators.flatten(values(catalog.producers))) &&
        throw(ArgumentError("Capability version already registered"))
    producer=ComputeCapability(name,output,inputs,run,verify,version,effect,kind,meaning)
    push!(get!(Vector{ComputeCapability},catalog.producers,output),producer)
    return producer
end

withdraw_capability!(catalog,name,version)=push!(catalog.withdrawn,(name,version))
capability_registered(catalog,c)=any(x->x===c,get(catalog.producers,c.output,()))
capability_available(catalog,c)=c.effect===:pure && (c.name,c.version) ∉ catalog.withdrawn &&
    capability_registered(catalog,c)

capability_id(c)=(c.name,c.version)
function canonical_producers(catalog,key)
    items=get(catalog.producers,key,())
    return length(items)<2 ? items : sort(items;by=capability_id)
end

# Transport the reachable graph only. Dense local port numbers are stable
# under renaming. Every activation is rebound to this catalogue and inputs,
# never to a producer or proof retained from another receipt.
function native_capability_owners!(known,candidates)
    owner=Dict{Symbol,ComputeCapability}()
    isempty(candidates) && return owner
    ports=Dict{Symbol,Int}()
    port(key)=get!(ports,key,length(ports)+1)
    rows=NTuple{4,Int}[]
    for (i,c) in enumerate(candidates)
        push!(rows,(i,0,port(c.output),length(c.inputs)))
        for (j,role) in enumerate(c.inputs)
            push!(rows,(i,j,port(role),Int(role in known)))
        end
    end
    w=NativeActionCategory.CHANNEL[]
    answer=lock(w.kernel.guard) do
        process_running(w.kernel.process) || error("Missing native capability worker")
        get!(w.ledger.groundings,rows) do
            result=authority_request(29,rows).reply
            first(result)==29 && length(result)<=length(candidates)+1 || error("Invalid capability proof")
            result
        end
    end
    for i in Iterators.drop(answer,1)
        i in eachindex(candidates) || error("Invalid producer index")
        c=candidates[i]
        c.output ∉ known && all(in(known),c.inputs) || error("Ungrounded capability")
        push!(known,c.output)
        owner[c.output]=c
    end
    return owner
end

function offline_capability_owners!(known,candidates)
    # Forward closure. Index only the backwards slice. A prerequisite may
    # satisfy many producers, but only a full conjunction wakes a producer.
    waiting=Dict{Symbol,Vector{Int}}()
    remaining=zeros(Int,length(candidates))
    ready=Int[]
    for (i,c) in enumerate(candidates)
        for name in c.inputs
            name in known && continue
            remaining[i]+=1
            push!(get!(Vector{Int},waiting,name),i)
        end
        remaining[i]==0 && push!(ready,i)
    end
    owner=Dict{Symbol,ComputeCapability}()
    for i in ready
        c=candidates[i]
        c.output in known && continue
        owner[c.output]=c
        push!(known,c.output)
        for j in get(waiting,c.output,())
            remaining[j]-=1
            remaining[j]==0 && push!(ready,j)
        end
    end
    return owner
end

# Keep the actual dependency slice, never a fresh selection from the same
# catalogue. A retained intermediate inherits its own input proof only.
function capability_steps!(steps,owner,goal)
    needed=Set{Symbol}()
    # Emit a dependency before its consumer exactly once, even when a
    # generated chain is much deeper than the process call stack.
    stack=Tuple{Symbol,Bool}[(goal,false)]
    while !isempty(stack)
        key,done=pop!(stack)
        if done
            push!(steps,owner[key])
        elseif haskey(owner,key) && key ∉ needed
            push!(needed,key)
            push!(stack,(key,true))
            for input in Iterators.reverse(owner[key].inputs)
                push!(stack,(input,false))
            end
        end
    end
    return steps
end

"""Reverse reachability first. A cyclic dependency without a grounded input cannot produce a fact."""
function grounded_capability(catalog,goal,inputs,bindings,requirements)
    demands=Tuple(requirements)
    all(p->p isa Pair{Symbol,CapabilityMeaning},demands) && allunique(first.(demands)) ||
        throw(ArgumentError("Expected a unique answer meaning per requested output"))
    known=Set{Symbol}(inputs)
    isdisjoint(known,first.(demands)) || throw(ArgumentError("Unverified inputs cannot satisfy a typed output"))
    pending=Symbol[goal]
    relevant=Set{Symbol}()
    candidates=ComputeCapability[]
    catalogue=ComputeCapability[]
    selected(c)=all(p->first(p)!=c.output || last(p)==(c.name,c.version),bindings)
    gaps=Symbol[]
    while !isempty(pending)
        key=pop!(pending)
        (key in known || key in relevant) && continue
        push!(relevant,key)
        found=false
        for c in canonical_producers(catalog,key)
            push!(catalogue,c)
            c.effect===:pure && capability_id(c) ∉ catalog.withdrawn &&
                selected(c) && capability_matches(c,demands) || continue
            found=true
            push!(candidates,c)
            append!(pending,c.inputs)
        end
        found || push!(gaps,key)
    end
    owner=goal_authority_active() ? native_capability_owners!(known,candidates) :
        offline_capability_owners!(known,candidates)
    steps=ComputeCapability[]
    if goal in known
        capability_steps!(steps,owner,goal)
        empty!(gaps)
    elseif isempty(gaps)
        append!(gaps,setdiff(relevant,known))
    end
    # Keep a factored AND/OR graph, including candidates that woke after
    # delivery. No Cartesian product of independent derivations is built.
    # A local readiness fact can depend on its rival. Check it by pinning
    # the producer and grounding the whole query again before substitution.
    frontier=(;catalogue,known,bindings=Tuple(bindings),requirements=demands)
    return (;goal,catalog,inputs=Tuple(inputs),ready=goal in known,steps,missing=sort!(gaps),frontier)
end

# The closure supplies one witness. A second locally ready producer can
# depend on that witness (including indirectly). Certify only substitutions
# which ground the complete reader again. Preserve other user bindings.
function pinned_witness(plan,c)
    f=plan.frontier
    constraints=filter(p->first(p)!=c.output,f.bindings)
    rebound=grounded_capability(plan.catalog,plan.goal,plan.inputs,
        (constraints...,c.output=>capability_id(c)),f.requirements)
    return any(x->x===c,rebound.steps) ? rebound : nothing
end

function resolve_capability(catalog,goal,inputs;bindings=(),requirements=())
    plan=grounded_capability(catalog,goal,inputs,Tuple(bindings),Tuple(requirements))
    alternatives=NamedTuple[]
    choices=[plan.steps]
    f=plan.frontier
    if plan.ready && length(f.catalogue)>length(plan.steps)
        chosen=Dict(c.output=>c for c in plan.steps)
        for c in f.catalogue
            haskey(chosen,c.output) && c!==chosen[c.output] || continue
            capability_available(catalog,c) && capability_matches(c,f.requirements) || continue
            any(p->first(p)==c.output,f.bindings) && continue
            all(k->k in f.known,c.inputs) || continue
            rebound=pinned_witness(plan,c)
            isnothing(rebound) && continue
            push!(choices,rebound.steps)
        end
    end
    # No price is inferred from a missing measurement. Break ties on
    # grounded definitions, starting at the requested output. Origin price
    # comparisons use an explicit binding from an earlier sealed window.
    length(choices)==1 && return merge(plan,(;alternatives))
    sort!(choices;by=steps->map(capability_id,reverse(steps)))
    steps=first(choices)
    for other in Iterators.drop(choices,1)
        push!(alternatives,(;steps=capability_id.(other)))
    end
    return merge(plan,(;steps,alternatives))
end

capability_description(c)=(;c.name,c.version,c.inputs,c.output,c.kind,c.effect)

function capability_derivations(plan)
    used=Set((c.name,c.version) for c in plan.steps)
    return map(plan.frontier.catalogue) do c
        id=(c.name,c.version)
        missing=filter(x->x ∉ plan.frontier.known,c.inputs)
        status=if c.effect!==:pure
            :effectful
        elseif id in plan.catalog.withdrawn
            :withdrawn
        elseif !capability_matches(c,plan.frontier.requirements)
            :incompatible
        elseif any(p->first(p)==c.output && last(p)!=id,plan.frontier.bindings)
            :excluded
        elseif id in used
            :selected
        elseif !isempty(missing)
            :unmet
        else
            :inputs_ready
        end
        (;capability_description(c)...,missing,status)
    end
end

function rebind_capability(plan,output,producer,version)
    constraints=filter(p->first(p)!=output,plan.frontier.bindings)
    next=resolve_capability(plan.catalog,plan.goal,plan.inputs;
        bindings=(constraints...,output=>(producer,version)),requirements=plan.frontier.requirements)
    # Pinning an unrelated, unused producer does not certify an alternative.
    any(c->c.output==output && (c.name,c.version)==(producer,version),next.steps) || return nothing
    return next
end

function require_capability_delivery(catalog,steps)
    all(c->capability_available(catalog,c),steps) || error("Proof withdrawn before delivery")
end

function execute_capability(plan,inputs::NamedTuple)
    plan.ready && issetequal(keys(inputs),plan.inputs) || throw(ArgumentError("Missing capability input"))
    values=Dict{Symbol,Any}(pairs(inputs))
    for c in plan.steps
        capability_available(plan.catalog,c) || error("Withdrawn or effectful capability: $(c.name)")
        capability_matches(c,plan.frontier.requirements) || error("Changed answer meaning")
        args=map(k->values[k],c.inputs)
        value=c.run(args...)
        c.verify(value,args...)===true || error("Unverified capability output: $(c.name)")
        values[c.output]=value
    end
    require_capability_delivery(plan.catalog,plan.steps)
    return values[plan.goal]
end

# Both inputs and results are private to the receipt transaction. Public
# evidence retains the concrete event ids even for two missing mappings.
function read_confirmation_origins(groups,event,sources)
    origins=Dict{String,Union{Nothing,String}}(event=>confirmation_group(groups,event))
    for ref in sources
        ref==event || (origins[ref]=confirmation_group(groups,ref))
    end
    return origins
end

function check_confirmation_origins(origins,groups,event,sources)
    return haskey(origins,event) && origins[event]==confirmation_group(groups,event) &&
        length(origins)==length(sources)+Int(event ∉ sources) &&
        all(r->haskey(origins,r) && origins[r]==confirmation_group(groups,r),sources)
end

# Check the complete inverse image of each reported outcome. Iterate the
# verified projection once per distinct key, never its consuming declarations.
function check_independence_witness(answer,origins,event,sources)
    group=origins[event]
    answer.group==group || return false
    for entries in (answer.missing,answer.overlap,answer.source_groups)
        all(i->entries[i-1]<entries[i],2:length(entries)) || return false
    end
    missing=overlap=0
    cited=falses(length(answer.source_groups))
    self_read=event in sources
    for (ref,origin) in origins
        if isnothing(origin)
            insorted(ref,answer.missing) || return false
            missing+=1
        end
        ref==event && !self_read && continue
        if !isnothing(origin)
            i=searchsortedfirst(answer.source_groups,origin)
            i<=length(cited) && answer.source_groups[i]==origin || return false
            cited[i]=true
        end
        if ref==event || !isnothing(group) && origin==group
            insorted(ref,answer.overlap) || return false
            overlap+=1
        end
    end
    return all(cited) && missing==length(answer.missing) && overlap==length(answer.overlap) &&
        answer.status==(overlap>0 ? :overlap : missing>0 || isempty(sources) ? :unknown : :separate)
end

const ORIGIN_MEANING=CapabilityMeaning(:partial_map,:confirmation_group,:receipt_references,
    :all_references,:explicit_unknown,:lookup_equality,:independence_input)
const INDEPENDENCE_MEANING=CapabilityMeaning(:three_valued,:independent_group,:receipt_references,
    :all_sources,:unknown,:complete_inverse_image,:source_eligibility)
const ORIGIN_REQUIREMENTS=(:origins=>ORIGIN_MEANING,:source_independence=>INDEPENDENCE_MEANING)

function compute_capabilities(;retained=false,terminal=false)
    catalog=ComputeCapabilities()
    terminal && terminal_definition!(catalog)
    register_capability!(catalog,:read_confirmation_origins,:origins,(:groups,:event,:sources),
        read_confirmation_origins,check_confirmation_origins;meaning=ORIGIN_MEANING)
    register_capability!(catalog,:assess_source_independence,:source_independence,(:origins,:event,:sources),
        assess_source_independence,check_independence_witness;meaning=INDEPENDENCE_MEANING)
    if retained
        register_capability!(catalog,:reuse_verified_origins,:origins,(:groups,:event,:sources,:retained),
            reuse_verified_origins,verify_reused_origins;kind=:derived_method,meaning=ORIGIN_MEANING)
    end
    return catalog
end

include("OriginPrices.jl")
include("OriginDerivations.jl")

"""One exact event-set index for one paid receipt. Never stores authorization or feedback.
Only ordered, sealed receipt inputs may use the identity shortcut. Control readers
can request a different subset or include ordering witnesses and must use their own key.
"""
mutable struct ReceiptSources
    event::String
    origins::Dict{String,Union{Nothing,String}}
    plan::Union{Nothing,NamedTuple}
    ordered::IdDict{Any,Int}
    positions::Dict{Vector{String},Int}
    proofs::Vector{NamedTuple}
    runs::Vector{Tuple{Int,Int}}
    consumers::Dict{Symbol,Int}
    eligibility::Vector{Int}
    construction_count::Int
    requests::Int
    setup_ns::UInt64
    service_ns::UInt64
    execution_ns::UInt64
    construction_ns::UInt64
    recovery_ns::UInt64
    routing::Union{Nothing,OriginDerivations}
end

function receipt_sources(groups,event;routing=false,catalog=nothing,pricing=nothing)
    start=time_ns()
    plan=if !routing
        book=isnothing(catalog) ? compute_capabilities() : catalog
        p=resolve_capability(book,:source_independence,(:groups,:event,:sources);requirements=ORIGIN_REQUIREMENTS)
        p.ready || error("Source assessment unavailable: $(p.missing)")
        p
    end
    batch=ReceiptSources(event,copy(groups),plan,IdDict(),Dict(),NamedTuple[],Tuple{Int,Int}[],
        Dict(),Int[],0,0,0,0,0,0,0,routing ? OriginDerivations(catalog;pricing) : nothing)
    batch.setup_ns=time_ns()-start
    return batch
end

confirmation_group(service::ReceiptSources,ref)=confirmation_group(service.origins,ref)

# Proof identity is local to the receipt. An identity or key hit skips
# evaluation but must pass the same producer check as a fresh delivery.
function check_source_slot(service,slot)
    if isnothing(service.routing)
        require_capability_delivery(service.plan.catalog,service.plan.steps)
    else
        route=service.routing
        require_capability_delivery(route.catalog,route.published[slot].steps)
    end
    return slot
end

function source_position!(service,sources)
    start=time_ns()
    canonical=sort!(unique!(collect(String,sources)))
    construction=time_ns()-start
    slot=get(service.positions,canonical,0)
    if iszero(slot)
        t=time_ns()
        result=if isnothing(service.routing)
            execute_capability(service.plan,(;groups=service.origins,event=service.event,sources=canonical))
        else
            resolve_origins!(service.routing,service.origins,service.event,canonical)
        end
        solved=time_ns()
        service.execution_ns+=solved-t
        push!(service.proofs,(;reads=canonical,result...))
        push!(service.eligibility,0)
        slot=length(service.proofs)
        service.positions[canonical]=slot
        construction+=time_ns()-solved
    else
        check_source_slot(service,slot)
    end
    service.construction_count+=1
    service.construction_ns+=construction
    return slot
end

# The declaration reader is part of the original settlement pass, not a second
# expansion of projected claims. Query identity is its verified coverage ordinal.
function require_open_origin_service(service)
    isnothing(service.routing) || isnothing(service.routing.report) ||
        error("Cannot append to a closed origin service")
end

function consume_source_declaration!(service::ReceiptSources,reads)
    require_open_origin_service(service)
    start=time_ns()
    slot=get(service.ordered,reads,0)
    if iszero(slot)
        slot=source_position!(service,reads)
        service.ordered[reads]=slot
    else
        check_source_slot(service,slot)
    end
    restore=time_ns()
    service.requests+=1
    if isempty(service.runs) || last(service.runs)[1]!=slot
        push!(service.runs,(slot,1))
    else
        service.runs[end]=(slot,last(service.runs)[2]+1)
    end
    stop=time_ns()
    service.recovery_ns+=stop-restore
    service.service_ns+=stop-start
    return nothing
end

function outside_confirmation_sources(service::ReceiptSources,event,sources)
    require_open_origin_service(service)
    event==service.event || error("Source query crossed the frozen receipt")
    start=time_ns()
    slot=source_position!(service,sources)
    restore=time_ns()
    service.eligibility[slot]+=1
    service.consumers[:eligibility]=get(service.consumers,:eligibility,0)+1
    answer=service.proofs[slot].status===:separate
    stop=time_ns()
    service.recovery_ns+=stop-restore
    service.service_ns+=stop-start
    return answer
end

function source_independence_record(service::ReceiptSources)
    (;event,requests,proofs,runs,consumers,construction_count,setup_ns,service_ns,execution_ns)=service
    steps=isnothing(service.routing) ? map(capability_description,service.plan.steps) : NamedTuple[]
    eligibility=sum(service.eligibility)
    calls=requests+eligibility
    # The outer service timer covers lookups, hashing, memo insertion and
    # dispatch. Subtract its disjoint inner slices once. Plan setup is separate.
    probe_ns=service_ns-service.construction_ns-execution_ns-service.recovery_ns
    stages=(;version=1,
        probe=(;requests=calls,ns=probe_ns,identity_hits=requests-length(service.ordered),
            key_hits=construction_count-length(proofs)),
        construction=(;requests=construction_count,ns=service.construction_ns),
        evaluation=(;requests=length(proofs),ns=execution_ns),
        recovery=(;requests=calls,ns=service.recovery_ns,declarations=requests,eligibility))
    count_work!("source_requests",requests)
    count_work!("source_executions",length(proofs))
    count_work!("source_eligibility",eligibility)
    record=(;version=1,event,group=confirmation_group(service,event),steps,proofs,runs,service.eligibility,
            requests,consumers,construction_count,executions=length(proofs),setup_ns,service_ns,execution_ns,stages)
    isnothing(service.routing) && return record
    return merge(record,(;derivations=origin_derivations_record(service.routing)))
end
