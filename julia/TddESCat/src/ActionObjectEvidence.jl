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

function action_object_observation(pattern, before, after, decision;endpoint_view=nothing)
    source=action_object_source(before,after,decision)
    pattern.event==source.event && pattern.before==source.before ||
        error("An action–object observation cannot change its original read")
    function observed(edits,shape)
        isnothing(edits) && return nothing
        changed=length(edits)÷4
        return (;changed,held=prod(shape)-changed,edits=content_hash(edits))
    end
    endpoints=receipt_endpoint_edits(pattern,endpoint_view;reader=:action_object_observation)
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

function receipt_endpoint_reuse(view,phase_response,observation)
    readers=(:phase_response_summary,:action_object_observation)
    (isnothing(view) || isnothing(view.readers) || isnothing(phase_response) ||
        !all(in(view.readers),readers)) && return nothing
    pattern,source=view.pattern,observation.source
    pattern.event==source.event && pattern.before==source.before ||
        error("Shared endpoint edits lost their original action observation")
    phases=[(;p.phase,p.extent,p.alignment,p.from_before) for p in observation.phases]
    material=(;schema_version=1,source.event,source.before,source.before_response,source.response,
        source.pre_action_cutoff,source.observed_at,pattern.before_phase,observation.boundary,phases)
    proof=semantic_hash(material)
    results=(phase_response.scope,semantic_hash(observation.phases))
    return (;schema_version=1,source.event,source.before,pattern.before_phase,proof,
        readers=[(;reader=string(reader),proof,result) for (reader,result) in zip(readers,results)])
end

function phase_object_interpretation(evidence,event)
    evidence.kind=="phase_response_distinction" && all(!isnothing,evidence.observed_values) || return nothing
    models=[(;v.kind,v.version) for v in evidence.verdicts if v.result=="supported"]
    isempty(models) && return nothing
    return (;evidence.context,evidence.scope,issued_at=event["event_id"],issued_sequence=event["sequence"],models)
end

function current_action_object_phase(state,context,scope)
    phases=get(state,:phase_interpretations,nothing)
    isnothing(phases) || return get(phases,(context,scope),nothing)
    phase=get(state,:phase_interpretation,nothing)
    (isnothing(phase) || phase.context!=context || phase.scope!=scope) && return nothing
    return (;phase...,state.version)
end

function action_object_phase_read(index,context,scope,before_ref,action,sources,alternatives)
    isnothing(index) && return nothing
    for source in sources
        owner=get(index.owners,action_object_owner(source.event),nothing)
        isnothing(owner) && continue
        state=owner.origin
        phase=current_action_object_phase(state,context,scope)
        (isnothing(phase) || state.source.before!=source.before || phase.version in index.invalid) && continue
        for alternative in alternatives
            model=(;kind=string(alternative.kind),alternative.version)
            model in phase.models && all(!isnothing,alternative.expected) || continue
            reads=sort!(unique([source.before,source.event,phase.issued_at]))
            return (;source=source.event,state.unit,phase.version,phase.issued_at,before_ref,action,context,scope,
                model,alternative.expected,reads)
        end
    end
    return nothing
end

function action_object_role_distinction(premise)
    cases=premise.cases
    known=[c for c in cases if c.forecast=="predicted"]
    transition(row,_) = (;legal=true,output=row.changes,next=nothing)
    clauses=BitSet[]
    sources=Vector{Pixel}[]
    for (i,left) in pairs(known), right in @view known[i+1:end]
        result=dynamic_distinction(left,right,(premise.action,),transition)
        result.status==:distinguished || continue
        witness=result.witness
        push!(clauses,BitSet(j for j in eachindex(witness.left) if witness.left[j]!=witness.right[j]))
        push!(sources,[left.origin,right.origin])
    end
    isempty(clauses) && return nothing
    cover=minimal_distinction_cover(clauses;sources)
    # The first pair remains an example. Only the whole cover can certify
    # separation, and only within the readable predicted cases.
    left=first(known)
    right=first(c for c in known if c.origin==sources[1][2])
    changed=collect(first(clauses))
    cohort=first(changed)
    return (;command=premise.action,origins=first(sources),cohort,
        left=left.changes[cohort],right=right.changes[cohort],changed_cohorts=changed,
        shared_cohorts=setdiff(collect(eachindex(left.changes)),changed),cover,
        unread=[c.origin for c in cases if c.forecast=="unread"],
        outside=[c.origin for c in cases if c.forecast=="outside_entry_scope"])
