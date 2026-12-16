const FrontierState = Tuple{String,Tuple}

struct RelationHistoryScope
    width::Int
    receipts::Bool
end

history_scope(agenda,context) = get(agenda.history_scopes,context,RelationHistoryScope(1,false))
refined_history(scope::RelationHistoryScope) = scope.width > 1 || scope.receipts

struct FrontierRoute
    steps::Vector{Int}
    cursor::Int
    target::FrontierState
    experiment::PublicActionKey
    omission::Union{Nothing,NamedTuple}
    residual::Union{Nothing,NamedTuple}
    executed::Vector{String}
end

FrontierRoute(steps,cursor,target,experiment,omission=nothing) =
    FrontierRoute(steps,cursor,target,experiment,omission,nothing,String[])

struct FrontierBranchRoute
    policy::NamedTuple
    digest::String
    cursor::Int
    goal::NamedTuple
    experiment::PublicActionKey
    residual::NamedTuple
    witness::Int
    executed::Vector{String}
end

mutable struct PublicFrontier
    options::Dict{String,Vector{PublicActionKey}}
    outcomes::Dict{FrontierState,Dict{PublicActionKey,Vector{Int}}}
    visits::Dict{String,Vector{Int}}
    allowed_widths::Vector{Int}
    unresolved::Set{String}
    route::Union{Nothing,FrontierRoute,FrontierBranchRoute}
end

PublicFrontier(widths=[1,2,4]) = PublicFrontier(Dict(),Dict(),Dict(),
    sort!(unique([1;filter(>(1),widths)])),Set(),nothing)

function frontier_prior(agenda,index,width)
    collected = Int[]
    while index != 0 && length(collected) < width
        push!(collected,index)
        index = agenda.samples[index].preceding
    end
    return reverse!(collected)
end

function relation_history_key(agenda,context,index;scope=history_scope(agenda,context))
    prior = frontier_prior(agenda,index,scope.width)
    return Tuple(scope.receipts ? (action_key(row.effects.action),row.receipt) : action_key(row.effects.action)
        for i in prior for row in (agenda.samples[i],))
end

function public_history_cell(agenda,context,index;scope=history_scope(agenda,context))
    prior = frontier_prior(agenda,index,scope.width)
    value = relation_history_key(agenda,context,index;scope)
    definition = content_hash(JSON.json(("public_pre_action_suffix",context,scope.width,scope.receipts)))
    return (;definition,value,reads=[relation_ref(agenda.samples[i]) for i in prior],scope)
end

function confirmed_history_read(agenda,observation,before;context=relation_context(observation))
    index=agenda.previous
    matched=if index==0
        if observation.action["id"]==0
            true
        elseif isempty(agenda.samples)
            false
        else
            row=last(agenda.samples)
            row.advanced && relation_ref(row)==before && row.next_context==context && row.effects.action==observation.action
        end
    else
        row=agenda.samples[index]
        relation_ref(row)==before && row.next_context==context && row.effects.action==observation.action
    end
    cell=public_history_cell(agenda,context,index)
    return merge(cell,(at=before,qualification=matched ? :observed_public_prefix : :unknown_update,
        value=matched ? cell.value : nothing))
end

function qualified_history_read(cell)
    !isnothing(cell) && get(cell,:qualification,:declared) in (:observed_public_prefix,:witnessed_successor) || return nothing
    return cell
end

function history_read_binding(cell)
    known=qualified_history_read(cell)
    return isnothing(known) ? nothing : (known.definition,known.value)
end

function witnessed_history_successor(agenda,prior,latest,projected,action,coverage;partition=nothing)
    isnothing(agenda) && return nothing
    isnothing(projected.available_actions) && return nothing
    context=relation_context(projected)
    haskey(agenda.history_scopes,context) || return nothing
    declared=public_history_cell(agenda,context,0)
    unknown=merge(declared,(at=nothing,qualification=:unknown_update,value=nothing,reads=String[]))
    binding=history_read_binding(latest)
    if isnothing(binding) || !coverage.frame_complete || !coverage.action_complete || isempty(coverage.reads)
        return unknown
    end
    previous=relation_context(prior)
    rows=get(agenda.visits,(previous,action_key(action)),Int[])
    expected=nothing
    witnessed=false
    reads=copy(latest.reads)
    for index in rows
        row=agenda.samples[index]
        before=public_history_cell(agenda,previous,row.preceding;scope=latest.scope)
        (before.definition,before.value)==binding || continue
        !row.advanced && row.state=="NOT_FINISHED" || return unknown
        if row.next_context!=context
            # A different public outcome is a sibling only if this exact
            # observation and its source are in the same complete partition.
            !isnothing(partition) && any(partition) do g
                row.next_context==semantic_hash([row.level,g.shape,g.frame,g.actions]) &&
                    any(s->s.before==row.effects.before_id && s.event==relation_ref(row),g.sources)
            end || return unknown
            continue
        end
        observed=public_history_cell(agenda,context,index)
        isnothing(expected) || expected.value==observed.value || return unknown
        expected=observed
        witnessed |= relation_ref(row) in coverage.reads
        union!(reads,relation_refs(row),before.reads,observed.reads)
    end
    witnessed || return unknown
    return merge(expected,(at=nothing,qualification=:witnessed_successor,reads))
end

frontier_state(agenda,context,index) = (context,relation_history_key(agenda,context,index))

function frontier_options(search,context,ranked,interventions)
    current = PublicActionKey[action_key(row.action) for row in ranked]
    append!(current,(action_key(p.action) for p in as_offers(interventions)))
    return union(get(search.options,context,PublicActionKey[]),current)
end

function frontier_options!(search,context,ranked,interventions)
    return search.options[context] = frontier_options(search,context,ranked,interventions)
end

function frozen_context_coverage(frontier,agenda,obs;lookup=nothing)
    context = relation_context(obs)
    cell = public_history_cell(agenda,context,agenda.previous)
    visits = binding_coverage(lookup,get(frontier.outcomes,(context,cell.value),nothing))
    previous = isnothing(visits) ? NamedTuple[] :
        [(;key,event=relation_ref(agenda.samples[first(visits[key])])) for key in sort!(collect(keys(visits)))]
    available = sort(obs.available_actions)
    domain = sum(id->id==6 ? 4096 : 1,available;init=0)
    return (;context,level=obs.levels_completed,available,history=cell,previous,domain,
        unvisited=domain-length(previous),next_unvisited=frontier_new_configuration(frontier,(context,cell.value),available;tried=visits))
end

"""Count confirmed complete commands in the frozen public menu and history cell."""
function confirmed_action_coverage(available,context,confirmed)
    seen=Set{PublicActionKey}([confirmed])
    isnothing(context) || union!(seen,(r.key for r in context.previous))
    counts=Dict(id=>0 for id in available)
    for (id,x,y) in seen
        haskey(counts,id) && (id==6 ? 0<=x<64 && 0<=y<64 : x==y==-1) ||
            error("Confirmed coverage contains a command outside its frozen public menu")
        counts[id]+=1
    end
    scoped=!isnothing(context)
    rows=map(sort(available)) do id
        legal=id==6 ? 4096 : 1
        count=counts[id]
        (;id,legal,confirmed=count,unvisited=scoped ? legal-count : nothing)
    end
    return (;version=1,scope=scoped ? "frozen_context_and_history" : "current_confirmation",
        confirmed_key=confirmed,actions=rows)
