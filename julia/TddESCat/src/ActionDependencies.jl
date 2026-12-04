effect_dependency_watch(definition,qualification) =
    (kind=:range,space=("effect-qualification",definition),pattern=(qualification,))

function effect_reader_proof(query,status)
    operands=NamedTuple[(;definition=response_field(r,:definition),scope=response_field(r,:scope))
        for r in response_field(query,:output_reads,())]
    return (;query=response_field(query,:query_ref),definition=response_field(query,:definition),
        qualification=response_field(query,:qualification),status,operands)
end

function same_effect_use(a,b)
    return all(field->isequal(response_field(a,field),response_field(b,field)),
        (:definition_version,:channel,:context,:port,:phase,:window,:value,:holds,:semantics,:before_ref,:action)) &&
        effect_operand_digest(a)==effect_operand_digest(b)
end

function effect_operand_digest(query)
    digest=response_field(query,:operand_digest)
    return isnothing(digest) ? semantic_hash(response_field(query,:operand)) : digest
end

function effect_use_versions(query)
    definitions=String[response_field(query,:definition_version)]
    append!(definitions,response_field(query,:definition_reads,()))
    append!(definitions,(response_field(r,:definition) for r in response_field(query,:relation_reads,())))
    return sort!(unique(definitions))
end

"""Index the declarations actually read by frozen control and question contracts."""
function receipt_effect_reads(claims,checks,proofs,contracts,event)
    uses=Dict{String,Vector{NamedTuple}}()
    for p in proofs
        string(response_field(p,:kind))=="effect" || continue
        push!(get!(Vector{NamedTuple},uses,response_field(p,:query_ref)),
            (kind=:control,question=response_field(p,:question),consumer=Symbol(response_field(p,:consumer))))
    end
    for contract in contracts, q in response_field(contract,:queries,())
        push!(get!(Vector{NamedTuple},uses,q),
            (kind=:question,question=response_field(contract,:question),consumer=Symbol(response_field(contract,:source,:question))))
    end
    isempty(uses) && return NamedTuple[]
    direct=Dict(response_field(q,:query_ref)=>q for q in claims if haskey(uses,response_field(q,:query_ref)))
    isempty(direct) && return NamedTuple[]
    key(q)=(response_field(q,:definition_version),response_field(q,:channel))
    routes=Set(key(q) for q in values(direct))
    related=Dict{Tuple,Vector{NamedTuple}}()
    for q in claims
        k=key(q)
        k in routes && push!(get!(Vector{NamedTuple},related,k),q)
    end
    related_refs=Set(response_field(q,:query_ref) for group in values(related) for q in group)
    outcomes=Dict(response_field(c,:query_ref)=>Symbol(response_field(c,:status)) for c in checks
        if response_field(c,:query_ref) in related_refs)
    return map(sort!(collect(keys(direct)))) do ref
        q=direct[ref]
        qualification=response_field(q,:qualification)
        qualification isa String || error("An executed effect query has no qualification scope")
        status=outcomes[ref]
        alternatives=filter(p->response_field(p,:query_ref)!=ref && outcomes[response_field(p,:query_ref)]==:supported &&
            same_effect_use(q,p),related[key(q)])
        sort!(alternatives;by=p->response_field(p,:query_ref))
        equivalent=[effect_reader_proof(p,:supported) for p in alternatives]
        basis=[q;alternatives]
        choice=effect_reader_proof(q,status)
        origin=(kind=:effect_adjudication,event=event["event_id"],before=event["before_ref"],
            cutoff=event["sequence"],action=event["action"],query=ref,version=response_field(q,:definition_version),
            scope=(;context=response_field(q,:context),channel=response_field(q,:channel),
                window=Symbol(response_field(q,:window)),phase=response_field(q,:phase),
                binding=effect_operand_digest(q)),
            uses=unique(uses[ref]),choice,equivalent)
        refs=String[event["before_ref"],event["event_id"],ref]
        for p in basis
            append!(refs,effect_use_versions(p))
            append!(refs,response_field(p,:reads,()))
        end
        watches=NamedTuple[]
        for p in (choice,equivalent...)
            push!(watches,effect_dependency_watch(p.definition,p.qualification))
            append!(watches,(effect_dependency_watch(r.definition,r.scope) for r in p.operands))
        end
        return (;id=semantic_hash(["effect-adjudication",origin.event,ref]),origin,
            reads=sort!(unique(refs)),watches=unique(watches))
    end
end

function register_receipt_effect_reads!(index,reads)
    for r in reads
        register_consumer!(index,r.id,r.origin;reads=r.reads,watches=r.watches)
    end
end

function effect_feedback_changed!(updates,index,key,previous,current)
    isnothing(updates) && return
    previous==current && return
    definition,qualification=key
    space=effect_dependency_watch(definition,qualification).space
    readers=get(index.watches,(:range,space,1,qualification),())
    isempty(readers) && return
    validation_changed=!isnothing(previous) &&
        isnothing(get(previous,:control_validation,nothing))!=isnothing(get(current,:control_validation,nothing))
    if isnothing(previous) || previous.status!=current.status || current.status==:refuted || validation_changed ||
            any(in(index.invalid),readers)
        push!(updates,space=>(qualification,))
    end
    return
end

