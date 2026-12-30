# Read once per live worker. A method on the graph is only a lead. In
# particular, arbitrary category getters cannot be transported as programs.
const SEARCH_ADAPTERS=(
    "factor"=>("CoastrictionToImage","IsColiftable","Colift","PreCompose"),
    "squares"=>("PreCompose","ProjectionInFactorOfFiberProduct","CoastrictionToImage"),
    "projection"=>("EmbeddingOfEqualizer","PreCompose","ProjectionInFactorOfFiberProduct"),
)

function decode_search_inventory(wire,identity)
    cursor=0
    function take()
        cursor<length(wire) || throw(ArgumentError("Truncated CAP inventory"))
        cursor+=1
        wire[cursor]
    end
    function countof()
        n=take()
        0<=n<=length(wire)-cursor || throw(ArgumentError("Invalid CAP inventory width"))
        n
    end
    function label()
        n=countof()
        bytes=wire[cursor+1:cursor+n]
        n>0 && all(x->33<=x<=126,bytes) || throw(ArgumentError("Invalid CAP identifier"))
        cursor+=n
        String(UInt8.(bytes))
    end
    function flag()
        n=take()
        n in (0,1) || throw(ArgumentError("Invalid CAP flag"))
        n==1
    end
    take()==1 && take()==1 || throw(ArgumentError("Wrong inventory or finite category"))
    packages=Dict{String,String}()
    for _ in 1:countof()
        name=label()
        haskey(packages,name) && throw(ArgumentError("Repeated package"))
        packages[name]=label()
    end
    identity["protocol"]==AdjacentEffects.ACTION_PROTOCOL &&
        identity["operations"]==collect(AdjacentEffects.ACTION_OPERATIONS) &&
        get(packages,"cap",nothing)==identity["versions"][2] &&
        get(packages,"finsetsforcap",nothing)==identity["versions"][3] &&
        haskey(packages,"actioncognition") || throw(ArgumentError("Unbound CAP inventory"))
    nops=countof()
    operations=Dict{String,NamedTuple}()
    names=String[]
    users=[Int[] for _ in 1:nops]
    for i in 1:nops
        name=label()
        (i==1 || last(names)<name) || throw(ArgumentError("Unordered CAP operation IDs"))
        push!(names,name)
        weight=take()
        uses=take()
        weight>=-1 && uses>=0 || throw(ArgumentError("Invalid CAP capability"))
        methods=NamedTuple[]
        for _ in 1:countof()
            applicable=flag()
            inputs=Tuple{Int,Int,Bool}[]
            for _ in 1:countof()
                op=take()
                multiplicity=take()
                getter=flag()
                1<=op<=nops && multiplicity>=1 || throw(ArgumentError("Invalid derivation input"))
                push!(inputs,(op,multiplicity,getter))
                push!(users[op],i)
            end
            push!(methods,(;applicable,inputs))
        end
        operations[name]=(;id=i,weight,uses,methods)
    end
    cursor==length(wire) && nops>0 || throw(ArgumentError("Unconsumed CAP inventory"))
    digest=semantic_hash((;identity,wire))
    (;operations,names,users,packages,digest,protocol=identity["protocol"],adapters=SEARCH_ADAPTERS)
end

function search_inventory()
    w=NativeActionCategory.CHANNEL[]
    isnothing(w) && throw(ArgumentError("Missing native inventory worker"))
    lock(w.kernel.guard) do
        process_running(w.kernel.process) || error("Closed capability service")
        if isnothing(w.inventory)
            request=IOBuffer()
            println(request,1)
            data=NativeActionCategory.exchange(w,request,"search_inventory")
            w.inventory=decode_search_inventory(data,w.identity)
        end
        w.inventory
    end
end

