# One actual primary service can promise one successor. Keep the request on
# the immutable original receipt, including when no constructed port exists.
control_service_scope(reader,target)=semantic_hash(["control-service",reader,target])

scoped_payment_key(request)="scoped-payment/"*request

function scoped_receipt(index,event)
    link=get(index.owners,"scoped-receipt/"*event,nothing)
    isnothing(link) && return nothing
    entry=index.owners[scoped_root_key(link.origin.sequence)].origin
    entry.event==event && entry.sequence==link.origin.sequence || error("Foreign predecessor in control ledger")
    return entry
end

function scoped_control_services!(work,contracts,answers,components,services,event,root,link;boundaries=false)
    request=nothing
    for c in components
        c.participation==:dispatch || continue
        a=answers[c.question]
        use=only(r.control_use for r in contracts if r.question==c.question)
        a.scope==use.scope==c.scope && a.event==c.event==event["event_id"] &&
            use.participation==a.participation==:dispatch && use.grant==a.grant &&
            use.before_ref==event["before_ref"] && use.definition.action==event["action"] ||
            error("Control service lost its original dispatch")
        grant=use.grant
        valid=c.binding in (:supported,:located,:not_required) && c.joint in (:supported,:not_required) &&
            !a.scope_conflict && a.source_outside && !isempty(a.proof_paths)
        if !isnothing(grant)
            reader=c.question
            outcome=only(r.outcome for r in services[reader].roles if r.purpose=="control")
            outcome==:immediate_target_supported && (outcome=valid ? :supported : :unread)
            # A scoped receipt is proof of what was paid even after the
            # authority is retired. A subsequent grant cannot change it.
            proof=semantic_hash([grant.id,root,reader])
            scope=control_service_scope(reader,c.scope)
            id=scoped_fact_key(c.event,semantic_hash([proof,scope]))
            fact=(;id,c.event,sequence=event["sequence"],scope,proof,question=reader,purpose="control",reader,
                c.group,eligible=valid,outcome)
            push!(work,(;fact,reads=sort!(unique!([c.event,grant.event,proof]))))
        end
        isnothing(c.request) && continue
        isnothing(request) && !isnothing(link) || error("Ambiguous or missing primary goal request")
        target=use.definition.target
        use.definition.owner==:public_goal && link.event==c.event && link.goal==target.goal &&
            link.scope==c.scope && link.status==a.status && link.next_action==c.continuation ||
            error("Continuation changed its reader, target or command")
        purpose=isnothing(grant) ? "control_validation" : "control"
        reader=c.question
        id=semantic_hash([root,link.root_command,reader,c.scope,link.goal,purpose])
        sources=String[c.event]
        isnothing(grant) || push!(sources,grant.event)
        for path in a.proof_paths
            append!(sources,path.sources)
        end
        sort!(unique!(sources))
        edges=sort!([r.fact.id for r in work if r.fact.reader==reader && r.fact.purpose=="control" &&
            r.fact.outcome==:awaiting_successor])
        status=boundaries && c.progress!=:unchanged && c.continuation_status==:pending ?
            :boundary : c.continuation_status
        request=(;id,root,reader,purpose,link,target.goal_action,c.group,
            grant=isnothing(grant) ? nothing : grant.id,command=event["command_ref"],status,valid,sources,edges)
    end
    isnothing(request)==isnothing(link) || error("Goal plan has no matching paid service")
    return request
end

function native_goal_permission(index,prior;boundary=false)
    rows=Tuple[]
    while true
        request=get(prior.result,:request,nothing)
        isnothing(request) && error("Detached goal permissions")
        head=(prior.sequence,authority_id(prior.event),authority_id(request.id),authority_id(request.link.root_command))
        if boundary
            push!(rows,(head...,0,0,0,0,1))
            break
        end
        grant=isnothing(request.grant) ? nothing : active_control_grant(index,request.link.scope)
        paid=get(prior.result,:payment,nothing)
        linked=!isnothing(paid) && paid.result==:continued
        push!(rows,(head...,authority_id(request.grant),isnothing(grant) ? 0 : authority_id(grant.id),
            linked ? authority_id(paid.previous) : 0,linked ? authority_id(paid.request) : 0,0))
        linked || break
        parent=scoped_receipt(index,paid.previous)
        !isnothing(parent) && parent.sequence<prior.sequence || error("Detached or cyclic goal permissions")
        prior=parent
    end
    answer=authority_request(21,rows).reply
    length(answer)==2 && answer[1]==21 && answer[2] in 0:2 || error("Invalid native goal permission")
    (nothing,"goal_permission_withdrawn","goal_boundary_or_unavailable")[answer[2]+1]
