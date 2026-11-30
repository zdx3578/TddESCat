# Certify paths in the finite graph of actual public receipts. Every edge is
# one logged command. Completeness is limited to this historical query.
include("audit_partial_public_queries.jl")

function sequential_receipts(public,limit,out)
    game=pinned_source(public)
    rows=NamedTuple[]; each_receipt(e->push!(rows,e),public,limit)
    isdir(out) && !isempty(readdir(out)) && error("Replay output already exists")
    mkpath(out)
    root=findfirst(2:length(rows)-2) do i
        all(j->T.receipt_query_boundary(rows[j].observation,rows[j+1].observation).reason==:continuous,i:i+1) &&
            all(j->rows[j].observation.state=="NOT_FINISHED",i:i+2)
    end
    isnothing(root) && error("No two consecutive same-level original commands")
    i=root+1
    chain=rows[i:i+2]
    ids=[e.event["event_id"] for e in chain]
    actions=[T.action_key(e.observation.action) for e in chain[2:end]]
    available=Dict(ids[j]=>Set(T.ConcreteAction[(a,-1,-1) for a in chain[j].observation.available_actions if a!=6])
        for j in eachindex(ids))
    refs=Dict(id=>id for id in ids)
    source=Set(ids)
    effects=Dict{Tuple{String,T.ConcreteAction},T.SuccessorScope{String}}()
    for (j,command) in enumerate(actions)
        push!(available[ids[j]],command)
        effects[(ids[j],command)]=T.SuccessorScope(Set([ids[j+1]]),T.proven,true,Set(ids[j:j+1]))
    end
    labels=Dict(ids[j]=>Set([T.frame_key(last(chain[j].observation.frames))]) for j in eachindex(ids))
    model=T.PlanningModel(source,available,effects,labels,refs)
    capture=T.OperationReceipts((;store=T.RunStore(out),before_ref=last(ids)),ReentrantLock(),Dict(),Set())
    Base.ScopedValues.with(T.OPERATION_RECEIPTS=>capture) do
        start,goal=Set(ids[1:1]),Set(ids[end:end])
        policy=T.solve_policy(model,start,goal;abstract=false).policy
        @assert !isnothing(policy) && policy.action==actions[1] && T.finite_policy_certificate(model,policy,start,goal)
        combined=T.policy_step_composition(model,policy,start,goal)
        @assert combined.execution_complete==start && T.post_image(combined.relation,start)==goal
        @assert combined.relation.proofs[(ids[1],ids[end])]==[Set(ids)]
        @assert policy.branches[only(labels[ids[2]])].action==actions[2]
    end
    T.atomic_json(joinpath(out,"replayed-operations.json"),(;game,original=public,
        sequence=Dict(e.event["event_id"]=>e.event["sequence"] for e in rows),receipts=ids))
    return (;game,source=public,receipts=ids,commands=actions,scope="two_confirmed_original_requests")
end

length(ARGS)==3 || error("MAX_COMMANDS ORIGINAL_PUBLIC FRESH_REPLAY_DIRECTORY")
println(T.JSON.json(sequential_receipts(abspath(ARGS[2]),parse(Int,first(ARGS)),abspath(ARGS[3]))))
