const PUBLIC_DIAGNOSIS_INTERVAL = 5

function diagnosis_receipts(store,event,steps)
    receipts=Dict{String,Any}[]
    entry=event
    while length(receipts)<steps
        if entry["action"]["id"]!=0
            push!(receipts,entry)
        end
        length(receipts)==steps && break
        before=entry["before_ref"]
        isnothing(before) && error("Window diagnosis lost its confirmed prefix")
        entry=read_json(store_path(store,"events",before*".json"))
        entry["event_id"]==before || error("Window diagnosis changed its confirmed predecessor")
    end
    return reverse!(receipts)
end

function diagnosis_intervention(store,event,state,progress)
    ref=event["event_id"]
    path=store_path(store,"checks",event["command_ref"]*".json")
    result=(;event=ref,command=event["command_ref"],before=event["before_ref"],response=event["response_blob"],
        sequence=event["sequence"],action=event["action"],phases=event["frame_shapes"])
    verdict=get(state.intervention_closure.verdicts,ref,nothing)
    pending=get(progress.open,ref,nothing)
    if !isfile(path) || isnothing(verdict)
        return merge(result,(;verdict=get(something(pending,Dict()),"status",nothing),check=nothing,
            residuals=nothing,qualifications=nothing,goal=nothing))
    end
    raw=read(path)
    check=parse_json(String(copy(raw)))
    check["event_ref"]==ref || error("Window diagnosis found another intervention's check")
    relation=something(get(check,"public_relation_feedback",nothing),Dict())
    coverage=something(get(check,"coverage",nothing),Dict())
    residuals=[(;id=q["id"],window=q["window"],phase=q["phase"],pixels=length(q["points"]),
        old=q["old"],new=q["new"]) for q in get(relation,"residual_questions",())]
    qualifications=[r for r in get(check,"control_qualifications",()) if get(r,"representative",r["question"])==r["question"]]
    return merge(result,(;verdict=verdict.verdict,check=content_hash(raw),residuals,
        public_domain=get(coverage,"domain",nothing),unexplained_pixels=get(coverage,"unexplained_pixels",nothing),
        qualifications,goal=get(check,"policy",nothing),
        effect_queries=get(check,"effect_query_checks",()),history=get(check,"history_prediction_feedback",nothing),
        construction_uses=get(relation,"construction_uses",()),
        construction_feedback=get(check,"window_construction_feedback",nothing)))
end

function diagnosis_construction_requests(state,interventions,window)
    bank=state.knowledge.constructions
    isempty(bank.queue) && return NamedTuple[]
    index=state.knowledge.dependencies
    recent=Set(r.event for r in interventions)
    linked=Dict{String,NamedTuple}()
    repetitions=Dict{String,Dict{String,String}}()
    for ref in recent, id in get(index.readers,ref,())
        owner=get(index.owners,id,nothing)
        isnothing(owner) && continue
        origin=owner.origin
        if origin.kind==:construction_source_use && origin.event==ref
            hits=get!(Dict{String,String},repetitions,origin.task)
            hits[ref]=min(get(hits,ref,id),id)
        end
        origin.kind==:construction_residual && origin.status in (:needs_before_attribute,:blocked_read) || continue
        base=origin.key
        task=get(bank.tasks,base,nothing)
        isnothing(task) && continue
        base in bank.queue || continue
        source=(;kind="retained_input_conflict",id,events=sort!([r.event for r in origin.receipts]))
        choice=(;question=base,catalog=task.front.catalog,scope=task.domain,source)
        prior=get(linked,base,nothing)
        (isnothing(prior) || source.id<prior.source.id) && (linked[base]=choice)
    end
    for (base,hits) in repetitions
        length(hits)>=2 && !haskey(linked,base) && base in bank.queue || continue
        task=bank.tasks[base]
        isempty(task.accepted) || continue
        events=sort!(collect(keys(hits)))
        source=(;kind="repeated_unexplained_read",events,links=[hits[e] for e in events])
        linked[base]=(;question=base,catalog=task.front.catalog,scope=task.domain,source)
    end
    # A request schedules an existing bounded construction slice. It grants
    # neither an expression nor a use of an expression.
    return map(sort!(collect(keys(linked)))) do key
        task=linked[key]
        id=response_digest([task.question,task.catalog,task.scope,task.source])
        (;id,window,owner="construction",task...)
    end
end

function settled_diagnosis_requests(store,progress,old)
    (isnothing(old) || isempty(old["pending_requests"]) || isempty(progress.closed)) && return old
    consumed=NamedTuple[]
    outstanding=Dict(r["id"]=>r for r in old["pending_requests"])
    for finished in progress.closed
        event=read_json(store_path(store,"events",finished.event*".json"))
        check=read_json(store_path(store,"checks",event["command_ref"]*".json"))
        feedback=get(check,"window_construction_feedback",nothing)
        isnothing(feedback) && continue
        id=feedback["id"]
        request=pop!(outstanding,id,nothing)
        isnothing(request) && error("Diagnosis consumed an unavailable construction request")
        push!(consumed,(;id,window=request["window"],event=finished.event,verdict=finished.verdict,proof=finished.proof,
            status=feedback["status"]))
    end
    isempty(consumed) && return old
    retired=sort!(union(String.(old["retired_requests"]),getproperty.(consumed,:id)))
    return merge(old,Dict("pending_requests"=>[outstanding[k] for k in sort!(collect(keys(outstanding)))],
        "retired_requests"=>retired,"last_consumptions"=>consumed))
