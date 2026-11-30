include("v14_recorded_click_programs.jl")

function audit_recorded_history(paths,destination,host,limit)
    catalog=T.read_json(joinpath(@__DIR__,"../../config/official-public25-sources.json"))
    prefixes=[last(confirmed_prefix(path,limit,catalog)) for path in paths]
    @assert allunique(first(ep).observation.guid for ep in prefixes)
    store=T.RunStore(destination)
    agenda,memory=T.RelationAgenda(),T.ResponseLearning()
    @assert readchomp(Cmd([T.native_python_path(host),"-I","-c","import sys; print(sys.prefix==sys.base_prefix)"]))=="True"
    worker=T.ComputeWorker(Cmd([host,"-I","-m","tddesc_compute.worker"]))
    scores=NamedTuple[]
    artifacts=NamedTuple[]
    try
        T.declare_compute_backend!(worker,"history","cvc5",["learn_history"])
        for (attempt,ep) in enumerate(prefixes)
            T.begin_relation_attempt!(agenda,nothing)
            for (before,after) in zip(ep,Iterators.drop(ep,1))
                if after.observation.action["id"]==0
                    T.begin_relation_attempt!(agenda,nothing)
                    continue
                end
                context=T.relation_context(before.observation)
                p=T.freeze_history_prediction(memory,agenda,context,after.observation.action,before.event["event_id"],
                    after.event["command_ref"];provenance="ordered_recorded_recomputation")
                T.observe_relations!(agenda,before,after,T.observed_effects(before,after),nothing,NamedTuple[],nothing)
                score=T.settle_history_prediction!(memory,store,p,agenda;event=after.event)
                if !isnothing(score)
                    @assert score==T.settle_history_prediction!(memory,store,p,agenda;event=after.event)
                    push!(scores,score)
                end
                T.observe_response!(memory,agenda)
            end
            cut=T.relation_ref(last(agenda.samples))
            T.request_history_model!(memory,worker,agenda,cut,4;priority=true)
            if !isnothing(memory.history.job)
                wait(memory.history.job)
                T.collect_history_model!(memory,store,agenda)
                spec=memory.spectral
                @assert !isnothing(spec)
                @assert isdisjoint(spec["training_events"],spec["validation_events"])
                queries=spec["tests"]
                multi=filter(q->length(q["steps"])>1,queries)
                for q in multi
                    @assert issubset(q["source"]["events"],spec["training_events"])
                end
                rows=spec["matrix"]
                for row in rows, c in row["cells"]
                    @assert c["opportunities"]==c["matched"]+c["mismatched"]==length(unique(c["opportunity_events"]))
                    @assert c["missing_continuation"]==0 || isnothing(c["observed_probability"])
                end
                push!(artifacts,(;cut,ref=memory.history_ref,rpni=!isnothing(memory.history.model),
                    tests=length(queries),multi_step=length(multi),research=spec["status"],reason=get(spec,"reason",nothing),
                    actual_counterexamples=length(memory.history.counterexamples),rows=length(rows)))
            end
        end
        @assert !isempty(artifacts)
        report=(;sources=paths,games=length(paths),ordinary=length(agenda.samples),artifacts,scores,
            provenance="ordered_recorded_recomputation")
        T.atomic_json(T.store_path(store,"readback.json"),report)
        return report
    finally
        close(worker)
    end
end

if abspath(PROGRAM_FILE)==@__FILE__
    r=audit_recorded_history(ARGS[4:end],ARGS[1],ARGS[2],parse(Int,ARGS[3]))
    println(T.JSON.json((;r.ordinary,r.artifacts,frozen_checked=length(r.scores))))
end