end

function blocked_goal_reason(index,event)
    prior=scoped_receipt(index,event)
    isnothing(prior) && return nothing
    request=get(prior.result,:request,nothing)
    isnothing(request) && return nothing
    if goal_authority_active()
        return native_goal_permission(index,prior;boundary=request.status in (:boundary,:suspended))
    end
    request.status in (:boundary,:suspended) && return "goal_boundary_or_unavailable"
    return current_goal_permission(index,event) ? nothing : "goal_permission_withdrawn"
end

function current_goal_permission(index,event)
    prior=scoped_receipt(index,event)
    isnothing(prior) && return true # pre-protocol, or an unlearned evaluation
    isnothing(get(prior.result,:request,nothing)) && return true
    goal_authority_active() && return isnothing(native_goal_permission(index,prior))
    while true
        request=get(prior.result,:request,nothing)
        isnothing(request) && return true
        if !isnothing(request.grant)
            grant=active_control_grant(index,request.link.scope)
            !isnothing(grant) && grant.id==request.grant || return false
        end
        paid=get(prior.result,:payment,nothing)
        (isnothing(paid) || paid.result!=:continued) && return true
        parent=scoped_receipt(index,paid.previous)
        !isnothing(parent) && parent.sequence<prior.sequence && parent.result.request.id==paid.request &&
            parent.result.request.link.root_command==request.link.root_command || error("Detached goal permissions")
        prior=parent
    end
end

# The final command must be selected by the offered question. An unchanged
# progress counter on an intermediate preparation is not a failed goal.
function measured_goal_payment(request,paid,contracts,controls,components,next)
    link=request.link
    paid.disposition==:issued || return paid.disposition
    link.status==:supported && link.feedback in ("achieved","supported") && request.status==:pending &&
        !isnothing(paid.offer) && paid.offer.question==paid.question && paid.offer.ready && paid.offer.voting &&
        paid.action==paid.offer.action==link.next_action || error("Unselected goal successor")
    matches=[c for c in components if c.question==paid.question && c.participation==:dispatch]
    length(matches)==1 || return :unread
    c=only(matches)
    answer=controls[c.question]
    use=only(r.control_use for r in contracts if r.question==c.question)
    target=use.definition.target
    terminal=link.feedback=="achieved"
    c.event==paid.event && c.scope==use.scope && use.definition.owner==:public_goal &&
        target.goal==link.goal && target.goal_action==request.goal_action &&
        target.operation==(terminal ? "apply_public_goal_producer" : "regress_public_goal") &&
        c.progress==paid.progress || error("Continuation paid a different goal")
    if terminal
        paid.action==request.goal_action && isnothing(next) || error("Goal ended on the wrong action")
        paid.progress==:unread || answer.result.advanced===(paid.progress==:advanced) ||
            error("Goal result contradicts public progress")
    else
        !isnothing(next) && next.link.root_command==link.root_command && next.reader==paid.question ||
            error("Issued preparation lost its remaining suffix")
    end
    if goal_authority_active()
        progress=paid.progress==:unread ? 0 : paid.progress==:advanced ? 1 : 2
        binding=c.binding in (:located,:not_required) ? 1 : goal_verdict(c.binding)
        joint=c.joint==:not_required ? 1 : goal_verdict(c.joint)
        return native_goal_outcome((2,Int(terminal),goal_verdict(answer.status),progress,binding,joint,Int(answer.scope_conflict)))
    end
    if terminal
        paid.progress==:unread && return :unread
        answer.status==:supported && paid.progress!=:advanced && error("Goal result contradicts public progress")
    end
    answer.scope_conflict && return :conflict
    (answer.status==:refuted || c.binding==:refuted || c.joint==:refuted) && return :refuted
    (answer.status==:supported && c.binding in (:supported,:not_required,:located) &&
        c.joint in (:supported,:not_required)) || return :unread
    return terminal ? :supported : :continued
end

