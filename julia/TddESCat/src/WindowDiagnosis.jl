const PUBLIC_DIAGNOSIS_INTERVAL = 5

include("GeneratorPublication.jl")
include("SelfForecast.jl")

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

function diagnosis_intervention(store,event,state,progress;version=1,reference_version=0,observations=nothing)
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
    proof=parse_json(String(read_blob(store,verdict.proof)))
    proof["event"]==ref && proof["verdict"]==verdict.verdict ||
        error("Window diagnosis changed the original adjudication")
    check_digest=proof["check"]
    if reference_version===1
        (;check,answer_count)=read_window_check(path,check_digest,WINDOW_DIAGNOSIS_FIELDS)
    else
        # The legacy format embeds the expanded answers themselves.
        raw=read(path,String)
        content_hash(raw)==check_digest || error("Window diagnosis changed the original adjudication")
        check=parse_json(raw)
    end
    check["event_ref"]==ref || error("Window diagnosis found another intervention's check")
    relation=something(get(check,"public_relation_feedback",nothing),Dict())
    coverage=something(get(check,"coverage",nothing),Dict())
    residuals=[(;id=q["id"],window=q["window"],phase=q["phase"],pixels=length(q["points"]),
        old=q["old"],new=q["new"]) for q in get(relation,"residual_questions",())]
    qualifications=[r for r in get(check,"control_qualifications",()) if get(r,"representative",r["question"])==r["question"]]
    version>=3 && (result=merge(result,(role_withdrawals=get(check,"role_control_withdrawals",()),)))
    if haskey(check,"discovery_offers") || haskey(check,"discovery_obligations") ||
            haskey(check,"discovery_sources") || haskey(relation,"delayed_history") ||
            haskey(check,"generation_withdrawals") || haskey(check,"action_category")
        questions=get(something(get(check,"question_settlement",nothing),Dict()),"questions",())
        offers=get(check,"discovery_offers",())
        settlements=[(;question=q["question"],status=q["status"],reason=q["reason"]) for q in questions
            if any(p->p["question"]==q["question"],offers)]
        discovery=(;offers,settlements,roles=get(check,"discovery_obligations",()),
            history=get(relation,"delayed_history",nothing),sources=get(check,"discovery_sources",()))
        if haskey(check,"generation_withdrawals")
            discovery=merge(discovery,(withdrawals=check["generation_withdrawals"],))
        end
        if haskey(check,"action_category")
            discovery=merge(discovery,(category=check["action_category"],))
        end
        result=merge(result,(;discovery))
    end
    if haskey(check,"abstract_query_obligations")
        result=merge(result,(;abstract_query_obligations=check["abstract_query_obligations"]))
    end
    if haskey(check,"action_object_unit")
        result=merge(result,(;action_object_unit=check["action_object_unit"]))
    end
    if haskey(check,"control_components")
        result=merge(result,(;control_components=check["control_components"]))
    end
    if haskey(check,"control_followup")
        result=merge(result,(;control_followup=check["control_followup"]))
    end
    if !isnothing(observations)
        observations[ref]=check["self_assessment"]
    end
    if haskey(check,"operator_judgment")
        record=check["operator_judgment"]
        get(proof,"window_request_feedback",Dict())["operator"]==record && record["event"]==ref ||
            error("Window changed the adjudicated operator judgment")
        result=merge(result,(operator_judgment=record,))
    end
    learning=get(proof,"learning",nothing)
    if !isnothing(learning) && learning["version"]==2
        learning["event"]==ref || error("Window diagnosis changed the original learning event")
        result=merge(result,(;learning_effects=learning["effects"]))
    end
    if reference_version===1
        # The verdict proof already commits to the exact bytes of the ordered answers.
        answers=get(check,"effect_query_checks",nothing)
        count_answers=answers isa AbstractDict ? checked_verdict_table(check)["count"] :
            !isnothing(answer_count) ? answer_count : error("Missing ordered effect answers")
        result=merge(result,(effect_query_ref=(version=1,check=check_digest,
            field="effect_query_checks",count=count_answers),))
    elseif reference_version===0
        if get(check,"effect_query_checks",nothing) isa AbstractDict
            filename=event["command_ref"]*".json"
            expanded=read_public_decision(store,filename)
            expand_stored_verdicts!(store,filename,check,expanded["effect_declarations"])
        end
        result=merge(result,(effect_queries=get(check,"effect_query_checks",()),))
    else
        error("Unknown window effect reference")
    end
    haskey(check,"scoped_settlement") && (result=merge(result,(scoped_settlement=check["scoped_settlement"],)))
    if haskey(check,"unclaimed")
        evidence=check["unclaimed"]
        missed=evidence["missed"]
        observations=(;open=[(scope=r["scope"],cause=r["cause"]) for r in missed["rows"]],
            unknown=missed["unknown"],reused=length(missed["reused"]),
            read=[(scope=r["scope"],mode=r["mode"],status=r["status"],outside=r["outside"]) for r in evidence["answers"]])
        transfers=[(;scope=r["scope"],result=r["role_rebinding"]) for r in evidence["answers"]
            if haskey(r,"role_rebinding")]
        isempty(transfers) || (observations=merge(observations,(;transfers)))
        result=merge(result,(;observations))
    end
    return merge(result,(;verdict=verdict.verdict,check=check_digest,residuals,
        public_domain=get(coverage,"domain",nothing),unexplained_pixels=get(coverage,"unexplained_pixels",nothing),
        qualifications,goal=get(check,"policy",nothing),
        history=get(check,"history_prediction_feedback",nothing),
        construction_uses=get(relation,"construction_uses",()),
        history_wait=get(check,"window_history_wait",nothing),
        construction_feedback=get(check,"window_construction_feedback",nothing)))
end