end

function index_frontier_observation!(search,agenda,index)
    row = agenda.samples[index]
    node = frontier_state(agenda,row.context,row.coverage_previous)
    outcomes = get!(Dict{PublicActionKey,Vector{Int}},search.outcomes,node)
    return push!(get!(Vector{Int},outcomes,action_key(row.effects.action)),index)
end

frontier_outcome(row) = (row.next_context,row.state,row.advanced)

function compatible_frontier_history(search,agenda,context,scope)
    responses = Dict{Tuple,Tuple}()
    for index in search.visits[context]
        row = agenda.samples[index]
        past = relation_history_key(agenda,context,row.coverage_previous;scope)
        key = (past,action_key(row.effects.action))
        outcome = frontier_outcome(row)
        get!(responses,key,outcome) == outcome || return false
    end
    return true
end

function extended_frontier_history(search,agenda,context,old)
    lower = max(old.width + Int(old.receipts),last(search.allowed_widths)+1)
    upper = maximum(search.visits[context];init=0) do i
        parent=agenda.samples[i].coverage_previous
        parent==0 ? 0 : agenda.samples[parent].history_depth
    end
    lower <= upper && compatible_frontier_history(search,agenda,context,RelationHistoryScope(upper,true)) ||
        return nothing
    # Wider confirmed histories only refine equivalence classes. Search the
    # observed range for the first separation without manufacturing a prefix.
    while lower < upper
        middle = lower + (upper-lower)÷2
        if compatible_frontier_history(search,agenda,context,RelationHistoryScope(middle,true))
            upper = middle
        else
            lower = middle+1
        end
    end
    actions = RelationHistoryScope(lower,false)
    if !old.receipts && lower > old.width && compatible_frontier_history(search,agenda,context,actions)
        return actions
    end
    return RelationHistoryScope(lower,true)
end

function frontier_response_matrix(search,agenda,context)
    visits = get(search.visits,context,Int[])
    histories = unique([relation_history_key(agenda,context,agenda.samples[i].coverage_previous) for i in visits])
    actions = PublicActionKey[]
    rows = map(histories) do past
        observed = search.outcomes[(context,past)]
        row_actions = sort!(collect(keys(observed)))
        union!(actions,row_actions)
        cells = map(row_actions) do action
            samples = [agenda.samples[i] for i in observed[action]]
            outcomes = unique([frontier_outcome(row) for row in samples])
            status = length(outcomes) == 1 ? :observed : :conflict
            reads = unique([ref for row in samples for ref in relation_refs(row)])
            (;action,status,outcomes,reads)
        end
        (;history=past,cells)
    end
    available_actions = isempty(visits) ? Int[] : agenda.samples[first(visits)].available
    scope = history_scope(agenda,context)
    return (;context,scope.width,scope.receipts,actions=sort!(actions),available_actions,
        coordinate_domain=6 in available_actions ? 4096 : 0,unrecorded_response=:unknown,rows)
end

history_projection_owner(context)="history-projection/"*context

# Store a proposal under its exact context. The retained suffix is still
# used for planning. Reusing its smaller key is a prospective experiment.
function remember_history_projection!(agenda,context,information,visits)
    index=agenda.transitions.dependencies
    id=history_projection_owner(context)
    if isnothing(information) || information.column_cover.status!=:complete
        forget_consumer!(index,id)
        return
    end
    cover=information.column_cover
    selected=cover.columns[cover.proof.selected]
    claim=(;kind=:history_projection,information.cutoff,information.before_scope,information.after_scope,
        selected,proof=response_digest(cover))
    reads=copy(information.reads)
    for i in visits
        row=agenda.samples[i]
        push!(reads,row.effects.before_id)
        prefix=frontier_prior(agenda,row.coverage_previous,information.fine.width)
        append!(reads,relation_ref.(agenda.samples[prefix]))
    end
    register_consumer!(index,id,claim;reads)
end

function history_projection_key(basis,history)
    old=basis.before_scope
    receipts=basis.after_scope.receipts
    prefix=history[max(1,end-old.width+1):end]
    retained=receipts && !old.receipts ? Tuple(first(p) for p in prefix) : Tuple(prefix)
    sparse=map(basis.selected) do column
        length(history)<column.lag && return nothing
        cell=history[end-column.lag+1]
        return !receipts ? cell : column.field==:command ? first(cell) : last(cell)
    end
    return (retained,Tuple(sparse))
end

function history_transfer_probe(search,agenda,obs,context,live,tried)
    index=agenda.transitions.dependencies
    id=history_projection_owner(context)
    entry=get(index.owners,id,nothing)
    (isnothing(entry) || id in index.invalid) && return nothing
    basis=entry.origin
    scope=history_scope(agenda,context)
    basis.after_scope==scope || error("History projection escaped its original suffix")
    key=history_projection_key(basis,last(live))
    # Re-read *all* matches, including those obtained after the original
    # separation. A single conflicting output retires this key and command.
    matches=Dict{PublicActionKey,Vector{Int}}()
    for i in get(search.visits,context,Int[])
        row=agenda.samples[i]
        action=action_key(row.effects.action)
        first(action) in obs.available_actions && (isnothing(tried) || !haskey(tried,action)) || continue
        history=relation_history_key(agenda,context,row.coverage_previous;scope)
        history_projection_key(basis,history)==key || continue
        push!(get!(Vector{Int},matches,action),i)
    end
    for action in sort!(collect(keys(matches)))
        indices=matches[action]
        row=agenda.samples[first(indices)]
        expected=frontier_outcome(row)
        all(i->frontier_outcome(agenda.samples[i])==expected,indices) || continue
        live_reads=relation_ref.(agenda.samples[frontier_prior(agenda,agenda.previous,scope.width)])
        reads=copy(entry.reads)
        for i in indices
            r=agenda.samples[i]
            append!(reads,relation_refs(r))
            append!(reads,relation_ref.(agenda.samples[frontier_prior(agenda,r.coverage_previous,scope.width)]))
        end
        sources=relation_ref.(agenda.samples[indices])
        training=sort!(unique!(copy(reads)))
        reads=sort!(unique!([reads;live_reads]))
        comparison=relation_history_key(agenda,context,row.coverage_previous;scope)
        transfer=(;basis,key,sources,training,reads)
        obligation=(;context,current=last(live),comparison,action=concrete_action(action),
            source=relation_ref(row),answer="unknown",observed_response=expected,
            scope="observed_history_matrix",transfer)
        return (;action=obligation.action,intent=:test_history_response,tests=NamedTuple[],reads,obligation)
    end
    return nothing
end

function history_transfer_readings(contracts,after,groups,event,boundary)
    readings=Dict{String,NamedTuple}()
    for c in contracts
        q=get(c,:public_query,nothing)
        get(something(q,(;)),:kind,nothing)==:history_projection || continue
        o=q.obligation
        o.action==c.action==after.action && o.current!=o.comparison ||
            error("History transfer did not compare different cells of the same command")
        outside=outside_confirmation_sources(groups,event,o.transfer.training)
        readable=boundary.reason in (:continuous,:level_boundary)
        actual=readable ? (relation_context(after),after.state,boundary.advanced) : nothing
        reason=!readable ? :history_projection_unread : !outside ? :history_projection_training_group :
            actual==o.observed_response ? :history_projection_supported : :history_projection_refuted
        observed=(;actual,outside)
        readings[c.question]=(;status=readable ? :resolved : :pending,reason,observed)
    end
    return readings