function scoped_goal_payment!(work,index,event,root,groups,contracts,controls,components,offer,paid,next)
    prior=scoped_receipt(index,event["before_ref"])
    request=isnothing(prior) ? nothing : get(prior.result,:request,nothing)
    if isnothing(request)
        isnothing(paid) && isnothing(offer) || error("Orphaned control follow-up")
        return nothing
    end
    !isnothing(offer) && !isnothing(paid) || error("Missing control follow-up")
    link=request.link
    ref=event["event_id"]
    prior.root==request.root && prior.sequence<event["sequence"] && prior.event==paid.previous==link.event &&
        offer.link==link && offer.offer==paid.offer && offer.reason==paid.reason &&
        paid.scope==link.scope && paid.root_command==link.root_command && paid.next_action==link.next_action &&
        paid.action==event["action"] && paid.event==ref || error("Stale or foreign control follow-up")
    result=measured_goal_payment(request,paid,contracts,controls,components,next)
    group=confirmation_group(groups,ref)
    independent=paid.disposition==:issued && request.valid && !isnothing(group) &&
        outside_confirmation_sources(groups,ref,request.sources) &&
        haskey(controls,paid.question) && controls[paid.question].source_outside
    id=semantic_hash([request.id,link.event,link.scope,ref,root])
    settled=get(index.owners,scoped_payment_key(request.id),nothing)
    !isnothing(settled) && (settled.origin.event!=ref || settled.origin.id!=id) &&
        error("Goal already paid by a different successor")
    resolutions=resolve_pending_goal!(work,index,prior,event,groups,group,result,independent)
    return (;id,request=request.id,previous=link.event,event=ref,request.reader,link.scope,paid.question,
        paid.disposition,paid.progress,result,independent,resolutions)
end

function resolve_pending_goal!(work,index,prior,event,groups,group,result,independent)
    ref=event["event_id"]
    link=prior.result.request.link
    resolutions=NamedTuple[]
    # Chase only the actual continued suffix. The earlier root is not
    # credited for a payment made by a replacement plan for the same goal.
    source=prior
    separate=independent
    chain=String[ref]
    while result!=:continued
        push!(chain,source.event)
        pending=source.result.request
        separate=separate && outside_confirmation_sources(groups,ref,pending.sources)
        if pending.purpose=="control" && !isempty(pending.edges)
            affected=String[]
            by_id=Dict(f.id=>f for f in source.result.facts)
            for key in pending.edges
                original=by_id[key]
                original.event==source.event && original.reader==pending.reader && original.purpose=="control" &&
                    original.outcome==:awaiting_successor || error("A successor cannot replace a different use")
                edge=semantic_hash([pending.id,key,original.scope,ref])
                eligible=original.eligible && separate
                outcome=result==:supported && !eligible ? :dependent : result
                fact=merge(original,(;id=scoped_fact_key(ref,edge),event=ref,sequence=event["sequence"],
                    group,eligible,outcome,resolves=key))
                reads=sort!(unique!([chain;key;original.proof]))
                push!(work,(;fact,reads))
                push!(affected,fact.id)
            end
            stop=result==:refuted
            push!(resolutions,(;request=pending.id,event=source.event,pending.reader,scope=pending.link.scope,
                pending.grant,independent=separate,stop,affected))
        end
        previous=get(source.result,:payment,nothing)
        (isnothing(previous) || previous.result!=:continued) && break
        separate &= previous.independent
        ancestor=scoped_receipt(index,previous.previous)
        !isnothing(ancestor) && ancestor.sequence<source.sequence &&
            ancestor.result.request.id==previous.request &&
            ancestor.result.request.link.root_command==link.root_command || error("Detached goal suffix")
        source=ancestor
    end
    return resolutions
end

# RESET can interrupt a specific pending obligation. It never supplies a
# goal outcome or a confirmation group and never enters the service clock.
function reset_goal_edges(index,event)
    event["action"]==Dict("id"=>0) && event["completion"]=="confirmed" ||
        error("A goal boundary requires a confirmed RESET")
    isnothing(event["before_ref"]) && return nothing
    prior=scoped_receipt(index,event["before_ref"])
    request=isnothing(prior) ? nothing : get(prior.result,:request,nothing)
    isnothing(request) && return nothing
    previous=prior.event
    previous==request.link.event && prior.sequence<event["sequence"] || error("Wrong RESET predecessor")
    work=NamedTuple[]
    resolutions=resolve_pending_goal!(work,index,prior,event,nothing,nothing,:interrupted,false)
    ref=event["event_id"]
    root=scoped_event_root(event)
    id=semantic_hash([request.id,previous,request.link.scope,ref,root])
    boundary=(;id,root,request=request.id,previous,event=ref,request.reader,scope=request.link.scope,
        result=:interrupted,resolutions,facts=[r.fact for r in work])
    return (;boundary,work)