# Generate a second question only from a completed preparation and *other*
# purposes with their own live control grants. The extra predicate is legal
# availability of that exact command, never the future validity of its grant.
function diagnosed_preparation(store,row)
    controls=something(row.qualifications,())
    selected=findfirst(r->r["participation"]=="dispatch",controls)
    isnothing(selected) && return nothing
    answer=controls[selected]
    answer["status"]=="supported" && answer["source_outside"] && !answer["scope_conflict"] &&
        get(answer["result"],"preparation",nothing)=="proven" || return nothing
    decision=read_json(store_path(store,"decisions",row.command*".json"))
    a=decision["task_arbitration"]
    choice=a["choice"]
    choice["source"]=="public_goal" && choice["question"]==answer["question"] || return nothing
    use=only(c["control_use"] for c in decision["question_contracts"] if c["question"]==answer["question"])
    d=use["definition"]
    goal=d["target"]["goal"]
    d["owner"]=="public_goal" && use["scope"]==answer["scope"] && d["action"]==row.action ||
        error("Preparation diagnosis lost its original dispatched purpose")
    ready=Set(get(a,"ranking_ready",a["ready"]))
    needs=Dict{String,NamedTuple}()
    for p in a["candidates"]
        u=get(p,"control_use",nothing)
        p["ready"] && p["control"] && p["question"] in ready && !isnothing(u) &&
            u["mode"]=="adopt" && p["action"]!=row.action || continue
        p["source"]=="public_goal" && first(p["subject"])==goal && continue
        needs[p["question"]]=(;question=p["question"],scope=u["scope"],grant=u["grant"],action=p["action"])
    end
    after=row.public_observation.after
    comparable=after["state"]=="NOT_FINISHED" &&
        after["levels_completed"]==row.public_observation.before["levels_completed"] &&
        all(p->!isnothing(p.changed),row.public_observation.phases)
    menu=comparable ? sort(after["available_actions"]) : nothing
    return (;goal,context=response_digest(d["context"]),needs=[needs[k] for k in sort!(collect(keys(needs)))],
        row.event,row.before,row.action,scope=use["scope"],group=answer["group"],menu)
end

function preservation_problem(needs,strategies)
    isempty(strategies) && return (;status="no_success",cover=nothing)
    isempty(needs) && return (;status="no_other_use",cover=nothing)
    all(preservation_readable,strategies) || return (;status="await_readable_menu",cover=nothing)
    losses=[[i for (i,r) in enumerate(needs) if preservation_missing(r,s)] for s in strategies]
    cover=minimal_distinction_cover(losses;sources=[s.event for s in strategies])
    return (;status=cover.status==:covered ? "new_requirement" : "reuse_available",cover)
end

# A second, purely observational use of the converter. It asks which other
# menu entries survive one *paid* transition. It cannot issue a control
# grant, amend a preparation proof, or promote a menu id to a click site.
function menu_transfer(interventions,learned,previous,groups;method_pairs=false,generator=cover_generator(),
                       modifier=nothing,trace_order=false)
    problems=NamedTuple[]
    methods=NamedTuple[]
    prior=nothing
    if !isnothing(previous)
        discovery=get(previous,"discovery",nothing)
        menu=isnothing(discovery) ? nothing : get(discovery,"menu",nothing)
        if !isnothing(menu)
            prior=merge(previous,Dict("preservation_problems"=>menu["problems"],
                "discovery"=>merge(discovery,Dict("methods"=>menu["methods"]))))
        end
    end
    for r in interventions
        view=r.public_observation
        view.after["state"]=="NOT_FINISHED" && all(p->!isnothing(p.changed),view.phases) || continue
        ids=sort!([a for a in view.before["available_actions"] if a in 1:6 && a!=r.action["id"]])
        isempty(ids) && continue
        needs=[(;action=Dict("id"=>a)) for a in ids]
        strategies=[(;r.event,r.before,group=confirmation_group(groups,r.event),
            prior_group=confirmation_group(groups,r.before),menu=sort(view.after["available_actions"]))]
        cohort=response_digest(["menu",r.before,r.event])
        found=discover_preservation(learned,needs,strategies;previous=prior,cohort,method_pairs,generator,modifier,trace_order)
        push!(problems,(;cohort,needs,strategies,found.result...))
        push!(methods,(;cohort,found.audit))
    end
    return (;problems,methods)
end

function diagnosis_preservation_requests(store,interventions,window;learned=nothing,previous=nothing,groups=nothing,method_pairs=false,generator=cover_generator())
    scopes=Dict{String,Vector{NamedTuple}}()
    for row in interventions
        r=diagnosed_preparation(store,row)
        isnothing(r) && continue
        cohort=response_digest([r.goal,r.context,r.needs])
        push!(get!(Vector{NamedTuple},scopes,cohort),r)
    end
    problems=NamedTuple[]
    requests=NamedTuple[]
    methods=NamedTuple[]
    for cohort in sort!(collect(keys(scopes)))
        rows=scopes[cohort]
        (;goal,context,needs)=first(rows)
        strategies=[(;r.event,r.action,r.scope,r.group,r.menu) for r in rows]
        if !isnothing(learned)
            strategies=[(;s...,r.before,prior_group=confirmation_group(groups,r.before)) for (s,r) in zip(strategies,rows)]
        end
        found=discover_preservation(learned,needs,strategies;previous,cohort,method_pairs,generator)
        isnothing(learned) || push!(methods,(;cohort,found.audit))
        solution=found.result
        (;status,cover)=solution
        problem=(;cohort,goal,context,needs,strategies,status,cover)
        push!(problems,problem)
        status=="new_requirement" || continue
        id=response_digest(["preserve_legal_commands",window,problem])
        push!(requests,(;id,window,owner="preservation",goal,context,cohort,requirements=needs[cover.selected]))
    end
    return (;problems,requests,methods)
end

# A postcondition may break an exact tie only. A missing branch, a
# different bound, or an unverified side condition cannot improve rank.
function missing_legal_requirements(needs,menus,states)
    isempty(states) && error("A guaranteed goal lost all successor observations")
    return [k for (k,r) in enumerate(needs) if any(s->r["action"]["id"] ∉ menus[s],states)]
end

function preserving_root_choice(rows,order,counts,leaders,offers,ready,inputs)
    requests=get(inputs,:preservation,())
    isempty(requests) && return nothing
    i=first(order)
    baseline=rows[i]
    root=baseline.goal
    (isnothing(root) || isnothing(root.guaranteed) || root.guaranteed>=inputs.remaining ||
        any(r->!isnothing(r.science) || isnothing(r.goal) || r.goal.domain!=root.domain ||
            isnothing(r.goal.guaranteed),rows)) && return nothing
    tied=filter(order) do j
        row=rows[j]
        p=leaders[row.action]
        row.goal.guaranteed==root.guaranteed && counts[row.action]==counts[baseline.action] &&
            p.source==:public_goal && p.control && get(p,:root_consequence,nothing)==row.goal
    end
    require_comparison=get(inputs,:preservation_feedback_version,1)==1
    (!require_comparison || length(tied)>=2) && i in tied || return nothing
    available=Set((p.question,p.control_use.scope,p.control_use.grant,action_key(p.action)) for p in offers
        if p.question in ready && p.control && hasproperty(p,:control_use) && p.control_use.mode==:adopt)
    for request in requests
        request["goal"]==root.domain.goal_ref || continue
        needs=request["requirements"]
        all(r->(r["question"],r["scope"],r["grant"],action_key(r["action"])) in available,needs) || continue
        proof=inputs.planning_proofs[root.domain.projection]
        menus=Dict(v.id=>v.actions for v in proof.projected_inputs.views)
        readings=map(tied) do j
            row=rows[j]
            states=sort!(unique!([s for b in row.goal.branches for s in b.belief]))
            missing=missing_legal_requirements(needs,menus,states)
            (;row.action,states,missing)
        end
        keep=findfirst(r->isempty(r.missing),readings)
        require_comparison && isnothing(keep) && continue
        winner=isnothing(keep) ? baseline.action : readings[keep].action
        return (;id=request["id"],window=request["window"],baseline=baseline.action,winner,readings,
            predicted=!isnothing(keep))
    end
    return nothing