end

function current_action_object_role(state,context,scope)
    roles=get(state,:role_interpretations,nothing)
    return isnothing(roles) ? nothing : get(roles,(context,scope),nothing)
end

function action_object_role_read(index,probe,before_ref)
    premise=probe.premise
    isnothing(probe.validation) && return nothing
    owner=get(index.owners,action_object_owner(premise.training),nothing)
    isnothing(owner) && return nothing
    state=owner.origin
    role=current_action_object_role(state,premise.context,probe.scope)
    (isnothing(role) || role.version in index.invalid || state.source.before!=premise.training_before ||
        role.origin!=probe.validation.origin) && return nothing
    reads=sort!(unique([state.source.before,state.source.event,role.issued_at]))
    return (;source=state.source.event,state.unit,role.version,role.issued_at,before_ref,action=premise.action,
        premise.context,probe.scope,role.origin,role.expected,reads)
end

function action_object_role_obligation(index,probe,before_ref)
    distinction=action_object_role_distinction(probe.premise)
    isnothing(distinction) && error("A joint role question has no common-command distinction")
    return (;distinction,read=action_object_role_read(index,probe,before_ref))
end

function withdraw_action_object_reads!(index,previous,version,event;models=nothing)
    withdrawals=NamedTuple[]
    for hit in affected_by(index;changed=(previous,))
        get(hit.origin,:kind,nothing)==:action_object_interpretation_read && hit.origin.version==previous &&
            !hasproperty(hit.origin,:withdrawn_at) || continue
        (isnothing(models) || get(hit.origin,:model,nothing) in models) || continue
        owner=index.owners[hit.id]
        change=(;consumer=hit.id,version=previous,superseded_by=version,withdrawn_at=event["event_id"])
        register_consumer!(index,hit.id,merge(hit.origin,(;change.superseded_by,change.withdrawn_at));
            reads=unique([owner.reads;change.withdrawn_at]),watches=owner.watches,proofs=owner.proofs)
        push!(withdrawals,change)
    end
    roots=isnothing(models) ? [previous] : String[w.consumer for w in withdrawals]
    invalidate_dependents!(index,roots)
    return withdrawals
end

function apply_action_object_revision!(index, original, event, evidence;historical_reads=(),interpretation_reads=false,
                                       scoped_interpretations=false,dynamic_interpretations=false,training=nothing)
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
    revision=(;body...,version)
    if interpretation_reads
        previous_version=nothing
        retired_models=nothing
        if scoped_interpretations
            if evidence.kind=="phase_response_distinction"
                key=(evidence.context,evidence.scope)
                prior=current_action_object_phase(state,key...)
                previous_version=isnothing(prior) ? nothing : prior.version
                phases=copy(get(state,:phase_interpretations,Dict{Tuple{String,String},NamedTuple}()))
                interpretation=phase_object_interpretation(evidence,event)
                remaining=if dynamic_interpretations && !isnothing(prior)
                    refuted=[(;v.kind,v.version) for v in evidence.verdicts if v.result=="refuted"]
                    setdiff(prior.models,refuted)
                else
                    []
                end
                if !isempty(remaining)
                    retired_models=setdiff(prior.models,remaining)
                    isempty(retired_models) && (previous_version=nothing)
                    phases[key]=merge(prior,(models=remaining,))
                elseif isnothing(interpretation)
                    delete!(phases,key)
                else
                    phases[key]=(;interpretation...,version)
                    isnothing(training) || (phases[key]=merge(phases[key],(;training)))
                end
                next=merge(next,(;phase_interpretations=phases))
            elseif dynamic_interpretations && evidence.kind=="joint_object_role_interpretation"
                key=(evidence.context,evidence.scope)
                prior=current_action_object_role(state,key...)
                roles=copy(get(state,:role_interpretations,Dict{Tuple{String,String},NamedTuple}()))
                if !isnothing(prior) && any(r->r.origin==prior.origin && r.reading=="refuted",evidence.assignments)
                    previous_version=prior.version
                    delete!(roles,key)
                end
                if !haskey(roles,key) && evidence.status=="distinguished"
                    origin=only(r.origin for r in evidence.assignments if r.reading=="compatible")
                    roles[key]=(;evidence.context,evidence.scope,origin,expected=evidence.observed_anchors,
                        issued_at=event["event_id"],issued_sequence=event["sequence"],version)
                    isnothing(training) || (roles[key]=merge(roles[key],(;training)))
                end
                next=merge(next,(;role_interpretations=roles))
            end
        else
            prior=get(state,:phase_interpretation,nothing)
            isnothing(prior) || (previous_version=state.version)
            next=merge(next,(phase_interpretation=phase_object_interpretation(evidence,event),))
        end
        if !isnothing(previous_version)
            withdrawals=withdraw_action_object_reads!(index,previous_version,version,event;models=retired_models)
            isempty(withdrawals) || (revision=merge(revision,(;withdrawals)))
        end
    end
    register_consumer!(index,id,next;reads=unique([owner.reads;old_reads;demands;event["event_id"]]))
    return revision
