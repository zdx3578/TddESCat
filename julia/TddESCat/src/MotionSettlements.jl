# A paired validation has two distinct questions: did the first command
# move as predicted, and can the original input be restored at the stated
# cost? Only the second is deferred. Neither is public level advancement.
motion_return_scope(grant)=semantic_hash(["motion-return",grant])
motion_return_key(grant)="motion-payment/"*grant

function motion_request(index,ref)
    isnothing(ref) && return nothing
    previous=scoped_receipt(index,ref)
    return isnothing(previous) ? nothing : get(previous.result,:motion_request,nothing)
end

function motion_obligation!(work,use,answer,part,event,root)
    intent=get(use.origin,:motion_experiment,nothing)
    (isnothing(intent) || intent.phase!=:validate_return || isnothing(answer.admitted)) && return nothing
    grant=answer.admitted
    ref=event["event_id"]
    grant.event==ref==part.event && grant.before==intent.turn==use.before_ref==event["before_ref"] &&
        grant.scope==answer.scope==use.scope && grant.group==part.group &&
        use.participation==part.participation==answer.participation==:dispatch &&
        use.definition.owner==:spatial && use.definition.action==event["action"] &&
        !answer.scope_conflict && answer.source_outside && answer.status==:supported &&
        !isempty(answer.proof_paths) && all(p->p.mode==:replication,answer.proof_paths) ||
        error("Detached reversible experiment")
    part.binding in (:supported,:located) && part.joint==:not_required || return nothing
    reader=use.question
    authority=grant.scope
    proof=grant.id
    scope=motion_return_scope(proof)
    id=scoped_fact_key(ref,semantic_hash([root,scope,reader]))
    fact=(;id,event=ref,sequence=event["sequence"],scope,proof,question=reader,purpose="motion_return",
        reader,part.group,eligible=true,outcome=:awaiting_successor)
    sources=sort!(unique!([ref;String[r for path in answer.proof_paths for r in path.sources]]))
    push!(work,(;fact,reads=sort!(unique([proof;sources]))))
    return (;id,scope,authority,grant=proof,reader,event=ref,root,part.group,sources,intent)
end

function return_judgment(request,use,answer,part,definition,before,after)
    t=definition.target
    m=t.meter_motion
    intent=request.intent
    proposal=use.origin.motion_experiment
    proposal.scope==request.authority && proposal.request==intent && proposal.grant==request.grant &&
        proposal.event==request.event==use.before_ref && use.definition.action==intent.reverse &&
        use.definition.target.role==t.role && use.definition.target.destination==t.binding.point &&
        use.definition.target.binding.point==t.destination && proposal.expected==intent.input-2m.cost &&
        before.action==definition.action && after.action==intent.reverse &&
        use.participation==part.participation==answer.participation==:dispatch ||
        error("Return changed its original action, cost, or role")
    receipt_query_boundary(before,after).history==:continuous && after.state=="NOT_FINISHED" ||
        return (:interrupted,nothing)
    measurement=metered_result(t.role,t.destination,t.binding.point,m,before,after)
    if isnothing(measurement) || length(after.frames)!=1 || isnothing(measurement.observed) ||
            answer.scope_conflict || part.binding==:unread || answer.status==:unread
        return (:unread,measurement)
    end
    matched=part.binding in (:located,:supported) && part.joint==:not_required &&
        answer.status==:supported && measurement.complete && measurement.observed==proposal.expected &&
        control_input_context(definition,after)==definition.context
    return (matched ? :supported : :refuted,measurement)
end

function motion_resolution!(work,index,request,event,root,groups,result,measurement,question)
    ref=event["event_id"]
    prior=index.owners[request.id].origin.fact
    prior.event==request.event==event["before_ref"] && prior.sequence<event["sequence"] &&
        prior.outcome==:awaiting_successor && prior.purpose=="motion_return" &&
        prior.reader==request.reader && prior.proof==request.grant && prior.scope==request.scope ||
        error("Foreign motion predecessor")
    independent=result in (:supported,:refuted) && outside_confirmation_sources(groups,ref,request.sources)
    outcome=!independent && result in (:supported,:refuted) ? :dependent : result
    id=scoped_fact_key(ref,semantic_hash([root,request.id,request.scope]))
    group=confirmation_group(groups,ref)
    fact=merge(prior,(;id,event=ref,sequence=event["sequence"],group,eligible=independent,outcome,resolves=request.id))
    push!(work,(;fact,reads=sort!([request.id,request.grant,ref,request.event])))
    payment=(;id,request=request.id,request.scope,request.authority,request.grant,previous=request.event,event=ref,
        question,measurement,result,independent,outcome)
    existing=get(index.owners,motion_return_key(request.grant),nothing)
    isnothing(existing) || existing.origin.payment==payment || error("Replaced another experiment payment")
    return payment
end

