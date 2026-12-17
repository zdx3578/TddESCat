# Native offline diagnostic only. A new build may inspect a historical
# dispatch graph, but must never write a recovery watermark into that run.
# julia --project=julia/TddESCat tests/julia/audit_isolated_settlement.jl PUBLIC FRESH_COPY REPORT.json
using TddESCat
const T=TddESCat

function fingerprint(path)
    pairs=Tuple{String,String}[]
    for (directory,children,files) in walkdir(path)
        @assert !any(islink(joinpath(directory,f)) for f in Iterators.flatten((children,files)))
        for name in files
            file=joinpath(directory,name)
            push!(pairs,(relpath(file,path),T.content_hash_file(file)))
        end
    end
    return T.content_hash(T.JSON.json(sort!(pairs)))
end

function dispatch_graph(store,before,after)
    event=after.event
    from=before.event
    marker=T.read_json(T.store_path(store,"learning","cognitive-journal",from["event_id"]*"-dispatch.json"))
    manifest=T.parse_json(String(T.read_blob(store,marker["manifest"])))
    @assert manifest["changes"]["phase"]=="dispatch"
    @assert manifest["event"]==event["before_ref"]==from["event_id"]
    @assert manifest["response"]==event["dispatch"]["before_response"]==from["response_blob"]
    @assert manifest["sequence"]==from["sequence"]<event["sequence"]
    run=T.unpack_epoch_graph(store,manifest["graph"])["run"]
    ticket=run.ticket
    T.verify_cognitive_decision(store,ticket;verify_storage=true)
    @assert ticket.kind===:action && ticket.before==from["event_id"]
    @assert ticket.decision_sha256==event["dispatch"]["decision_sha256"]
    @assert ticket.item.action==event["action"] && run.state.knowledge.receipt.event==ticket.before
    @assert !haskey(run.state.knowledge.observations,event["event_id"])
    return (;digest=marker["manifest"],manifest,run)
end

function inspect_isolation(store,prior,before,after)
    old=dispatch_graph(store,prior,before)
    current=dispatch_graph(store,before,after)
    @assert old.manifest["build"]==current.manifest["build"]
    @assert current.digest==T.read_json(T.store_path(store,"learning","cognitive-current.json"))["manifest"]
    event=after.event
    failure=T.read_json(T.store_path(store,"learning","cognitive-journal",event["event_id"]*"-ingestion-failure.json"))
    @assert failure["error"]=="A pending confirmation was bypassed" && failure["owner"]=="ingestion"
    @assert failure["event"]==event["event_id"] && failure["response"]==event["response_blob"]
    @assert failure["before"]==before.event["event_id"] && failure["dispatch"]==current.digest
    @assert failure["decision"]==current.run.ticket.decision_sha256
    @assert !isfile(T.store_path(store,"checks",event["command_ref"]*".json"))
    check=T.read_json(T.store_path(store,"checks",before.event["command_ref"]*".json"))
    evidence=check["effect_comparison"]
    @assert check["event_ref"]==before.event["event_id"]==evidence["event"]==evidence["seed"]
    @assert evidence["status"]=="pending" && evidence["stage"]=="seed" && evidence["repeats"]==0
    @assert isnothing(check["repeat_confirmation"]) && isnothing(check["public_relation_feedback"]["feedback"])
    @assert before.observation.action["id"]==7 && T.receipt_query_boundary(prior.observation,before.observation).history==:isolated
    prev=old.run.ticket
    @assert isnothing(prev.comparison) && isnothing(prev.conditional_response)
    memory=old.run.state.effect_comparisons
    orphan=current.run.state.effect_comparisons
    # The isolated intervention itself interrupted a genuine earlier study.
    # Reproduce the ordinary pre-ingestion transition and require the exact
    # already-recorded interrupted group, retaining its full witness.
    if !isnothing(prev.confirmation) && isnothing(prev.certified_repeat)
        group=T.interrupt_effect_confirmation!(old.run.state.confirmations,"intervening_public_event")
        @assert group.origin==prior.event["event_id"]==memory.pending.reads[2]
        @assert T.parse_json(T.JSON.json(group))==
            T.read_json(T.store_path(store,"effect-confirmations",group.origin*".json"))
        memory.pending=nothing
    end
    p=orphan.pending
    @assert isnothing(memory.pending) && !isnothing(p)
    @assert p.stage===:seed && p.reads==[prior.event["event_id"],before.event["event_id"]]
    @assert p.action==T.action_key(before.observation.action) && p.frame==last(prior.observation.frames)
    @assert p.available==prior.observation.available_actions && isempty(p.judgments) && isempty(p.local_checks)
    @assert isempty(p.ancestors) && isempty(p.transfer_candidates) && isempty(p.local_candidates)
    @assert !p.transfer_ready && isnothing(p.contrast) && p.contrast_strength==0
    @assert p.footprint==last(T.confirmation_response(prior.observation,before.observation))
    @assert all(getfield(memory,f)==getfield(orphan,f) for f in fieldnames(T.EffectComparisons) if f!=:pending)
    revised=T.settle_effect_comparison!(memory,prior,before,prev.comparison;
        context=prev.comparison_context,conditional=prev.conditional_response,
        response_window=T.confirmation_window(prev.relation_proposal),
        state_history=get(prev,:effect_history,nothing),remaining=1)
    @assert revised.status===:isolated_observation && isnothing(memory.pending)
    @assert T.parse_json(T.JSON.json(revised.actual))==evidence["actual"]
    @assert all(getproperty(p.response,key)==value for (key,value) in pairs(revised.actual))
    @assert isnothing(current.run.ticket.comparison)
    # Reuse the original next dispatch and all other owners. Only the
    # comparison result above came from recomputing the previous receipt.
    state=merge(current.run.state,(;effect_comparisons=memory))
    return (;old=old.digest,current,revised,state)