end

function action_object_joint_cases(premise, answer)
    return map(filter(c->c.forecast!="outside_entry_scope",premise.cases)) do case
        assignments=[(;p.cohort,anchor=case.origin .+ p.offset,p.delta) for p in premise.joint.ports]
        reading=case.origin in answer.compatible ? "compatible" :
            case.origin in answer.refuted ? "refuted" : "unread"
        (;case.origin,assignments,case.changes,reading)
    end
end

phase_training_refs(q) = sort!(unique!(String[r for s in q.sources for r in (s.before,s.event)]))
role_training_refs(probe) = sort!(unique!(String[probe.reads;get(something(probe.validation,(;)),:reads,String[])]))

function action_object_revisions!(index,event,history,contracts,phase_answers,role_answers;interpretation_reads=false,
                                  scoped_interpretations=false,dynamic_interpretations=false,history_distinction=nothing,
                                  track_training=false)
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
        # endpoint_history_from emits a tuple. Keep its exact order in
        # row.work but pass each receipt separately to the provenance set.
        original_reads=(row.reads.before,row.reads.prefix...)
        evidence=(;kind="endpoint_history_condition",source=row.event,row.work,
            scope=row.scope,dependencies=[row.scope.transition,row.scope.definition])
        if dynamic_interpretations
            !isnothing(history_distinction) && history_distinction.right.event==event["event_id"] &&
                history_distinction.context==row.scope.context ||
                error("Historical re-interpretation lost its original shared-command distinction")
            dependencies=[evidence.dependencies;history_distinction.left.event;history_distinction.right.event]
            evidence=merge(evidence,(distinction=history_distinction,dependencies=unique(dependencies)))
        end
        revision=apply_action_object_revision!(index,source,event,evidence;
            historical_reads=original_reads,interpretation_reads,scoped_interpretations)
        isnothing(revision) || push!(revisions,revision)
    end
    for contract in contracts
        q=get(contract,:public_query,nothing)
        get(something(q,(;)),:kind,nothing)==:phase_response_contrast || continue
        if dynamic_interpretations
            hasproperty(q,:distinction) && !isnothing(q.distinction) ||
                error("An ordered phase question lost its common-command distinction")
        end
        answer=get(phase_answers,q.scope,nothing)
        (isnothing(answer) || answer.status!=:resolved) && continue
        observed=answer.observed
        verdicts=[(;kind=string(v.kind),v.version,result=string(v.result)) for v in observed.verdicts]
        references=sort!(unique([s.event for s in q.sources]))
        training=track_training ? phase_training_refs(q) : nothing
        for ref in [references;event["event_id"]]
            source=previous_source(ref)
            isnothing(source) && error("Resolved phase contrast lost its recorded action")
            source.observed_at<=event["sequence"] || error("Phase contrast reads a future response")
            work=semantic_hash([event["event_id"],contract.question,q.scope,ref])
            evidence=(;kind="phase_response_distinction",source=ref,work,scope=q.scope,
                question=contract.question,reference_events=references,observed_values=observed.values,verdicts,
                dependencies=[contract.question;getproperty.(verdicts,:version);references])
            interpretation_reads && (evidence=merge(evidence,(;q.context)))
            dynamic_interpretations && (evidence=merge(evidence,(;q.distinction)))
            revision=apply_action_object_revision!(index,source,event,evidence;
                interpretation_reads,scoped_interpretations,dynamic_interpretations,training)
            isnothing(revision) || push!(revisions,revision)
        end
    end
    isempty(role_answers) && return revisions
    for contract in contracts
        probe=get(contract,:role_binding_probe,nothing)
        (isnothing(probe) || !hasproperty(probe.premise,:joint) || local_role_reader(probe)) && continue
        answer=get(role_answers,contract.question,nothing)
        (isnothing(answer) || !answer.window.readable || isempty(answer.refuted)) && continue
        premise=probe.premise
        training=previous_source(premise.training)
        !isnothing(training) && training.before==premise.training_before &&
            training.observed_at<event["sequence"] && answer.event==event["event_id"] &&
            answer.scope==probe.scope && premise.action==event["action"] ||
            error("A joint role interpretation lost its actual command or original training event")
        assignments=action_object_joint_cases(premise,answer)
        validation=get(something(probe.validation,(;)),:reads,String[])
        dependencies=sort!(unique([probe.reads;validation;premise.version;contract.question]))
        issuing_refs=track_training ? role_training_refs(probe) : nothing
        current=previous_source(answer.event)
        isnothing(current) && error("A joint role interpretation needs the confirmed consumer receipt")
        for source in (training,current)
            work=semantic_hash([answer.event,contract.question,probe.scope,source.event])
            evidence=(;kind="joint_object_role_interpretation",source=source.event,work,scope=probe.scope,
                contract.question,training=premise.training,definition=premise.version,command=premise.action,
                history=premise.history,cohorts=premise.joint.cohorts,phase=answer.window.index,
                assignments,observed_anchors=answer.anchors,status=string(answer.status),dependencies)
            if dynamic_interpretations
                # The cover is a runtime proof. Hash the public spelling of its status.
                proof=probe.action_object.distinction
                cover=merge(proof.cover,(status=string(proof.cover.status),))
                evidence=merge(evidence,(;premise.context,distinction=merge(proof,(;cover))))
            end
            revision=apply_action_object_revision!(index,source,event,evidence;
                interpretation_reads,scoped_interpretations,dynamic_interpretations,training=issuing_refs)
            isnothing(revision) || push!(revisions,revision)
        end
    end
    return revisions
