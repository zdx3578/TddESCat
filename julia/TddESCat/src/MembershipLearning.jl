# The durable part contains only data owned by the cognitive checkpoint.
# Timers, strategy objects, task identities and resumable positions cannot
# be deserialized as live authority.
function member_journal(;review=0,revision=0,cardinality=0,gates=0)
    review===0 || review===MEMBER_REVIEW_VERSION || error("Unsupported member review")
    revision===0 || (revision===MEMBER_REVISION_VERSION && review===MEMBER_REVIEW_VERSION) ||
        error("Unsupported member revision")
    result=(;version=MEMBER_OBSERVER_VERSION,frames=Dict{String,Int}(),
        active=NamedTuple[],seed=NamedTuple[],series=Dict{String,NamedTuple}(),
        pending=NamedTuple[],withdrawn=Set{String}(),settled=Dict{String,Int}(),
        totals=Dict{String,Int}())
    review===0 || (result=merge(result,(;review_version=review)))
    revision===0 || (result=merge(result,(;revision_version=revision)))
    gates===0 || cardinality===CARDINALITY_REQUEST_VERSION || error("Gate without count acquisition")
    cardinality===0 && return result
    cardinality===CARDINALITY_REQUEST_VERSION && revision===MEMBER_REVISION_VERSION ||
        error("Invalid count acquisition protocol")
    return merge(result,(;cardinality=cardinality_journal(;gates)))
end

member_series_id(family,caller)=string(family,"/",caller)
function member_series(family,caller)
    return (;family,caller=string(caller),phase="discovery",calibration=NamedTuple[],
        discovery=NamedTuple[],validation=NamedTuple[],audit=NamedTuple[],
        program=nothing,approval=nothing,reason=nothing)
end

function new_member_router(journal)
    journal.version===MEMBER_OBSERVER_VERSION && length(journal.active)<=1 && length(journal.seed)<=1 ||
        error("Unsupported member journal")
    revision=get(journal,:revision_version,0)
    revision===0 || (revision===MEMBER_REVISION_VERSION && get(journal,:review_version,0)===MEMBER_REVIEW_VERSION) ||
        error("Unknown member revision")
    cardinality_version(journal)===0 || revision===MEMBER_REVISION_VERSION ||
        error("Missing count acquisition dependencies")
    host=(;journal,invalid=Set{String}(),counters=Dict{String,Int}(),trials=NamedTuple[],
        cardinality_handlers=HandlerBinding[],
        traces=NamedTuple[],sampled=Set{Tuple}(),handlers=VerifiedRowHandler[],events=NamedTuple[],
        first=Dict{Tuple,NamedTuple}())
    router=MemberRouter(Dict{String,Union{Nothing,String}}(),0,();learning=host)
    if !isempty(journal.seed)
        seed=only(journal.seed)
        verify_member_seed(seed)
        regenerated=synthesize_row_handler([seed.sample],(handler_condition(),))
        regenerated.status===:candidate && regenerated.program===seed.program ||
            error("Unreproducible membership handler")
        push!(host.handlers,VerifiedRowHandler(seed.program))
    end
    restore_cardinality!(host)
    rebuild_member_permits!(router)
    return router
end

function with_member_router(f,contract,frozen,restored)
    version=get(contract,"member_observer_version",0)
    version===0 && return f()
    !frozen && version===MEMBER_OBSERVER_VERSION || error("Unexpected member observation contract")
    review=get(contract,"member_review_version",0)
    revision=get(contract,"member_revision_version",0)
    cardinality=get(contract,"cardinality_request_version",0)
    gates=get(contract,"cardinality_gate_version",0)
    journal=isnothing(restored) ? member_journal(;review,revision,cardinality,gates) : restored.state.membership
    cardinality_gate_version(journal)===gates || error("Changed gate evidence protocol")
    cardinality_version(journal)===cardinality || error("Changed count request protocol")
    get(journal,:review_version,0)===review && get(journal,:revision_version,0)===revision ||
        error("Changed review or revision protocol")
    service=new_member_router(journal)
    return Base.ScopedValues.with(f,MEMBER_ROUTER=>service)
end

function active_member_service()
    r=MEMBER_ROUTER[]
    (isnothing(r) || r.owner!==current_task() || isnothing(r.learning)) && return nothing
    return r
end

function bind_member_journal!(groups,invalid)
    service=active_member_service()
    isnothing(service) && return nothing
    service.groups=groups
    service.learning=merge(service.learning,(;invalid))
    return service.learning.journal
end

function charge_member!(service,name,n=1)
    host=service.learning
    for counts in (host.counters,host.journal.totals)
        counts[name]=get(counts,name,0)+n
    end
end