end

function offline_ingest(store,config,before,after,trial)
    session=T.read_json(T.store_path(store,"learning","session.json"))
    (;current,state)=trial
    ticket=current.run.ticket
    remaining=config.execution["max_ordinary_actions"]-state.count-1
    @assert iszero(remaining) && config.execution["max_public_commands"]=="unlimited"
    responses=T.ResponseLearning()
    traces=Dict{Symbol,NamedTuple}()
    result=T.with_compute(config) do backends
        T.restore_response_artifacts!(responses,store,state.relations,get(backends,"circuit_python",nothing);
            refs=current.manifest["response_refs"],change_process=T.circuit_change_process(config))
        Base.ScopedValues.with(T.INGESTION_JOIN_REUSE=>Ref{Any}(nothing),T.DISCOVERY_TRACES=>traces) do
            T.ingest_confirmed_intervention!(store,before,after,state,ticket,config,responses,backends;
                frozen=session["frozen"],remaining,elapsed=nothing)
        end
    end
    @assert result.count==state.count+1 && state.knowledge.receipt.event==after.event["event_id"]
    path=T.store_path(store,"checks",after.event["command_ref"]*".json")
    check=T.read_json(path)
    @assert check["event_ref"]==after.event["event_id"] && check["action"]==after.event["action"]
    @assert check["coverage"]["confirmation_group"]==check["repeat_confirmation"]["origin"]==after.event["event_id"]
    return (;step=result.count,check_sha256=T.content_hash_file(path),group=check["coverage"]["confirmation_group"],
        comparison=check["effect_comparison"]["status"],repeat_status=check["repeat_confirmation"]["status"])
end

function study(source,scratch,report)
    @assert !ispath(scratch) && !ispath(report) && !islink(source)
    original=realpath(source)
    @assert !startswith(joinpath(realpath(dirname(abspath(scratch))),basename(scratch)),original*"/")
    @assert !startswith(joinpath(realpath(dirname(abspath(report))),basename(report)),original*"/")
    digest=fingerprint(source)
    cp(source,scratch)
    @assert fingerprint(scratch)==digest
    record=T.with_knowledge_run(scratch) do store
        sources=T.recover_run(store;read_only=true)
        prior,before,after=sources[end-2:end]
        config=T.load_run_config(T.store_path(store,"agent.toml"))
        # Enforce the ordinary build gate first. This standalone comparison
        # trial is not a migration, a recovery, or a continuation of the run.
        rejected=try
            T.recover_cognition(store,sources;build=T.cognitive_build(store,config))
            false
        catch ex
            sprint(showerror,ex)=="Cognitive checkpoint build differs" || rethrow()
            true
        end
        @assert rejected
        trial=inspect_isolation(store,prior,before,after)
        println("checked original receipts and recomputed isolated comparison")
        flush(stdout)
        elapsed=@timed Base.invokelatest(offline_ingest,store,config,before,after,trial)
        @assert T.read_json(T.store_path(store,"learning","cognitive-current.json"))["manifest"]==trial.current.digest
        return (;mode="independent_offline_ingestion_only",production_rejected=rejected,sent=0,
            receipt_count=length(sources),original_manifest=trial.current.digest,previous_dispatch=trial.old,
            previous_event=before.event["event_id"],action=before.event["action"],original_status=:pending,
            revised_status=trial.revised.status,observed_pattern=trial.revised.actual.pattern,
            following_event=after.event["event_id"],following_action=after.event["action"],
            following_response=after.event["response_blob"],following_decision=trial.current.run.ticket.decision_sha256,
            evidence=elapsed.value,time_s=elapsed.time,compile_s=elapsed.compile_time,allocated_bytes=elapsed.bytes)
    end
    @assert fingerprint(original)==digest
    for relative in ("commands","events","predictions","decisions","learning/cognitive-journal")
        @assert fingerprint(joinpath(source,relative))==fingerprint(joinpath(scratch,relative))
    end
    T.atomic_json(report,merge(record,(;script_sha256=T.content_hash_file(@__FILE__),original_sha256=digest)))
    println(T.JSON.json(record))
end

length(ARGS)==3 || error("Expected original, separate fresh copy, and report")
study(ARGS...)