end

function frontier_history_probe(search,agenda,obs,context)
    scope = history_scope(agenda,context)
    refined_history(scope) || return nothing
    live = frontier_state(agenda,context,agenda.previous)
    tried = get(search.outcomes,live,nothing)
    transfer=history_transfer_probe(search,agenda,obs,context,live,tried)
    isnothing(transfer) || return transfer
    for index in get(search.visits,context,Int[])
        row = agenda.samples[index]
        action = action_key(row.effects.action)
        (first(action) in obs.available_actions && (isnothing(tried) || !haskey(tried,action))) || continue
        witnessed = frontier_state(agenda,context,row.coverage_previous)
        witnessed == live && continue
        samples = search.outcomes[witnessed][action]
        all(i->frontier_outcome(agenda.samples[i]) == frontier_outcome(row),samples) || continue
        live_reads = relation_ref.(agenda.samples[frontier_prior(agenda,agenda.previous,scope.width)])
        history_reads = relation_ref.(agenda.samples[frontier_prior(agenda,row.coverage_previous,scope.width)])
        reads = unique([live_reads;history_reads;relation_refs(row)])
        obligation = (;context,current=last(live),comparison=last(witnessed),
            action=concrete_action(action),source=relation_ref(row),answer="unknown",
            observed_response=frontier_outcome(row),scope="observed_history_matrix")
        return (;action=concrete_action(action),intent=:test_history_response,tests=NamedTuple[],reads,obligation)
    end
    return nothing
end

# History scopes are contiguous so that future steps can update the same
# suffix. Within that retained suffix, identify the sparse observations which
# actually distinguish the original outcomes at the current cutoff.
function minimal_frontier_suffix(old,limit,compatible)
    lo=old.width+Int(limit.receipts==old.receipts)
    hi=limit.width
    while lo<hi
        width=lo+(hi-lo)÷2
        if compatible(RelationHistoryScope(width,limit.receipts))
            hi=width
        else
            lo=width+1
        end
    end
    scope=RelationHistoryScope(lo,limit.receipts)
    if !old.receipts && scope.receipts && compatible(RelationHistoryScope(lo,false))
        scope=RelationHistoryScope(lo,false)
    end
    return scope
end

function history_column_cover(carrier,old,scope)
    columns=NamedTuple[]
    for lag in 1:scope.width
        lag>old.width && push!(columns,(;lag,field=:command))
        scope.receipts && (!old.receipts || lag>old.width) && push!(columns,(;lag,field=:response))
    end
    function value(row,i)
        column=columns[i]
        column.lag>length(row.fine) && return nothing # observed start of the prefix
        item=row.fine[end-column.lag+1]
        return !scope.receipts ? item : column.field==:command ? first(item) : last(item)
    end
    constraints=BitSet[]
    sources=Tuple{String,String}[]
    while true
        proof=minimal_distinction_cover(constraints;sources)
        proof.status==:unseparated && error("The chosen suffix lost its distinguishing observation")
        ids=Dict{Tuple,Int}()
        conflict=nothing
        for (i,row) in enumerate(carrier)
            key=(row.old,row.action,Tuple(value(row,c) for c in proof.selected))
            j=get!(ids,key,i)
            carrier[j].output==row.output && continue
            conflict=(j,i)
            break
        end
        isnothing(conflict) && return (;version=1,status=:complete,columns,proof)
        a,b=carrier[conflict[1]],carrier[conflict[2]]
        if length(constraints)>=64
            return (;version=1,status=:work_limit,columns,proof,unresolved=(a.event,b.event))
        end
        push!(constraints,BitSet(i for i in eachindex(columns) if value(a,i)!=value(b,i)))
        push!(sources,(a.event,b.event))
    end
end

function frontier_input_information(agenda,visits,context,old,candidate;minimal_history=false)
    rows=agenda.samples[visits]
    fine=RelationHistoryScope(max(old.width,candidate.width),old.receipts || candidate.receipts)
    function comparison(row)
        prior=frontier_prior(agenda,row.coverage_previous,fine.width)
        history(scope)=relation_history_key(agenda,context,row.coverage_previous;scope)
        return (;event=relation_ref(row),before_ref=row.effects.before_id,
            prefix_reads=relation_ref.(agenda.samples[prior]),weight=1,action=action_key(row.effects.action),
            fine=history(fine),old=history(old),refined=history(candidate),output=frontier_outcome(row))
    end
    carrier=comparison.(rows)
    info=input_partition_information(carrier)
    if minimal_history
        cover=history_column_cover(carrier,old,candidate)
        info=merge(info,(;column_cover=cover))
    end
    return (;info...,context,reads=relation_ref.(rows),actions=unique(r.action for r in carrier),
        fine,before_scope=old,after_scope=candidate,cutoff=last(carrier).event,
        carrier_sha256=semantic_hash(carrier),fine_domain="common_refinement_of_observed_history_scopes",
        interpretation="historical_pre_action_reinterpretation",target="public_successor_context_and_outcome",
        measure="uniform_over_confirmed_observed_interventions",unit="nats")
end

function frontier_history_distinction(agenda,left,right,scope)
    command=right.effects.action
    history=relation_history_key(agenda,right.context,right.coverage_previous;scope)
    left.context==right.context &&
        relation_history_key(agenda,left.context,left.coverage_previous;scope)==history || return nothing
    transition(row,label)=row.effects.action==label && label["id"] in row.available ?
        (;legal=true,output=frontier_outcome(row),next=nothing) : nothing
    result=dynamic_distinction(left,right,(command,),transition)
    result.status==:distinguished && result.witness.kind==:output || return nothing
    source(row,value)=(;event=relation_ref(row),before=row.effects.before_id,output=value)
    return (;command=result.witness.label,context=right.context,scope=(;scope.width,scope.receipts),history,
        left=source(left,result.witness.left),right=source(right,result.witness.right))
end