end

function settle_action_object_reads!(index,event,contracts,phase_answers)
    uses=NamedTuple[]
    for contract in contracts
        q=get(contract,:public_query,nothing)
        read=get(contract,:action_object_read,nothing)
        if get(something(q,(;)),:kind,nothing)!=:phase_response_contrast
            isnothing(read) || error("Action–object interpretation read has no ordinary phase question")
            continue
        end
        expected=action_object_phase_read(index,q.context,q.scope,q.before_ref,q.action,q.sources,q.alternatives)
        isequal(read,expected) || error("Ordinary phase question changed its current action–object interpretation")
        isnothing(read) && continue
        answer=get(phase_answers,q.scope,nothing)
        (isnothing(answer) || !all(!isnothing,answer.observed.values)) && continue
        observed=answer.observed
        source=index.owners[action_object_owner(read.source)].origin
        phase=current_action_object_phase(source,read.context,read.scope)
        phase.issued_sequence<event["sequence"] &&
            observed.event==event["event_id"] && observed.before_ref==event["before_ref"]==read.before_ref &&
            observed.action==event["action"]==read.action && observed.response_blob==event["response_blob"] ||
            error("Action–object interpretation read has no independent original receipt")
        result=string(phase_prediction_result(read.expected,observed.values))
        id="action-object-read/"*semantic_hash([observed.event,contract.question,read.unit,read.version])
        use=(;consumer=id,observed.event,observed.response_blob,contract.question,read.source,read.unit,read.version,
            read.scope,read.model,result)
        register_consumer!(index,id,(;kind=:action_object_interpretation_read,use...);
            reads=[read.version;read.reads;observed.event])
        push!(uses,use)
    end
    return uses
end

