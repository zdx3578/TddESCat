effect_dependency_watch(definition,qualification) =
    (kind=:range,space=("effect-qualification",definition),pattern=(qualification,))

function effect_reader_proof(query,status)
    operands=NamedTuple[(;definition=response_field(r,:definition),scope=response_field(r,:scope))
        for r in response_field(query,:output_reads,())]
    return (;query=response_field(query,:query_ref),definition=response_field(query,:definition),
        qualification=response_field(query,:qualification),status,operands)
end

effect_use_key(q) = (response_field(q,:definition_version),response_field(q,:port),effect_answer_key(q))

function effect_operand_digest(query, operands=nothing)
    digest=response_field(query,:operand_digest)
    isnothing(digest) || return digest
    operand=response_field(query,:operand)
    isnothing(operands) && return semantic_hash(operand)
    return get!(() -> semantic_hash(operand),operands,operand)
end

effect_read_scope(q) = (context=response_field(q,:context),channel=response_field(q,:channel),
    window=Symbol(response_field(q,:window)),phase=response_field(q,:phase),binding=effect_operand_digest(q))

effect_choice_watch(context) = (kind=:interest,space=("effect-choice",),pattern=(context,))
has_pending_effect_choices(index) = haskey(index.watches,(:interest,("effect-choice",),:all))

function pending_effect_choices(index,context)
    grouped=Dict{PublicActionKey,Vector{NamedTuple}}()
    ids=get(index.watches,watch_keys(effect_choice_watch(context)),())
    for id in sort!(collect(ids))
        impact=index.owners[id].origin
        origin=index.owners[impact.source].origin
        push!(get!(Vector{NamedTuple},grouped,action_key(origin.action)),(;id,impact...))
    end
    return grouped
end

function original_effect_use(index,origin)
    bases=get(origin,:control_bases,())
    isempty(bases) && return (origin,)
    return map(first(bases).ports) do port
        id=semantic_hash(["effect-adjudication",origin.event,first(port).query])
        index.owners[id].origin
    end
end

function rechecked_original_effect(origin,queries)
    i=findfirst(queries) do q
        effect_read_scope(q)==origin.scope &&
            (q.definition,q.qualification)==(origin.choice.definition,origin.choice.qualification)
    end
    return isnothing(i) ? nothing : queries[i]
end

function effect_choice_numeric_read(query,queries)
    (isnothing(query) || isnothing(get(query,:numeric_scope,nothing))) && return query
    i=findfirst(q->q.query_ref==query.query_ref,queries)
    return isnothing(i) ? query : merge(query,(candidate_numeric=queries[i].candidate_numeric,))
end

function rechecked_effect_basis(original,origins,proofs)
    length(proofs)==length(origins) || return nothing
    by_scope=Dict(effect_read_scope(q)=>q for q in proofs)
    candidate=[get(by_scope,o.scope,nothing) for o in origins]
    any(isnothing,candidate) && return nothing
    allequal(q.definition_version for q in candidate) || return nothing
    old_joint=get(original,:joint_ports,original.joint ? eachindex(original.ports) : ())
    joint=union(old_joint,findall(joint_effect_proof,candidate))
    all(i->joint_effect_proof(candidate[i]),joint) || return nothing
    events=[get(something(get(candidate[i],:control_validation,nothing),(;)),:event,nothing) for i in joint]
    all(e->e isa String,events) && allequal(events) || return nothing
    return candidate
end

function effect_choice_recomputation(index,origin,revision_inputs)
    isnothing(revision_inputs) && return nothing
    (;query_feedback,committed)=revision_inputs
    isnothing(effect_qualification_withdrawal(query_feedback,origin.choice.definition,origin.choice.qualification)) &&
        return nothing
    scope=(;origin.scope.channel,origin.scope.window,origin.scope.phase,origin.scope.binding)
    latest=nothing
    for id in get(index.readers,origin.query,())
        haskey(index.owners,id) || continue
        row=index.owners[id].origin
        row.kind==:original_query_recomputation && row.query==origin.query && row.source==origin.event &&
            row.before==origin.before && row.action==origin.action && row.scope==scope &&
            haskey(committed,row.event) || continue
        order=(row.cutoff,id)
        if isnothing(latest) || order>latest.order
            latest=(;order,id,row)
        end
    end
    isnothing(latest) && return nothing
    (;event,version,status)=latest.row
    return status in (:inapplicable,:absent) ? (;latest.id,event,version,status) : nothing
