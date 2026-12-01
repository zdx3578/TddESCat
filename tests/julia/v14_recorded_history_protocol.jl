include("v14_recorded_history.jl")

function replay_history_protocol_contract(replay,destination,host)
    recorded=T.read_json(joinpath(replay,"readback.json"))
    scores=[r for step in recorded["scores"] for r in get(step,"future_tests",[])]
    test=first(r for r in scores if r["status"]=="matched" && length(r["events"])==2)
    template=T.RunStore(replay)
    model_ref=test["model_ref"]
    model=T.circuit_blob(template,model_ref)
    catalog=T.read_json(joinpath(@__DIR__,"../../config/official-public25-sources.json"))
    prefixes=[last(confirmed_prefix(path,48,catalog)) for path in recorded["sources"]]
    worker=T.ComputeWorker(T.native_compute_worker_command(host))
    reports=NamedTuple[]
    try
        T.declare_compute_backend!(worker,"history","cvc5",["learn_history"])
        for run in ("complete","not_selected")
            agenda,memory=T.RelationAgenda(),T.ResponseLearning()
            store=T.RunStore(joinpath(destination,run))
            @assert T.write_blob(store,T.read_blob(template,model_ref))==model_ref
            output=nothing
            for ep in prefixes
                T.begin_relation_attempt!(agenda,nothing)
                for (before,after) in zip(ep,Iterators.drop(ep,1))
                    event=after.event
                    action=event["action"]
                    if action["id"]==0
                        T.begin_relation_attempt!(agenda,nothing)
                        continue
                    end
                    idx=findfirst(==(event["event_id"]),test["events"])
                    prediction=nothing
                    if !isnothing(idx)
                        context=T.relation_context(before.observation)
                        if idx==1
                            memory.spectral=T.history_spectral_record(model)
                            memory.spectral_ref=model_ref
                        end
                        # This contract supplies an explicit choice against the same archived actions.
                        # It never claims the historical policy chose those actions to serve this test.
                        q=T.response_digest((purpose="history_protocol_contract",ticket=test["ticket"]))
                        choose=idx==1 || run=="complete"
                        subject=(nothing,nothing,nothing,nothing,(history=(ticket=test["ticket"],),))
                        choice=(source=choose ? :relation : :base,reason=choose ? "test_history_response" : "recorded_default",question=q,subject)
                        arbitration=(;choice,served=[q])
                        selected_ticket=T.history_dispatch_ticket(arbitration)
                        before_ref=before.event["event_id"]
                        command=event["command_ref"]
                        prediction=T.freeze_history_prediction(memory,agenda,context,action,before_ref,command;selected_ticket)
                        @assert !isnothing(prediction)
                        T.atomic_json(T.store_path(store,"decisions",command*".json"),
                            (;history_prediction=prediction,task_arbitration=arbitration))
                        T.atomic_json(T.store_path(store,"events",event["event_id"]*".json"),event)
                    end
                    T.observe_relations!(agenda,before,after,T.observed_effects(before,after),nothing,NamedTuple[],nothing)
                    T.observe_response!(memory,agenda)
                    if !isnothing(idx)
                        feedback=T.settle_history_prediction!(memory,store,prediction,agenda;event)
                        protocol=only(feedback.protocols)
                        @assert feedback==T.settle_history_prediction!(memory,store,prediction,agenda;event)
                        restored=T.ResponseLearning()
                        refs=T.parse_json(T.JSON.json(T.response_artifact_refs(memory)))
                        T.restore_response_artifacts!(restored,store,agenda,worker;refs)
                        @assert restored.history.protocols==memory.history.protocols
                        @assert restored.history.future_tests==memory.history.future_tests
                        memory=restored
                        if idx==1
                            @assert protocol.status=="continuation"
                            continue
                        end
                        @assert only(feedback.future_tests).status=="matched"
                        @assert protocol.status==(run=="complete" ? "completed" : "deviated")
                        @assert protocol.reason==(run=="complete" ? nothing : "not_selected")
                        @assert isempty(memory.history.future_tests)
                        memory.history.needed=true
                        T.request_history_model!(memory,worker,agenda,event["event_id"],1;priority=true)
                        wait(memory.history.job)
                        T.collect_history_model!(memory,store,agenda)
                        spec=memory.spectral["prospective_identification"]
                        block=only(spec["blocks"])
                        @assert isempty(block["validation_tickets"]) && only(block["training_tickets"])==test["ticket"]
                        @assert only(block["queries"])["status"]=="unknown"
                        record=memory.history.protocols[test["ticket"]].record
                        @assert [r["event"] for r in record["receipts"]]==test["events"]
                        @assert count(r->r["applied"],record["receipts"])==(run=="complete" ? 2 : 1)
                        output=(;mode=run,protocol,identified=block["queries"],refs=T.response_artifact_refs(memory),
                            alignment=record["receipts"])
                        break
                    end
                end
                isnothing(output) || break
            end
            @assert !isnothing(output)
            push!(reports,output)
        end
        recorded_output_scope=haskey(model["spectral"],"output_scope_digest")
        report=(;scope="dispatch_contract_on_original_receipts",replay,model_ref,recorded_output_scope,original_events=test["events"],reports)
        T.atomic_json(joinpath(destination,"readback.json"),report)
        return report
    finally
        close(worker)
    end
end

if abspath(PROGRAM_FILE)==@__FILE__
    r=replay_history_protocol_contract(ARGS...)
    println(T.JSON.json((;r.scope,r.original_events,settled=[x.protocol.status for x in r.reports])))
end