end

function interrupt_scoped_goal!(knowledge,event,pending)
    index=knowledge.dependencies
    prepared=reset_goal_edges(index,event)
    isnothing(prepared) && return nothing
    (;boundary,work)=prepared
    hasproperty(pending,:link) && pending.link==scoped_receipt(index,boundary.previous).result.request.link ||
        error("Unbound pending goal on reset")
    key=scoped_payment_key(boundary.request)
    old=get(index.owners,key,nothing)
    if !isnothing(old)
        old.origin.kind==:scoped_boundary && old.origin.result.boundary==boundary ||
            error("Double termination of an interrupted goal")
        return old.origin.result
    end
    updates=publish_scoped_facts!(knowledge,work)
    result=(;boundary,updates)
    write_construction_owner!(knowledge,key,(;kind=:scoped_boundary,result,event=boundary.event,boundary.id);
        reads=sort!([boundary.previous,boundary.event]))
    return result
end

function verify_goal_boundary(store,index,event,expected,counts)
    isnothing(event["before_ref"]) && return
    prepared=reset_goal_edges(index,event)
    path=store_path(store,"attempts",event["command_ref"]*".json")
    recorded=isfile(path) ? get(read_json(path),"goal_interruption",nothing) : nothing
    isnothing(prepared)==isnothing(recorded) || error("Missing or invented reset interruption")
    isnothing(prepared) && return
    (;boundary,work)=prepared
    key=scoped_payment_key(boundary.request)
    owner=index.owners[key]
    owner.origin.kind==:scoped_boundary && owner.origin.result.boundary==boundary &&
        parse_json(JSON.json(owner.origin.result))==recorded && owner.reads==sort!([boundary.previous,boundary.event]) &&
        all(x->key in get(index.readers,x,()),owner.reads) || error("Reset broke the original goal")
    push!(expected,key)
    for w in work
        fact=w.fact
        stored=index.owners[fact.id]
        stored.origin.fact==fact && stored.reads==w.reads &&
            all(x->fact.id in get(index.readers,x,()),stored.reads) || error("Reset lost a dependent reader")
        claim=scoped_claim_key(fact.scope)
        fact.id ∉ expected && fact.id in index.owners[claim].origin.facts || error("Lost interrupted fact")
        push!(expected,fact.id,claim)
        counts[claim]=get(counts,claim,0)+1
    end
end

function apply_scoped_stops!(knowledge,payment)
    isnothing(payment) && return
    index=knowledge.dependencies
    for row in payment.resolutions
        row.stop || continue
        owner=index.owners[row.scope].origin
        owner.kind==:control_qualification && !isnothing(owner.grant) &&
            owner.grant.id==row.grant || error("Goal withdrawal targeted a different grant")
        isnothing(owner.withdrawal) || continue
        withdraw_control_use!(index,row.scope,row.reader,owner.grant,payment;changes=nothing)
        mark_cognitive_write!(:knowledge)
        mark_cognitive_write!(:relations)
    end
end