end

function effect_choice_rechecks(index,pending,queries,chosen;complete_uses=false,revision_inputs=nothing)
    isempty(pending) && return NamedTuple[]
    proofs=isnothing(chosen) ? () : values(chosen.proofs)
    grouped=Dict{String,Vector{NamedTuple}}()
    reports=NamedTuple[]
    for impact in pending
        origin=index.owners[impact.source].origin
        bases=get(origin,:control_bases,())
        if complete_uses && !isempty(bases) && length(first(bases).ports)>1
            push!(get!(Vector{NamedTuple},grouped,origin.event),impact)
            continue
        end
        original=rechecked_original_effect(origin,queries)
        candidates=sort!([q for q in proofs if effect_read_scope(q)==origin.scope];by=q->q.query_ref)
        basis=isempty(candidates) ? nothing : effect_choice_numeric_read(first(candidates),queries)
        row=(;impact=impact.id,action=origin.action,original,basis)
        recomputation=effect_choice_recomputation(index,origin,revision_inputs)
        push!(reports,isnothing(recomputation) ? row : merge(row,(;recomputation)))
    end
    for impacts in values(grouped)
        ids=sort!(getproperty.(impacts,:id))
        origin=index.owners[first(impacts).source].origin
        origins=original_effect_use(index,origin)
        required=getproperty.(origins,:query)
        original=[rechecked_original_effect(o,queries) for o in origins]
        basis=rechecked_effect_basis(first(origin.control_bases),origins,proofs)
        isnothing(basis) || (basis=[effect_choice_numeric_read(q,queries) for q in basis])
        use=(;impacts=ids,required,original,basis)
        if !isnothing(revision_inputs)
            recomputations=[effect_choice_recomputation(index,o,revision_inputs) for o in origins]
            any(!isnothing,recomputations) && (use=merge(use,(;recomputations)))
        end
        push!(reports,(;impact=first(ids),action=origin.action,use))
    end
    return sort!(reports;by=r->r.impact)
end

"""Bind a recheck to the required outputs actually selected for the dispatched command."""
function freeze_effect_choice_adoptions(index,rechecks,action,adopted,claims)
    (isempty(rechecks) || isempty(adopted)) && return rechecks
    choice=first(adopted)
    all(p->p.kind==:effect && p.action==action && p.question==choice.question && p.consumer==choice.consumer,adopted) ||
        return rechecks
    by_ref=Dict(q.query_ref=>q for q in claims)
    proofs=map(adopted) do p
        q=by_ref[p.query_ref]
        return hasproperty(p,:control_validation) ? merge(q,(;p.control_validation)) : q
    end
    return map(rechecks) do row
        row.action==action || return row
        impact=index.owners[row.impact].origin
        origin=index.owners[impact.source].origin
        if hasproperty(row,:use)
            basis=rechecked_effect_basis(first(origin.control_bases),original_effect_use(index,origin),proofs)
            isnothing(basis) && return row
        else
            basis=[q for q in proofs if effect_read_scope(q)==origin.scope]
            length(basis)==1 || return row
        end
        return merge(row,(adopted_queries=getproperty.(basis,:query_ref),))
    end
end

function effect_choice_readable(recheck)
    isnothing(response_field(recheck,:adopted_queries)) || return true
    use=response_field(recheck,:use)
    if !isnothing(use)
        basis=response_field(use,:basis)
        !isnothing(basis) && return true
        any(!isnothing,response_field(use,:recomputations,())) && return true
        return all(q->!isnothing(q) && response_field(q,:holds)===true,response_field(use,:original))
    end
    original=response_field(recheck,:original)
    return !isnothing(response_field(recheck,:basis)) ||
        !isnothing(response_field(recheck,:recomputation)) ||
        !isnothing(original) && response_field(original,:holds)===true