end

function preservation_outcome(frozen,results,obs,after)
    (;review,request)=frozen
    q=get(results,frozen.question,nothing)
    isnothing(q) && error("A diagnosed preparation lost its control receipt")
    boundary=receipt_query_boundary(obs,after)
    menu=boundary.reason==:continuous && after.state=="NOT_FINISHED" &&
        all(==(boundary.before_size),boundary.sizes) ? after.available_actions : nothing
    missing=isnothing(menu) ? nothing :
        [i for (i,r) in enumerate(request["requirements"]) if r["action"]["id"] ∉ menu]
    status=q.scope_conflict || q.status==:unread || isnothing(missing) ? "unread" :
        q.status==:refuted ? "original_refuted" : get(q.result,:preparation,nothing)!=proven ? "preparation_pending" :
        isempty(missing) ? "preserved" : "lost_availability"
    return (;review.id,review.window,frozen.question,status,missing,review.predicted,
        changed=review.baseline!=review.winner,source_outside=q.source_outside)
end

# Keep predictions conditional on the actual two plans. Only the issued
# one can acquire a menu observation or an independent control result.
function preservation_comparison(frozen,feedback)
    review=frozen.review
    function forecast(action)
        reading=only(filter(r->r.action==action,review.readings))
        return (;action,reading.states,reading.missing)
    end
    return (;version=1,baseline=forecast(review.baseline),selected=forecast(review.winner),
        feedback,unissued_outcome=nothing)
end

# The task catalog identifies reusable work, not the fact that asked for it.
# A scoped claim indexes alternatives. Only retracting a live fact requires
# another reduction of its current image.
function window_scoped_source(index,scope)
    owner=get(index.owners,scoped_claim_key(scope),nothing)
    isnothing(owner) && return nothing
    claim=owner.origin
    claim.kind==:scoped_claim && claim.scope==scope || return nothing
    live=[index.owners[key].origin.fact for key in claim.facts if key ∉ index.invalid]
    isempty(live) && return nothing
    revision=length(live)==length(claim.facts) ? claim.revision :
        scoped_revision(scope,reduce_scoped_facts(live),live)
    isnothing(revision) && return nothing
    events=sort!(unique([r.event for r in live if r.sequence>=revision.since]))
    return (;kind="scoped_use_revision",id=scope,events,revision)
end

function current_window_source(knowledge,request)
    source=request["source"]
    events=source["events"]
    question=request["question"]
    index=knowledge.dependencies
    isempty(events) && return false
    isdisjoint(request_sources(request),index.invalid) || return false
    if source["kind"]=="scoped_use_revision"
        current=window_scoped_source(index,source["id"])
        return !isnothing(current) && current.revision.question==question &&
            response_digest(current.revision)==response_digest(source["revision"]) &&
            issubset(events,current.events)
    elseif source["kind"]=="retained_input_conflict"
        id=source["id"]
        id ∉ index.invalid && haskey(index.owners,id) || return false
        r=index.owners[id].origin
        return r.kind==:construction_residual && r.key==question &&
            r.status in (:needs_before_attribute,:blocked_read) && string(r.status)==source["status"] &&
            r.language==source["language"] && events==sort!([row.event for row in r.receipts])
    elseif source["kind"]=="repeated_unexplained_read"
        links=source["links"]
        length(links)==length(events)>=2 && allunique(events) || return false
        for (id,event) in zip(links,events)
            id ∉ index.invalid && haskey(index.owners,id) || return false
            r=index.owners[id].origin
            r.kind==:construction_source_use && r.task==question && r.event==event || return false
        end
        return true
    end
    return false
end

# A confirmed RESET advances the public sequence without paying an ordinary
# action. This difference also identifies a reset *inside* a five-step window.
function construction_segment_rows(rows,previous_step,segment)
    return [r for (offset,r) in enumerate(rows) if r.sequence-previous_step-offset==segment]
end

function diagnosis_construction_requests(state,interventions,window;verify_sources=false,segment=0)
    bank=state.knowledge.constructions
    isempty(bank.queue) && return NamedTuple[]
    index=state.knowledge.dependencies
    recent=Set(r.event for r in interventions if !verify_sources || !isnothing(r.check))
    linked=Dict{String,NamedTuple}()
    repetitions=Dict{String,Dict{String,String}}()
    revised=Set{String}()
    for ref in recent, id in get(index.readers,ref,())
        verify_sources && (ref in index.invalid || id in index.invalid) && continue
        owner=get(index.owners,id,nothing)
        isnothing(owner) && continue
        origin=owner.origin
        if origin.kind==:construction_source_use && origin.event==ref
            hits=get!(Dict{String,String},repetitions,origin.task)
            hits[ref]=min(get(hits,ref,id),id)
        end
        if origin.kind==:scoped_fact
            id in index.invalid && continue
            fact=origin.fact
            fact.scope in revised && continue
            push!(revised,fact.scope)
            source=window_scoped_source(index,fact.scope)
            isnothing(source) && continue
            verify_sources && isdisjoint(recent,source.events) && continue
            revision=source.revision
            task=get(bank.tasks,revision.question,nothing)
            (isnothing(task) || revision.question ∉ bank.queue) && continue
            candidate=(;question=revision.question,catalog=task.front.catalog,scope=task.domain,source)
            prior=get(linked,revision.question,nothing)
            if isnothing(prior) || prior.source.kind!="scoped_use_revision" ||
                    (revision.since,source.id)<(prior.source.revision.since,prior.source.id)
                linked[revision.question]=candidate
            end
            continue
        end
        origin.kind==:construction_residual && origin.status in (:needs_before_attribute,:blocked_read) || continue
        base=origin.key
        task=get(bank.tasks,base,nothing)
        isnothing(task) && continue
        base in bank.queue || continue
        source=(;kind="retained_input_conflict",id,events=sort!([r.event for r in origin.receipts]))
        if verify_sources
            isdisjoint(recent,source.events) && continue
            source=merge(source,(;status=string(origin.status),origin.language))
        end
        choice=(;question=base,catalog=task.front.catalog,scope=task.domain,source)
        prior=get(linked,base,nothing)
        (isnothing(prior) || prior.source.kind!="scoped_use_revision" && source.id<prior.source.id) && (linked[base]=choice)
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
        source=task.source
        verify_sources && (source=merge(source,(;version=3,segment)))
        identity=!verify_sources && source.kind=="scoped_use_revision" ? (;source.kind,source.id,source.revision) : source
        id=response_digest([task.question,task.catalog,task.scope,identity])
        (;id,window,owner="construction",task...,source)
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