function frontier_observe!(search,agenda;dynamic_interpretations=false,minimal_history=false,project_history=false)
    project_history && !minimal_history && error("History projection requires a verified column cover")
    index = length(agenda.samples)
    row = agenda.samples[index]
    context = row.context
    options = get!(Vector{PublicActionKey},search.options,context)
    key = action_key(row.effects.action)
    key in options || push!(options,key)
    all_visits = push!(get!(Vector{Int},search.visits,context),index)
    bucket = index_frontier_observation!(search,agenda,index)
    contrasted = first(bucket)
    previous=agenda.samples[contrasted]
    frontier_outcome(previous)==frontier_outcome(row) && return nothing
    old = history_scope(agenda,context)
    distinction=if dynamic_interpretations
        candidate=frontier_history_distinction(agenda,previous,row,old)
        isnothing(candidate) && return nothing
        candidate
    end
    candidates = [RelationHistoryScope(width,receipts) for receipts in (false,true)
        for width in search.allowed_widths if width >= old.width &&
        ((receipts == old.receipts && width > old.width) || (receipts && !old.receipts))]
    usable = findfirst(scope->compatible_frontier_history(search,agenda,context,scope),candidates)
    refined = isnothing(usable) ? extended_frontier_history(search,agenda,context,old) : candidates[usable]
    if minimal_history && !isnothing(refined)
        refined=minimal_frontier_suffix(old,refined,s->compatible_frontier_history(search,agenda,context,s))
    end
    information = isnothing(refined) ? nothing : frontier_input_information(agenda,all_visits,context,old,refined;minimal_history)
    if !isnothing(information) && !information.complete
        refined=nothing
    end
    scope=something(refined,old)
    isnothing(refined) || information.before>information.after ||
        error("A witnessed history distinction did not refine the frozen observed outcomes")
    if isnothing(refined)
        push!(search.unresolved,context)
    else
        delete!(search.unresolved,context)
        agenda.history_scopes[context] = scope
        filter!(pair->first(first(pair)) != context,search.outcomes)
        for past in all_visits
            index_frontier_observation!(search,agenda,past)
        end
    end
    histories = [relation_ref.(agenda.samples[frontier_prior(agenda,agenda.samples[i].coverage_previous,scope.width)])
        for i in (contrasted,index)]
    project_history && remember_history_projection!(agenda,context,isnothing(refined) ? nothing : information,all_visits)
    matrix = frontier_response_matrix(search,agenda,context)
    result=(;context,before_width=old.width,before_receipts=old.receipts,scope.width,scope.receipts,
        history_reads=histories,response_matrix=matrix,input_information_loss=information,
        evidence=relation_ref.(agenda.samples[[contrasted,index]]),
        status=isnothing(refined) ? "unresolved" : "refined")
    return isnothing(distinction) ? result : merge(result,(;distinction))
end

function reinterpret_endpoint_history!(agenda,refinement)
    context=refinement.context
    scope=history_scope(agenda,context)
    earlier=Dict(relation_ref(row)=>row for row in agenda.samples if row.context==context)
    memory=agenda.transitions
    completed=NamedTuple[]
    for key in sort!(collect(keys(memory.candidates)))
        condition=memory.candidates[key].condition
        isnothing(condition.rows) && continue
        renewed=false
        for ref in sort!(collect(keys(condition.rows)))
            row=condition.rows[ref]
            row.context==context && haskey(earlier,ref) || continue
            sample=earlier[ref]
            row.source==sample.effects.before_id || error("Historical endpoint lost its original input")
            old=row.observation.history
            prior=frontier_prior(agenda,sample.preceding,max(scope.width,length(old.actions)))
            history=endpoint_history_from(agenda,prior,scope.receipts ? scope.width : 0)
            history==old && continue
            length(history.actions)>=length(old.actions) || error("New history lost an earlier confirmed prefix")
            first_new=length(history.actions)-length(old.actions)+1
            history.actions[first_new:end]==old.actions && history.reads[first_new:end]==old.reads ||
                error("New history changed an earlier confirmed prefix")
            old_values,new_values=endpoint_receipt_keys(old),endpoint_receipt_keys(history)
            length(new_values)>=length(old_values) && new_values[end-length(old_values)+1:end]==old_values ||
                error("New history changed an earlier qualified receipt cell")
            cell=public_history_cell(agenda,context,sample.preceding;scope)
            scope_key=(;transition=key,context,definition=cell.definition)
            reads=(;before=row.source,prefix=history.reads)
            kind="endpoint_history_condition"
            work=interpretation_work_id(ref,kind,scope_key,reads)
            condition.rows[ref]=merge(row,(observation=merge(row.observation,(;history)),))
            push!(completed,(;work,event=ref,kind,scope=scope_key,reads,before=row.source,
                previous=old,history))
            renewed=true
        end
        renewed || continue
        old=condition.construction
        # Existing conjunctions can be tried directly on the extended reads.
        # The changed finite search domain must still reopen every old anchor.
        isnothing(old) || (condition.construction=merge(old,(events=String[],known=String[])))
        if !condition.queued && mixed_condition_evidence(condition)
            condition.queued=true
            push!(memory.condition_queue,key)
        end
    end
    return completed
end

function frontier_untried(search,node;options=get(search.options,first(node),PublicActionKey[]))
    tried = get(search.outcomes,node,nothing)
    return isnothing(tried) ? options : filter(key->!haskey(tried,key),options)
end

function frontier_binding_gain(search,agenda,frozen;changes=nothing)
    isnothing(frozen) && return nothing
    index=length(agenda.samples)
    row=agenda.samples[index]
    action=action_key(row.effects.action)
    cell=public_history_cell(agenda,row.context,row.coverage_previous;scope=frozen.history.scope)
    cell==frozen.history && row.context==frozen.context && row.level==frozen.level &&
        action[1] in frozen.available || error("Frontier observation changed its frozen action scope")
    any(p->p.key==action,frozen.previous) && return nothing
    node=(row.context,cell.value)
    outcomes=search.outcomes[node]
    bucket=get(outcomes,action,())
    bucket==[index] && isempty(frontier_untried(search,node;options=[action])) ||
        error("New frontier observation did not close its previously unmeasured binding")
    outcome=(;context=row.next_context,state=row.state,advanced=row.advanced)
    gain=(;event=relation_ref(row),before=row.effects.before_id,context=row.context,
        history=cell,action,outcome,consumer="frontier_untried")
    record_learning_change!(changes,gain.event,gain.consumer,action,(gain.context,cell),:unobserved,outcome,gain)
    return gain
end

function frontier_new_configuration(search,node,available;tried=get(search.outcomes,node,nothing))
    untried(key) = isnothing(tried) || !haskey(tried,key)
    for id in available
        id == 6 && continue
        key = (id,-1,-1)
        untried(key) && return key
    end
    if 6 in available
        for index in 0:4095
            x,y = spatial_probe_point(index)
            key = (6,x,y)
            untried(key) && return key
        end
    end
    return nothing
end

function frontier_successor(agenda,indices)
    next = frontier_state(agenda,agenda.samples[first(indices)].next_context,first(indices))
    for index in indices
        row = agenda.samples[index]
        row.effects.action["id"]!=7 && row.state == "NOT_FINISHED" && !row.advanced &&
            frontier_state(agenda,row.next_context,index) == next || return nothing
    end
    return next
end

function readable_frontier_step(row)
    pattern=row.effects.pattern
    return row.effects.action["id"]!=7 && !isnothing(pattern) && pattern.boundary==:continuous &&
        !isempty(pattern.windows) && all(w->w.alignment==:aligned,pattern.windows)
end

function frontier_omission_at(agenda,context,previous,available)
    pending = get(agenda.uses.omissions,context,nothing)
    isnothing(pending) && return nothing
    for (key,obligation) in sort!(collect(pending);by=p->omission_order(first(p),last(p)))
        first(key) in available || continue
        compatible_omission_history(agenda,context,previous,obligation) || continue
        observed_failure(agenda,context,key,previous) && continue
        return (;experiment=key,omission=obligation)
    end
    return nothing
end