# A source proof is useful only after a row handler exists. The live
# journal can acquire it strictly inside an unsealed measurement window.
# Read-only semantic comparisons without a router only keep the local fact.
function issue_component_keys!(e,edges,colors)
    service=MEMBER_ROUTER[]
    isnothing(service) && return remember_component_keys!(e,edges,colors)
    membership_route_live() || return false
    isnothing(service.learning) && return remember_component_keys!(e,edges,colors)
    isempty(service.learning.handlers) && return false
    begin_ns=time_ns()
    issued=remember_component_keys!(e,edges,colors)
    charge_member!(service,issued ? "component_issued" : "component_no_epoch")
    charge_member!(service,"component_issue_ns",Int(time_ns()-begin_ns))
    return issued
end

# Distinguish a cheap probe from a result actually used by the solver.
# Keep the paid domain/key work even when no inclusion can be justified.
function count_member_keys!(service,work,live)
    isnothing(work) && return nothing
    counts=get(work,:counts,nothing)
    isnothing(counts) && return nothing
    prefix=live ? "component_served_" : "component_trial_"
    charge_member!(service,prefix*"calls")
    for field in (:inclusions,:domain_rows,:key_rows,:rechecks,:open)
        n=get(counts,field,0)
        n>0 && charge_member!(service,prefix*string(field),n)
    end
    live || return nothing
    return (;ordinal=service.learning.counters["component_served_calls"],counts)
end

function member_trace!(service,row)
    isnothing(ACTIVE_EXECUTION[]) && return
    push!(service.learning.traces,row)
end

function drain_member_trace!()
    service=active_member_service()
    isnothing(service) && return nothing
    records=service.learning.traces
    isempty(records) && return nothing
    result=copy(records)
    empty!(records)
    return result
end

function member_seed_origin(seed)
    return (;seed.event,seed.group)
end

function verify_member_seed(entry)
    data=Base.structdiff(entry,(;seal=nothing))
    semantic_hash(data)==entry.seal || error("Changed member handler source")
    entry.sample==handler_snapshot(entry.sample.proofs;closed=entry.sample.closed) ||
        error("Changed member handler example")
    input=entry.source
    input.phase=="seed" && (input.event,input.group,input.order)==(entry.event,entry.group,entry.order) ||
        error("Rebound member handler source")
    expected=entry.sample.closed ? NamedTuple[] : [handler_proof((input.target,),entry.witness)]
    entry.sample==handler_snapshot(expected;closed=entry.sample.closed) ||
        error("Wrong proof for membership example")
    entry.program.conditions==(handler_condition(),) || error("Unexpected member predicate")
    validate_row_handler(entry.program)
end

function rebuild_member_permits!(service)
    host=service.learning
    journal=host.journal
    empty!(service.permits)
    isempty(journal.seed) && !isempty(journal.series) && error("Missing membership handler seed")
    for (id,record) in journal.series
        id==member_series_id(record.family,record.caller) || error("Wrong member family")
        record.phase in ("discovery","validation","ready","retired") || error("Unknown member phase")
        history=member_lineage(record)
        isempty(history) || get(journal,:revision_version,0)===MEMBER_REVISION_VERSION ||
            error("Unexpected observer revisions")
        record.phase=="retired" && continue
        seed=only(journal.seed)
        length(record.calibration)==1 || error("Missing membership calibration")
        all(Iterators.flatten((record.calibration,record.discovery,record.validation,record.audit))) do r
            r.family==record.family && r.caller==record.caller && r.order>seed.order &&
                r.handler==seed.program.definition && r.group!=seed.group && r.event!=seed.event
        end || error("Changed membership training partition")
        if record.phase in ("ready","validation")
            length(unique(r.group for r in record.discovery))>=2 || error("Missing discovery groups")
            found=reconstruct_member_observer(record.discovery,history)
            found.status===:candidate && found.program===record.program || error("Changed membership observer")
        end
        record.phase=="ready" || continue
        length(unique(r.group for r in record.validation))>=2 || error("Missing validation groups")
        all(r->r.order>record.approval.through &&
                !any(s->s.group==r.group,(record.program.source...,record.approval.source...)),record.audit) ||
            error("Reused approval source")
        permit=MemberPermit(only(host.handlers),record.discovery,record.validation;
            revisions=member_lineage(record),seeds=(member_seed_origin(seed),))
        permit.approval===record.approval || error("Changed membership approval")
        service.permits[(record.family,record.caller)]=permit
    end
    return nothing
end

function valid_member_input(service,event,group)
    invalid=service.learning.invalid
    return !isnothing(group) && event ∉ invalid && group ∉ invalid &&
        confirmation_group(service.groups,event)==group
end

function retire_member_series!(service,id,reason)
    journal=service.learning.journal
    record=journal.series[id]
    record.phase=="retired" && return
    delete!(service.permits,(record.family,record.caller))
    journal.series[id]=merge(record,(;phase="retired",reason))
    charge_member!(service,"retired")
    member_trace!(service,(;kind="retired",id,reason,service.order))
end