end

function diagnosis_pressure(interventions)
    residuals=[q for r in interventions if !isnothing(r.residuals) for q in r.residuals]
    scopes=Set((q.window,q.phase,q.old,q.new) for q in residuals)
    controls=[q for r in interventions if !isnothing(r.qualifications) for q in r.qualifications]
    computation=exact_join_window_counts()
    return (cognitive=(;residual_reads=length(residuals),residual_phase_color_domains=length(scopes),
        unread_interventions=count(r->isnothing(r.residuals),interventions)),
        control=(;attempts=length(controls),refuted=count(c->c["status"]=="refuted",controls),
            unread=count(c->c["status"]=="unread",controls)),
        computation)
end

function next_window_diagnosis(store,event,phase,progress,prior,parent,run,release)
    isnothing(progress) && return nothing
    get(run,:diagnosis_version,0)==1 || return nothing
    old=prior===nothing ? nothing : settled_diagnosis_requests(store,progress,get(prior,"self_diagnosis",nothing))
    if !(phase in ("settled","cognitive_timeout","cognitive_failure")) ||
            event["action"]["id"]==0 && progress.counts["N"]>0 && !get(run,:diagnosis_final,false)
        return old
    end
    n=progress.counts["N"]
    prior_step=isnothing(old) ? 0 : old["last_step"]
    final=get(run,:diagnosis_final,false)
    revision=!isnothing(old) && n==prior_step && n>0 && phase=="settled" && old["phase"]!="settled"
    if (!revision && n==prior_step && (n>0 || !final)) || (!final && n%PUBLIC_DIAGNOSIS_INTERVAL!=0)
        return old
    end
    revision && (prior_step=old["start_step"]-1)
    start_ns=time_ns()
    receipts=n==0 ? Dict{String,Any}[] : diagnosis_receipts(store,event,n-prior_step)
    interventions=[diagnosis_intervention(store,e,run.state,progress) for e in receipts]
    first_event=isempty(receipts) ? event["event_id"] : first(receipts)["event_id"]
    last_event=isempty(receipts) ? event["event_id"] : last(receipts)["event_id"]
    game=event["version_refs"]["game"]
    identity=content_hash(codeunits(JSON.json([1,game,first_event,last_event])))
    enabled=get(run,:enforce_ordinary_closure,false)
    proposed=phase=="settled" ? diagnosis_construction_requests(run.state,interventions,identity) : NamedTuple[]
    previous=isnothing(old) ? () : old["pending_requests"]
    retired=Set{String}(isnothing(old) ? () : old["retired_requests"])
    pending=Dict{String,Any}(r["id"]=>r for r in previous if r["id"] ∉ retired)
    for request in proposed
        enabled && request.id ∉ retired && get!(pending,request.id,request)
    end
    ordered=[pending[k] for k in sort!(collect(keys(pending)))]
    pressure=diagnosis_pressure(interventions)
    record=(;schema_version=1,id=identity,game,first_event,last_event,start_step=isempty(receipts) ? 0 : prior_step+1,
        end_step=n,final,phase,raw_cutoff=event["event_id"],parent,source_sequence=event["sequence"],
        cognition=(;progress.confirmed,progress.completed,progress.counts,progress.open),
        knowledge=isnothing(release) ? nothing : (;release.library,release.generation),
        interventions,pressure,proposals=proposed,pending_requests=ordered,
        previous_record=isnothing(old) ? nothing : old["record"], revision,
        frozen=!enabled,collection_ns=Int(time_ns()-start_ns))
    serialized=Vector{UInt8}(codeunits(JSON.json(record)))
    written=time_ns()
    ref=write_blob(store,serialized)
    return (;version=1,start_step=record.start_step,last_step=n,phase,record=ref,window=identity,
        record_bytes=length(serialized),publication_ns=Int(time_ns()-written),pending_requests=ordered,
        retired_requests=sort!(collect(retired)))
end

function active_window_construction_request(store,digest,knowledge,observation,enabled)
    (!enabled || isnothing(digest)) && return nothing
    manifest=parse_json(String(read_blob(store,digest)))
    diagnosis=get(manifest,"self_diagnosis",nothing)
    (isnothing(diagnosis) || !isempty(manifest["cognitive_progress"]["open"])) && return nothing
    domain=trial_domain(observation)
    for request in diagnosis["pending_requests"]
        task=get(knowledge.constructions.tasks,request["question"],nothing)
        (isnothing(task) || task.front.catalog!=request["catalog"] || task.domain!=domain) && continue
        request["question"] in knowledge.constructions.queue || continue
        return request
    end
    return nothing
end

function window_construction_slice(bank,request,feedback)
    original=first(bank.queue)
    isnothing(request) && return popfirst!(bank.queue)
    question=request["question"]
    candidates=copy(bank.queue)
    position=findfirst(==(question),bank.queue)
    if isnothing(position) || bank.tasks[question].front.catalog!=request["catalog"]
        feedback[]=(;id=request["id"],window=request["window"],question,original,
            selected=original,status="stale_construction_scope",catalog=request["catalog"],candidates)
        return popfirst!(bank.queue)
    end
    selected=splice!(bank.queue,position)
    feedback[]=(;id=request["id"],window=request["window"],question,original,selected,
        status=position==1 ? "ordinary_slice_already_due" : "construction_slice_reordered",
        catalog=request["catalog"],candidates)
    return selected
end