function scoped_motion!(work,index,event,root,groups,contracts,answers,components,before,after)
    previous=motion_request(index,event["before_ref"])
    row=findfirst(c->c.participation==:dispatch,components)
    selected=isnothing(row) ? nothing : components[row]
    use=isnothing(selected) ? nothing : only(c.control_use for c in contracts if c.question==selected.question)
    spatial=!isnothing(use) && use.definition.owner==:spatial && hasproperty(get(use,:origin,nothing),:motion_experiment)
    request=spatial ? motion_obligation!(work,use,answers[use.question],selected,event,root) : nothing
    extra=isnothing(request) ? (;) : (motion_request=request,)
    restoring=spatial && use.origin.motion_experiment.phase==:restore_input
    if isnothing(previous)
        restoring && error("Return without an original validation")
        return extra
    end
    live=active_control_grant(index,previous.authority)
    question=isnothing(selected) ? nothing : selected.question
    result,measurement=if restoring
        definition=index.owners[previous.authority].origin.spatial_use.definition
        return_judgment(previous,use,answers[question],selected,definition,before,after)
    elseif isnothing(live) || live.id!=previous.grant
        (:withdrawn,nothing)
    elseif event["action"]==previous.intent.reverse
        (:suspended,nothing)
    else
        (:switched,nothing)
    end
    payment=motion_resolution!(work,index,previous,event,root,groups,result,measurement,question)
    return merge(extra,(motion_payment=payment,))
end

function record_motion_payment!(knowledge,payment;boundary=nothing)
    key=motion_return_key(payment.grant)
    write_construction_owner!(knowledge,key,(;kind=:motion_payment,payment,boundary);
        reads=sort!([payment.id,payment.event,payment.grant]))
end

function interrupt_motion!(knowledge,event)
    index=knowledge.dependencies
    request=motion_request(index,event["before_ref"])
    isnothing(request) && return nothing
    event["action"]==Dict("id"=>0) || error("Missing RESET boundary")
    work=NamedTuple[]
    payment=motion_resolution!(work,index,request,event,scoped_event_root(event),nothing,:interrupted,nothing,nothing)
    existing=get(index.owners,motion_return_key(payment.grant),nothing)
    isnothing(existing) || return existing.origin.boundary
    updates=publish_scoped_facts!(knowledge,work)
    boundary=(;payment,only(work).fact,updates)
    record_motion_payment!(knowledge,payment;boundary)
    return boundary
end

# Check this read on ranking and before dispatch. The validation of the
# outward motion stays in its own scope even when the return failed.
function motion_return_read(index,grant)
    owner=get(index.owners,motion_return_key(grant.id),nothing)
    isnothing(owner) && return nothing
    p=owner.origin.payment
    p.grant==grant.id && p.authority==grant.scope && p.previous==grant.event &&
        p.scope==motion_return_scope(grant.id) && p.outcome==:supported && p.independent &&
        isdisjoint((p.id,p.request,p.event,p.previous,p.grant,motion_return_key(grant.id)),index.invalid) ||
        return nothing
    state=current_scoped_claim(index,p.scope)
    !isnothing(state) && state.status==:supported && state.proofs==[grant.id] || return nothing
    return (;p.scope,p.grant,p.request,p.previous,p.event,resolution=p.id)
end

function bind_motion_return(index,use,saved)
    experiment=get(saved,:motion_experiment,nothing)
    (isnothing(experiment) || experiment.version<2) && return use
    receipt=motion_return_read(index,use.grant)
    return isnothing(receipt) ? nothing : merge(use,(return_receipt=receipt,))
end

function check_motion_ticket(record,ticket)
    version=get(record,"motion_experiment_version",0)
    version===get(ticket.decision_record,"motion_experiment_version",0) ||
        error("Return experiment protocol changed in storage")
    get(record,"motion_application_version",0)===get(ticket.decision_record,"motion_application_version",0) ||
        error("Motion application protocol changed in storage")
    get(record,"motion_priority_version",0)===get(ticket.decision_record,"motion_priority_version",0) &&
        haskey(record,"motion_priority")==haskey(ticket.decision_record,"motion_priority") &&
        response_digest(get(record,"motion_priority",nothing))==
            response_digest(get(ticket.decision_record,"motion_priority",nothing)) ||
        error("Motion priority owner changed in storage")
    version>=2 || return
    # Compare the original command's exact reader and payment to its one
    # contract owner. Do not copy all contracts into the compact decision.
    function linked(contracts)
        result=NamedTuple[]
        for row in contracts
            use=response_field(row,:control_use,nothing)
            isnothing(use) && continue
            receipt=response_field(use,:return_receipt,nothing)
            isnothing(receipt) && continue
            push!(result,(question=response_field(row,:question),scope=response_field(use,:scope),
                grant=response_field(use,:grant),receipt,application=response_field(use,:application,nothing)))
        end
        return result
    end
    expected=linked(get(record,"question_contracts",()))
    actual=linked(ticket.arbitration.contracts)
    isempty(expected) && isempty(actual) && return
    response_digest(expected)==response_digest(actual) || error("Changed frozen control return contract")
    return