function check_member_sources!(service)
    host=service.learning
    journal=host.journal
    isempty(journal.seed) && return
    seed=only(journal.seed)
    if !valid_member_input(service,seed.event,seed.group) || seed.witness in host.invalid
        push!(journal.withdrawn,seed.program.definition)
        empty!(service.permits)
    end
    for (id,record) in journal.series
        record.phase=="retired" && continue
        if seed.program.definition in journal.withdrawn ||
                any(r->!valid_member_input(service,r.event,r.group),
                    Iterators.flatten((record.discovery,record.validation,record.audit)))
            retire_member_series!(service,id,"origin_withdrawn")
        end
    end
end

function abandon_member_samples!(journal,service)
    isempty(journal.active) && return
    mark_cognitive_write!(:membership)
    # The measurements are paid but cannot certify any ordinary command.
    count=length(journal.pending)
    if isnothing(service)
        journal.totals["abandoned_samples"]=get(journal.totals,"abandoned_samples",0)+count
    else
        service.learning.journal===journal || error("Wrong checkpoint owns abandoned membership evidence")
        charge_member!(service,"abandoned_samples",count)
    end
    clear_cardinality_trials!(journal)
    empty!(journal.active)
    empty!(journal.pending)
    nothing
end

function reset_member_command!(state,event)
    journal=get(state,:membership,nothing)
    isnothing(journal) && return
    event["action"]["id"]==0 && event["completion"]=="confirmed" ||
        error("Expected a confirmed reset")
    isempty(journal.active) && return
    active=only(journal.active)
    active.before==event["before_ref"] && active.sequence==event["sequence"] && !haskey(active,:samples) ||
        error("Reset cannot abandon a different member command")
    abandon_member_samples!(journal,active_member_service())
end

function open_member_command!(entry,sequence)
    service=active_member_service()
    isnothing(service) && return
    host=service.learning
    journal=host.journal
    before=entry.event["event_id"]
    source=entry.event["sequence"]
    source<sequence || error("Member frame crossed command")
    get!(journal.frames,before,source)==source || error("Member source order changed")
    abandon_member_samples!(journal,service)
    empty!(host.counters)
    empty!(host.sampled)
    empty!(host.first)
    empty!(host.trials)
    empty!(host.events)
    service.order=sequence
    ticket=(;before,sequence)
    if haskey(journal,:review_version)
        ticket=merge(ticket,(;journal.review_version))
    end
    haskey(journal,:revision_version) && (ticket=merge(ticket,(;journal.revision_version)))
    push!(journal.active,ticket)
    check_member_sources!(service)
    activate_member_methods!(service)
end

function member_proposal_source(service,compiled,e,target,caller,request,family)
    host=service.learning
    journal=host.journal
    isempty(journal.active) && return nothing
    e.scope.episode=="visible-frame" || (charge_member!(service,"nonpublic");return nothing)
    event=e.scope.frame_ref
    group=confirmation_group(service.groups,event)
    order=get(journal.frames,event,nothing)
    if isnothing(order) || order>=service.order || !valid_member_input(service,event,group)
        charge_member!(service,"no_source")
        return nothing
    end
    isnothing(family) && (charge_member!(service,"unsupported");return nothing)
    id=member_series_id(family,caller)
    seed=isempty(journal.seed)
    if seed
        any(p->p.kind=="seed",journal.pending) && return nothing
    else
        parent=only(journal.seed)
        (parent.program.definition in journal.withdrawn || order<=parent.order || group==parent.group) && return nothing
    end
    record=get(journal.series,id,nothing)
    phase=seed ? "seed" : isnothing(record) ? "discovery" : record.phase
    if !isnothing(record)
        phase=="retired" && return nothing
        if phase=="validation"
            (order<=record.program.through || any(r->r.group==group,record.program.source)) && return nothing
        elseif phase=="ready"
            # The first new frame per confirmed source is checked once.
            (order<=record.approval.through || any(r->r.group==group,record.audit)) && return nothing
            any(r->r.group==group,record.program.source) && return nothing
            any(r->r.group==group,record.approval.source) && return nothing
        end
    end
    fields=member_fields(request,e,compiled)
    # Only a candidate already using an extra distinction can request
    # another price in the same group and original binary cell.
    extra=!isnothing(record) && !isempty(member_lineage(record))
    projected=extra ? member_read_fields(request,e,compiled,record.program.fields) : ()
    key=(id,group,fields,projected)
    key in host.sampled && return nothing
    if !isnothing(record) && phase!="ready"
        prior=phase=="validation" ? record.validation : record.discovery
        any(r->r.group==group && r.features==fields &&
            (!extra || member_price_key(r,record.program.fields)==projected),prior) && return nothing
    end
    push!(host.sampled,key)
    return (;id,group,event,order,family,caller=string(caller),phase,target,fields,
        scope=Tuple(scope_identity(e.scope)),term=first(request.site.args),request.context.rights)
end

# Collect only the evidence that actually answered the first consumer.
# The fixed completion rules are verified separately by the finite checker.
function member_seed_example(input,answer)
    proofs=answer.verdict==proven ? [handler_proof((input.target,),answer.witness)] : NamedTuple[]
    sample=handler_snapshot(proofs;closed=answer.verdict==disproven)
    return (;kind="seed",input,answer.witness,sample)