function surviving_effect_read(feedback,reader;control=false)
    row=get(feedback,(reader.definition,reader.qualification),nothing)
    status=isnothing(row) ? reader.status : row.status
    status==:supported || return nothing
    if control && !isempty(reader.operands) && (isnothing(row) || hasproperty(row,:control_validation))
        validation=effect_control_support(row)
        isnothing(validation) && return nothing
        source=validation.event
    else
        source=isnothing(row) ? nothing : row.event
    end
    pending=typed_output_revalidation(feedback,reader.definition,reader.qualification,reader.operands,nothing;
        include_head=true).pending
    isempty(pending) || return nothing
    return (;reader.query,event=source)
end

"""Revalidate only actual consumers of the changed definition at this binding."""
function apply_effect_read_impacts!(knowledge,changes,event)
    isempty(changes) && return NamedTuple[]
    index=knowledge.dependencies
    ordered=sort!(collect(changes);by=c->(first(c),last(c)))
    updates=[(;kind=:range,space,values) for (space,values) in ordered]
    hits=affected_by(index;updates)
    reports=NamedTuple[]
    for hit in hits
        hit.origin.kind==:effect_adjudication || continue
        origin=index.owners[hit.id].origin
        survivor=nothing
        control=any(use->use.kind==:control,origin.uses)
        for reader in (origin.choice,origin.equivalent...)
            survivor=surviving_effect_read(knowledge.query_feedback,reader;control)
            isnothing(survivor) || break
        end
        status=if isnothing(survivor)
            push!(index.invalid,hit.id)
            :recheck
        else
            delete!(index.invalid,hit.id)
            :preserved
        end
        id=semantic_hash(["effect-impact",event["event_id"],hit.id])
        read=(kind=:effect_impact,event=event["event_id"],cutoff=event["sequence"],
            source=hit.id,source_event=origin.event,origin.query,origin.version,origin.scope,status,survivor,causes=hit.causes)
        register_consumer!(index,id,read;reads=[hit.id,origin.event,origin.version,event["event_id"]])
        push!(reports,(;id,read...))
    end
    return reports
end

function register_learning_evaluation!(knowledge,answer,trial,revised,event)
    id=semantic_hash(["learning-evaluation",event["event_id"],answer.request,revised.version])
    origin=(kind=:learning_evaluation,event=event["event_id"],cutoff=event["sequence"],
        before=trial.sample.before_id,trial.action,query=answer.request,version=revised.version,
        truth=revised.truth,meaning=revised.meaning,consumer=:candidate_evaluation)
    register_consumer!(knowledge.dependencies,id,origin;reads=[origin.before,answer.event,answer.origin,
        answer.request,origin.version,answer.prior.version])
    return (;id,origin...)
end

function record_open_continuation_learning!(changes,result)
    isnothing(result.gain) && return
    gain=result.gain
    record_learning_change!(changes,result.event,gain.consumer,result.request,(result.origin,result.scope),
        (gain.prior.meaning,gain.prior.truth),(gain.revised.meaning,gain.revised.truth),gain)
end

"""Read the repaired definition on the original query's public input and operand."""
function recheck_open_queries!(knowledge,model,trial,duty,event)
    bindings=get(duty,:bindings,())
    isempty(bindings) && return NamedTuple[]
    sample=trial.sample
    groups=public_components(sample.before)
    evaluated=open_repair_evaluation(model,sample.before,groups,trial.action,sample.previous_actions,
        isnothing(trial.effects) ? () : trial_meters(trial.effects),sample.before_id;transients=sample.previous_transients)
    version=active_id(model)
    meaning=mechanism_digest(model)
    return map(bindings) do q
        q.before==sample.before_id && q.action==trial.action || error("Refit moved to a different before-action input")
        port=get(evaluated.fragments,q.port,nothing)
        bound=!isnothing(port) && q.phase==-1 && q.window==:final &&
            scope_key(port)==q.channel && semantic_hash(program_input(port))==q.binding
        truth=bound ? evaluated.truth : unknown_truth
        status = if !bound
            :unresolved_binding
        elseif truth==proven && !isnothing(port.expected) && !joint_alternatives(get(port,:joint_prediction,nothing))
            :predicted
        elseif truth==disproven
            q.semantics==:total ? :absent : :inapplicable
        else
            :unresolved
        end
        value=status==:predicted ? port.expected : nothing
        origin=(kind=:original_query_recomputation,event=event["event_id"],cutoff=event["sequence"],source=sample.event_id,
            q.before,q.action,query=q.query_ref,previous_version=duty.parent,version,meaning,
            scope=(;q.channel,q.window,q.phase,q.binding),q.semantics,original=q.value,status,truth,value)
        refs=String[sample.before_id,sample.event_id,event["event_id"],q.query_ref,version]
        bound && append!(refs,get(port,:reads,()))
        id=semantic_hash(["open-query-recomputation",event["event_id"],q.query_ref,version])
        register_consumer!(knowledge.dependencies,id,origin;reads=refs)
        return (;id,origin...)
    end
end

function record_open_query_rechecks!(knowledge,duty,result,event)
    (!haskey(event,"sequence") || isempty(get(duty,:bindings,())) || !hasproperty(result,:domain)) &&
        return result
    source=only(t for t in knowledge.trials if t.sample.event_id==result.event)
    table,key=open_condition_slot(knowledge,duty.rule.id)
    model=table[key]
    active_id(model)==result.replacement && mechanism_digest(model)==result.domain.meaning ||
        error("Recomputed query lost its revised definition")
    return merge(result,(recomputed=recheck_open_queries!(knowledge,model,source,duty,event),))
end