function native_search_status(book,operation,adapter)
    row=get(book.operations,operation,nothing)
    isnothing(row) && return :unlisted
    row.weight<0 && return :not_computable
    book.protocol==AdjacentEffects.ACTION_PROTOCOL || return :wrong_version
    any(p->first(p)==adapter && operation in last(p),book.adapters) &&
        adapter in AdjacentEffects.ACTION_OPERATIONS || return :missing_adapter
    :ready
end

# Inverse image of a contract and the forward index of an input being
# supplied. An input role names a position, not its value or its Julia type.
function search_indexes(book)
    outputs=Dict{CapabilityMeaning,Vector{Symbol}}()
    users=Dict{Symbol,Vector{ComputeCapability}}()
    for cs in values(book.producers), c in cs
        # A helper without a result contract may still produce an internal
        # input. Only typed results are discoverable as terminal answers.
        if !isnothing(c.meaning)
            ports=get!(Vector{Symbol},outputs,c.meaning)
            c.output in ports || push!(ports,c.output)
        end
        for input in c.inputs
            push!(get!(Vector{ComputeCapability},users,input),c)
        end
    end
    (;outputs,users)
end

struct SearchBinding
    kind::Symbol
    origin::String
    catalog::ComputeCapabilities
    contract::CapabilityMeaning
    arguments::NamedTuple
    requirements::Tuple
    added::Union{Nothing,Symbol}
    plan_only::Bool
end
SearchBinding(origin,catalog,contract,args;requirements=(),added=nothing,plan_only=false)=
    SearchBinding(isnothing(added) ? :observed_use : :available_change,origin,catalog,contract,args,
                  Tuple(requirements),added,plan_only)

# Guard rejection is local to the current binding. Exceptions, including
# an invalid verifier response, are never empirical counterexamples.
struct SearchGuard <: Exception
    reason::Symbol
end

# Restrict users of an added role to the backwards slice of this
# consumer. Never wake a different task or replace a supplied role.
function seed_search_change!(queue,e,index,goal,roles,meanings)
    users=get(index.users,e.added,())
    isempty(users) && return
    needed=Set{Symbol}()
    pending=Symbol[goal]
    while !isempty(pending)
        role=pop!(pending)
        (role in roles || role in needed) && continue
        push!(needed,role)
        for c in get(e.catalog.producers,role,())
            capability_available(e.catalog,c) && capability_matches(c,meanings) || continue
            append!(pending,c.inputs)
        end
    end
    for c in users
        c.output in needed && capability_available(e.catalog,c) && capability_matches(c,meanings) || continue
        push!(queue,(c.output=>capability_id(c),))
    end
end

# A valid old proof may have bypassed a pinned intermediate. Every proof
# using it must first enter the old proof at some alternative producer.
# Rebind only those entry points, not combinations of the untaken branches.
# Local readiness can depend on a rival, so the caller always grounds the
# entire constrained problem again before executing or delivering it.
function reconnect_search_change!(queue,plan,pins,role,unmet)
    frontier=capability_derivations(plan)
    if role ∉ plan.frontier.known
        for r in frontier
            r.output==role && r.status===:unmet || continue
            push!(unmet,(;r.output,r.inputs,r.status,r.missing))
        end
        return
    end
    active=Set(c.output for c in plan.steps)
    users=Dict{Symbol,Vector{Int}}()
    for (i,r) in pairs(frontier)
        r.status in (:inputs_ready,:unmet) || continue
        for input in r.inputs
            push!(get!(Vector{Int},users,input),i)
        end
    end
    pending=Symbol[role]
    visited=Set(pending)
    examined=BitSet()
    for key in pending, i in get(users,key,())
        i in examined && continue
        push!(examined,i)
        r=frontier[i]
        if r.status===:unmet
            push!(unmet,(;r.output,r.inputs,r.status,r.missing))
        elseif r.output in active
            any(p->first(p)==r.output,pins) && continue
            next=(pins...,r.output=>(r.name,r.version))
            push!(queue,Tuple(sort!(collect(next);by=first)))
        elseif r.output ∉ visited
            push!(visited,r.output)
            push!(pending,r.output)
        end
    end