end

function confirm_effect_choice_rechecks!(index,rechecks)
    changed=false
    for row in rechecks
        effect_choice_readable(row) || continue
        use=response_field(row,:use)
        ids=isnothing(use) ? (response_field(row,:impact),) : response_field(use,:impacts)
        for id in ids
            owner=index.owners[id]
            isempty(owner.watches) && continue
            register_consumer!(index,id,owner.origin;reads=owner.reads,proofs=owner.proofs)
            changed=true
        end
    end
    return changed
end

function effect_use_versions(query)
    definitions=String[response_field(query,:definition_version)]
    append!(definitions,response_field(query,:definition_reads,()))
    append!(definitions,(response_field(r,:definition) for r in response_field(query,:relation_reads,())))
    return sort!(unique(definitions))
end

function add_effect_read_references!(refs,query)
    append!(refs,effect_use_versions(query))
    append!(refs,response_field(query,:reads,()))
    return refs
end

function add_effect_read_watches!(watches,proof)
    push!(watches,effect_dependency_watch(proof.definition,proof.qualification))
    append!(watches,(effect_dependency_watch(r.definition,r.scope) for r in proof.operands))
    return watches
end

"""Index the declarations actually read by frozen control and question contracts."""
function receipt_effect_reads(claims,checks,proofs,contracts,event;alternatives=(),primary=nothing,grouped=false)
    isnothing(primary) || response_digest(primary)==response_digest(frozen_effect_primary(proofs,claims)) ||
        error("The frozen control use changed its required effect queries")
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
    related=[q for q in claims if key(q) in routes]
    related_refs=Set(response_field(q,:query_ref) for q in related)
    selected_refs=String[]
    declarations=direct
    if !isnothing(primary) || !isempty(alternatives)
        selected_refs=isnothing(primary) ? sort!([response_field(p,:query_ref) for p in proofs]) :
            response_field(primary,:queries)
        union!(related_refs,(ref for group in alternatives for port in group.ports for ref in port))
        declarations=Dict(response_field(q,:query_ref)=>q for q in claims if response_field(q,:query_ref) in related_refs)
    end
    outcomes=Dict(response_field(c,:query_ref)=>Symbol(response_field(c,:status)) for c in checks
        if response_field(c,:query_ref) in related_refs)
    supported=Dict{Tuple,Vector{NamedTuple}}()
    for q in related
        outcomes[response_field(q,:query_ref)]==:supported || continue
        push!(get!(Vector{NamedTuple},supported,effect_use_key(q)),q)
    end
    for group in values(supported)
        sort!(group;by=q->response_field(q,:query_ref))
    end
    frozen_proofs=IdDict{Any,NamedTuple}()
    function proof(q)
        return get!(frozen_proofs,q) do
            effect_reader_proof(q,outcomes[response_field(q,:query_ref)])
        end
    end
    function companions(q)
        ref=response_field(q,:query_ref)
        return [p for p in get(supported,effect_use_key(q),()) if response_field(p,:query_ref)!=ref]
    end
    control_bases=effect_basis_witnesses(alternatives,declarations,selected_refs,proof,companions;primary)
    full_basis=unique(w.query for b in control_bases for port in b.ports for w in port)
    shared_reads=Dict{Tuple,NamedTuple}()
    function shared_support(key,group)
        return get!(shared_reads,key) do
            group_proofs=map(proof,group)
            references=String[]
            watches=NamedTuple[]
            foreach(q->add_effect_read_references!(references,q),group)
            foreach(p->add_effect_read_watches!(watches,p),group_proofs)
            id=semantic_hash(["effect-adjudication-support",event["event_id"],first(group_proofs).query])
            (;id,proofs=group_proofs,reads=sort!(unique(references)),watches=unique(watches))
        end
    end
    return map(sort!(collect(keys(direct)))) do ref
        q=direct[ref]
        qualification=response_field(q,:qualification)
        qualification isa String || error("An executed effect query has no qualification scope")
        choice=proof(q)
        origin=(kind=:effect_adjudication,event=event["event_id"],before=event["before_ref"],
            cutoff=event["sequence"],action=event["action"],query=ref,version=response_field(q,:definition_version),
            scope=effect_read_scope(q),
            uses=unique(uses[ref]),choice)
        id=semantic_hash(["effect-adjudication",origin.event,ref])
        lane=findfirst(==(ref),selected_refs)
        refs=String[event["before_ref"],event["event_id"],ref]
        watches=NamedTuple[]
        shared_key=effect_use_key(q)
        group=get(supported,shared_key,())
        if grouped && isnothing(lane) && length(group)>1 && all(u->u.kind==:question,origin.uses)
            support=shared_support(shared_key,group)
            append!(refs,support.reads)
            add_effect_read_references!(refs,q)
            add_effect_read_watches!(watches,choice)
            # A supported choice is already in the common proofs. The local
            # subscriber retains its original choice and only tries others after it.
            origin=merge(origin,(;equivalent=support.proofs,support_id=support.id))
            return (;id,origin,reads=sort!(unique(refs)),watches=unique(watches),support)
        end
        others=companions(q)
        equivalent=map(proof,others)
        origin=merge(origin,(;equivalent))
        # Different ports can return different types, even under one control
        # proof. Project each declaration directly without converting later
        # ports to the selected port's value or witness type.
        add_effect_read_references!(refs,q)
        add_effect_read_watches!(watches,choice)
        for (other,witness) in zip(others,equivalent)
            add_effect_read_references!(refs,other)
            add_effect_read_watches!(watches,witness)
        end
        if !isnothing(lane)
            origin=merge(origin,(;control_bases,control_lane=lane))
            for r in full_basis
                declaration=declarations[r]
                add_effect_read_references!(refs,declaration)
                add_effect_read_watches!(watches,proof(declaration))
            end
        end
        return (;id,origin,reads=sort!(unique(refs)),watches=unique(watches))
    end