function settle_action_object_role_reads!(index,event,contracts,role_answers)
    uses=NamedTuple[]
    for contract in contracts
        probe=get(contract,:role_binding_probe,nothing)
        (isnothing(probe) || !hasproperty(probe.premise,:joint) || local_role_reader(probe)) && continue
        expected=action_object_role_obligation(index,probe,event["before_ref"])
        get(probe,:action_object,nothing)==expected ||
            error("A joint role question changed its original action–object interpretation")
        read=expected.read
        isnothing(read) && continue
        answer=get(role_answers,contract.question,nothing)
        (isnothing(answer) || !answer.window.readable) && continue
        source=index.owners[action_object_owner(read.source)].origin
        role=current_action_object_role(source,read.context,read.scope)
        role.issued_sequence<event["sequence"] && answer.event==event["event_id"] &&
            answer.scope==probe.scope && read.action==event["action"] ||
            error("A joint role interpretation read needs its independently readable receipt")
        id="action-object-read/"*semantic_hash([answer.event,contract.question,read.unit,read.version])
        result=answer.anchors==read.expected ? "supported" : "refuted"
        use=(;consumer=id,answer.event,response_blob=event["response_blob"],contract.question,read.source,read.unit,
            read.version,read.scope,origin=read.origin,result)
        register_consumer!(index,id,(;kind=:action_object_interpretation_read,use...);
            reads=[read.version;read.reads;answer.event])
        push!(uses,use)
    end
    return uses
end

# Every frozen reader contributes to the denominator, even when no complete
# interpretation can be consumed. Recover the version's original training set
# before this receipt can replace it or retire just one of its phase models.
function action_object_stability(index,event,groups,contracts,phase_answers,role_answers,uses)
    ref=event["event_id"]
    haskey(groups,ref) || error("Action–object probe has no confirmation group")
    group=confirmation_group(groups,ref)
    rows=NamedTuple[]
    for c in contracts
        probe=get(c,:role_binding_probe,nothing)
        read=get(c,:action_object_read,nothing)
        if !isnothing(read)
            stage=length(read.expected)==1 ? "endpoint_phase" : "ordered_phase"
            definition=read.model
            training=phase_training_refs(c.public_query)
            current=current_action_object_phase
            answer=get(phase_answers,read.scope,nothing)
            !isnothing(answer) && answer.observed.event==ref && answer.observed.response_blob==event["response_blob"] ||
                error("Missing original phase settlement for an action–object reader")
            values=answer.observed.values
            length(values)==length(read.expected)>0 || error("Ordered interpretation changed its phase domain")
            missing=[i-1 for i in eachindex(values) if isnothing(values[i])]
            result=string(phase_prediction_result(read.expected,values))
        elseif !isnothing(probe) && hasproperty(probe.premise,:joint) && !local_role_reader(probe) && !isnothing(probe.action_object.read)
            read=probe.action_object.read
            stage="joint_role_final"
            definition=read.origin
            training=role_training_refs(probe)
            current=current_action_object_role
            answer=get(role_answers,c.question,nothing)
            !isnothing(answer) && answer.event==ref && answer.scope==read.scope && answer.group==group ||
                error("Missing original joint-role settlement for an action–object reader")
            missing=answer.window.readable ? Int[] : [answer.window.index]
            result=!isempty(missing) ? "unread" : answer.anchors==read.expected ? "supported" : "refuted"
        else
            continue
        end
        state=index.owners[action_object_owner(read.source)].origin
        issued=current(state,read.context,read.scope)
        issued.version==read.version && issued.issued_sequence<event["sequence"] &&
            read.before_ref==event["before_ref"] && read.action==event["action"] ||
            error("Action–object probe detached from the pre-action interpretation")
        refs=sort!(unique!([training;issued.training;read.reads]))
        assessment=assess_source_independence(groups,ref,refs)
        source_groups=assessment.source_groups
        purpose=(;reason=string(c.reason),selected_control=!isnothing(get(c,:control_use,nothing)))
        identity=semantic_hash([stage,purpose,read.unit,read.version,read.context,read.scope,read.action,definition,read.expected])
        consumer=nothing
        if isempty(missing)
            use=only(u for u in uses if u.question==c.question && u.version==read.version)
            use.result==result || error("Action–object stability verdict differs from the actual reader")
            consumer=use.consumer
        end
        push!(rows,(;event=ref,c.question,group,source_groups,source_outside=assessment.status==:separate,
            source_status=assessment.status,missing_sources=assessment.missing,overlapping_sources=assessment.overlap,
            stage,purpose,identity,read.source,read.issued_at,read.version,read.scope,read.action,
            inputs=semantic_hash(refs),result,missing,consumer))
    end
    return (;version=1,rows)