function frontier_experiment(search,agenda,node,incoming;include_configurations,seek_omission)
    row = agenda.samples[incoming]
    delta = get(row.effects.public_delta,"available_actions",nothing)
    available = isnothing(delta) ? row.available : delta["after"]
    seek_omission && return frontier_omission_at(agenda,first(node),incoming,available)
    untried = frontier_untried(search,node)
    if !isempty(untried)
        return (;experiment=first(untried),omission=nothing)
    end
    include_configurations || return nothing
    key = frontier_new_configuration(search,node,available)
    return isnothing(key) ? nothing : (;experiment=key,omission=nothing)
end

function frontier_path(search,agenda,start;include_configurations=false,seek_omission=false,
                       residual_target=nothing,history=(),history_width=0)
    haskey(search.outcomes,start) || return nothing
    least_changed = seek_omission ? minimum((omission_priority(trial) for pending in values(agenda.uses.omissions)
        for trial in values(pending));init=(true,typemax(Int),typemax(Int),typemax(Int))) : nothing
    root=(start,Tuple(history))
    keytype=Tuple{FrontierState,Tuple}
    queue = keytype[root]
    parents = Dict{keytype,Union{Nothing,Tuple{keytype,Int}}}(root=>nothing)
    best = nothing
    for location in queue
        node,prefix=location
        if location != root
            _, incoming = parents[location]
            target = isnothing(residual_target) ?
                frontier_experiment(search,agenda,node,incoming;include_configurations,seek_omission) :
                residual_target(incoming,prefix)
            if !isnothing(target) && (isnothing(best) || !seek_omission ||
                    omission_priority(target.omission) < omission_priority(best.omission))
                best = (;location,target=node,target.experiment,target.omission)
                hasproperty(target,:residual) && (best=merge(best,(;target.residual)))
                # Breadth-first traversal preserves the shortest confirmed route
                # between equally controlled contrasts. Other ties retain visit order.
                (!seek_omission || omission_priority(target.omission) == least_changed) && break
            end
        end
        outcomes = get(search.outcomes,node,nothing)
        isnothing(outcomes) && continue
        for key in get(search.options,first(node),PublicActionKey[])
            indices = get(outcomes,key,nothing)
            isnothing(indices) && continue
            successor = frontier_successor(agenda,indices)
            isnothing(successor) && continue
            if !isnothing(residual_target) && !all(i->readable_frontier_step(agenda.samples[i]),indices)
                continue
            end
            extended=(prefix...,key[1])
            next_prefix=isnothing(residual_target) ? () : extended[max(1,length(extended)-history_width+1):end]
            next=(successor,next_prefix)
            haskey(parents,next) && continue
            parents[next] = (location,last(indices))
            push!(queue,next)
        end
    end
    isnothing(best) && return nothing
    route = Int[]
    cursor = best.location
    while cursor != root
        cursor,index = parents[cursor]
        push!(route,index)
    end
    reverse!(route)
    record_operation!("frontier","reachability",length(agenda.samples)) do
        edges=NamedTuple[]
        for (from,allowed) in search.outcomes, (action,indices) in allowed
            action in get(search.options,first(from),PublicActionKey[]) || continue
            to=frontier_successor(agenda,indices)
            isnothing(to) || push!(edges,(;from,to,action,sources=relation_ref.(agenda.samples[indices])))
        end
        (;start,goal=best.target,edges,route=relation_ref.(agenda.samples[route]),
            consumer="reachable_frontier_experiment",include_configurations,seek_omission)
    end
    return merge(Base.structdiff(best,(;location=nothing)),(;route))
end

"""Freeze a witnessed path for one experiment, with open successor support."""
function frontier_preparation(search,agenda,route,node)
    source=node
    steps=NamedTuple[]
    for index in @view(route.steps[route.cursor:end])
        row=agenda.samples[index]
        action=row.effects.action
        frontier_state(agenda,row.context,row.coverage_previous)==node && action["id"] in row.available || return nothing
        observed=get(get(search.outcomes,node,Dict()),action_key(action),nothing)
        isnothing(observed) && return nothing
        !isnothing(route.residual) && !all(i->readable_frontier_step(agenda.samples[i]),observed) && return nothing
        successor=frontier_state(agenda,row.next_context,index)
        frontier_successor(agenda,observed)==successor || return nothing
        reads=relation_ref.(agenda.samples[observed])
        push!(steps,(;event=relation_ref(row),before=row.effects.before_id,action,from=node,to=successor,
            observed=length(reads),observations=semantic_hash(reads)))
        node=successor
    end
    isempty(steps) && return nothing
    node==route.target || return nothing
    final=agenda.samples[last(route.steps)]
    delta=get(final.effects.public_delta,"available_actions",nothing)
    available=isnothing(delta) ? final.available : delta["after"]
    first(route.experiment) in available || return nothing
    question=(;target=route.target,action=concrete_action(route.experiment),
        omission=isnothing(route.omission) ? nothing :
            (;writer=relation_ref(agenda.samples[route.omission.writer]),
              consumer=relation_ref(agenda.samples[route.omission.consumer])))
    successor_history=history_scope(agenda,first(first(steps).to))
    proof=(;source,question,steps,successor_scope=:open,successor_history)
    return isnothing(route.residual) ? proof : merge(proof,(question=merge(question,(;route.residual)),executed=copy(route.executed)))
end

function frontier_preparation_identity(proof)
    goal=proof.question
    omission=isnothing(goal.omission) ? nothing : (goal.omission.writer,goal.omission.consumer)
    identity=(:observed_frontier_preparation,proof.source,action_key(frontier_preparation_action(proof)),
        (goal.target,action_key(goal.action),omission))
    return hasproperty(goal,:residual) ? (identity...,goal.residual.scope) : identity
end

frontier_preparation_action(proof) = hasproperty(proof,:policy_sha256) ? proof.action : first(proof.steps).action

function frontier_preparation_reads(proof)
    sources = if hasproperty(proof,:policy_sha256)
        isnothing(proof.policy) ? proof.branches :
            Iterators.flatten(node.branches for node in values(proof.policy.nodes))
    else
        proof.steps
    end
    reads=String[ref for step in sources for ref in (step.before,step.event)]
    residual=get(proof.question,:residual,nothing)
    isnothing(residual) || union!(reads,residual.reads,[residual.observation],proof.executed)
    omission=proof.question.omission
    isnothing(omission) || union!(reads,[omission.writer,omission.consumer])
    return unique!(reads)
end

