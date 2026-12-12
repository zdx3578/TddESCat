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

function diagnosis_public_observation(store,event)
    previous=read_json(store_path(store,"events",event["before_ref"]*".json"))
    before=parse_json(String(read_blob(store,previous["response_blob"])))
    after=parse_json(String(read_blob(store,event["response_blob"])))
    original=last(before["frame"])
    final=last(after["frame"])
    aligned=before["guid"]==after["guid"] && before["game_id"]==after["game_id"] &&
        before["state"]=="NOT_FINISHED" && before["levels_completed"]==after["levels_completed"] &&
        get(after,"full_reset",false)!==true
    shape(frame)=(length(frame),length(first(frame)))
    phases=NamedTuple[]
    for (index,frame) in enumerate(after["frame"])
        aligned &= shape(original)==shape(frame)
        changed=aligned ? sum(count(p->p[1]!=p[2],zip(a,b)) for (a,b) in zip(original,frame)) : nothing
        restored=if aligned && shape(original)==shape(final)
            sum(count(p->p[1]!=p[2] && p[1]==p[3],zip(a,b,c)) for (a,b,c) in zip(original,frame,final))
        else
            nothing
        end
        held=isnothing(changed) ? nothing : prod(shape(frame))-changed
        push!(phases,(;phase=index-1,shape=collect(shape(frame)),changed,held,returned_by_final=restored))
    end
    fields=("state","levels_completed","win_levels","available_actions")
    return (before=Dict(k=>get(before,k,nothing) for k in fields),
            after=Dict(k=>get(after,k,nothing) for k in fields),phases)
end

