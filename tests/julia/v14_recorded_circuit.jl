# Ordered recomputation on original signed-in-source Public25 HTTP command and
# receipt archives. No score from this program is a live prospective validation.
include("v14_recorded_click_programs.jl")

function audit_recorded_circuit(public,destination,host;cut=12,limit=24)
    catalog = T.read_json(joinpath(@__DIR__,"../../config/official-public25-sources.json"))
    game,entries = confirmed_prefix(public,limit,catalog)
    store,agenda,memory = T.RunStore(destination),T.RelationAgenda(),T.ResponseLearning()
    @assert readchomp(Cmd([T.native_python_path(host),"-I","-c","import sys; print(sys.prefix==sys.base_prefix)"]))=="True"
    command = Cmd([host,"-I","-m","tddesc_compute.worker"])
    fit = T.ComputeWorker(command)
    query = T.ComputeWorker(command)
    scores = NamedTuple[]
    concurrent=nothing
    interrupted=nothing
    try
        T.declare_compute_backend!(fit,"fit","cvc5",["train_circuit"])
        T.declare_compute_backend!(query,"query","cvc5",["query_circuit"])
        @assert fit.pin==query.pin && getpid(fit.process)!=getpid(query.process)
        for (before,after) in zip(entries,Iterators.drop(entries,1))
            action = after.observation.action
            if action["id"]==0
                T.begin_relation_attempt!(agenda,nothing)
                continue
            end
            public_actions = T.public_action_candidates(before.observation,64)
            groups = public_actions.groups
            item = (;action,rank=0)
            choices = [(;action=a,rank=i) for (i,a) in enumerate(public_actions.actions)]
            decision = (;groups,ranked=choices)
            context = T.relation_context(before.observation)
            ref = before.event["event_id"]
            simultaneous=isnothing(concurrent) && !isnothing(memory.scope) && !isempty(memory.unfinished)
            if simultaneous
                T.run_circuit_job!(memory,store,fit,first(memory.unfinished))
                yield()
            end
            started=time_ns()
            designs = T.evaluate_circuit_designs(memory,agenda,context,decision,query;before_ref=ref)
            if simultaneous
                concurrent=(fit_inflight=!isnothing(memory.job) && !istaskdone(memory.job),query_seconds=(time_ns()-started)/1e9,
                    fit_pid=getpid(fit.process),query_pid=getpid(query.process),designs=length(designs))
            end
            all_scores=T.circuit_design_scores(designs)
            offers=T.circuit_information_proposals(decision,all_scores,memory.scope;designs)
            @assert length(offers)==count(r->haskey(all_scores,T.action_key(r.action)),decision.ranked)
            frozen = T.freeze_circuit_prediction(memory,agenda,context,decision,item,query,ref,after.event["command_ref"],designs;provenance="ordered_recorded_recomputation")
            @assert action["id"] in before.observation.available_actions
            if !isnothing(frozen)
                # The ledger is separate from the archived live decisions.
                T.atomic_json(T.store_path(store,"decisions",after.event["command_ref"]*".json"),(;circuit_prediction=frozen))
            end
            T.observe_relations!(agenda,before,after,T.observed_effects(before,after),nothing,NamedTuple[],nothing)
            feedback = T.settle_circuit_prediction!(memory,store,frozen,agenda;event=after.event)
            if !isnothing(feedback)
                @assert feedback == T.settle_circuit_prediction!(memory,store,frozen,agenda;event=after.event)
                @assert feedback["actual"] == [T.response_class(last(agenda.samples))]
                push!(scores,(;event=feedback["event"],scope=feedback["scope"],member_statuses=[m["status"] for m in feedback["members"]],
                    eligible_designs=length(T.circuit_design_scores(designs)),frozen.value,log_probability=feedback["log_probability"]))
            end
            T.observe_response!(memory,agenda)
            if length(agenda.samples)==cut
                # Close only the actual worker owned by this test before its
                # next real fitting request, then recover from the durable job.
                close(fit)
                T.request_response_model!(memory,fit,agenda,after.event["event_id"],4;store)
                isnothing(memory.job) && continue
                wait(memory.job)
                T.collect_response_model!(memory,store,agenda)
                failed=T.circuit_blob(store,memory.checkpoint_ref)
                @assert all(m->m["status"]=="unfinished",values(failed["members"]))
                @assert isnothing(memory.scope) && failed["id"] in memory.unfinished
                fit=T.ComputeWorker(command)
                T.declare_compute_backend!(fit,"fit","cvc5",["train_circuit","sample_circuit"])
                reboot=T.ResponseLearning()
                status=T.restore_response_artifacts!(reboot,store,agenda,fit;refs=T.response_artifact_refs(memory))
                @assert !isnothing(reboot.ensemble) && "circuit_same_input" in status.resumed
                interrupted=(;job=failed["id"],ref=memory.checkpoint_ref,count=length(failed["members"]),
                    resumed_without_receipt=length(agenda.samples)==cut)
                memory=reboot
            end
        end
        if !isnothing(memory.job)
            wait(memory.job)
            T.collect_response_model!(memory,store,agenda)
        end
        refs = T.response_artifact_refs(memory)
        restored = T.ResponseLearning()
        status = T.restore_response_artifacts!(restored,store,agenda,fit;refs)
        @assert !isempty(scores) && length(memory.evaluations)==length(scores)
        @assert all(r->r["qualification"]=="ordered_recorded_recomputation",values(memory.evaluations))
        @assert status.circuit==:restored && !isnothing(restored.scope)
        @assert restored.evaluations==memory.evaluations
        archived = T.circuit_blob(store,memory.checkpoint_ref)
        report = (;game,source=public,qualification="ordered_offline_recomputation",fit_pid=getpid(fit.process),
            query_pid=getpid(query.process),snapshot=archived["job"]["snapshot"],job=archived["id"],
            concurrent,interrupted,training_events=length(archived["job"]["samples"]),members=length(archived["members"]),scores,status)
        T.atomic_json(T.store_path(store,"readback.json"),report)
        return report
    finally
        close(query)
        close(fit)
    end
end

if abspath(PROGRAM_FILE)==@__FILE__
    result = audit_recorded_circuit(ARGS[1],ARGS[2],ARGS[3];cut=parse(Int,ARGS[4]),limit=parse(Int,ARGS[5]))
    println(T.JSON.json(result))
end