# The same construction queue slot can answer different revision questions.
# Only the queue check is shared across such questions.
function construction_problem(row)
    source=response_field(row,:source)
    return response_digest([response_field(row,:question),response_field(source,:kind),response_field(source,:id)])
end

# Supersede a changed question instead of carrying residuals or a blocked
# proof from a no-longer comparable revision. Repeated reads retain the
# exact use edge per event, not just the event count.
function construction_replaced(prior,candidate,verify_sources)
    isnothing(candidate) && return false
    (candidate.catalog!=prior["catalog"] || response_digest(candidate.scope)!=response_digest(prior["scope"])) &&
        return true
    verify_sources || return false
    old=prior["source"]
    fresh=candidate.source
    issubset(old["events"],fresh.events) || return true
    if fresh.kind=="scoped_use_revision"
        return response_digest(fresh.revision)!=response_digest(old["revision"])
    elseif fresh.kind=="retained_input_conflict"
        return fresh.language!=old["language"] || string(fresh.status)!=old["status"]
    end
    links=Dict(zip(fresh.events,fresh.links))
    return any(links[e]!=id for (e,id) in zip(old["events"],old["links"]))
end

function construction_retry_source(old,candidate,events,verify_sources)
    source=(;kind=old["kind"],events)
    haskey(old,"id") && (source=merge(source,(id=old["id"],)))
    verify_sources || return source
    source=merge(source,(version=3,segment=old["segment"]))
    if source.kind=="scoped_use_revision"
        return merge(source,(revision=old["revision"],))
    elseif source.kind=="retained_input_conflict"
        return merge(source,(status=old["status"],language=old["language"]))
    end
    links=isnothing(candidate) ? Dict(zip(old["events"],old["links"])) :
        Dict(zip(candidate.source.events,candidate.source.links))
    return merge(source,(links=[links[e] for e in events],))
end

# A physical attempt is retired once. Keep only its receipt and original
# residuals per problem. Parent ids lead to earlier immutable windows.
function construction_attempts(proposals,original,previous,bases,consumed,pending,interventions,window,game;
                               verify_sources=false,segment=0)
    prior_waiting=(response_field(entry,:request) for entry in values(previous))
    for request in Iterators.flatten((proposals,original,pending,prior_waiting))
        response_field(request,:owner)=="construction" || continue
        source=response_field(request,:source)
        response_field(source,:version,0)===(verify_sources ? 3 : 0) ||
            error("Construction request belongs to another evidence protocol")
        if verify_sources
            stamp=response_field(source,:segment)
            stamp isa Int && 0<=stamp<=segment || error("Invalid construction segment")
        end
    end
    waiting=Dict{String,Any}(previous)
    inherited=Dict{String,Any}()
    blocked=("public_scope_changed","no_construction_work","stale_construction_scope")
    for result in consumed
        response_field(result,:owner)=="construction" || continue
        # Taking a slice settles that attempt only. Another verified, later
        # observation of the same demand can still justify a new attempt.
        status=response_field(result,:status)
        status in blocked || verify_sources && status in ("ordinary_slice_already_due","construction_slice_reordered") ||
            continue
        id=response_field(result,:id)
        prior=only(r for r in original if r["id"]==id)
        q=construction_problem(prior)
        prior["owner"]=="construction" && response_field(result,:window)==prior["window"] &&
            !haskey(waiting,q) || error("Detached blocked construction attempt")
        waiting[q]=(;request=prior,basis=bases[id],event=response_field(result,:event),proof=response_field(result,:proof),
            status=response_field(result,:status))
    end
    offered=Dict(construction_problem(r)=>r for r in proposals if r.owner=="construction")
    superseded=NamedTuple[]
    if verify_sources
        all(r->r.source.segment==segment,values(offered)) || error("Old construction entered a new segment")
        # Retire only the priority of this physical attempt. Knowledge remains
        # available for a fresh proposal based on a receipt after the reset.
        for (problem,entry) in collect(waiting)
            prior=response_field(entry,:request)
            prior["source"]["segment"]==segment && continue
            push!(superseded,(;prior=prior["id"],replacement=nothing,segment))
            delete!(waiting,problem)
        end
    end
    live=Set{String}()
    for r in pending
        r["owner"]=="construction" || continue
        problem=construction_problem(r)
        fresh=get(offered,problem,nothing)
        if verify_sources && r["source"]["segment"]!=segment
            push!(superseded,(;prior=r["id"],replacement=nothing,segment))
        elseif construction_replaced(r,fresh,verify_sources)
            push!(superseded,(;prior=r["id"],replacement=fresh.id))
        else
            push!(live,problem)
        end
    end
    out=NamedTuple[r for r in proposals if r.owner!="construction"]
    for (problem,request) in offered
        problem ∉ live && !haskey(waiting,problem) && push!(out,request)
    end
    for q in sort!(collect(keys(waiting)))
        q ∉ live || error("Duplicate outstanding construction problem")
        stopped=waiting[q]
        old=response_field(stopped,:request)
        candidate=get(offered,q,nothing)
        if construction_replaced(old,candidate,verify_sources)
            push!(superseded,(;prior=old["id"],replacement=candidate.id))
            push!(out,candidate)
            delete!(waiting,q)
            continue
        end
        isnothing(candidate) && response_field(stopped,:status)!="public_scope_changed" && continue
        # No clock, restart, retry counter or unrelated observation can
        # qualify. The blocking receipt itself is never a fresh observation.
        event=response_field(stopped,:event)
        pos=findfirst(r->r.event==event,interventions)
        later=Iterators.drop(interventions,something(pos,0))
        seen=Set(request_sources(old))
        relevant=isnothing(candidate) || candidate.source.kind!=old["source"]["kind"] ? Set{String}() : Set(request_sources(candidate))
        fresh=String[]
        returned=nothing
        for row in later
            row.event in seen && continue
            isnothing(row.check) && continue
            row.event in relevant && push!(fresh,row.event)
            if isnothing(returned) && response_field(stopped,:status)=="public_scope_changed"
                obs=row.public_observation
                if obs.after["state"]=="NOT_FINISHED" &&
                        old["scope"]==Any[game,obs.after["levels_completed"],last(obs.phases).shape]
                    returned=row.event
                end
            end
        end
        # The action still has to pass the ordinary native demand gate with
        # the live catalog, queue, task and current public domain.
        selected,_=window_demand([(true,!isempty(fresh)),(true,!isnothing(returned))])
        iszero(selected) && continue
        trigger=selected==1 ? sort!(unique!(fresh)) : String[returned]
        reason=selected==1 ? "new_source" : "scope_returned"
        root=get(get(old,"continuation",Dict()),"root",old["id"])
        support=sort!(unique!([collect(seen);event;trigger]))
        id=response_digest(["construction-attempt",root,support])
        events=sort!(unique!(String[old["source"]["events"]...;fresh...]))
        source=construction_retry_source(old["source"],candidate,events,verify_sources)
        inherited[id]=response_field(stopped,:basis)
        continuation=(;root,parent=old["id"],event,proof=response_field(stopped,:proof),
            status=response_field(stopped,:status),reason,trigger,support,
            proposal=selected==1 ? candidate.id : nothing)
        push!(out,(;id,window,owner="construction",question=old["question"],catalog=old["catalog"],
            scope=old["scope"],source,continuation))
        delete!(waiting,q)
    end
    return (;proposals=out,waiting,inherited,superseded=sort!(superseded;by=r->r.prior))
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