end

function read_action_object!(index,before,after,pattern,decision,contracts,phase_answers;
                             role_answers=(;),interpretation_reads=false,dynamic_interpretations=false,
                             endpoint_view=nothing,stability_groups=nothing)
    observation=action_object_observation(pattern,before,after,decision;endpoint_view)
    source, initial=observation.source,observation.initial
    id=action_object_owner(source.event)
    haskey(index.owners,id) && error("The original action–object observation was already recorded")
    origin=(;kind=:action_object,source,initial.unit,initial.version,work=String[])
    register_consumer!(index,id,origin;reads=[source.before,source.event,source.before_response,source.response,decision])
    uses=interpretation_reads ? settle_action_object_reads!(index,after.event,contracts,phase_answers) : nothing
    if dynamic_interpretations
        append!(uses,settle_action_object_role_reads!(index,after.event,contracts,role_answers))
    end
    track_training=!isnothing(stability_groups)
    stability=track_training ? action_object_stability(index,after.event,stability_groups,
        contracts,phase_answers,role_answers,uses) : nothing
    return (;observation,uses,stability)
end

function record_action_object!(index, before, after, pattern, decision, history, contracts, phase_answers;
                               role_answers=(;),interpretation_reads=false,scoped_interpretations=false,
                               dynamic_interpretations=false,history_distinction=nothing,endpoint_view=nothing,
                               stability_groups=nothing,prepared=nothing)
    if isnothing(prepared)
        prepared=read_action_object!(index,before,after,pattern,decision,contracts,phase_answers;
            role_answers,interpretation_reads,dynamic_interpretations,endpoint_view,stability_groups)
    end
    (;observation,uses,stability)=prepared
    observation.source==action_object_source(before,after,decision) ||
        error("Action-object reading belongs to a different dispatch")
    track_training=!isnothing(stability_groups)
    track_training==!isnothing(stability) || error("Action-object stability contract changed after reading")
    revisions=action_object_revisions!(index,after.event,history,contracts,phase_answers,role_answers;
        interpretation_reads,scoped_interpretations,dynamic_interpretations,history_distinction,track_training)
    result=(;contract_version=1,observation...,revisions)
    track_training && (result=merge(result,(;stability)))
    return interpretation_reads ? merge(result,(;interpretation_uses=uses)) : result
end

function verify_action_object_source!(index,before,after,ticket)
    get(ticket,:action_object_contract_version,0)>=1 || return
    expected=action_object_source(before,after,ticket.decision_sha256)
    owner=get(index.owners,action_object_owner(expected.event),nothing)
    !isnothing(owner) && isequal(owner.origin.source,expected) &&
        owner.origin.unit==semantic_hash(expected) ||
        error("Recovered action–object observation differs from the confirmed action")
    return
end