end

function register_receipt_effect_reads!(index,reads)
    isempty(reads) && return nothing
    shared_watches=Dict{String,Set{NamedTuple}}()
    receipt_columns=IdDict{Any,Any}()
    for r in reads
        support=get(r,:support,nothing)
        if isnothing(support)
            register_consumer!(index,r.id,r.origin;reads=r.reads,watches=r.watches,receipt_columns)
        else
            common=get!(shared_watches,support.id) do
                haskey(index.owners,support.id) || register_consumer!(index,support.id,
                    (;kind=:effect_adjudication_support);watches=support.watches)
                Set(support.watches)
            end
            register_consumer!(index,r.id,r.origin;reads=[r.reads;support.id],
                watches=filter(!in(common),r.watches),receipt_columns)
        end
    end
end

function effect_read_trace(store,reads)
    isempty(reads) && return nothing
    references=String[]
    proofs=NamedTuple[]
    watches=NamedTuple[]
    reference_indices=Dict{String,Int}()
    proof_indices=IdDict{Any,Int}()
    watch_indices=Dict{NamedTuple,Int}()
    groups=Vector{Int}[]
    group_indices=Dict{String,Int}()
    function index!(table,indices,value)
        return get!(indices,value) do
            push!(table,value)
            length(table)
        end
    end
    rows=map(reads) do row
        origin=row.origin
        choice=index!(proofs,proof_indices,origin.choice)
        refs=[index!(references,reference_indices,r) for r in row.reads]
        watching=[index!(watches,watch_indices,m) for m in row.watches]
        support=get(row,:support,nothing)
        if isnothing(support)
            equivalent=[index!(proofs,proof_indices,p) for p in origin.equivalent]
            return (;row.id,origin=merge(origin,(;choice,equivalent)),reads=refs,watches=watching)
        end
        group=get!(group_indices,support.id) do
            push!(groups,[index!(proofs,proof_indices,p) for p in support.proofs])
            length(groups)
        end
        origin=merge(Base.structdiff(origin,(;support_id=nothing,equivalent=nothing)),(;choice))
        return (;row.id,origin,group,reads=refs,watches=watching)
    end
    format=isempty(groups) ? "indexed-effect-adjudication/v1" : "grouped-effect-adjudication/v2"
    payload=(;format,references,proofs,watches,rows)
    isempty(groups) || (payload=merge(payload,(;groups)))
    return (;reads=write_blob(store,codeunits(JSON.json(payload))),count=length(rows),format)