end

function prepare_member_comparison(service,compiled,e,target,caller,request,family)
    isnothing(service.learning) && return nothing
    host=service.learning
    start=time_ns()
    input=member_proposal_source(service,compiled,e,target,caller,request,family)
    revision=!isnothing(input) && input.phase!="seed" && haskey(host.journal,:revision_version)
    if revision
        profile=@timed member_input_size(request,e)
        input=merge(input,(;input_size=profile.value,profile_ns=compression_ns(profile)))
        charge_member!(service,"profile_ns",input.profile_ns)
        charge_member!(service,"profile_reads",length(request.context.rights))
    end
    charge_member!(service,"screen_ns",Int(time_ns()-start))
    isnothing(input) && return nothing
    input.phase=="seed" && return (;input,pair=nothing)
    # Isolate both price probes from the user's inference cache and from
    # the public receipt writer. The real consumer runs exactly once.
    first=isodd(get(host.journal.totals,"paid_pairs",0))
    timed=@timed member_pair_trial(compiled,e,request,target,only(host.handlers),input.group,input.order,caller,first;
        revision)
    revision && timed.value.input_size!=input.input_size && error("Different declared member row sizes")
    charge_member!(service,"paid_pairs")
    charge_member!(service,"comparison_ns",compression_ns(timed))
    charge_member!(service,"comparison_bytes",timed.bytes)
    trial=timed.value.measurement
    cost=(;timed.value.costs...,compile_ns=member_compile_ns(timed))
    for (k,v) in pairs(cost)
        k===:version || charge_member!(service,"pair_"*string(k),v)
    end
    if trial.status===:unsupported
        charge_member!(service,"unsupported_cut")
        return nothing
    end
    if trial.status!==:measured
        push!(host.journal.withdrawn,only(host.handlers).program.definition)
        empty!(service.permits)
        error("Membership interpreter disagrees with reference")
    end
    COMPONENT_KEY_PROOFS[] && count_member_keys!(service,trial.pull.work.handler,false)
    trial.row.features==input.fields || error("Frozen membership inputs changed")
    return (;input,pair=trial,ns=compression_ns(timed),bytes=timed.bytes,cost)
end

function record_member_delivery!(service,item,answer,route,work,e,target,request)
    host=service.learning
    isnothing(host) && return
    journal=host.journal
    isempty(journal.active) && return
    charge_member!(service,"eligible")
    charge_member!(service,"route_"*string(route))
    charge_member!(service,"advice_"*work.choice)
    charge_member!(service,"observation_ns",work.observation_ns)
    charge_member!(service,"execution_ns",work.execution_ns)
    event=e.scope.frame_ref
    grant=COMPONENT_KEY_PROOFS[] ? count_member_keys!(service,work.physical,true) : nothing
    key=(work.consumer,work.choice,string(route),work.approval,route===:demand ? event : nothing)
    isnothing(grant) || (key=(key,grant.ordinal))
    get!(host.first,key) do
        use=(;event,group=confirmation_group(service.groups,event),target,scope=Tuple(scope_identity(e.scope)),
            term=first(request.site.args),work.consumer,work.choice,route=string(route),work.definition,work.observer,work.approval,
            work.values,work.estimate_ns,work.observation_ns,work.execution_ns,observed=string(answer.verdict),
            proof=answer.witness,first=isnothing(work.physical) ? nothing : work.physical.first)
        isnothing(grant) ? use : (;use...,component=(;grant...,rights=Tuple(request.context.rights)))
    end
    isnothing(item) && return
    input=item.input
    if isnothing(item.pair)
        answer.verdict==unknown_truth && return
        row=member_seed_example(input,answer)
    else
        trial=item.pair
        if trial.direct.result.verdict!=string(answer.verdict)
            empty!(service.permits)
            error("Membership reading changed after isolated check")
        end
        price=merge(trial.row,(;observe_ns=max(work.observation_ns,trial.row.observe_ns)))
        if haskey(input,:input_size)
            # The observed path and a prospective full profile are two
            # ways of pricing the decision, never two paid deliveries.
            charge=max(work.observation_ns,trial.row.observe_ns+input.profile_ns)
            price=merge(price,(;input.input_size,observe_ns=charge,route_ns=work.observation_ns,
                fields_ns=trial.row.observe_ns))
        end
        row=(;kind="paired",input,price)
        detail=(;kind="comparison",service.order,input,price,item.ns,item.bytes,item.cost,
            estimate_ns=work.estimate_ns,choice=work.choice,route=string(route),trial.demand_first,
            trial.direct,trial.pull)
        member_trace!(service,detail)
        push!(host.trials,(;input,price,route=string(route),work.choice,item.ns,item.bytes,item.cost))
    end
    push!(journal.pending,row)
end