"""Freeze command and component opportunities without building their product.

The component census deliberately includes background. An object reader
covers an input component when it explicitly addresses part of that support.
The click input and the predicted bearer of an effect are separate roles.
This inventory makes no causal or independence claim.
"""
function freeze_action_opportunities(obs,before_ref,action,arbitration,contracts,click;
                                     groups=public_components(last(obs.frames)))
    menu=sort(obs.available_actions)
    allunique(menu) && all(in(1:7),menu) || error("Invalid action opportunity menu")
    id=action["id"]
    id in menu && arbitration.choice.action==action || error("Opportunity changed the selected command")
    id==6 && !all(coord,(action["x"],action["y"])) && error("Unbound public coordinate")
    check_served_contracts(arbitration.served,contracts,action,before_ref)
    frame=last(obs.frames)
    width=size(frame,2)
    if !isnothing(click)
        6 in menu && click.before==before_ref && click.extent==size(frame) &&
            sum(click.counts)==4096 || error("Click partition has a different public prefix")
        id==6 && (isnothing(click.selected) || click.selected.point!=(action["x"],action["y"])) &&
            error("Click target changed before dispatch")
    end
    offered=Set{PublicActionKey}()
    ready=Set{PublicActionKey}()
    for p in arbitration.candidates
        key=action_key(p.action)
        key[1] in menu || continue
        push!(offered,key)
        p.ready && push!(ready,key)
    end
    actions=map(menu) do k
        legal=k==6 ? 4096 : 1
        proposals=count(a->a[1]==k,offered)
        available=count(a->a[1]==k,ready)
        0<=available<=proposals<=legal || error("Offer outside the legal command census")
        (;id=k,legal,offered=proposals,ready=available,selected=Int(k==id))
    end

    # Collect only offsets requested by an actual frozen motion reader.
    # A joined reader retains its scope and each complete alternative.
    requested=Set{Pixel}()
    pending=NamedTuple[]
    function register(question,kind,scope,origin,positions)
        for point in positions
            checkbounds(Bool,frame,point[2]+1,point[1]+1) || error("Object reader outside visible frame")
            push!(requested,point)
        end
        push!(pending,(;question,kind,scope,origin,positions))
    end
    for c in contracts
        role=get(c,:role_binding_probe,nothing)
        if !isnothing(role)
            m=role.premise
            for trial in m.cases
                trial.forecast=="outside_entry_scope" && continue
                o=trial.origin
                positions=Pixel[]
                if hasproperty(m,:joint)
                    for port in m.joint.ports
                        dx,dy,_=first(m.joint.cohorts[port.cohort].template)
                        push!(positions,o .+ port.offset .+ (dx,dy))
                    end
                else
                    dx,dy,_=first(m.template)
                    push!(positions,o .+ (dx,dy))
                end
                kind=trial.forecast=="unread" ? :unread :
                    !isnothing(role.validation) && role.validation.origin==o ? :bound : :competing
                register(c.question,kind,role.scope,o,positions)
            end
        end
        spatial=get(c,:spatial_probe,nothing)
        use=get(c,:control_use,nothing)
        if !isnothing(use) && use.definition.owner==:spatial
            t=use.definition.target
            scope=use.scope
        elseif !isnothing(spatial)
            t=spatial
            scope=spatial.scope
        else
            continue
        end
        orientation=t.binding.orientation
        template=orientation==1 ? t.role : t.orientations[orientation-1]
        register(c.question,:bound,scope,t.binding.point,
            Pixel[t.binding.point .+ (x,y) for (x,y,_) in template])
    end
    roots=Dict{Pixel,Int}()
    if !isempty(requested)
        for group in groups
            any(cell->cell[1:2] in requested,group) || continue
            root=minimum(y*width+x for (x,y,_) in group)
            for (x,y,_) in group
                (x,y) in requested && (roots[(x,y)]=root)
            end
        end
    end
    addressed=Set{Int}()
    readers=map(pending) do r
        supports=sort!(unique(roots[p] for p in r.positions))
        union!(addressed,supports)
        (;r.question,r.kind,r.scope,r.origin,supports)
    end
    commands=sum(r->r.legal,actions)
    components=length(groups)
    return (;version=1,before_ref,command=action_key(action),actions,commands,components,
        command_component_pairs=commands*components,other_commands=(commands-1)*components,
        selected_without_motion_reader=components-length(addressed),motion_readers=readers,
        phase_readers=[c.question for c in contracts if hasproperty(c,:action_object_read)],
        click_partition=isnothing(click) ? nothing : click.partition,isolated=id==7)
end

# The operational view is derived from this original receipt, not from
# its most recent interpretation. The source may outlive a role revision.
function response_source_roots(index,trial)
    sample=trial.sample
    id=action_object_owner(sample.event_id)
    id in index.invalid && return nothing
    owner=get(index.owners,id,nothing)
    !isnothing(owner) && owner.origin.kind===:action_object ||
        error("Missing settled action-object source for response")
    source=owner.origin.source
    source.event==sample.event_id && source.before==sample.before_id &&
        action_key(source.action)==action_key(trial.action) &&
        source.observed_at>source.pre_action_cutoff && owner.origin.unit==semantic_hash(source) ||
        error("Mismatched action-object response provenance")
    roots=String[id,source.before,source.event,source.before_response,source.response,source.decision]
    isdisjoint(roots,index.invalid) ? roots : nothing
end