function frontier_route_step(search,agenda,obs,decision,node,route,preferred,history_reads)
    path = relation_ref.(agenda.samples[route.steps])
    plan_refs = unique([ref for index in route.steps for ref in relation_refs(agenda.samples[index])])
    reads = unique([history_reads;plan_refs])
    target,experiment = first(route.target),concrete_action(route.experiment)
    if !isnothing(route.omission)
        pending = get(agenda.uses.omissions,target,nothing)
        (isnothing(pending) || get(pending,route.experiment,nothing) != route.omission) && return nothing
        append!(reads,omission_evidence_refs(agenda,route.omission))
        unique!(reads)
    end
    if route.cursor > length(route.steps)
        isnothing(route.residual) || return nothing
        if !isnothing(route.omission)
            node == route.target || return nothing
            proposal = omitted_preparation_experiment(agenda,obs,decision,target)
            (isnothing(proposal) || proposal.obligation != route.omission) && return nothing
            return merge(proposal,(;reads=unique([reads;proposal.reads])))
        end
        tried = get(search.outcomes,node,nothing)
        node == route.target && (isnothing(tried) || !haskey(tried,route.experiment)) &&
            first(route.experiment) in obs.available_actions || return nothing
        obligation = (;target,source="reachable_frontier_obligation",path,baseline=preferred)
        return (;action=experiment,intent=:distinguish_public_frontier,tests=NamedTuple[],reads,obligation)
    end
    preparation=frontier_preparation(search,agenda,route,node)
    isnothing(preparation) && return nothing
    step=first(preparation.steps)
    step.action["id"] in obs.available_actions || return nothing
    obligation = (;expected=first(step.to),advanced=false,target,future_experiment=experiment,
        path,step=route.cursor,baseline=preferred)
    if !isnothing(route.omission)
        obligation = merge(obligation,(;purpose=:test_preparation_omission,
            writer=relation_ref(agenda.samples[route.omission.writer]),
            consumer=relation_ref(agenda.samples[route.omission.consumer])))
    end
    if !isnothing(route.residual)
        union!(reads,route.residual.reads,[route.residual.observation],route.executed)
    end
    return (;step.action,intent=:explore_observed_frontier_path,tests=NamedTuple[],reads,obligation,route,preparation)
end

function frontier_omission_route(search,agenda,obs,decision,preferred,node,history_reads)
    isempty(agenda.uses.omissions) && return nothing
    found = frontier_path(search,agenda,node;seek_omission=true)
    isnothing(found) && return nothing
    route = FrontierRoute(found.route,1,found.target,found.experiment,found.omission)
    return frontier_route_step(search,agenda,obs,decision,node,route,preferred,history_reads)
end

function residual_frontier_target(agenda,obs,inputs,index,history,width,actions;required=nothing)
    row=agenda.samples[index]
    delta=get(row.effects.public_delta,"available_actions",nothing)
    available=isnothing(delta) ? row.available : delta["after"]
    any(key->key[1] in available,actions) || return nothing
    ref=relation_ref(row)
    entry=inputs.read(ref)
    analogue=entry.observation
    entry.event["event_id"]==ref && entry.event["sequence"]<=inputs.cutoff &&
        analogue.guid==obs.guid && trial_domain(analogue)==trial_domain(obs) &&
        analogue.state=="NOT_FINISHED" && relation_context(analogue)==row.next_context || return nothing
    cell=haskey(agenda.history_scopes,row.next_context) ?
        merge(public_history_cell(agenda,row.next_context,index),(at=ref,qualification=:observed_public_prefix)) : nothing
    knowledge=inputs.knowledge
    ranking=ranked_public_actions(knowledge,analogue,collect(Int,history),Dict{PublicActionKey,Int}(),0;
        guard_source=GuardQueryFrame(ref,last(analogue.frames)),state_history=cell,
        confirmation_groups=inputs.groups,sequence_by_event=inputs.sequences,
        meters=trial_meters(row.effects),observe_unseen_outputs=false)
    for key in actions
        key[1] in analogue.available_actions || continue
        item=ranking.evaluate_action(concrete_action(key))
        item=freeze_residual_omissions(item,knowledge,analogue,ranking.groups;historical=true)
        open=open_effect_questions((;ranked=[item]),knowledge.query_feedback;
            residual_observations=knowledge.constructions.residual_omission_observations)
        for offer in open
            probe=get(offer,:residual_omission_probe,nothing)
            isnothing(probe) && continue
            (isnothing(required) ? probe.scope in inputs.current : probe.scope!=required) && continue
            q,forecast=only((q,f) for f in item.forecasts for q in f.claims if q.query_ref==probe.query)
            effect=forecast.choice.model.effects[q.port]
            numeric_scope=quantity_output(effect.family) ?
                numeric_read_contract(effect,forecast.choice.fragments[q.port];value_only=true) : nothing
            residual=(;observation=ref,probe.scope,probe.definition,version=q.definition_version,q.port,q.operand,
                output=q.value,comparison=q.residual_omissions,origin=q.qualification_origin,q.context,
                history,history_width=width,history_binding=history_read_binding(cell),numeric_scope,q.reads)
            return (;experiment=key,omission=nothing,residual)
        end
    end
    return nothing
end

function terminal_residual_omission_route(search,agenda,obs,before)
    route=search.route
    if route isa FrontierBranchRoute
        node=route.policy.nodes[string(route.cursor)]
        return isnothing(node.action) && !isempty(route.executed) && last(route.executed)==before &&
            frontier_state(agenda,relation_context(obs),agenda.previous)==node.state ? route : nothing
    end
    isnothing(route) || isnothing(route.residual) || route.cursor<=length(route.steps) ||
        isempty(route.executed) || last(route.executed)!=before ||
        frontier_state(agenda,relation_context(obs),agenda.previous)!=route.target || return route
    return nothing
end

function residual_frontier_route(search,agenda,obs,decision,preferred,node,history_reads,inputs)
    actions=residual_omission_actions(inputs.knowledge)
    isempty(actions) && return nothing
    width=goal_history_width(inputs.knowledge)
    history=Tuple(last(inputs.history,min(width,length(inputs.history))))
    active=search.route
    if !isnothing(active) && !isnothing(active.residual) && active.residual.history_width==width &&
            active.cursor<=length(active.steps) && !isempty(active.executed) && last(active.executed)==inputs.before
        remaining=(agenda.samples[i].effects.action["id"] for i in @view(active.steps[active.cursor:end]))
        full=(history...,remaining...)
        target=residual_frontier_target(agenda,obs,inputs,last(active.steps),full[max(1,length(full)-width+1):end],
            width,[active.experiment];required=active.residual.scope)
        if !isnothing(target) && target.residual==active.residual
            next=frontier_route_step(search,agenda,obs,decision,node,active,preferred,history_reads)
            isnothing(next) || return next
        end
    end
    target(index,prefix)=residual_frontier_target(agenda,obs,inputs,index,prefix,width,actions)
    found=frontier_path(search,agenda,node;residual_target=target,history,history_width=width)
    isnothing(found) && return nothing
    route=FrontierRoute(found.route,1,found.target,found.experiment,nothing,found.residual,String[])
    return frontier_route_step(search,agenda,obs,decision,node,route,preferred,history_reads)
end

const FrontierBranchState = Tuple{FrontierState,Tuple}

function branch_history_scope(agenda,state)
    scope=history_scope(agenda,first(state))
    return (;scope.width,scope.receipts)
end

function frontier_successor_groups(agenda,indices)
    groups=Dict{FrontierState,Vector{Int}}()
    for index in indices
        row=agenda.samples[index]
        row.state=="NOT_FINISHED" && !row.advanced && readable_frontier_step(row) || return nothing
        state=frontier_state(agenda,row.next_context,index)
        push!(get!(Vector{Int},groups,state),index)
    end
    return groups
end