end

# A joint qualification is a conjunction at one confirmation event. Two
# positive per-port validations can stop sharing a source without either
# changing truth value. A reread retaining the old validation is harmless.
function joint_validation_moved(previous,current)
    isnothing(previous) && return false
    get(previous,:joint,false)==get(current,:joint,false) || return true
    get(current,:joint,false) || return false
    old=effect_control_support(previous)
    new=effect_control_support(current)
    return !isnothing(old) && !isnothing(new) && old.event!=new.event
end

function effect_feedback_changed!(updates,index,key,previous,current;track_joint=false)
    isnothing(updates) && return
    previous==current && return
    definition,qualification=key
    space=effect_dependency_watch(definition,qualification).space
    readers=get(index.watches,(:range,space,1,qualification),())
    isempty(readers) && return
    validation_changed=!isnothing(previous) &&
        isnothing(get(previous,:control_validation,nothing))!=isnothing(get(current,:control_validation,nothing))
    if isnothing(previous) || previous.status!=current.status || current.status==:refuted || validation_changed ||
            (track_joint && joint_validation_moved(previous,current)) || any(in(index.invalid),readers)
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

"""Revalidate prior readers and control uses contradicted on their own receipt."""
function apply_effect_read_impacts!(knowledge,changes,event;receipt_reads=(),track_joint=false)
    isempty(changes) && isempty(receipt_reads) && return NamedTuple[]
    index=knowledge.dependencies
    feedback=knowledge.query_feedback
    ref=event["event_id"]
    ordered=sort!(collect(changes);by=c->(first(c),last(c)))
    updates=[(;kind=:range,space,values) for (space,values) in ordered]
    hits=Dict(hit.id=>hit.causes for hit in affected_by(index;updates)
        if hit.origin.kind in (:effect_adjudication,:effect_adjudication_support))
    subscribers=Set(id for id in keys(hits) if index.owners[id].origin.kind==:effect_adjudication)
    for id in keys(hits)
        index.owners[id].origin.kind==:effect_adjudication_support || continue
        union!(subscribers,get(index.readers,id,()))
    end
    register_receipt_effect_reads!(index,receipt_reads)
    for reader in receipt_reads
        any(use->use.kind==:control,reader.origin.uses) || continue
        causes=NamedTuple[]
        for w in reader.watches
            row=get(feedback,(w.space[2],only(w.pattern)),nothing)
            !isnothing(row) && row.event==ref && row.status==:refuted || continue
            push!(causes,(;w.kind,w.space,values=w.pattern))
        end
        isempty(causes) && continue
        hits[reader.id]=sort!(causes;by=c->(c.space,c.values))
        push!(subscribers,reader.id)
    end
    reports=NamedTuple[]
    group_survivors=Dict{String,Union{Nothing,NamedTuple}}()
    settled_groups=Set{String}()
    revoked=String[]
    for source in sort!(collect(subscribers))
        origin=index.owners[source].origin
        group=get(origin,:support_id,nothing)
        own=get(hits,source,())
        shared=isnothing(group) ? () : get(hits,group,())
        causes=isempty(shared) ? own : isempty(own) ? shared : sort!(unique([own;shared]);by=c->(c.space,c.values))
        survivor=nothing
        control=any(use->use.kind==:control,origin.uses)
        if hasproperty(origin,:control_bases)
            survivor=surviving_effect_basis(feedback,origin.control_bases,origin.control_lane)
        else
            survivor=surviving_effect_read(feedback,origin.choice;control)
            if isnothing(survivor)
                if isnothing(group)
                    survivor=first_surviving_effect_read(feedback,origin.equivalent;control)
                else
                    survivor=get!(group_survivors,group) do
                        first_surviving_effect_read(feedback,origin.equivalent;control)
                    end
                end
            end
        end
        isnothing(group) || push!(settled_groups,group)
        # A surviving alternative cannot discharge an independent lost
        # input. The shared watch group schedules the individual recheck.
        any(r->r!=group && r in index.invalid,index.owners[source].reads) && (survivor=nothing)
        status=if isnothing(survivor)
            push!(revoked,source)
            :recheck
        else
            delete!(index.invalid,source)
            :preserved
        end
        id=semantic_hash(["effect-impact",ref,source])
        read=(kind=:effect_impact,event=ref,cutoff=event["sequence"],source,
            source_event=origin.event,origin.query,origin.version,origin.scope,status,survivor,causes)
        counterexample=control && any(c->feedback[(c.space[2],only(c.values))].status==:refuted,causes)
        # Loss of joint support is a reason to re-open the decision. It
        # cannot by itself be entered as a counterexample to a port.
        split=track_joint && control && !counterexample && isnothing(survivor) &&
            any(b->b.joint,get(origin,:control_bases,()))
        split && (read=merge(read,(;joint_recheck=true)))
        watches=counterexample || split ? (effect_choice_watch(origin.scope.context),) : ()
        # The immutable report cites the original reader via read.source.
        # It witnesses a loss, so it cannot require that reader to stay live.
        register_consumer!(index,id,read;reads=[origin.event,ref],watches)
        push!(reports,(;id,read...))
    end
    isempty(revoked) || invalidate_dependents!(index,revoked)
    for group in settled_groups
        if any(in(index.invalid),get(index.readers,group,()))
            push!(index.invalid,group)
        else
            delete!(index.invalid,group)
        end
    end
    return reports
