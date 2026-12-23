# Same public subject and same cut for the full interpreter, the existing
# sliced execution graph and the generated producer-side decision.
include("v21_join_replay.jl")

function demand_evidence(e,result)
    roots=String[]
    function leaves(id)
        w=e.witnesses[id]
        @assert w["scope"]==T.scope_identity(e.scope) && T.relation_support(e,id).valid
        isempty(w["parents"]) && push!(roots,id)
        foreach(leaves,w["parents"])
    end
    foreach(p->leaves(last(p)),result.proofs)
    !isnothing(result.completion) && leaves(result.completion)
    return sort!(unique!(roots))
end

function full_slice(compiled,e)
    run=T.prepared_relation_execution(compiled,e;purpose=:observation)
    while true
        step=T.advance_relation_execution!(run,e,31)
        step.status==:completed && return (;step.table,run.reused)
        step.status==:incomplete || error("Unexpected slice result")
    end
end

function timed_full(compiled,e,target)
    log=NamedTuple[]
    sample=@timed Base.ScopedValues.with(T.RELATION_REQUEST_TRACE=>log) do
        T.requested_relation_truth(compiled,e,target)
    end
    answer=sample.value
    raw=only(log)
    charge=(;ns=round(Int,sample.time*1e9),sample.bytes,raw.work.probes,raw.work.sorted,raw.work.hits,
        raw.work.columns,raw.work.first)
    return (;answer,charge)
end

function execute_pull(compiled,e,target,handler;pause=false)
    job=T.relation_demand(compiled,e,handler;pattern=(target,),consumer=pause ? "demand" : nothing)
    result=T.advance_relation_demand!(job,e,pause ? 1 : typemax(Int))
    while result.status==:waiting
        ticket=result.ticket
        result=T.advance_relation_demand!(job,e,17;ticket)
        retry=T.advance_relation_demand!(job,e,17;ticket)
        @assert retry.status==:already_delivered && retry.work==result.work
    end
    @assert result.status==:completed && result.work.deliveries==1
    return (;job,result.result,result.work)
end

function timed_pull(compiled,e,target,handler)
    sample=@timed execute_pull(compiled,e,target,handler)
    answer=sample.value
    charge=(;ns=round(Int,sample.time*1e9),sample.bytes,answer.work...)
    return (;answer.result,charge)
end

function trial_arm(compiled,direct_env,pull_env,target,handler,candidate_first)
    if candidate_first
        demand=timed_pull(compiled,pull_env,target,handler)
        full=timed_full(compiled,direct_env,target)
    else
        full=timed_full(compiled,direct_env,target)
        demand=timed_pull(compiled,pull_env,target,handler)
    end
    verdict=full.answer.verdict
    reply=verdict==T.proven ? "yes" : verdict==T.disproven ? "no" : "unknown"
    @assert demand.result.reply==reply
    @assert (reply=="yes" && only(demand.result.proofs)[1]==(target,)) || reply!="yes" && isempty(demand.result.proofs)
    @assert (reply=="no")==!isnothing(demand.result.completion)
    roots=demand_evidence(pull_env,demand.result)
    return (;candidate_first,reply,roots,full=full.charge,pull=demand.charge)
end

function demand_path(store,c,handler,ordinal)
    problem=path_problem(store,c)
    context=problem.setup()
    empty!(context.env.postings)
    compiled=problem.compiled
    target=c["subject"]
    results=NamedTuple[]
    for (order,stage) in enumerate(c["stages"])
        # All writable tables and caches are separate. The common input
        # preparation is outside timings for this reader-only comparison.
        read=deepcopy(context)
        retire!(read,stage["cut"])
        direct_env,pull_env=deepcopy(read.env),deepcopy(read.env)
        # Dict deepcopy reinserts pairs, changing the physical scan order
        # at different copy depths. All readers must fork the same snapshot.
        resume_env=deepcopy(read.env)
        for key in keys(read.env.atoms)
            order_of(e)=collect(keys(e.atoms[key].rows))
            @assert order_of(resume_env)==order_of(direct_env)==order_of(pull_env)
        end
        candidate_first=isodd(ordinal+order)
        cold=trial_arm(compiled,direct_env,pull_env,target,handler,candidate_first)
        hot=trial_arm(compiled,direct_env,pull_env,target,handler,!candidate_first)
        @assert cold.reply==hot.reply && cold.roots==hot.roots
        paused=execute_pull(compiled,resume_env,target,handler;pause=true)
        @assert paused.result.reply==cold.reply && demand_evidence(resume_env,paused.result)==cold.roots
        @assert paused.work.probes==cold.pull.probes && paused.work.examined==cold.pull.examined
        @assert haskey(resume_env.dependencies.owners,"demand")
        cached=T.advance_relation_demand!(paused.job,resume_env,1)
        @assert cached.status==:already_delivered && cached.work==paused.work
        slice_env=deepcopy(context)
        retire!(slice_env,stage["cut"])
        complete=full_slice(compiled,slice_env.env)
        again=full_slice(compiled,slice_env.env)
        @assert T.same_relation(complete.table,again.table)
        full=T.evaluate_prepared_relation(compiled,direct_env,:observation)
        @assert T.same_relation(full,complete.table)
        push!(results,(;stage=stage["stage"],cold,hot,resumed=paused.work.waits,reused=again.reused))
    end
    return (;request=c["request"],event=c["event"],target,results)
end

function demand_replay(public,cases,learned,out)
    !ispath(out) || error("Output exists")
    source=T.content_hash_file(cases)
    record=T.read_json(learned)
    @assert source==record["source"]
    handler=T.restore_row_handler(record["evidence"]["program"])
    store=T.RunStore(public)
    results=NamedTuple[]
    for (i,c) in enumerate(T.read_json(cases)["cases"])
        push!(results,demand_path(store,c,handler,i))
        i%10==0 && (println("checked ",i);flush(stdout))
    end
    T.atomic_json(out,(;source,handler.program.definition,results))
end

if abspath(PROGRAM_FILE)==@__FILE__
    demand_replay(ARGS...)
end