function residual_frontier_graph(search,agenda,start,history,width)
    locations=FrontierBranchState[(start,history)]
    ids=Dict{FrontierBranchState,Int}(first(locations)=>1)
    distances=[0]
    incoming=[0]
    enabled=Dict{Int,Set{PublicActionKey}}()
    effects=Dict{Tuple{Int,PublicActionKey},SuccessorScope{Int}}()
    readings=Dict{Tuple{Int,PublicActionKey},Vector{NamedTuple}}()
    for (i,(node,prefix)) in enumerate(locations)
        outcomes=get(search.outcomes,node,nothing)
        isnothing(outcomes) && continue
        for action in sort!(collect(keys(outcomes)))
            action in get(search.options,first(node),()) || continue
            groups=frontier_successor_groups(agenda,outcomes[action])
            isnothing(groups) && continue
            branches=NamedTuple[]
            extended=(prefix...,first(action))
            after_history=extended[max(1,length(extended)-width+1):end]
            for state in sort!(collect(keys(groups));by=repr)
                indices=groups[state]
                index=last(indices)
                next=get!(ids,(state,after_history)) do
                    push!(locations,(state,after_history))
                    push!(distances,distances[i]+1)
                    push!(incoming,index)
                    length(locations)
                end
                refs=relation_ref.(agenda.samples[indices])
                push!(branches,(;next,state,scope=branch_history_scope(agenda,state),event=last(refs),
                    before=agenda.samples[index].effects.before_id,observed=length(refs),observations=semantic_hash(refs)))
            end
            push!(get!(Set{PublicActionKey},enabled,i),action)
            readings[(i,action)]=branches
            effects[(i,action)]=SuccessorScope(Set(b.next for b in branches),proven,false,Set{String}())
        end
    end
    observations=Dict(i=>Set([i]) for i in eachindex(locations))
    model=PlanningModel(Set(eachindex(locations)),enabled,effects,observations,Dict{String,String}())
    return (;model,locations,distances,incoming,readings)
end

function residual_frontier_policy(graph,selected)
    nodes=Dict{String,NamedTuple}()
    function visit(policy)
        id=only(policy.belief)
        key=string(id)
        haskey(nodes,key) && return nodes[key].rank
        state,history=graph.locations[id]
        action=policy.action
        branches=isnothing(action) ? NamedTuple[] : graph.readings[(id,action)]
        rank=isempty(branches) ? 0 : 1+maximum(visit(policy.branches[b.next]) for b in branches)
        nodes[key]=(;state,history,rank,action=isnothing(action) ? nothing : concrete_action(action),branches)
        return rank
    end
    visit(selected)
    return (;root=only(selected.belief),nodes)
end

function branch_frontier_offer(search,agenda,obs,node,preferred,history_reads,route,history)
    current=route.policy.nodes[string(route.cursor)]
    action=current.action
    isnothing(action) && return nothing
    (current.state,current.history)==(node,history) && action["id"] in obs.available_actions || return nothing
    indices=get(get(search.outcomes,node,Dict()),action_key(action),nothing)
    isnothing(indices) && return nothing
    known=frontier_successor_groups(agenda,indices)
    isnothing(known) && return nothing
    Set(keys(known))==Set(b.state for b in current.branches) || return nothing
    all(b->b.scope==branch_history_scope(agenda,b.state),current.branches) || return nothing
    preparation=(;source=node,question=route.goal,successor_scope=:open,action,branches=current.branches,
        node=route.cursor,policy_sha256=route.digest,policy=isempty(route.executed) ? route.policy : nothing,
        executed=copy(route.executed))
    reads=union(history_reads,frontier_preparation_reads(preparation))
    obligation=(;target=first(route.goal.target),future_experiment=route.goal.action,baseline=preferred)
    return (;action,intent=:explore_observed_frontier_path,tests=NamedTuple[],reads,obligation,route,preparation)
end

function branch_residual_frontier_route(search,agenda,obs,preferred,node,history_reads,inputs)
    actions=residual_omission_actions(inputs.knowledge)
    isempty(actions) && return nothing
    width=goal_history_width(inputs.knowledge)
    history=Tuple(last(inputs.history,min(width,length(inputs.history))))
    active=search.route
    if active isa FrontierBranchRoute && active.residual.history_width==width &&
            !isempty(active.executed) && last(active.executed)==inputs.before
        pinned=residual_frontier_target(agenda,obs,inputs,active.witness,active.residual.history,width,
            [active.experiment];required=active.residual.scope)
        if !isnothing(pinned) && pinned.residual==active.residual
            next=branch_frontier_offer(search,agenda,obs,node,preferred,history_reads,active,history)
            isnothing(next) || return next
        end
    end
    haskey(search.outcomes,node) || return nothing
    graph=residual_frontier_graph(search,agenda,node,history,width)
    best=nothing
    best_rank=typemax(Int)
    for i in 2:length(graph.locations)
        graph.distances[i]>=best_rank && break
        location,prefix=graph.locations[i]
        target=residual_frontier_target(agenda,obs,inputs,graph.incoming[i],prefix,width,actions)
        isnothing(target) && continue
        result=solve_policy(graph.model,Set([1]),Set([i]);observed_only=true)
        result.status=="observed_policy" && result.rank<best_rank || continue
        policy=residual_frontier_policy(graph,result.policy)
        goal=(;target=location,action=concrete_action(target.experiment),omission=nothing,target.residual)
        best=FrontierBranchRoute(policy,semantic_hash(policy),policy.root,goal,target.experiment,
            target.residual,graph.incoming[i],String[])
        best_rank=result.rank
    end
    return isnothing(best) ? nothing : branch_frontier_offer(search,agenda,obs,node,preferred,history_reads,best,history)
end

function current_omission_experiment(search,agenda,obs,decision,context)
    trial = omitted_preparation_experiment(agenda,obs,decision,context)
    (isnothing(trial) || isnothing(search)) && return trial
    route = search.route
    if route isa FrontierRoute && route.cursor > length(route.steps) && route.omission == trial.obligation &&
            route.target == frontier_state(agenda,context,agenda.previous)
        path_reads = [ref for i in route.steps for ref in relation_refs(agenda.samples[i])]
        return merge(trial,(;reads=unique([trial.reads;path_reads])))
    end
    return trial
end

function advance_frontier_route(route::FrontierBranchRoute,answer)
    return FrontierBranchRoute(route.policy,route.digest,answer.next_node,route.goal,route.experiment,
        route.residual,route.witness,[route.executed;answer.event])
end

function advance_frontier_route(route::FrontierRoute,answer)
    executed=isnothing(route.residual) ? route.executed : [route.executed;answer.event]
    return FrontierRoute(route.steps,route.cursor+1,route.target,route.experiment,route.omission,route.residual,executed)
end