function prune_preservation_requests(schedule,interventions)
    revoked=Dict{Tuple{String,String},String}()
    for row in interventions
        for r in Iterators.flatten((something(row.qualifications,()),get(row,:role_withdrawals,())))
            change=get(r,"withdrawal",nothing)
            isnothing(change) || (revoked[(r["scope"],change["grant"])]=row.event)
        end
    end
    kept=Any[]
    removed=NamedTuple[]
    seen=Dict{String,String}()
    for request in schedule.pending_requests
        if response_field(request,:owner)=="preservation"
            id=response_field(request,:id)
            requirements=response_field(request,:requirements)
            key=response_digest([response_field(request,:goal),response_field(request,:context),requirements])
            causes=sort!(unique!([revoked[pair] for r in requirements
                for pair in ((response_field(r,:scope),response_field(r,:grant)),) if haskey(revoked,pair)]))
            if !isempty(causes) || haskey(seen,key)
                push!(removed,(;id,causes,retained=isempty(causes) ? seen[key] : nothing))
                continue
            end
            seen[key]=id
        end
        push!(kept,request)
    end
    retired=sort!(union(schedule.retired_requests,String[r.id for r in removed]))
    return merge(schedule,(pending_requests=kept,retired_requests=retired)),removed
end

function finalized_window_request_feedback(store,finished)
    proof=parse_json(String(read_blob(store,finished.proof)))
    proof["event"]==finished.event && proof["verdict"]==finished.verdict ||
        error("Window request feedback belongs to a different adjudication")
    check_seal=proof["check"]
    blob_path(store,check_seal)
    if haskey(proof,"window_request_feedback")
        summary=proof["window_request_feedback"]
        proof["stage"]=="event_fit" && proof["necessary_complete"]===true && summary["version"] in (1,2,3,4) ||
            error("Invalid window request feedback proof")
        if summary["version"]==4 || summary["version"]==3 && !isnothing(summary["preservation"])
            # Only an addressed comparison needs this second read. Bind
            # both forecasts to their sealed feedback before consumption.
            event=read_json(store_path(store,"events",finished.event*".json"))
            path=store_path(store,"checks",event["command_ref"]*".json")
            check=read_window_check(path,check_seal,WINDOW_FEEDBACK_FIELDS).check
            check["event_ref"]==finished.event && get(check,"preservation_comparison",nothing)==summary["preservation"] &&
                check["operator_judgment"]==summary["operator"] || error("Detached window comparison")
            comparisons=get(summary,"comparisons",Dict())
            if summary["version"]==4
                !isempty(comparisons) && comparisons==check["window_comparisons"] ||
                    error("Window decision changed after settlement")
            end
            function outcome(owner)
                pair=owner=="preservation" ? summary["preservation"] : get(comparisons,owner,nothing)
                feedback=get(check,"window_"*owner*"_feedback",nothing)
                item=window_feedback_outcome(feedback)
                if owner=="preservation"
                    (isnothing(pair) ? isnothing(item) : feedback==pair["feedback"]) ||
                        error("Detached preservation comparison")
                else
                    item==window_feedback_outcome(summary[owner]) || error("Changed window request outcome")
                    if summary["version"]==4
                        isnothing(item)==isnothing(pair) || error("Incomplete window decision")
                        isnothing(item) || (item==window_feedback_outcome(pair) && pair["event"]==finished.event &&
                            pair["owner"]==owner && pair["window"]==feedback["window"]) ||
                            error("Wrong window decision binding")
                    end
                end
                return isnothing(pair) ? item : merge(item,(comparison=pair,))
            end
            return (;construction=outcome("construction"),history=outcome("history"),preservation=outcome("preservation"))
        end
        return (;construction=window_feedback_outcome(summary["construction"]),
            history=window_feedback_outcome(summary["history"]),
            preservation=window_feedback_outcome(get(summary,"preservation",nothing)))
    end
    event=read_json(store_path(store,"events",finished.event*".json"))
    path=store_path(store,"checks",event["command_ref"]*".json")
    check=read_window_check(path,check_seal,WINDOW_FEEDBACK_FIELDS).check
    check["event_ref"]==finished.event || error("Window request feedback found another intervention's check")
    return summarize_window_request_feedback(check)
end

