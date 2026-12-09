# An action receipt is immutable. Reinterpreting its scope never edits the original
# check, prediction, action denominator, or source event.
action_object_owner(event) = "action-object/" * event

function action_object_source(before, after, decision)
    prior, event = before.event, after.event
    event["completion"] == "confirmed" && event["action"]["id"] > 0 &&
        prior["event_id"] == event["before_ref"] && prior["sequence"] < event["sequence"] ||
        error("An action–object observation needs its confirmed ordinary receipt")
    return (;event=event["event_id"],before=prior["event_id"],pre_action_cutoff=prior["sequence"],
        observed_at=event["sequence"],command=event["command_ref"],action=event["action"],
        before_response=prior["response_blob"],response=event["response_blob"],decision)
end

function action_object_observation(pattern, before, after, decision)
    source=action_object_source(before,after,decision)
    pattern.event==source.event && pattern.before==source.before ||
        error("An action–object observation cannot change its original read")
    function observed(edits,shape)
        isnothing(edits) && return nothing
        changed=length(edits)÷4
        return (;changed,held=prod(shape)-changed,edits=content_hash(edits))
    end
    endpoints=receipt_endpoint_edits(pattern)
    phases=[(;phase=i-1,extent=w.after_size,alignment=string(w.alignment),
        adjacent=observed(w.alignment==:aligned ? w.edits : nothing,w.after_size),
        from_before=observed(endpoints[i],w.after_size)) for (i,w) in enumerate(pattern.windows)]
    public_facts=(;before=pattern.public_before,after=pattern.public_after)
    pixel_change=any(r->!isnothing(r.adjacent) && r.adjacent.changed>0,phases)
    public_change=any(k->getproperty(public_facts.before,k)!=getproperty(public_facts.after,k),
        (:state,:levels_completed,:win_levels,:available_actions))
    alternatives=String[]
    if pixel_change || public_change
        append!(alternatives,("current_command","scene_dynamics"))
        pattern.boundary==:continuous && before.event["action"]["id"]>0 &&
            push!(alternatives,"preceding_command_or_delayed_effect")
        pixel_change && push!(alternatives,"unbound_object_or_region")
    end
    unit=semantic_hash(source)
    body=(;unit,issued_at=source.event,status="observed",object=nothing,cause=nothing,
        alternatives,open_world=true)
    initial=(;body...,version=semantic_hash(body))
    return (;source,initial,phases,public_facts,boundary=string(pattern.boundary))
end

function apply_action_object_revision!(index, original, event, evidence;historical_reads=())
    original.event==evidence.source || error("Interpretation is detached from the original action")
    id=action_object_owner(original.event)
    owner=index.owners[id]
    state=owner.origin
    state.kind==:action_object && isequal(state.source,original) || error("Immutable action observation changed")
    evidence.work in state.work && return nothing
    old_reads=sort!(unique!(String[original.before,original.event,historical_reads...]))
    body=(;unit=state.unit,previous=state.version,source=original.event,issued_at=event["event_id"],
        issued_sequence=event["sequence"],pre_action_cutoff=original.pre_action_cutoff,
        source_reads=old_reads,evidence)
    version=semantic_hash(body)
    demands=get(evidence,:dependencies,String[])
    next=merge(state,(;version,work=[state.work;evidence.work]))
    register_consumer!(index,id,next;reads=unique([owner.reads;old_reads;demands;event["event_id"]]))
    return (;body...,version)
end

function action_object_revisions!(index,event,history,contracts,phase_answers)
    revisions=NamedTuple[]
    function previous_source(ref)
        found=get(index.owners,action_object_owner(ref),nothing)
        return isnothing(found) ? nothing : found.origin.source
    end
    for row in history
        source=previous_source(row.event)
        isnothing(source) && error("Historical interpretation lost its recorded action")
        row.before==source.before && source.observed_at<=event["sequence"] ||
            error("History interpretation changed its original action prefix")
        original_reads=[row.reads.before;row.reads.prefix]
        evidence=(;kind="endpoint_history_condition",source=row.event,row.work,
            scope=row.scope,dependencies=[row.scope.transition,row.scope.definition])
        revision=apply_action_object_revision!(index,source,event,evidence;historical_reads=original_reads)
        isnothing(revision) || push!(revisions,revision)
    end
    for contract in contracts
        q=get(contract,:public_query,nothing)
        get(something(q,(;)),:kind,nothing)==:phase_response_contrast || continue
        answer=get(phase_answers,q.scope,nothing)
        (isnothing(answer) || answer.status!=:resolved) && continue
        observed=answer.observed
        verdicts=[(;kind=string(v.kind),v.version,result=string(v.result)) for v in observed.verdicts]
        references=sort!(unique([s.event for s in q.sources]))
        for ref in [references;event["event_id"]]
            source=previous_source(ref)
            isnothing(source) && error("Resolved phase contrast lost its recorded action")
            source.observed_at<=event["sequence"] || error("Phase contrast reads a future response")
            work=semantic_hash([event["event_id"],contract.question,q.scope,ref])
            evidence=(;kind="phase_response_distinction",source=ref,work,scope=q.scope,
                question=contract.question,reference_events=references,observed_values=observed.values,verdicts,
                dependencies=[contract.question;getproperty.(verdicts,:version);references])
            revision=apply_action_object_revision!(index,source,event,evidence)
            isnothing(revision) || push!(revisions,revision)
        end
    end
    return revisions
end

function record_action_object!(index, before, after, pattern, decision, history, contracts, phase_answers)
    observation=action_object_observation(pattern,before,after,decision)
    source, initial=observation.source,observation.initial
    id=action_object_owner(source.event)
    haskey(index.owners,id) && error("The original action–object observation was already recorded")
    origin=(;kind=:action_object,source,initial.unit,initial.version,work=String[])
    register_consumer!(index,id,origin;reads=[source.before,source.event,source.before_response,source.response,decision])
    revisions=action_object_revisions!(index,after.event,history,contracts,phase_answers)
    return (;contract_version=1,observation...,revisions)
end

function verify_action_object_source!(index,before,after,ticket)
    get(ticket,:action_object_contract_version,0)==1 || return
    expected=action_object_source(before,after,ticket.decision_sha256)
    owner=get(index.owners,action_object_owner(expected.event),nothing)
    !isnothing(owner) && isequal(owner.origin.source,expected) &&
        owner.origin.unit==semantic_hash(expected) ||
        error("Recovered action–object observation differs from the confirmed action")
    return
end