function candidate_member_seed!(service,sample,event)
    host=service.learning
    journal=host.journal
    isempty(journal.seed) || error("Repeated membership seed")
    input=sample.input
    valid_member_input(service,input.event,input.group) && sample.witness ∉ host.invalid || return
    fitted=@timed synthesize_row_handler([sample.sample],(handler_condition(),))
    result=fitted.value
    charge_member!(service,"synthesis_ns",compression_ns(fitted))
    charge_member!(service,"synthesis_bytes",fitted.bytes)
    result.status===:candidate || (charge_member!(service,"unsolved");return)
    data=(;input.event,input.group,input.order,sample.witness,sample.sample,result.program,
        source=input,settlement=event["event_id"])
    seed=(;data...,seal=semantic_hash(data))
    verify_member_seed(seed)
    push!(journal.seed,seed)
    push!(host.handlers,VerifiedRowHandler(result.program))
    member_trace!(service,(;kind="generation",seed,result.rejected,result.work,ns=compression_ns(fitted),fitted.bytes))
    charge_member!(service,"generated")
end

# Do not let the first compilation of either implementation determine
# which one is predicted cheaper. It remains in the cumulative account.
function apply_member_sample!(service,sample)
    host=service.learning
    journal=host.journal
    input,r=sample.input,sample.price
    seed=only(journal.seed)
    seed.program.definition in journal.withdrawn && return
    valid_member_input(service,r.event,r.group) && r.order>seed.order && r.group!=seed.group || return
    id=member_series_id(r.family,r.caller)
    id==input.id && r.handler==seed.program.definition && r.event==input.event && r.group==input.group &&
        r.features==input.fields && r.order==input.order && r.equivalent || error("Member evidence was rebound")
    if haskey(journal,:revision_version)
        input.input_size===r.input_size && r.input_size isa Int && r.input_size>=0 &&
            input.profile_ns>0 && r.observe_ns==max(r.route_ns,r.fields_ns+input.profile_ns) ||
            error("Unbound member observation")
    end
    series=get!(journal.series,id) do
        member_series(r.family,r.caller)
    end
    series.phase=="retired" && return
    series.phase==input.phase || error("Uncommitted observer version changed")
    if isempty(series.calibration)
        push!(series.calibration,r)
        charge_member!(service,"calibration")
    elseif series.phase=="discovery"
        push!(series.discovery,r)
    elseif series.phase=="validation"
        push!(series.validation,r)
    else
        push!(series.audit,r)
    end
end

# A marked counterexample may justify changing the observer. This never
# replaces the logical handler or changes a price already paid. Even on
# a recovered checkpoint a successor starts with no validation samples.
function try_member_revision!(service,id,record,event;miss_only=false)
    journal=service.learning.journal
    haskey(journal,:revision_version) || return false
    cause=member_revision_cause(record.program,record.validation,record.audit)
    isnothing(cause) && return false
    miss_only==(cause.reason=="repeated_miss") || return false
    training=[record.discovery;record.validation;record.audit]
    entry=member_revision_entry(record.program,record.discovery,record.validation,record.audit,cause)
    measured=@timed revise_member_observer(record.program,training;approved=cause.accepted)
    result=measured.value
    success=result.status===:candidate
    detail=success ? (;result.program,result.thresholds,result.collision,result.change,result.witness,result.work) : nothing
    member_trace!(service,(;kind="revision",id,event,entry,status=string(result.status),detail,
        ns=compression_ns(measured),measured.bytes))
    charge_member!(service,"revision_attempts")
    charge_member!(service,"revision_ns",compression_ns(measured))
    charge_member!(service,"revision_bytes",measured.bytes)
    success || return false
    delete!(service.permits,(record.family,record.caller))
    journal.series[id]=merge(record,(;phase="validation",discovery=training,validation=NamedTuple[],
        audit=NamedTuple[],program=result.program,approval=nothing,revisions=(member_lineage(record)...,entry)))
    charge_member!(service,"revised")
    return true
end

function promote_member_series!(service,id,event)
    host=service.learning
    journal=host.journal
    record=journal.series[id]
    record.phase=="retired" && return
    # Require two distinct roots to compare prices in each phase. Never
    # turn a retry or a confirmation of the same transaction into a vote.
    if record.phase=="discovery"
        length(unique(r.group for r in record.discovery))>=2 || return
        selected=discover_member_observer(record.discovery)
        if selected.status!==:candidate
            retire_member_series!(service,id,"unsolved_observation")
            return
        end
        record=merge(record,(;phase="validation",program=selected.program))
        member_trace!(service,(;kind="observer",id,event,selected.program,selected.witness,selected.old))
        charge_member!(service,"observers")
    elseif record.phase=="validation"
        length(unique(r.group for r in record.validation))>=2 || return
        claim=member_challenge(record.program,record.validation)
        if claim.status!==:verified
            claim.status===:no_verified_saving && try_member_revision!(service,id,record,event) && return
            retire_member_series!(service,id,string(claim.status))
            return
        end
        seed=only(journal.seed)
        permit=MemberPermit(only(host.handlers),record.discovery,record.validation;
            revisions=member_lineage(record),seeds=(member_seed_origin(seed),))
        permit.program===record.program || error("Decision changed between discovery and admission")
        record=merge(record,(;phase="ready",approval=permit.approval))
        # Only the next command may load the new table.
        member_trace!(service,(;kind="admission",id,event,permit.approval,claim.missed,claim.mistaken,claim.uncovered))
        charge_member!(service,"admitted")
    elseif record.phase=="ready" && !isempty(record.audit)
        # A service can lose a selection without losing the validity of its
        # row algebra. Stop only the previously approved physical route.
        stats=member_challenge(record.program,record.audit)
        allowed=record.approval.approved
        if stats.status ∉ (:verified,:no_verified_saving) ||
                any(s->s.ns<=0 && any(c->c.key==s.key,allowed),stats.stats)
            try_member_revision!(service,id,record,event) && return
            retire_member_series!(service,id,"measured_regression")
            return
        end
        if any(s->s.ns>0 && s.groups>=2 && all(c->c.key!=s.key,allowed),stats.stats)
            try_member_revision!(service,id,record,event;miss_only=true) && return
        end
    end
    journal.series[id]=record