function confirm_frontier_route!(search,agenda,proposal)
    previous = search.route
    search.route = nothing
    if isnothing(proposal) || !hasproperty(proposal,:route)
        return isnothing(previous) ? nothing : (;status=:released,step=previous.cursor)
    end
    route = proposal.route
    if route isa FrontierBranchRoute
        index=length(agenda.samples)
        row=agenda.samples[index]
        row.effects.action==frontier_preparation_action(proposal.preparation) &&
            (isempty(route.executed) || row.effects.before_id==last(route.executed)) ||
            error("Residual preparation lost its original confirmed command")
        answer=frontier_preparation_outcome(agenda,proposal.preparation,index)
        answer.status==:confirmed || return (;status=answer.status,step=route.cursor)
        search.route=advance_frontier_route(route,answer)
        return (;status=:confirmed,step=route.cursor,next=answer.next_node)
    end
    expected_index = route.steps[route.cursor]
    observed_index = length(agenda.samples)
    expected,observed = agenda.samples[expected_index],agenda.samples[observed_index]
    if !isnothing(route.residual)
        observed.effects.action==first(proposal.preparation.steps).action &&
            (isempty(route.executed) || observed.effects.before_id==last(route.executed)) ||
            error("Residual preparation lost its original confirmed command")
        answer=frontier_preparation_outcome(agenda,proposal.preparation,observed_index)
        answer.status==:confirmed || return (;status=answer.status,step=route.cursor)
        search.route=advance_frontier_route(route,answer)
        return (;status=:confirmed,step=route.cursor,next=search.route.cursor)
    end
    matches = observed.effects.action == expected.effects.action &&
        frontier_outcome(observed) == frontier_outcome(expected) &&
        frontier_state(agenda,observed.context,observed.coverage_previous) ==
            frontier_state(agenda,expected.context,expected.coverage_previous) &&
        frontier_state(agenda,observed.next_context,observed_index) ==
            frontier_state(agenda,expected.next_context,expected_index)
    matches || return (;status=:withdrawn,step=route.cursor)
    search.route = FrontierRoute(route.steps,route.cursor+1,route.target,route.experiment,route.omission)
    return (;status=:confirmed,step=route.cursor,next=search.route.cursor)
end

function confirm_frontier_routes!(search,routes,answers,event)
    if isempty(routes)
        previous=search.route
        search.route=nothing
        return isnothing(previous) ? nothing : (;status=:released,step=previous.cursor)
    end
    all(r->haskey(answers,r.question) && answers[r.question].event==event,routes) ||
        error("A frontier continuation lost its frozen question or receipt")
    selected=findfirst(r->answers[r.question].matched,routes)
    if isnothing(selected)
        status=get(answers[first(routes).question],:status,:withdrawn)
        search.route=nothing
        return (;event,question=nothing,status,next_node=nothing)
    end
    row=routes[selected]
    answer=answers[row.question]
    search.route=advance_frontier_route(row.route,answer)
    return (;event,row.question,status=:confirmed,next_node=get(answer,:next_node,nothing))
end

function frontier_preparation_outcome(agenda,proof,index)
    row=agenda.samples[index]
    context,state,advanced=frontier_outcome(row)
    outcome=(;context,state,advanced)
    branched=hasproperty(proof,:policy_sha256)
    next_node=nothing
    matched=false
    if state=="NOT_FINISHED" && !advanced
        if branched
            hit=findfirst(proof.branches) do branch
                first(branch.state)==context &&
                    relation_history_key(agenda,context,index;scope=branch.scope)==last(branch.state)
            end
            matched=!isnothing(hit)
            matched && (next_node=proof.branches[hit].next)
        else
            history=relation_history_key(agenda,context,index;scope=proof.successor_history)
            matched=(context,history)==first(proof.steps).to
        end
    end
    answer=(;event=relation_ref(row),outcome,matched)
    hasproperty(proof.question,:residual) || return answer
    pattern=row.effects.pattern
    readable=readable_frontier_step(row) || !isnothing(pattern) &&
        (pattern.boundary==:level_boundary || pattern.boundary==:continuous && state!="NOT_FINISHED")
    status=!readable ? :unread : matched ? :confirmed : :withdrawn
    answer=merge(answer,(;status,matched=readable && matched))
    return branched ? merge(answer,(next_node=answer.matched ? next_node : nothing,)) : answer
end

function settle_frontier_preparations(agenda,contracts,event)
    answers=Dict{String,NamedTuple}()
    for contract in contracts
        hasproperty(contract,:frontier_preparation) || continue
        proof=contract.frontier_preparation
        index=length(agenda.samples)
        row=agenda.samples[index]
        relation_ref(row)==event["event_id"] && row.effects.before_id==contract.before_ref==event["before_ref"] &&
            contract.action==row.effects.action==frontier_preparation_action(proof) ||
            error("Frontier preparation lost its original confirmed command")
        answers[contract.question]=frontier_preparation_outcome(agenda,proof,index)
    end
    return answers
end

function frontier_offers(search,agenda,obs,decision,intervention,preferred;allow_coverage=true,residual_search=nothing)
    context = relation_context(obs)
    node = frontier_state(agenda,context,agenda.previous)
    options = frontier_options(search,context,decision.ranked,intervention)
    live_history = frontier_prior(agenda,agenda.previous,history_scope(agenda,context).width)
    history_reads = relation_ref.(agenda.samples[live_history])
    offers = NamedTuple[]
    if search.route isa FrontierRoute && isnothing(search.route.residual)
        next = frontier_route_step(search,agenda,obs,decision,node,search.route,preferred,history_reads)
        isnothing(next) || push!(offers,next)
    end
    directed = frontier_omission_route(search,agenda,obs,decision,preferred,node,history_reads)
    isnothing(directed) || push!(offers,directed)
    if !isnothing(residual_search)
        residual=get(residual_search,:branching,false) ?
            branch_residual_frontier_route(search,agenda,obs,preferred,node,history_reads,residual_search) :
            residual_frontier_route(search,agenda,obs,decision,preferred,node,history_reads,residual_search)
        isnothing(residual) || push!(offers,residual)
    end
    allow_coverage || return offers
    covered=binding_coverage(get(decision,:binding_lookup,nothing),get(search.outcomes,node,nothing))
    repeated=isnothing(covered) ? nothing : get(covered,action_key(preferred),nothing)
    isnothing(repeated) && return offers
    latest = agenda.samples[last(repeated)]
    # Preserve repeated actions backed by a newly observed transition. Search a
    # different branch when the planned action already led to a known state.
    successor = frontier_successor(agenda,repeated)
    (latest.advanced || !isnothing(successor) && successor != node &&
        !haskey(search.outcomes,successor)) && return offers

    untried = filter(k->!haskey(covered,k),options)
    if !isempty(untried)
        obligation = (previous=relation_ref(latest),baseline=preferred,context)
        for key in untried
            push!(offers,(;action=concrete_action(key),intent=:distinguish_public_frontier,
                tests=NamedTuple[],reads=unique([history_reads;relation_refs(latest)]),obligation))
        end
    end
    found = frontier_path(search,agenda,node)
    if isnothing(found)
        fresh = frontier_new_configuration(search,node,obs.available_actions;tried=covered)
        if !isnothing(fresh) && fresh ∉ untried
            obligation = (previous=relation_ref(latest),baseline=preferred,context,
                source="untried_public_configuration")
            push!(offers,(;action=concrete_action(fresh),intent=:distinguish_public_frontier,
                tests=NamedTuple[],reads=unique([history_reads;relation_refs(latest)]),obligation))
        end
        found = frontier_path(search,agenda,node;include_configurations=true)
        isnothing(found) && return offers
    end
    route = FrontierRoute(found.route,1,found.target,found.experiment)
    step = frontier_route_step(search,agenda,obs,decision,node,route,preferred,history_reads)
    isnothing(step) || push!(offers,step)
    return offers
end


frontier_choice(args...;kwargs...) = first_offer(frontier_offers(args...;kwargs...))