end

function verify_motion_payment(index,payment,boundary,expected)
    key=motion_return_key(payment.grant)
    entry=index.owners[key]
    entry.origin==(;kind=:motion_payment,payment,boundary) &&
        entry.reads==sort!([payment.id,payment.event,payment.grant]) &&
        all(x->key in get(index.readers,x,()),entry.reads) && key ∉ expected ||
        error("Repeated or detached motion payment")
    push!(expected,key)
end

function verify_motion_boundary(store,index,event,expected,counts)
    isnothing(event["before_ref"]) && return
    request=motion_request(index,event["before_ref"])
    path=store_path(store,"attempts",event["command_ref"]*".json")
    recorded=isfile(path) ? get(read_json(path),"motion_interruption",nothing) : nothing
    isnothing(request)==isnothing(recorded) || error("RESET omitted or invented a motion interruption")
    isnothing(request) && return
    work=NamedTuple[]
    payment=motion_resolution!(work,index,request,event,scoped_event_root(event),nothing,:interrupted,nothing,nothing)
    boundary=index.owners[motion_return_key(payment.grant)].origin.boundary
    term=only(work)
    boundary.fact==term.fact && parse_json(JSON.json(boundary))==recorded ||
        error("RESET changed a pending motion")
    verify_motion_payment(index,payment,boundary,expected)
    saved=index.owners[term.fact.id]
    key=scoped_claim_key(term.fact.scope)
    saved.origin.fact==term.fact && saved.reads==term.reads &&
        term.fact.id ∉ expected && term.fact.id in index.owners[key].origin.facts &&
        all(x->term.fact.id in get(index.readers,x,()),term.reads) || error("RESET lost its motion reader")
    push!(expected,term.fact.id,key)
    counts[key]=get(counts,key,0)+1
end

function verify_motion_evidence(index,entry,decision,recorded,event,expected)
    evidence=entry.result
    prior=motion_request(index,event["before_ref"])
    request=get(evidence,:motion_request,nothing)
    payment=get(evidence,:motion_payment,nothing)
    isnothing(prior)==isnothing(payment) || error("Restored motion lost its successor")
    rows=[f for f in evidence.facts if f.purpose=="motion_return"]
    grants=[a for a in get(recorded,"control_qualifications",()) if a["participation"]=="dispatch" &&
        !isnothing(a["admitted"])]
    sealed=nothing
    for a in grants
        saved=get(index.owners[a["scope"]].origin,:spatial_use,nothing)
        !hasproperty(saved,:motion_experiment) && continue
        check=only(c for c in recorded["control_components"] if c["question"]==a["question"])
        check["binding"] in ("located","supported") && check["joint"]=="not_required" || continue
        sealed=a
        !isnothing(request) && request.authority==a["scope"] && request.reader==a["question"] &&
            request.grant==a["admitted"]["id"] && request.intent==saved.motion_experiment &&
            request.event==a["event"]==entry.event && request.root==entry.root &&
            request.scope==motion_return_scope(request.grant) && request.intent.turn==event["before_ref"] &&
            request.id==scoped_fact_key(entry.event,semantic_hash([entry.root,request.scope,request.reader])) &&
            request.sources==sort!(unique!([entry.event;String[r for p in a["proof_paths"] for r in p["sources"]]])) ||
            error("Motion request changed at recovery")
        pending=only(f for f in rows if f.id==request.id)
        pending.outcome==:awaiting_successor && pending.proof==request.grant && pending.reader==request.reader &&
            pending.scope==request.scope && pending.group==request.group && pending.eligible ||
            error("Motion lost its pending fact")
    end
    isnothing(sealed)==isnothing(request) && length(rows)==count(!isnothing,(request,payment)) ||
        error("Changed motion request count")
    if !isnothing(payment)
        verify_motion_payment(index,payment,nothing,expected)
        fact=only(f for f in rows if f.id==payment.id)
        fact.resolves==prior.id==payment.request && fact.scope==prior.scope==payment.scope &&
            fact.proof==payment.grant==prior.grant && fact.outcome==payment.outcome &&
            payment.previous==prior.event && payment.event==event["event_id"] &&
            payment.id==scoped_fact_key(entry.event,semantic_hash([entry.root,prior.id,prior.scope])) &&
            prior.id in index.owners[fact.id].reads || error("Unbound motion resolution")
        if payment.result in (:supported,:refuted,:unread,:interrupted)
            use=only(c["control_use"] for c in decision["question_contracts"] if c["question"]==payment.question)
            use["participation"]=="dispatch" && use["origin"]["motion_experiment"]["grant"]==payment.grant &&
                use["definition"]["action"]==event["action"]==prior.intent.reverse ||
                error("Motion was attributed to the wrong service")
        end
    end
end