function diagnosis_intervention(store,event,state,progress;version=1)
    ref=event["event_id"]
    path=store_path(store,"checks",event["command_ref"]*".json")
    result=(;event=ref,command=event["command_ref"],before=event["before_ref"],response=event["response_blob"],
        sequence=event["sequence"],action=event["action"],phases=event["frame_shapes"])
    if version>=2
        result=merge(result,(;public_observation=diagnosis_public_observation(store,event)))
    end
    verdict=get(state.intervention_closure.verdicts,ref,nothing)
    pending=get(progress.open,ref,nothing)
    if !isfile(path) || isnothing(verdict)
        return merge(result,(;verdict=get(something(pending,Dict()),"status",nothing),check=nothing,
            residuals=nothing,qualifications=nothing,goal=nothing))
    end
    raw=read(path,String)
    check_digest=content_hash(raw)
    check=parse_json(raw)
    check["event_ref"]==ref || error("Window diagnosis found another intervention's check")
    relation=something(get(check,"public_relation_feedback",nothing),Dict())
    coverage=something(get(check,"coverage",nothing),Dict())
    residuals=[(;id=q["id"],window=q["window"],phase=q["phase"],pixels=length(q["points"]),
        old=q["old"],new=q["new"]) for q in get(relation,"residual_questions",())]
    qualifications=[r for r in get(check,"control_qualifications",()) if get(r,"representative",r["question"])==r["question"]]
    if haskey(check,"abstract_query_obligations")
        result=merge(result,(;abstract_query_obligations=check["abstract_query_obligations"]))
    end
    if haskey(check,"action_object_unit")
        result=merge(result,(;action_object_unit=check["action_object_unit"]))
    end
    proof=parse_json(String(read_blob(store,verdict.proof)))
    proof["event"]==ref && proof["check"]==check_digest && proof["verdict"]==verdict.verdict ||
        error("Window diagnosis changed the original adjudication")
    learning=get(proof,"learning",nothing)
    if !isnothing(learning) && learning["version"]==2
        learning["event"]==ref || error("Window diagnosis changed the original learning event")
        result=merge(result,(;learning_effects=learning["effects"]))
    end
    return merge(result,(;verdict=verdict.verdict,check=check_digest,residuals,
        public_domain=get(coverage,"domain",nothing),unexplained_pixels=get(coverage,"unexplained_pixels",nothing),
        qualifications,goal=get(check,"policy",nothing),
        effect_queries=get(check,"effect_query_checks",()),history=get(check,"history_prediction_feedback",nothing),
        construction_uses=get(relation,"construction_uses",()),
        history_wait=get(check,"window_history_wait",nothing),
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

history_diagnosis_scope(request) = response_digest(["history-priority-review",
    response_field(request,:context),response_field(request,:receipt),response_field(request,:action_id)])

function history_diagnosis_traces(request)
    return sort!(unique([response_digest(response_field(r,:actions)) for r in response_field(request,:source)]))
end

function diagnosis_history_requests(store,relations,interventions,window)
    isnothing(relations) && return NamedTuple[]
    recent=@view relations.samples[max(1,end-length(interventions)):end]
    samples=Dict(relation_ref(row)=>row for row in recent)
    cohorts=Dict{Tuple{String,String,Int},Vector{NamedTuple}}()
    for row in interventions
        value=get(row,:history,nothing)
        (isnothing(value) || row.verdict!="L" || !isnothing(value["model_ref"])) && continue
        any(q->q.window=="indexed",row.residuals) || continue
        completed=Set(p["ticket"] for p in get(value,"protocols",()) if p["status"]=="completed")
        isempty(completed) && continue
        decision=read_json(store_path(store,"decisions",row.command*".json"))
        offer=get(get(get(decision,"public_relation_task",Dict()),"obligation",Dict()),"history",Dict())
        ticket=get(offer,"ticket",nothing)
        (ticket in completed && get(offer,"window",0)==2 && !isnothing(get(offer,"probe",nothing)) &&
            isnothing(get(offer,"controlled_requirement",nothing))) || continue
        for t in get(value,"future_tests",())
            t["ticket"]==ticket && t["status"]=="matched" && length(t["events"])==2 && last(t["events"])==row.event || continue
            evidence=[get(samples,ref,nothing) for ref in t["events"]]
            any(isnothing,evidence) && continue
            a,b=evidence
            scope=(a.context,a.receipt,a.effects.action["id"])
            a.context==a.next_context==b.context==b.next_context && a.receipt==b.receipt &&
                a.effects.action["id"]==b.effects.action["id"] && b.effects.before_id==relation_ref(a) || continue
            cohort=get!(Vector{NamedTuple},cohorts,scope)
            actions=[action_key(s.effects.action) for s in evidence]
            any(r->!isdisjoint(r.events,t["events"]) || r.actions==actions,cohort) && continue
            push!(cohort,(;ticket,events=t["events"],actions))
        end
    end
    proposals=NamedTuple[]
    for ((context,receipt,action_id),source) in sort!(collect(cohorts);by=first)
        length(source)>=2 || continue
        request=(;window,owner="history",context,receipt,action_id,source,version=2)
        id=response_digest([history_diagnosis_scope(request),history_diagnosis_traces(request)])
        push!(proposals,(;id,request...))
    end
    return proposals
end

function diagnosed_history_traces(store,old)
    known=Dict{String,Set{String}}()
    isnothing(old) && return known
    if haskey(old,"history_traces")
        return Dict{String,Set{String}}(scope=>Set{String}(traces) for (scope,traces) in old["history_traces"])
    end
    # An older checkpoint only retained request IDs. Its published windows
    # contain the frozen traces of the requests that actually entered the queue.
    ref=get(old,"record",nothing)
    while !isnothing(ref)
        record=parse_json(String(read_blob(store,ref)))
        for request in record["pending_requests"]
            request["owner"]=="history" || continue
            union!(get!(Set{String},known,history_diagnosis_scope(request)),history_diagnosis_traces(request))
        end
        ref=record["previous_record"]
    end
    return known
end

function schedule_window_diagnoses(store,old,proposed,enabled)
    previous=isnothing(old) ? () : old["pending_requests"]
    retired=Set{String}(isnothing(old) ? () : old["retired_requests"])
    pending=Dict{String,Any}(r["id"]=>r for r in previous if r["id"] ∉ retired)
    history_traces=diagnosed_history_traces(store,old)
    history_pending=Set(history_diagnosis_scope(r) for r in values(pending) if r["owner"]=="history")
    for request in proposed
        enabled && request.id ∉ retired && !haskey(pending,request.id) || continue
        if request.owner=="history"
            scope=history_diagnosis_scope(request)
            scope in history_pending && continue
            traces=history_diagnosis_traces(request)
            known=get!(Set{String},history_traces,scope)
            issubset(traces,known) && continue
            union!(known,traces)
            push!(history_pending,scope)
        end
        pending[request.id]=request
    end
    return (pending_requests=[pending[k] for k in sort!(collect(keys(pending)))],
        retired_requests=sort!(collect(retired)),
        history_traces=Dict(scope=>sort!(collect(traces)) for (scope,traces) in history_traces))
end

function finalized_window_request_feedback(store,finished)
    proof=parse_json(String(read_blob(store,finished.proof)))
    proof["event"]==finished.event && proof["verdict"]==finished.verdict ||
        error("Window request feedback belongs to a different adjudication")
    check_seal=proof["check"]
    blob_path(store,check_seal)
    if haskey(proof,"window_request_feedback")
        summary=proof["window_request_feedback"]
        proof["stage"]=="event_fit" && proof["necessary_complete"]===true && summary["version"]===1 ||
            error("Invalid window request feedback proof")
        return (;construction=window_feedback_outcome(summary["construction"]),
            history=window_feedback_outcome(summary["history"]))
    end
    event=read_json(store_path(store,"events",finished.event*".json"))
    raw=read(store_path(store,"checks",event["command_ref"]*".json"),String)
    content_hash(raw)==check_seal || error("Window request feedback differs from the original check seal")
    check=parse_json(raw)
    check["event_ref"]==finished.event || error("Window request feedback found another intervention's check")
    return summarize_window_request_feedback(check)
end

function settled_diagnosis_requests(store,progress,old)
    (isnothing(old) || isempty(old["pending_requests"])) && return old
    consumed=NamedTuple[]
    outstanding=Dict(r["id"]=>r for r in old["pending_requests"])
    if any(r->r["owner"] in ("construction","history"),values(outstanding))
        for finished in progress.closed
            summary=finalized_window_request_feedback(store,finished)
            for (owner,feedback) in (("construction",summary.construction),("history",summary.history))
                isnothing(feedback) && continue
                id=feedback.id
                request=pop!(outstanding,id,nothing)
                !isnothing(request) && request["owner"]==owner || error("Diagnosis consumed an unavailable request")
                push!(consumed,(;id,window=request["window"],owner,event=finished.event,
                    verdict=finished.verdict,proof=finished.proof,status=feedback.status))
            end
        end
    end
    ledger=COMPRESSION_RUN[]
    if !isnothing(ledger) && any(r->r["owner"]=="computation",values(outstanding))
        joins=ledger.exact_joins
        feedback=lock(() -> copy(joins.window_feedback),ledger.lock)
        for r in sort!(collect(values(outstanding));by=r->r["id"])
            r["owner"]=="computation" || continue
            id=r["id"]
            if haskey(feedback,id)
                push!(consumed,merge(feedback[id],(;owner="computation")))
                delete!(outstanding,id)
            elseif r["generation"]!=joins.generation
                push!(consumed,(;id,window=r["window"],owner="computation",status="physical_process_restarted"))
                delete!(outstanding,id)
            end
        end
    end
    isempty(consumed) && return old
    retired=sort!(union(String.(old["retired_requests"]),getproperty.(consumed,:id)))
    unpublished=[get(old,"last_consumptions",())...;consumed]
    return merge(old,Dict("pending_requests"=>[outstanding[k] for k in sort!(collect(keys(outstanding)))],
        "retired_requests"=>retired,"last_consumptions"=>unpublished))
end

function exact_join_window_proposals(window)
    ledger=COMPRESSION_RUN[]
    isnothing(ledger) && return NamedTuple[]
    return lock(ledger.lock) do
        joins=ledger.exact_joins
        candidates=NamedTuple[]
        for row in values(ledger.choices)
            row.consumer=="exact-relation-join" && row.status=="materialized" && row.paired_trials>=2 || continue
            get(row,:shared_output_material,false) && !isnothing(row.operands.context) || continue
            ref=row.operands.context.sha256
            id=semantic_hash(["exact-join-window-review",joins.generation,row.scope,row.dependency,ref])
            haskey(joins.window_feedback,id) && continue
            haskey(joins.window_reviews,(row.scope,row.dependency)) && continue
            next_paired_use=nextpow(2,row.uses+1)
            prior_cost_ns=row.baseline_ns+row.alternative_ns+row.verification_ns
            push!(candidates,(;id,window,owner="computation",joins.generation,row.scope,row.dependency,
                certificate=ref,row.operands,row.paired_trials,next_paired_use,prior_cost_ns,issued_after=joins.ordinal))
        end
        isempty(candidates) && return candidates
        sort!(candidates;by=r->(-r.prior_cost_ns,r.scope,r.dependency))
        return [first(candidates)]
    end
end

function activate_exact_join_window_requests!(diagnosis)
    ledger=COMPRESSION_RUN[]
    (isnothing(ledger) || isnothing(diagnosis)) && return nothing
    pending=response_field(diagnosis,:pending_requests)
    isempty(pending) && return nothing
    lock(ledger.lock) do
        joins=ledger.exact_joins
        for r in pending
            response_field(r,:owner)=="computation" && response_field(r,:generation)==joins.generation || continue
            request=(; (field=>response_field(r,field) for field in
                (:id,:window,:scope,:dependency,:certificate,:operands,:paired_trials,:next_paired_use,:issued_after))...)
            haskey(joins.window_feedback,request.id) && continue
            get!(joins.window_reviews,(request.scope,request.dependency),request)
        end
    end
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
    version=get(run,:diagnosis_version,0)
    version in (1,2) || return nothing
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
    interventions=[diagnosis_intervention(store,e,run.state,progress;version) for e in receipts]
    first_event=isempty(receipts) ? event["event_id"] : first(receipts)["event_id"]
    last_event=isempty(receipts) ? event["event_id"] : last(receipts)["event_id"]
    game=event["version_refs"]["game"]
    identity=content_hash(codeunits(JSON.json([1,game,first_event,last_event])))
    enabled=get(run,:enforce_ordinary_closure,false)
    proposed=NamedTuple[]
    if phase=="settled"
        append!(proposed,diagnosis_construction_requests(run.state,interventions,identity))
        append!(proposed,diagnosis_history_requests(store,get(run.state,:relations,nothing),interventions,identity))
        append!(proposed,exact_join_window_proposals(identity))
    end
    schedule=schedule_window_diagnoses(store,old,proposed,enabled)
    pressure=diagnosis_pressure(interventions)
    record=(;schema_version=version,id=identity,game,first_event,last_event,start_step=isempty(receipts) ? 0 : prior_step+1,
        end_step=n,final,phase,raw_cutoff=event["event_id"],parent,source_sequence=event["sequence"],
        cognition=(;progress.confirmed,progress.completed,progress.counts,progress.open),
        knowledge=isnothing(release) ? nothing : (;release.library,release.generation),
        interventions,pressure,proposals=proposed,pending_requests=schedule.pending_requests,history_admission_version=2,
        previous_consumptions=isnothing(old) ? () : get(old,"last_consumptions",()),
        previous_record=isnothing(old) ? nothing : old["record"], revision,
        frozen=!enabled,collection_ns=Int(time_ns()-start_ns))
    serialized=JSON.json(Vector{UInt8},record)
    written=time_ns()
    ref=write_blob(store,serialized)
    return (;version,start_step=record.start_step,last_step=n,phase,record=ref,window=identity,
        record_bytes=length(serialized),publication_ns=Int(time_ns()-written),schedule...)
end

function available_window_requests(store,digest,enabled)
    (!enabled || isnothing(digest)) && return ()
    manifest=parse_json(String(read_blob(store,digest)))
    diagnosis=get(manifest,"self_diagnosis",nothing)
    (isnothing(diagnosis) || !isempty(manifest["cognitive_progress"]["open"])) && return ()
    return diagnosis["pending_requests"]
end

function active_window_construction_request(requests,knowledge,observation)
    domain=trial_domain(observation)
    for request in requests
        request["owner"]=="construction" || continue
        task=get(knowledge.constructions.tasks,request["question"],nothing)
        (isnothing(task) || task.front.catalog!=request["catalog"] || task.domain!=domain) && continue
        request["question"] in knowledge.constructions.queue || continue
        return request
    end
    return nothing
end

function active_window_history_request(requests,relations,observation,context;routing_version=1)
    for request in requests
        request["owner"]=="history" && request["context"]==context || continue
        request["receipt"]==relation_receipt(observation,context) || continue
        visited=Set(key for (before,key) in keys(relations.visits) if before==context)
        return (;request,visited,routing_version)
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
