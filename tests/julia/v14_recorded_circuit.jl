# Ordered recomputation on original signed-in-source Public25 HTTP command and
# receipt archives. No score from this program is a live prospective validation.
include("v14_recorded_click_programs.jl")

function audit_partial_circuit(memory,store,agenda,worker,context,decision,before;intervention=nothing)
    id=T.response_digest(memory.ensemble.job)
    journal=T.read_json(T.circuit_job_path(store,id))["journal"]
    while !isnothing(journal)
        history=T.circuit_blob(store,journal)
        report=T.circuit_blob(store,history["ref"])
        structures=getindex.(report["job"]["structures"],"identity")
        member(i)=get(report["members"],i,Dict())
        missing=[i for i in structures if get(member(i),"status","unfinished")!="conflict" &&
                 get(member(i),"parameter_status",nothing)!="qualified"]
        complete=[i for i in structures if get(member(i),"parameter_status",nothing)=="qualified"]
        if !isempty(missing) && !isempty(complete)
            # Read the actual optimizer journal between member completions.
            partial=T.ResponseLearning()
            partial.schema=memory.schema
            partial.level=memory.level
            partial.observations=memory.observations
            @assert T.activate_circuit!(partial,store,report,history["ref"],agenda,worker)
            designs=T.evaluate_circuit_designs(partial,agenda,context,decision,worker;before_ref=before)
            found=filter(d->any(m->m.forecast["status"]=="supported",d.members),collect(values(designs)))
            if isempty(found)
                journal=history["prior"]
                continue
            end
            for design in found
                @assert isnothing(design.declared_model_information) && isnothing(design.value) &&
                    isnothing(design.comparison_domain) && design.covered_weight<1 && design.uncovered_weight>0
                @assert design.qualification=="supported_subset_with_unresolved_members"
                @assert all(m.forecast["status"]=="unknown" && isnothing(m.posterior_ref)
                    for m in design.members if m.id in missing)
                @assert all(m->m.id in complete,design.covered_members)
                @assert isempty(T.circuit_design_scores(Dict(T.action_key(design.action)=>design)))
                @assert issetequal(structures,[getproperty.(design.members,:id);design.construction_conflicts])
            end
            score=nothing
            if !isnothing(intervention)
                previous,after=intervention
                event=after.event
                @assert previous.event["event_id"]==before==event["before_ref"]
                item=(;action=after.observation.action,rank=0)
                frozen=T.freeze_circuit_prediction(partial,agenda,context,decision,item,worker,before,event["command_ref"],
                                                  designs;provenance="ordered_recorded_recomputation")
                audit=T.RunStore(T.store_path(store,"partial-fit"))
                @assert T.write_blob(audit,T.read_blob(store,history["ref"]))==history["ref"]
                T.atomic_json(T.store_path(audit,"decisions",event["command_ref"]*".json"),(;circuit_prediction=frozen))
                next=deepcopy(agenda)
                T.observe_relations!(next,previous,after,T.observed_effects(previous,after),nothing,NamedTuple[],nothing)
                feedback=T.settle_circuit_prediction!(partial,audit,frozen,next;event)
                @assert feedback["qualification"]=="ordered_recorded_recomputation"
                @assert isnothing(feedback["accuracy"]) && isnothing(feedback["log_probability"]) && !feedback["structure_growth"]
                @assert all(m->m["status"] in ("unknown","out_of_domain"),filter(m->m["id"] in missing,feedback["members"]))
                @assert any(m->m["status"]=="scored",feedback["members"])
                score=(;event=event["event_id"],command=event["command_ref"],prediction=frozen.digest)
            end
            return (;job=id,journal,report=history["ref"],missing,fitted=complete,designs=length(found),score)
        end
        journal=history["prior"]
    end
    return nothing
end

function audit_recorded_circuit(public,destination,host;cut=12,limit=24)
    catalog = T.read_json(joinpath(@__DIR__,"../../config/official-public25-sources.json"))
    game,entries = confirmed_prefix(public,limit,catalog)
    store,agenda,memory = T.RunStore(destination),T.RelationAgenda(),T.ResponseLearning()
    @assert readchomp(Cmd([T.native_python_path(host),"-I","-c","import sys; print(sys.prefix==sys.base_prefix)"]))=="True"
    command = T.native_compute_worker_command(host)
    fit = T.ComputeWorker(command)
    query = T.ComputeWorker(command)
    scores = NamedTuple[]
    concurrent=nothing
    interrupted=nothing
    partial_fit=nothing
    try
        T.declare_compute_backend!(fit,"fit","cvc5",["train_circuit","sample_circuit"])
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
            if isnothing(partial_fit) && !isnothing(memory.ensemble)
                partial_fit=audit_partial_circuit(memory,store,agenda,query,context,decision,ref;
                                                  intervention=(before,after))
            end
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
        @assert !isnothing(partial_fit) && !isnothing(partial_fit.score)
        report = (;game,source=public,qualification="ordered_offline_recomputation",fit_pid=getpid(fit.process),
            query_pid=getpid(query.process),snapshot=archived["job"]["snapshot"],job=archived["id"],
            concurrent,interrupted,partial_fit,training_events=length(archived["job"]["samples"]),members=length(archived["members"]),scores,status)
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