end

function check_member_snapshot(journal,active)
    check_cardinality_window(journal,active)
    haskey(active,:samples) || error("Unsealed membership samples")
    get(active,:revision_version,0)===get(journal,:revision_version,0) || error("Rebound observer revision")
    if !haskey(active,:review)
        active.samples==semantic_hash(journal.pending) || error("Changed pending membership samples")
        return
    end
    r=active.review
    get(journal,:review_version,0)===MEMBER_REVIEW_VERSION===get(active,:review_version,0) &&
        r.parent==active.seal && r.order==active.sequence && r.before==active.before &&
        strict_integer(r.prefix) && 0<=r.prefix<=length(journal.pending) &&
        active.samples==semantic_hash(journal.pending[1:r.prefix]) &&
        r.samples==semantic_hash(journal.pending) && r.replayed isa Bool &&
        (r.ordinary && !r.replayed || r.prefix==length(journal.pending)) &&
        r.seal==semantic_hash(Base.structdiff(r,(;seal=nothing))) ||
        error("Unbound post-receipt membership review")
end

"""Run the ordinary ingestion exactly once. Existing grants may serve its
truth-only requests. A second seal records the entire paid prefix without
altering the dispatch ticket. Checkpoint replay does not obtain new samples."""
function with_member_review(f,state,event,record;frozen=false,replay=false)
    service=active_member_service()
    (isnothing(service) || frozen || replay) && return f()
    host=service.learning
    journal=host.journal
    get(journal,:review_version,0)===0 && return f()
    get(state,:membership,nothing)===journal || error("Foreign receipt review")
    active=only(journal.active)
    d=record["member_observer"]
    isnothing(MEMBER_REVIEW[]) && !haskey(active,:review) &&
        active.review_version===MEMBER_REVIEW_VERSION && d.seal==active.seal &&
        active.before==d.before==event["before_ref"] && active.sequence==event["sequence"]==service.order &&
        event["completion"]=="confirmed" && !haskey(journal.settled,event["event_id"]) ||
        error("Wrong membership review window")
    check_member_snapshot(journal,active)
    prefix=length(journal.pending)
    ordinary=event["action"]["id"] in 1:6
    # The causal frame index was frozen by open_member_command!. Even
    # inside this window the newly returned observation is ineligible.
    result=Base.ScopedValues.with(f,MEMBER_REVIEW=>(ordinary ? active.seal : nothing))
    only(journal.active)===active && active.samples==semantic_hash(journal.pending[1:prefix]) ||
        error("Review modified frozen dispatch evidence")
    data=(;replayed=false,parent=active.seal,before=active.before,order=active.sequence,event=event["event_id"],
        response=event["response_blob"],ordinary,prefix,samples=semantic_hash(journal.pending),
        counters=copy(host.counters),trials=copy(host.trials),uses=collect(values(host.first)),
        cardinality_window(journal)...)
    journal.active[1]=merge(active,(;review=(;data...,seal=semantic_hash(data))))
    return result
end

# A receipt can already exist when the dispatch checkpoint is reopened.
# In that case its pre-dispatch measurements are the entire paid history.
function recover_member_review!(state,event,record)
    journal=get(state,:membership,nothing)
    (isnothing(journal) || !haskey(journal,:review_version)) && return
    active=only(journal.active)
    d=record["member_observer"]
    check_member_snapshot(journal,active)
    !haskey(active,:review) && journal.review_version===MEMBER_REVIEW_VERSION===active.review_version &&
        active.seal==d.seal && active.samples==d.samples &&
        semantic_hash(Base.structdiff(d,(;seal=nothing)))==d.seal &&
        active.before==d.before==event["before_ref"] && active.sequence==d.sequence==event["sequence"] &&
        event["completion"]=="confirmed" || error("Wrong replayed membership ticket")
    data=(;replayed=true,parent=active.seal,before=active.before,order=active.sequence,event=event["event_id"],
        response=event["response_blob"],ordinary=event["action"]["id"] in 1:6,prefix=length(journal.pending),
        d.samples,d.counters,d.trials,d.uses,cardinality_window(journal)...)
    journal.active[1]=merge(active,(;review=(;data...,seal=semantic_hash(data))))
    return nothing