function settled_diagnosis_requests(store,progress,old;preservation_feedback_version=0)
    (isnothing(old) || isempty(old["pending_requests"])) && return old
    consumed=NamedTuple[]
    outstanding=Dict(r["id"]=>r for r in old["pending_requests"])
    length(outstanding)==length(old["pending_requests"]) || error("Duplicate window request")
    if any(r->r["owner"] in ("construction","history","preservation"),values(outstanding))
        for finished in progress.closed
            summary=finalized_window_request_feedback(store,finished)
            for (owner,feedback) in (("construction",summary.construction),("history",summary.history),
                    ("preservation",get(summary,:preservation,nothing)))
                isnothing(feedback) && continue
                id=feedback.id
                if preservation_feedback_version==1 && owner=="preservation" && feedback.status in ("unread","preparation_pending")
                    get(get(outstanding,id,Dict()),"owner",nothing)==owner ||
                        error("Pending preparation has no live preservation request")
                    continue
                end
                request=pop!(outstanding,id,nothing)
                !isnothing(request) && request["owner"]==owner || error("Diagnosis consumed an unavailable request")
                item=(;id,window=request["window"],owner,event=finished.event,
                    verdict=finished.verdict,proof=finished.proof,status=feedback.status)
                if hasproperty(feedback,:comparison)
                    if owner!="preservation"
                        pair=feedback.comparison
                        pair["window"]==request["window"] && pair["sources"]==request_sources(request) &&
                            pair["before_outside"]===(pair["before"] ∉ pair["sources"]) ||
                            error("Window comparison borrowed other discovery evidence")
                    end
                    item=merge(item,(;feedback.comparison))
                end
                push!(consumed,item)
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
    return merge(old,Dict("pending_requests"=>[r for r in old["pending_requests"] if haskey(outstanding,r["id"])],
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

"""Order only new comparable construction work. Receipts sharing a group count once."""
# Only the residuals actually visible at discovery can promote that request.
# Across a restart retain their finite domains, never an ordinal or a rank.
function residual_basis(request,by_event)
    refs=sort!(unique([ref for ref in response_field(response_field(request,:source),:events)
                       if haskey(by_event,ref)]))
    return Dict(ref=>isnothing(by_event[ref]) ? nothing :
        sort!(unique([(q.window,q.phase,q.old,q.new) for q in by_event[ref]])) for ref in refs)
end

function route_window_requests(schedule,interventions,pressure,groups,window;previous=nothing,inherited=Dict())
    requests=Any[schedule.pending_requests...]
    ids()=String[response_field(r,:id) for r in requests]
    original=ids()
    evidence=NamedTuple[]
    by_event=Dict(r.event=>r.residuals for r in interventions)
    positions=Int[]
    ranked=Dict{String,NamedTuple}()
    retained=Dict{String,Any}()
    carry=!isnothing(previous)
    for (pos,request) in pairs(requests)
        response_field(request,:owner)=="construction" || continue
        source=response_field(request,:source)
        id=response_field(request,:id)
        fresh=response_field(request,:window)==window
        if fresh
            basis=residual_basis(request,by_event)
            if haskey(inherited,id)
                prior=inherited[id]
                issubset(keys(prior),response_field(source,:events)) || error("Detached earlier residuals")
                basis=merge(prior,basis)
            end
        else
            carry || continue
            haskey(previous,id) || error("Missing earlier construction evidence")
            basis=previous[id]
            issubset(keys(basis),response_field(source,:events)) || error("Crossed construction evidence")
        end
        retained[id]=basis
        refs=sort!(collect(keys(basis)))
        usable=filter(ref->!isempty(something(basis[ref],())),refs)
        witnesses=sort!(unique(String[g for ref in usable for g in (confirmation_group(groups,ref),) if !isnothing(g)]))
        missing=filter(ref->isnothing(basis[ref]) || isnothing(confirmation_group(groups,ref)),refs)
        domains=Set(Tuple(q) for ref in usable for q in basis[ref])
        row=(;id,events=usable,groups=witnesses,missing,domains=length(domains))
        push!(evidence,carry ? merge(row,(;origin=response_field(request,:window))) : row)
        kind=response_field(source,:kind)
        # A saved JSON scope is an array, a fresh scope is a tuple.
        scope=response_digest(response_field(request,:scope))
        haskey(ranked,id) && error("Duplicate window request")
        due=fresh && !haskey(inherited,id) ? pressure.cognitive.residual_reads>0 : !isempty(domains)
        ranked[id]=(;kind,scope,domains,groups=witnesses,missing=!isempty(missing),pressure=due,
            ready=due && !isempty(witnesses) && isempty(missing))
        push!(positions,pos)
    end
    names=original[positions]
    order,trace=residual_request_order([ranked[k] for k in names])
    requests[positions]=requests[positions[order]]
    moves=NamedTuple[(;before=names[a],preferred=names[b],reason="more_independent_residual_groups")
                     for (a,b) in trace]
    routing=(;version=carry ? 2 : 1,original,evidence,moves,ordered=ids())
    result=merge(schedule,(;pending_requests=requests))
    carry && (result=merge(result,(construction_evidence=retained,)))
    return result,routing
end

function discovery_window(interventions)
    return [(;r.event,r.action,r.verdict,observed=get(r,:discovery,nothing),
        delayed_gaps=[(;goal=o["goal"],state=o["gap"]["state"],other=o["gap"]["other"],
            future=o["gap"]["query"]["future"]) for o in get(r,:abstract_query_obligations,())
            if o["gap"]["reason"]=="no_public_distinguishing_command" && haskey(o["gap"]["query"],"future")])
        for r in interventions]
end

Base.@nospecializeinfer function next_window_diagnosis(store,event,phase,progress,prior,parent,@nospecialize(run),release)
    isnothing(progress) && return nothing
    version=get(run,:diagnosis_version,0)
    version in (1,2,3) || return nothing
    old=prior===nothing ? nothing : settled_diagnosis_requests(store,progress,get(prior,"self_diagnosis",nothing);
        preservation_feedback_version=get(run,:preservation_feedback_version,0))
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
    reference_version=get(run,:window_effect_reference_version,0)
    observations=get(run,:self_forecast_version,0) in (1,2) ? Dict{String,Any}() : nothing
    interventions=[diagnosis_intervention(store,e,run.state,progress;version,reference_version,observations) for e in receipts]
    first_event=isempty(receipts) ? event["event_id"] : first(receipts)["event_id"]
    last_event=isempty(receipts) ? event["event_id"] : last(receipts)["event_id"]
    game=event["version_refs"]["game"]
    identity=content_hash(codeunits(JSON.json([1,game,first_event,last_event])))
    enabled=get(run,:enforce_ordinary_closure,false)
    pressure=diagnosis_pressure(interventions)
    carry=get(run,:window_carry_version,0)
    verify_sources=carry===3
    segment=verify_sources ? event["sequence"]-n : 0
    eligible=verify_sources ? construction_segment_rows(interventions,prior_step,segment) : interventions
    proposed=NamedTuple[]
    problems=NamedTuple[]
    discovery=nothing
    forecast_parent=nothing
    if phase=="settled"
        if version>=3
            # Freeze the committed parent before either preservation solve. No
            # proposal or comparison from this window can change those calls.
            lineage=if get(run,:generator_lineage_version,0)===GENERATOR_LINEAGE_VERSION &&
                    get(run,:recursive_discovery_version,0)==7 && enabled
                active_lineage(ref->parse_json(String(read_blob(store,ref))),run.state.generator,
                    run.state.confirmations.seen,run.state.knowledge.dependencies.invalid,game)
            end
            lookup_reader=if !isnothing(lineage) && get(run,:cover_reader_version,0)===COVER_READER_VERSION
                @timed reader_context(ref->parse_json(String(read_blob(store,ref))),lineage,run.state.generator,
                    run.state.knowledge.dependencies.invalid)
            end
            reader=isnothing(lookup_reader) ? nothing : lookup_reader.value
            learned=if get(run,:recursive_discovery_version,0)>=1 && enabled
                excluded=[r.event for r in interventions]
                get(run,:recursive_discovery_version,0)>=4 && append!(excluded,[r.before for r in interventions])
                sources=available_discovery_sources(run.state.knowledge.dependencies,excluded;
                    groups=run.state.confirmations.seen)
                fold=isnothing(reader) || isnothing(reader.proof) ? nothing : reader
                discover_cover_method(sources;reader=fold)
            end
            previous=if get(run,:recursive_discovery_version,0)>=2 && !isnothing(learned) &&
                         learned.status==:generated && !isnothing(old) && !revision
                parse_json(String(read_blob(store,old["record"])))
            end
            method_pairs=get(run,:method_pair_version,0)===METHOD_PAIR_VERSION && !isnothing(learned)
            parent_generator=isnothing(lineage) ? cover_generator() : lineage.generator
            if !isnothing(observations)
                isnothing(lineage) && error("Missing self-forecast lineage")
                forecast_parent=parent_generator.definition
            end
            frozen_modifier=if !isnothing(lineage) && get(run,:cover_modifier_version,0)===COVER_MODIFIER_VERSION
                @timed modifier_state(lineage,run.state.generator,run.state.knowledge.dependencies.invalid)
            end
            modifier=isnothing(frozen_modifier) || isempty(frozen_modifier.value.active.claims) ? nothing :
                frozen_modifier.value.active.program
            invention=diagnosis_preservation_requests(store,interventions,identity;learned,previous,method_pairs,generator=parent_generator,
                groups=isnothing(learned) ? nothing : run.state.confirmations.seen)
            if !isnothing(learned)
                generator_enabled=get(run,:recursive_discovery_version,0)==7
                discovery=(;version=generator_enabled ? 5 : 4,learning=learned.status,sources,invention.methods,
                    obligations=discovery_window(interventions))
                if get(run,:recursive_discovery_version,0)>=4
                    factors_version=get(run,:method_factor_version,0)
                    trace_order=factors_version in (1,2) && !isnothing(frozen_modifier)
                    menu=menu_transfer(interventions,learned,previous,run.state.confirmations.seen;
                        method_pairs,generator=parent_generator,modifier,trace_order)
                    discovery=merge(discovery,(;menu))
                    method_pairs && (discovery=merge(discovery,(method_pair_version=METHOD_PAIR_VERSION,)))
                    if generator_enabled
                        scope=(;game,window=identity,revision,cutoff=event["event_id"])
                        inputs=generator_inputs(sources,interventions)
                        generator=generator_diagnosis(store,run,scope,learned,sources,interventions,
                            Iterators.flatten((invention.problems,menu.problems)),progress.open;lineage,inputs)
                        discovery=merge(discovery,(;generator))
                        if !isnothing(reader)
                            effort=@timed reader_revision(lineage,reader,inputs.observed,run.state.confirmations.seen,
                                run.state.knowledge.dependencies.invalid,scope,progress.open;
                                derive=get(run,:reader_derivation_version,0)===READER_DERIVATION_VERSION)
                            price=(elapsed_ns=compression_ns(effort)+compression_ns(lookup_reader),
                                allocated=effort.bytes+lookup_reader.bytes)
                            discovery=merge(discovery,(reader_revision=merge(effort.value,(;price)),))
                        end
                        if !isnothing(frozen_modifier)
                            lookup=(elapsed_ns=compression_ns(frozen_modifier),allocated=frozen_modifier.bytes)
                            revised=modifier_diagnosis(menu,lineage,frozen_modifier.value,run.state.generator,
                                run.state.knowledge.dependencies.invalid,scope,progress.open,lookup;all_pending=factors_version===2)
                            discovery=merge(discovery,(modifier=revised,))
                            if trace_order
                                factors=method_factors(menu,learned,parent_generator,revised,run.state.generator,
                                    run.state.knowledge.dependencies.invalid;version=factors_version)
                                discovery=merge(discovery,(;factors))
                            end
                        end
                    end
                end
            end
            problems=invention.problems
            append!(proposed,invention.requests)
        end
        append!(proposed,diagnosis_construction_requests(run.state,eligible,identity;verify_sources,segment))
        append!(proposed,diagnosis_history_requests(store,get(run.state,:relations,nothing),interventions,identity))
        append!(proposed,exact_join_window_proposals(identity))
    end
    retry=carry>=2
    waiting=retry && !isnothing(old) ? old["construction_waiting"] : Dict{String,Any}()
    inherited=Dict{String,Any}()
    superseded=NamedTuple[]
    scheduling=proposed
    if retry
        pending=isnothing(old) ? () : old["pending_requests"]
        consumed=isnothing(old) ? () : get(old,"last_consumptions",())
        original=if any(r->response_field(r,:owner)=="construction",consumed)
            parse_json(String(read_blob(store,old["record"])))["pending_requests"]
        else
            ()
        end
        bases=isnothing(old) ? Dict() : old["construction_evidence"]
        attempts=construction_attempts(proposed,original,waiting,bases,consumed,pending,
            phase=="settled" ? eligible : (),identity,game;verify_sources,segment)
        scheduling=attempts.proposals
        (;waiting,inherited,superseded)=attempts
    end
    if !isempty(superseded)
        retired=sort!(unique!([old["retired_requests"];[r.prior for r in superseded]]))
        old=merge(old,Dict("retired_requests"=>retired))
    end
    schedule=schedule_window_diagnoses(store,old,scheduling,enabled)
    retry && (schedule=merge(schedule,(;construction_waiting=waiting)))
    verify_sources && (schedule=merge(schedule,(construction_segment=segment,)))
    removed=NamedTuple[]
    if version>=3 && phase=="settled"
        schedule,removed=prune_preservation_requests(schedule,interventions)
    end
    routing=nothing
    prior_basis=if carry>=1
        isnothing(old) ? Dict{String,Any}() : old["construction_evidence"]
    end
    if !isnothing(discovery)
        schedule,routing=route_window_requests(schedule,eligible,pressure,run.state.confirmations.seen,identity;
            previous=prior_basis,inherited)
    elseif !isnothing(prior_basis)
        schedule=merge(schedule,(construction_evidence=prior_basis,))
    end
    record=(;schema_version=version,id=identity,game,first_event,last_event,start_step=isempty(receipts) ? 0 : prior_step+1,
        end_step=n,final,phase,raw_cutoff=event["event_id"],parent,source_sequence=event["sequence"],
        cognition=(;progress.confirmed,progress.completed,progress.counts,progress.open),
        knowledge=isnothing(release) ? nothing : (;release.library,release.generation),
        interventions,pressure,proposals=proposed,pending_requests=schedule.pending_requests,history_admission_version=2,
        previous_consumptions=isnothing(old) ? () : get(old,"last_consumptions",()),
        previous_record=isnothing(old) ? nothing : old["record"], revision,
        frozen=!enabled,collection_ns=Int(time_ns()-start_ns))
    retry && (record=merge(record,(;construction_superseded=superseded)))
    version>=3 && (record=merge(record,(;preservation_problems=problems,preservation_retirements=removed)))
    isnothing(discovery) || (record=merge(record,(;discovery,request_routing=routing)))
    if !isnothing(forecast_parent)
        model=self_forecast_publication(record,observations,run.state.confirmations.seen,
            run.state.knowledge.dependencies.invalid,forecast_parent;version=run.self_forecast_version)
        isnothing(model) || (record=merge(record,(self_forecast=model,)))
    end
    serialized=JSON.json(Vector{UInt8},record)
    written=time_ns()
    ref=write_blob(store,serialized)
    return (;version,start_step=record.start_step,last_step=n,phase,record=ref,window=identity,
        record_bytes=length(serialized),publication_ns=Int(time_ns()-written),request_order_version=1,schedule...)
end

function available_window_requests(store,digest,enabled)
    (!enabled || isnothing(digest)) && return ()
    manifest=parse_json(String(read_blob(store,digest)))
    diagnosis=get(manifest,"self_diagnosis",nothing)
    (isnothing(diagnosis) || !isempty(manifest["cognitive_progress"]["open"])) && return ()
    requests=diagnosis["pending_requests"]
    haskey(diagnosis,"construction_segment") || return requests
    segment=manifest["sequence"]-manifest["cognitive_progress"]["counts"]["N"]
    # A reset is committed immediately, while the next diagnosis can still
    # be several ordinary receipts away.
    return [r for r in requests if r["owner"]!="construction" ||
        r["source"]["segment"]==diagnosis["construction_segment"]==segment]
end

# Validate before collapsing equal queue columns, then again when the
# selected slice is actually consumed. Admission transfers no permission.
function current_window_work(knowledge,request,task)
    source=get(request,"source",nothing)
    version=response_field(something(source,(;)),:version,0)
    version===0 && return true
    version===3 || error("Unknown construction source protocol")
    (isnothing(knowledge) || isnothing(task)) && return false
    request["question"]==get(task,:base_question,nothing) &&
        response_digest(task.domain)==response_digest(request["scope"]) || return false
    # An accepted program can itself be the subject of a scoped failure.
    # Only a repeated unexplained reading requires a still empty answer.
    source["kind"]=="repeated_unexplained_read" && !isempty(task.accepted) && return false
    return !isnothing(current_output_task(knowledge,task;restart=true)) && current_window_source(knowledge,request)
end

function active_window_construction_request(requests,knowledge,observation;record=nothing)
    tasks=[r for r in requests if r["owner"]=="construction"]
    isempty(tasks) && return nothing
    domain=trial_domain(observation)
    key=response_digest(domain)
    available=Set(knowledge.constructions.queue)
    rows=NTuple{6,Bool}[]
    owners=Int[]
    checked=Dict{Tuple{String,String,String,Bool},Int}()
    # Keep only the inputs actually inspected. An alias shares the queue
    # lookup, never its source proof, selected service or publication.
    evidence=NamedTuple[]
    for (i,request) in pairs(tasks)
        # Equal eligibility columns use the first ranked witness. Neither
        # its proof nor its later consumption belongs to the other requests.
        scope=response_digest(request["scope"])
        retry=haskey(request,"continuation")
        slot=(request["question"],request["catalog"],scope,retry)
        if haskey(checked,slot)
            isnothing(record) || push!(evidence,(id=request["id"],alias=checked[slot]))
            continue
        end
        task=get(knowledge.constructions.tasks,request["question"],nothing)
        if !current_window_work(knowledge,request,task)
            isnothing(record) || push!(evidence,(id=request["id"],live=false))
            continue
        end
        checked[slot]=i
        current=!retry || get(request["source"],"version",0)===3 ||
            (!isnothing(task) && isempty(task.accepted) && !isnothing(current_output_task(knowledge,task;restart=true)))
        if !isnothing(record)
            present=isnothing(task) ? nothing : (catalog=task.front.catalog,scope=task.domain)
            push!(evidence,(;id=request["id"],live=true,current,present,queued=request["question"] in available))
        end
        push!(rows,(current,scope==key,!isnothing(task),!isnothing(task) && task.front.catalog==request["catalog"],
            !isnothing(task) && task.domain==domain,request["question"] in available))
        push!(owners,i)
    end
    count_work!("window_construction_requests",length(tasks))
    count_work!("window_construction_checks",length(rows))
    index,_=window_demand(rows)
    selected=index==0 ? nothing : tasks[owners[index]]
    if !isnothing(record)
        record["window_construction_gate"]=(;version=1,evidence,selected=isnothing(selected) ? nothing : selected["id"])
    end
    return selected
end

function active_window_history_request(requests,relations,observation,context;routing_version=1)
    tasks=[r for r in requests if r["owner"]=="history"]
    any(r->r["context"]==context,tasks) || return nothing
    receipt=relation_receipt(observation,context)
    index,_=window_demand([(r["context"]==context,r["context"]==context && r["receipt"]==receipt) for r in tasks])
    index==0 && return nothing
    visited=Set(key for (before,key) in keys(relations.visits) if before==context)
    return (;request=tasks[index],visited,routing_version)
end

function window_construction_slice(bank,request,feedback;knowledge=nothing)
    original=first(bank.queue)
    isnothing(request) && return popfirst!(bank.queue)
    question=request["question"]
    candidates=copy(bank.queue)
    position=findfirst(==(question),bank.queue)
    current=!isnothing(position) && bank.tasks[question].front.catalog==request["catalog"] &&
        current_window_work(knowledge,request,bank.tasks[question])
    chosen,disposition=construction_slice(length(candidates),position,current)
    if disposition==1
        feedback[]=(;id=request["id"],window=request["window"],question,original,
            selected=original,status="stale_construction_scope",catalog=request["catalog"],candidates)
        return popfirst!(bank.queue)
    end
    selected=splice!(bank.queue,chosen)
    feedback[]=(;id=request["id"],window=request["window"],question,original,selected,
        status=disposition==2 ? "ordinary_slice_already_due" : "construction_slice_reordered",
        catalog=request["catalog"],candidates)
    return selected
end