end

function first_surviving_effect_read(feedback,proofs;control)
    for proof in proofs
        survivor=surviving_effect_read(feedback,proof;control)
        isnothing(survivor) || return survivor
    end
    return nothing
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

function evaluate_open_query_input(model,trial;frozen_guard=false)
    sample=trial.sample
    recorded=nothing
    # The condition corpus retains the original roles even if the revised
    # candidate evaluator can no longer bind them or produce an output.
    if frozen_guard && model.condition.feasible
        assessment=get(trial.assessments,model.rule,nothing)
        if !isnothing(assessment)
            families=getproperty.(model.rule.effects,:family)
            inputs=effect_role_query.(families,assessment.roles)
            truth=bound_effect_condition_truth(model.condition.atoms,assessment.roles,findfirst(==(:translation),families),
                sample.before,sample.previous_actions;components=color_components(sample.before),
                transients=sample.previous_transients,source=sample.before_id,available=.!isnothing.(inputs))
            recorded=(;inputs,truth)
            truth==disproven && return (;truth,fragments=(),recorded)
        end
    end
    groups=public_components(sample.before)
    evaluated=open_repair_evaluation(model,sample.before,groups,trial.action,sample.previous_actions,
        isnothing(trial.effects) ? () : trial_meters(trial.effects),sample.before_id;transients=sample.previous_transients)
    return frozen_guard && model.condition.feasible ? merge(evaluated,(;recorded)) : evaluated
end