end

function search_step!(knowledge,snapshot,e::SearchBinding)
    e.origin==snapshot.prefix && e.kind==(isnothing(e.added) ? :observed_use : :available_change) ||
        throw(ArgumentError("Crossed capability invocation"))
    index=search_indexes(e.catalog)
    outputs=get(index.outputs,e.contract,Symbol[])
    unmet=NamedTuple[]
    rejected=NamedTuple[]
    isempty(outputs) && return (;status=:waiting,reason=:missing_implementation,unmet,rejected)
    roles=keys(e.arguments)
    for goal in sort(outputs)
        goal in roles && throw(ArgumentError("Unverified input supplied as result"))
        meanings=any(p->first(p)==goal,e.requirements) ? e.requirements :
            (e.requirements...,goal=>e.contract)
        any(p->first(p)==goal && last(p)!==e.contract,meanings) &&
            throw(ArgumentError("Contradictory capability contract"))
        # Only a newly reachable producer can account for a new path.
        queue=Tuple[]
        if isnothing(e.added)
            push!(queue,())
        elseif e.added in roles
            seed_search_change!(queue,e,index,goal,roles,meanings)
        end
        seen=Set{Tuple}()
        for pins in queue
            pins in seen && continue
            push!(seen,pins)
            plan=resolve_capability(e.catalog,goal,roles;bindings=pins,requirements=meanings)
            if !plan.ready
                for r in capability_derivations(plan)
                    r.status==:selected && continue
                    push!(unmet,(;r.output,r.inputs,r.status,r.missing))
                end
                continue
            end
            missing=findfirst(p->!any(c->c.output==first(p) && capability_id(c)==last(p),plan.steps),pins)
            if !isnothing(missing)
                isnothing(e.added) || reconnect_search_change!(queue,plan,pins,first(pins[missing]),unmet)
                continue
            end
            require_capability_delivery(e.catalog,plan.steps)
            e.plan_only && return (;status=:ready,plan,unmet,rejected)
            try
                value=execute_capability(plan,e.arguments)
                return (;status=:ready,value,plan,unmet,rejected)
            catch ex
                ex isa InterruptException && rethrow()
                if !(ex isa SearchGuard)
                    return (;status=:fault,reason=sprint(showerror,ex),unmet,rejected)
                end
                push!(rejected,(;reason=ex.reason,steps=capability_id.(plan.steps)))
            end
            # Expand just the grounded witness that failed its real guard.
            # Re-ground the whole root, including every other pinned choice.
            for c in plan.frontier.catalogue
                capability_available(e.catalog,c) && capability_matches(c,meanings) || continue
                any(p->first(p)==c.output,pins) && continue
                any(t->t.output==c.output && t!==c,plan.steps) || continue
                next=(pins...,c.output=>capability_id(c))
                push!(queue,Tuple(sort!(collect(next);by=first)))
            end
        end
    end
    (;status=:waiting,reason=isempty(rejected) ? :missing_prerequisite : :guard,unmet,rejected)
end

# Compile from the actual consumer contract. Supplying the retained role
# must change a grounded path, not just make another name visible.
function source_search_plan(book,retained,event)
    ports=retained ? (;groups=nothing,event=nothing,sources=nothing,retained=nothing) :
                     (;groups=nothing,event=nothing,sources=nothing)
    request=SearchBinding(event,book,INDEPENDENCE_MEANING,ports;requirements=ORIGIN_REQUIREMENTS,
                          added=retained ? :retained : nothing,plan_only=true)
    view=(;prefix=event,anchor=event,phase=:after,menu=(),generation=length(book.withdrawn),
          protection=(),permissions=keys(ports),build=UNIFIED_SEARCH_VERSION,catalog=book)
    result=advance_search!(book,view,request)
    result.status==:ready || error("Source assessment unavailable: $(result.reason)")
    result.plan
end