# The restored owner and its postings must still refer to the sealed
# predecessor. Never rebuild a missing use by dispatching the command again.
function verify_goal_evidence(index,entry,decision,recorded,event)
    evidence=entry.result
    request=get(evidence,:request,nothing)
    policy=get(decision,"policy",nothing)
    plan=isnothing(policy) ? nothing : get(policy,"goal_plan",nothing)
    components=get(recorded,"control_components",())
    promised=[c for c in components if c["participation"]=="dispatch" && !isnothing(c["request"])]
    isnothing(plan)==isnothing(request)==isempty(promised) || error("Restored goal obligation count changed")
    if !isnothing(request)
        c=only(promised)
        l=request.link
        request.command==event["command_ref"] && request.root==entry.root && l.event==entry.event &&
            request.reader==c["question"] && l.scope==c["scope"] && l.next_action==c["continuation"] &&
            plan["root_command"]==l.root_command && l.goal==policy["goal"]["definition"] &&
            request.goal_action==policy["goal"]["goal_action"] &&
            request.id==semantic_hash([entry.root,l.root_command,request.reader,l.scope,l.goal,request.purpose]) &&
            request.edges==sort!([f.id for f in evidence.facts if f.reader==request.reader && f.purpose=="control" &&
                f.outcome==:awaiting_successor && !hasproperty(f,:resolves)]) ||
            error("Restored goal lost the original purpose")
    end
    parent=scoped_receipt(index,event["before_ref"])
    required=isnothing(parent) ? nothing : get(parent.result,:request,nothing)
    payment=get(evidence,:payment,nothing)
    paid=get(recorded,"control_followup",nothing)
    isnothing(payment)==isnothing(paid)==isnothing(required) || error("Restored successor lacks its adjacent receipt")
    resolutions=Dict{String,String}()
    if !isnothing(payment)
        payment.request==required.id && payment.previous==paid["previous"]==parent.event &&
            payment.event==paid["event"]==entry.event && payment.scope==paid["scope"]==required.link.scope &&
            payment.question==paid["question"] && string(payment.disposition)==paid["disposition"] &&
            paid["action"]==event["action"] && paid["next_action"]==required.link.next_action &&
            paid["root_command"]==required.link.root_command &&
            payment.id==semantic_hash([required.id,parent.event,payment.scope,entry.event,entry.root]) ||
            error("Changed successor ticket on recovery")
        key=scoped_payment_key(required.id)
        owner=index.owners[key]
        owner.origin==(;kind=:scoped_payment,payment.request,payment.event,payment.id) &&
            owner.reads==sort!([parent.event,entry.event]) && all(r->key in get(index.readers,r,()),owner.reads) ||
            error("Restored payment lost the original postings")
        payment.progress==Symbol(paid["progress"]) &&
            (payment.disposition==:issued ? payment.result in (:continued,:supported,:refuted,:conflict,:unread) :
                payment.result==payment.disposition) || error("Restored successor changed its outcome")
        expected=String[]
        source=parent
        while payment.result!=:continued
            pending=source.result.request
            pending.purpose=="control" && !isempty(pending.edges) && push!(expected,source.event)
            prev=get(source.result,:payment,nothing)
            (isnothing(prev) || prev.result!=:continued) && break
            ancestor=scoped_receipt(index,prev.previous)
            ancestor.sequence<source.sequence && ancestor.result.request.id==prev.request &&
                ancestor.result.request.link.root_command==required.link.root_command ||
                error("Noncausal step in restored goal")
            source=ancestor
        end
        [r.event for r in payment.resolutions]==expected || error("Missing ancestor payment")
        for row in payment.resolutions
            source=scoped_receipt(index,row.event)
            original=source.result.request
            row.request==original.id && row.grant==original.grant && row.reader==original.reader &&
                row.scope==original.link.scope && length(row.affected)==length(original.edges) &&
                row.stop==(payment.result==:refuted) || error("Wrong restored control reader")
            if row.stop
                owner=index.owners[row.scope].origin
                w=owner.withdrawal
                row.grant in index.invalid && row.scope in index.invalid && !isnothing(w) &&
                    owner.grant.id==w.grant==row.grant && w.event in index.owners[row.scope].reads ||
                    error("Revoked control became live after recovery")
            end
            for (fact,edge) in zip(row.affected,original.edges)
                haskey(resolutions,fact) && error("Duplicated successor")
                resolutions[fact]=edge
            end
        end
    end
    for fact in evidence.facts
        hasproperty(fact,:resolves) && fact.purpose!="motion_return" || continue
        fact.resolves==pop!(resolutions,fact.id) && fact.resolves in index.owners[fact.id].reads ||
            error("Missing successor proof")
    end
    isempty(resolutions) || error("Restored payment skipped an affected purpose")
end

function check_goal_ticket(record,ticket)
    expected=get(record,"public_goal_recheck",nothing)
    actual=get(ticket,"goal_offer",nothing)
    isnothing(expected)==isnothing(actual) || error("Missing or invented goal offer on recovery")
    isnothing(expected) && return
    arb=record["task_arbitration"]
    linked=[r for r in arb["candidates"] if haskey(r,"goal_continuation")]
    offer=if !isempty(linked)
        p=only(linked)
        ref=p["goal_continuation"]
        link=expected["link"]
        ref["previous"]==link["event"] && ref["root_command"]==link["root_command"] &&
            p["action"]==link["next_action"] && link["status"]=="supported" ||
            error("Restored offer has no confirmed goal branch")
        Dict("question"=>p["question"],"action"=>p["action"],"ready"=>p["ready"],
            "voting"=>p["question"] in arb["ranking_ready"])
    end
    parse_json(JSON.json(actual))==Dict("link"=>expected["link"],"reason"=>expected["reason"],"offer"=>offer) ||
        error("Restored goal offer changed its frozen audience")
end