function record_open_query_read!(knowledge,trial,q,evaluated,previous_version,domain,event)
    sample=trial.sample
    q.before==sample.before_id && q.action==trial.action || error("Refit moved to a different before-action input")
    port=get(evaluated.fragments,q.port,nothing)
    final=q.phase==-1 && q.window==:final
    live_bound=final && !isnothing(port) &&
        scope_key(port)==q.channel && semantic_hash(program_input(port))==q.binding
    bound=live_bound
    truth=live_bound ? evaluated.truth : unknown_truth
    if hasproperty(evaluated,:recorded)
        recorded=evaluated.recorded
        bound=final && !isnothing(recorded) && get(recorded.inputs,q.port,nothing)==(;q.channel,q.binding)
        truth=if bound && recorded.truth==disproven
            disproven
        elseif bound && recorded.truth==proven && live_bound && evaluated.truth==proven
            proven
        else
            unknown_truth
        end
    end
    status = if !bound
        :unresolved_binding
    elseif truth==proven && live_bound && !isnothing(port.expected) && !joint_alternatives(get(port,:joint_prediction,nothing))
        :predicted
    elseif truth==disproven
        q.semantics==:total ? :absent : :inapplicable
    else
        :unresolved
    end
    value=status==:predicted ? port.expected : nothing
    origin=(kind=:original_query_recomputation,event=event["event_id"],cutoff=event["sequence"],source=sample.event_id,
        q.before,q.action,query=q.query_ref,previous_version,domain.version,domain.meaning,
        scope=(;q.channel,q.window,q.phase,q.binding),q.semantics,original=q.value,status,truth,value)
    refs=String[sample.before_id,sample.event_id,event["event_id"],q.query_ref,domain.version]
    bound && live_bound && append!(refs,get(port,:reads,()))
    id=semantic_hash(["open-query-recomputation",event["event_id"],q.query_ref,domain.version])
    register_consumer!(knowledge.dependencies,id,origin;reads=refs)
    return (;id,origin...)
end

open_refit_space(rule,scope) = ("open-effect-refit",rule,scope)

function watch_open_query!(index,rule,scope,binding,record)
    id=semantic_hash(["open-refit-reader",rule,scope,record.source,record.query])
    if record.status in (:unresolved,:unresolved_binding)
        origin=(kind=:open_refit_reader,record.source,binding,previous=record.id,record.version)
        watch=(kind=:range,space=open_refit_space(rule,scope),pattern=())
        register_consumer!(index,id,origin;reads=[record.before,record.source,record.query,record.version,record.id],
            watches=[watch])
    else
        forget_consumer!(index,id)
    end
end

function wake_open_query_reads!(knowledge,model,domain,event;frozen_guard=false)
    index=knowledge.dependencies
    rule,scope=model.rule.id,knowledge.trial_scope
    update=(kind=:range,space=open_refit_space(rule,scope),values=nothing)
    readers=filter(h->h.origin.kind==:open_refit_reader && h.origin.version!=domain.version,
        affected_by(index;updates=(update,)))
    isempty(readers) && return NamedTuple[]
    originals=Dict(t.sample.event_id=>t for t in knowledge.trials)
    evaluations=Dict{String,NamedTuple}()
    return map(readers) do reader
        origin=reader.origin
        trial=originals[origin.source]
        evaluated=get!(() -> evaluate_open_query_input(model,trial;frozen_guard),evaluations,origin.source)
        recomputed=record_open_query_read!(knowledge,trial,origin.binding,evaluated,origin.version,domain,event)
        watch_open_query!(index,rule,scope,origin.binding,recomputed)
        return (;reader=reader.id,prior=origin.previous,recomputed)
    end
end

function record_open_query_rechecks!(knowledge,duty,result,event;watch=false,frozen_guard=false)
    bindings=get(duty,:bindings,())
    (!haskey(event,"sequence") || !hasproperty(result,:domain)) && return result
    isempty(bindings) && !watch && return result
    table,key=open_condition_slot(knowledge,duty.rule.id)
    model=table[key]
    active_id(model)==result.replacement && mechanism_digest(model)==result.domain.meaning ||
        error("Recomputed query lost its revised definition")
    if !isempty(bindings)
        trial=only(t for t in knowledge.trials if t.sample.event_id==result.event)
        evaluated=evaluate_open_query_input(model,trial;frozen_guard)
        recomputed=map(bindings) do q
            read=record_open_query_read!(knowledge,trial,q,evaluated,duty.parent,result.domain,event)
            watch && watch_open_query!(knowledge.dependencies,duty.rule.id,knowledge.trial_scope,q,read)
            return read
        end
        result=merge(result,(;recomputed))
    end
    watch || return result
    woken=wake_open_query_reads!(knowledge,model,result.domain,event;frozen_guard)
    return isempty(woken) ? result : merge(result,(rechecked_readers=woken,))
end
