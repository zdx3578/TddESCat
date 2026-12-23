# Additional post-observation classification on a confirmed prefix. The
# query is never a proposed action. The current response is not an input.
include("../julia/audit_partial_public_queries.jl")

struct ProfileBindings
    frame::Matrix{UInt8}
    before::String
    regions::Vector{T.MotionShape}
    cache::Dict{Int,NamedTuple}
end

function Base.getindex(b::ProfileBindings,i::Int)
    return get!(b.cache,i) do
        part=b.regions[i]
        T.observed_relation_context(b.frame,T.MotionBinding(part,T.anchor(part)),b.before)
    end
end

function profile_task(previous,current,d)
    before=previous.event["event_id"]
    e=current.event
    e["before_ref"]==before || error("Missing comparison predecessor")
    frame=last(previous.observation.frames)
    after=last(current.observation.frames)
    size(frame)==size(after) || return (;d,status="shape")
    groups=T.color_components(frame,d)
    n=length(groups.groups)
    changed=[any(p->after[p[2]+1,p[1]+1]!=p[3],region) for region in groups.groups]
    positive,negative=findall(changed),findall(!,changed)
    labels=(;d,n,positive)
    (isempty(positive) || length(negative)<2) && return (;labels...,status="insufficient")
    # One pass over the shared component graph. A binding with full named
    # witnesses is only constructed on a selected scalar comparison.
    graph=[BitSet() for _ in 1:n]
    for y in axes(frame,1), x in axes(frame,2), (dx,dy) in (d==4 ? T.FOUR_NEIGHBORS : T.EIGHT_NEIGHBORS)
        u,v=x+dx,y+dy
        checkbounds(Bool,frame,v,u) || continue
        a,b=groups.owner[y,x],groups.owner[v,u]
        a==b || push!(graph[a],b)
    end
    counts=[zeros(Int,16) for _ in 1:n]
    for i in 1:n, k in graph[i]
        counts[i][Int(first(groups.groups[k])[3])+1]+=1
    end
    incidence=Dict((i,j-1)=>(counts[i][j]>0 ? T.proven : T.disproven) for i in 1:n for j in 1:16)
    roles=T.relational_factors(1:n,0:15,incidence,[positive])
    examples=fill((;sample=(;before_id=before,event_id=e["event_id"])),n)
    bindings=ProfileBindings(frame,before,groups.groups,Dict())
    b=T.begin_cardinality_batch(bindings,examples,d,incidence,positive,1:n)
    reference=T.count_guard_pattern(counts,positive,negative)
    result=T.count_guard_pattern(counts,positive,negative;comparisons=b)
    T.finish_cardinality_batch!(b)
    reference==result || error("A count handler changed a guard")
    return (;labels...,status="read",concepts=length(roles.concepts),bound=length(bindings.cache),
        profile=T.semantic_hash(counts),pattern=!isnothing(result))
end

function ledger_session(path;gates=0)
    game=pinned_source(path)
    groups=Dict{String,Union{Nothing,String}}()
    invalid=Set{String}()
    service=T.new_member_router(T.member_journal(;review=1,revision=1,cardinality=1,gates))
    previous=current=proposal=nothing
    records=NamedTuple[]
    function classify()
        isnothing(previous) && return NamedTuple[]
        current.event["action"]["id"] in 1:6 || return NamedTuple[]
        return [profile_task(previous,current,d) for d in (4,8)]
    end
    function before_action(input)
        iszero(input.action["id"]) && return
        ref=current.event["event_id"]
        ref==input.before || error("Mismatched action scope")
        Base.ScopedValues.with(T.MEMBER_ROUTER=>service) do
            journal=T.bind_member_journal!(groups,invalid)
            T.open_member_command!(current,input.sequence)
            tasks=iseven(input.sequence) ? classify() : NamedTuple[]
            record=Dict{String,Any}("before_ref"=>ref)
            T.record_member_decision!(record)
            T.check_member_dispatch!((;membership=journal),record,input.sequence,ref)
            proposal=(;input.sequence,record,tasks)
        end
    end
    each_receipt(path,typemax(Int);before_action) do receipt
        event=receipt.event
        if event["action"]["id"]!=0
            check=T.read_json(joinpath(path,"checks",event["command_ref"]*".json"))
            check["event_ref"]==event["event_id"] || error("Different membership source")
            confirm=get(check,"repeat_confirmation",nothing)
            groups[event["event_id"]]=isnothing(confirm) ? nothing : get(confirm,"group",nothing)
            n=proposal.sequence
            event["sequence"]==n || error("Shifted profile decision")
            row=Base.ScopedValues.with(T.MEMBER_ROUTER=>service) do
                state=(;membership=service.learning.journal)
                tasks=T.with_member_review(state,event,proposal.record) do
                    isodd(n) && event["action"]["id"] in 1:6 ? classify() : proposal.tasks
                end
                T.close_member_command!(state,event)
                activity=T.drain_member_trace!()
                return (;order=n,decision=proposal.record["member_observer"],tasks,activity)
            end
            push!(records,row)
            status=only(row.activity).cardinality_update.status
            if status in ("candidate","approved")
                recovered=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(service.learning.journal))))
                service=T.new_member_router(recovered)
            end
            println(game," ",n," ",status)
            flush(stdout)
        end
        previous,current=current,receipt
    end
    result=(;game,records,service.learning.journal.totals)
    return iszero(gates) ? result : (;result...,cardinality_gate_version=gates)
end

function run_cardinality_sessions(path,inputs;gates=0)
    ispath(path) && error("Count ledger exists")
    results=NamedTuple[]
    for src in inputs
        mktempdir() do tmp
            trace=T.ExecutionTrace(T.RunStore(tmp))
            work=@timed Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
                ledger_session(src;gates)
            end
            push!(results,(;work.value...,ns=T.compression_ns(work),work.bytes))
        end
    end
    T.atomic_json(path,(;version=T.CARDINALITY_REQUEST_VERSION,results))
end
if abspath(PROGRAM_FILE)==abspath(@__FILE__)
    gates=first(ARGS)=="--gates" ? T.CARDINALITY_GATE_VERSION : 0
    iszero(gates) || popfirst!(ARGS)
    run_cardinality_sessions(first(ARGS),ARGS[2:end];gates)
end