end

function close_member_command!(state,event)
    service=active_member_service()
    if isnothing(service)
        # Recovery of an already dispatched command can precede the
        # construction of the next live session. Only its own sealed
        # evidence is eligible. Never replay a reader to fill in samples.
        journal=get(state,:membership,nothing)
        (isnothing(journal) || isempty(journal.active)) && return
        active=only(journal.active)
        active.sequence==event["sequence"] || return
        check_member_snapshot(journal,active)
        resumed=new_member_router(journal)
        resumed.order=active.sequence
        return Base.ScopedValues.with(MEMBER_ROUTER=>resumed) do
            bind_member_journal!(state.confirmations.seen,state.knowledge.dependencies.invalid)
            close_member_command!(state,event)
        end
    end
    host=service.learning
    journal=host.journal
    get(state,:membership,nothing)===journal || error("Wrong checkpoint owns membership evidence")
    isempty(journal.active) && return
    active=only(journal.active)
    event["sequence"]==active.sequence || return
    haskey(active,:samples) && check_member_snapshot(journal,active)
    ref=event["event_id"]
    event["before_ref"]==active.before && !haskey(journal.settled,ref) ||
        error("Membership settlement is out of order")
    event["completion"]=="confirmed" || error("Missing confirmed membership source")
    if haskey(active,:review_version) && !haskey(active,:review)
        error("Missing confirmed membership review")
    end
    if haskey(active,:review)
        r=active.review
        r.event==ref && r.response==event["response_blob"] && r.ordinary==(event["action"]["id"] in 1:6) ||
            error("Membership review belongs to a different response")
        isempty(host.counters) && merge!(host.counters,r.counters)
        host.counters==r.counters || error("Unsealed work after review")
    end
    # A bounded writer may reuse the preceding checkpoint of this very
    # event. Settlement mutates the journal in place even without a seed.
    mark_cognitive_write!(:membership)
    profile=(;)
    measured=@timed begin
        check_member_sources!(service)
        profile=settle_cardinality!(service,event)
        affected=Set{String}()
        if event["action"]["id"] in 1:6
            for sample in journal.pending
                if sample.kind=="seed"
                    candidate_member_seed!(service,sample,event)
                elseif sample.kind=="paired"
                    apply_member_sample!(service,sample)
                    push!(affected,sample.input.id)
                else
                    error("Unexpected membership evidence")
                end
            end
            for id in sort!(collect(affected))
                haskey(journal.series,id) && promote_member_series!(service,id,ref)
            end
        else
            charge_member!(service,"isolated")
        end
        journal.settled[ref]=event["sequence"]
        clear_cardinality_trials!(journal)
        empty!(journal.pending)
        empty!(journal.active)
    end
    charge_member!(service,"settlement_ns",compression_ns(measured))
    charge_member!(service,"settlement_bytes",measured.bytes)
    member_trace!(service,(;kind="settlement",event=ref,active...,profile...,totals=copy(journal.totals),
        counters=copy(host.counters),first=collect(values(host.first)),ns=compression_ns(measured),measured.bytes))
    return nothing
end

function issued_member_methods(service)
    return sort!([(;p.program.family,p.program.caller,handler=p.handler.program.definition,
        observer=p.program.definition,approval=p.approval.definition,through=p.approval.through)
        for p in values(service.permits)];by=r->(r.family,r.caller))
end

# Rebuild a key once at the first public transaction following a successful
# checkpoint. No replay can change the interpretation of an unpaid ticket.
function activate_member_methods!(service)
    host=service.learning
    journal=host.journal
    isempty(journal.seed) && return
    seed=only(journal.seed)
    seed.program.definition in journal.withdrawn && return
    for record in values(journal.series)
        record.phase=="ready" || continue
        key=(record.family,record.caller)
        haskey(service.permits,key) && continue
        validation=@timed MemberPermit(only(host.handlers),record.discovery,record.validation;
            revisions=member_lineage(record),seeds=(member_seed_origin(seed),))
        permit=validation.value
        permit.approval===record.approval || error("Stale membership adoption")
        charge_member!(service,"activation_ns",compression_ns(validation))
        service.permits[key]=permit
    end
end

function record_member_decision!(record;tentative=false)
    service=active_member_service()
    isnothing(service) && return
    host=service.learning
    journal=host.journal
    active=only(journal.active)
    active.before==record["before_ref"] || error("Member decision moved across observations")
    seed=isempty(journal.seed) ? nothing : only(journal.seed)
    haskey(active,:seal) && error("Membership evidence already sealed")
    samples=semantic_hash(journal.pending)
    material=(;version=journal.version,active...,samples,cardinality_window(journal)...,methods=issued_member_methods(service),
        handler=isnothing(seed) ? nothing : seed.program.definition,
        origin=isnothing(seed) ? nothing : member_seed_origin(seed),
        counters=copy(host.counters),trials=copy(host.trials),uses=collect(values(host.first)))
    seal=semantic_hash(material)
    record["member_observer"]=(;material...,seal)
    tentative || seal_member_decision!(record)
    return nothing
end

function seal_member_decision!(record)
    service=active_member_service()
    isnothing(service) && return
    journal=service.learning.journal
    active=only(journal.active)
    d=record["member_observer"]
    !haskey(active,:seal) && (d.before,d.sequence)==(active.before,active.sequence) ||
        error("Unexpected membership sealing order")
    get(d,:cardinality,nothing)==get(cardinality_window(journal),:cardinality,nothing) ||
        error("Changed evidence while sealing count request")
    journal.active[1]=(;active...,d.samples,d.seal,cardinality_window(journal)...)
    return nothing
end

function check_member_ticket(record,protocol)
    enabled=get(protocol,:member_observer_version,0)===MEMBER_OBSERVER_VERSION
    haskey(record,"member_observer")==enabled || error("Missing or unexpected membership observation")
    enabled || return
    d=record["member_observer"]
    d.version===MEMBER_OBSERVER_VERSION && d.before==record["before_ref"] &&
        cardinality_version(d)===get(protocol,:cardinality_request_version,0) &&
        cardinality_gate_version(d)===get(protocol,:cardinality_gate_version,0) &&
        get(d,:review_version,0)===get(protocol,:member_review_version,0) &&
        get(d,:revision_version,0)===get(protocol,:member_revision_version,0) &&
        d.seal==semantic_hash(Base.structdiff(d,(;seal=nothing))) ||
        error("Changed membership decision")
    return nothing
end

function check_member_dispatch!(state,record,sequence,before)
    journal=get(state,:membership,nothing)
    if isnothing(journal)
        haskey(record,"member_observer") && error("Membership observation without service")
        return
    end
    check_member_ticket(record,(;member_observer_version=journal.version,cardinality_request_version=cardinality_version(journal),
        cardinality_gate_version=cardinality_gate_version(journal),
        member_review_version=get(journal,:review_version,0),member_revision_version=get(journal,:revision_version,0)))
    active=only(journal.active)
    check_member_snapshot(journal,active)
    d=record["member_observer"]
    !haskey(active,:review) && isnothing(MEMBER_REVIEW[]) &&
        d.sequence==sequence==active.sequence && d.before==before==active.before &&
        d.seal==active.seal && d.samples==active.samples || error("Membership ticket rebound")
    service=active_member_service()
    !isnothing(service) && service.learning.journal===journal && service.order==sequence ||
        error("Wrong membership session")
    d.methods==issued_member_methods(service) || error("Changed membership permission")
    if haskey(journal,:cardinality)
        profile=d.cardinality
        profile==active.cardinality || error("Rebound count dispatch")
        sample=profile.sample
        if !isnothing(sample)
            current_cardinality_source(service,sample) &&
                all(r->current_cardinality_source(service,r.sample),journal.cardinality.history) ||
                error("Revoked count delivery")
        end
    end
    for use in d.uses
        use.route=="demand" || continue
        valid_member_input(service,use.event,use.group) || error("Withdrawn membership input")
        permit=only(p for p in values(service.permits) if p.approval.definition==use.approval)
        permit.program.caller==use.consumer && permit.program.definition==use.observer &&
            permit.handler.program.definition==use.definition &&
            current_member_permit(permit,service.groups,use.event,get(journal.frames,use.event,0),
                service.learning.invalid) &&
            only(journal.seed).witness ∉ service.learning.invalid && use.definition ∉ journal.withdrawn ||
            error("Withdrawn membership method")
    end
    return nothing
end

# In a rejected candidate the generator consumes at most the first
# contrary and first unreadable certificates. Keep their original proofs.
# A successful candidate always takes the full certificate path.
function judge_member_contexts(compiled,contexts,connectivity,examples,labelled)
    if !membership_route_live()
        return [relation_truth(compiled,observed,connectivity) for observed in contexts]
    end
    contrary=unreadable=false
    values=NamedTuple[]
    for (i,observed) in pairs(contexts)
        labelled_here=examples[i].verdict!=unknown_truth
        screened=contrary || unreadable
        caller=screened ? :candidate_screen : :certificate
        answer=relation_truth(compiled,observed,connectivity;caller)
        missing=labelled_here && answer.verdict==unknown_truth
        refutes=labelled_here && !missing && answer.verdict!=examples[i].verdict
        if hasproperty(answer,:proposition_only) && ((missing && !unreadable) || (refutes && !contrary))
            full=relation_truth(compiled,observed,connectivity)
            full.verdict==answer.verdict || error("A guard counterexample lost its original proof")
            answer=full
            service=active_member_service()
            isnothing(service) || charge_member!(service,"full_certificate_rechecks")
        end
        contrary |= refutes
        unreadable |= missing
        push!(values,answer)
    end
    return values
end
