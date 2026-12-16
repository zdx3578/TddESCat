"""Live occurrence index. A port names the exact public effect in its writer receipt."""
mutable struct RelationUseIndex
    roles::Dict{MotionShape,NamedTuple}
    permissions::Dict{Int,NamedTuple}
    inputs::Dict{Int,Vector{NamedTuple}}
    omissions::Dict{String,Dict{PublicActionKey,NamedTuple}}
    omission_screens::Set{Tuple{Int,PublicActionKey,UInt}}
    signatures::Dict{String,UInt}
    rebound::Dict{Tuple,Dict{MotionShape,Vector{NamedTuple}}}
    rebound_receipts::Set{Int}
end

RelationUseIndex() = RelationUseIndex(Dict(),Dict(),Dict(),Dict(),Set(),Dict(),Dict(),Set())

relation_inputs(agenda,index) = get(agenda.uses.inputs,index,NamedTuple[])

function input_edge(agenda,fact,port,usage;comparison=0,tested_producer=nothing)
    writer = agenda.samples[fact.writer]
    through = agenda.previous
    reads = relation_refs(writer)
    through == 0 || push!(reads,relation_ref(agenda.samples[through]))
    comparison == 0 || append!(reads,relation_refs(agenda.samples[comparison]))
    return (;fact.writer,writer_event=relation_ref(writer),fact.kind,fact.producer,fact.relation,
        fact.output_port,fact.action,input_port=port,usage,comparison,tested_producer,
        since=fact.writer,through,reads=unique!(reads))
end

function bind_relation_reads(agenda,proposal,obs,action)
    isnothing(proposal) && return nothing
    proposal.action == action || error("Cannot bind facts to a different public action")
    edges = NamedTuple[]
    permission = get(agenda.uses.permissions,action["id"],nothing)
    isnothing(permission) || push!(edges,input_edge(agenda,permission,0,:dispatch_legality))
    if proposal.intent in (:test_preparation_omission,:test_rebound_omission)
        trial = proposal.obligation
        relation_context(obs) == trial.comparison_context || error("Omission context changed before dispatch")
        original = agenda.samples[trial.consumer]
        for cause in trial.candidates
            fact = (;cause.writer,kind=:role_support,cause.producer,cause.relation,cause.output_port,action=nothing)
            rebound = proposal.intent == :test_rebound_omission
            usage = rebound ? :rebound_omission_test : :omission_test
            edge = input_edge(agenda,fact,0,usage)
            push!(edges,merge(edge,(scope=rebound ? :confounded_rebinding : :historical_contrast,through=cause.writer,
                baseline=relation_ref(original),reads=unique([edge.reads;relation_refs(original)]))))
        end
    elseif proposal.intent in (:execute_relation_policy,:continue_outcome_preparation,:continue_outcome_relation) &&
            !isnothing(proposal.obligation)
        usage = proposal.intent==:execute_relation_policy ? :policy_preparation_read : :outcome_preparation_read
        for role in get(proposal.obligation,:role_reads,())
            for (shape,fact) in agenda.uses.roles
                fact.output_port == role.port && relation_ref(agenda.samples[fact.writer]) == role.writer || continue
                semantic_hash(shape) == role.support || continue
                push!(edges,input_edge(agenda,fact,0,usage))
            end
        end
    end
    for test in proposal.tests, (port,part) in enumerate(test.fragments)
        part.family in (:pigment,:translation,:selection) || continue
        fact = get(agenda.uses.roles,part.basis,nothing)
        isnothing(fact) || push!(edges,input_edge(agenda,fact,port,:task_read;tested_producer=test.key))
    end
    isempty(edges) && return proposal
    reads = unique([proposal.reads; reduce(vcat,getproperty.(edges,:reads))])
    return merge(proposal,(;fact_reads=unique!(edges),reads))
end

function observed_inputs!(edges,agenda,sample)
    if !sample.advanced && sample.state == "NOT_FINISHED"
        for (port,effect) in enumerate(sample.effects.effects)
            effect.family in (:translation,:pigment,:selection) && local_output_observed(sample.effects,effect) || continue
            fact = get(agenda.uses.roles,effect.before,nothing)
            isnothing(fact) || push!(edges,input_edge(agenda,fact,port,:observed_input))
        end
    end
    id,x,y = action_key(sample.effects.action)
    if !isnothing(sample.binding)
        for (support,fact) in agenda.uses.roles
            if any(cell->cell[1]==x && cell[2]==y,support)
                push!(edges,input_edge(agenda,fact,0,:selected_role))
                break
            end
        end
    end
    permission = get(agenda.uses.permissions,id,nothing)
    isnothing(permission) || push!(edges,input_edge(agenda,permission,0,:dispatch_legality))
    return unique!(edges)
end

# The fingerprint only filters impossible screen matches. Positive hits still
# require reconstructing the omitted screen and checking its full context.
function screen_signature(uses,context,frame)
    return get!(uses.signatures,context) do
        value = zero(UInt)
        for x in axes(frame,2), y in axes(frame,1)
            value ⊻= hash((x-1,y-1,frame[y,x]))
        end
        value
    end
end

function omitted_context(agenda,sample,frame,fact,source)
    isempty(fact.patch) && return nothing
    fact.isolated && sample.context == source.next_context && return source.context
    isempty(agenda.uses.omission_screens) && return nothing
    screen = screen_signature(agenda.uses,sample.context,frame) ⊻ fact.patch_delta
    (sample.level,action_key(sample.effects.action),screen) in agenda.uses.omission_screens || return nothing
    restored = copy(frame)
    for (x,y,old,new) in fact.patch
        checkbounds(Bool,frame,y+1,x+1) && frame[y+1,x+1] == new || return nothing
        restored[y+1,x+1] = old
    end
    return semantic_hash([sample.level,size(restored),content_hash(vec(restored)),sort(sample.available)])
end

function same_relation_response(a,b)
    a.advanced == b.advanced && a.state == b.state || return false
    (a.advanced || a.state != "NOT_FINISHED") && return true
    return length(a.effects.effects) == length(b.effects.effects) && all(zip(a.effects.effects,b.effects.effects)) do (x,y)
        (x.family,x.before,x.after,x.values) == (y.family,y.before,y.after,y.values)
    end
end

function readable_ordered_response(row)
    pattern=row.effects.pattern
    return !isnothing(pattern) && pattern.boundary==:continuous && !row.advanced &&
        row.state=="NOT_FINISHED" && !isempty(pattern.windows) && all(w->w.alignment==:aligned,pattern.windows)
end

"""An unchanged A followed by an effect of B has a usable omission only
when B alone was unchanged at the same public input and history *before A*.
Recompute on use. A later B-alone effect or a different AB response makes
this contrast unsuitable for a new preparation or a policy edge."""
function delayed_control(agenda,index)
    consumer=agenda.samples[index]
    i=consumer.preceding
    i>0 || return nothing
    prefix=agenda.samples[i]
    prefix.unchanged && !consumer.unchanged && prefix.attempt==consumer.attempt &&
        prefix.context==consumer.context && relation_ref(prefix)==consumer.effects.before_id &&
        readable_ordered_response(prefix) && readable_ordered_response(consumer) || return nothing
    rebound=agenda.uses.rebound_receipts
    (i in rebound || index in rebound) && return nothing
    groups=(relation_trial_origin(agenda,i),relation_trial_origin(agenda,index))
    nothing ∉ groups && allunique(groups) || return nothing
    context=prefix.context
    cell=public_history_cell(agenda,context,prefix.preceding)
    a,b=action_key(prefix.effects.action),action_key(consumer.effects.action)
    control=nothing
    for j in get(agenda.visits,(context,b),Int[])
        (j==index || j==i || j in rebound) && continue
        other=agenda.samples[j]
        if previous_key(agenda,other.preceding)==a
            previous=agenda.samples[other.preceding]
            previous.unchanged && previous.context==context &&
                relation_history_key(agenda,context,previous.preceding)==cell.value || continue
            readable_ordered_response(other) && other.receipt==consumer.receipt || return nothing
        elseif relation_history_key(agenda,context,other.preceding)==cell.value
            readable_ordered_response(other) && other.unchanged || return nothing
            if j<i && !isnothing(relation_trial_origin(agenda,j)) && relation_trial_origin(agenda,j) ∉ groups
                control=j
            end
        end
    end
    isnothing(control) && return nothing
    baseline=agenda.samples[control]
    prior=public_history_cell(agenda,context,baseline.preceding)
    reads=unique([relation_refs(baseline);relation_refs(prefix);relation_refs(consumer);prior.reads;cell.reads])
    return (;control,cell,reads)
end

"""The first three columns are B alone and the witnessed AB. Compare
only the part of AB or BA actually reached. Group aliases are not new trials."""
function ordered_control_groups(commands,groups,step,reverse)
    step in (1,2) && length(commands)==length(groups)==3+step ||
        error("Ordered contrast changed its arity")
    b,a=commands[1],commands[2]
    b==commands[3] && (!reverse || a!=b) && commands[4]==(reverse ? b : a) &&
        (step==1 || commands[5]==(reverse ? a : b)) && allunique(groups[1:3]) ||
        error("Ordered contrast substituted a command or its omission group")
    return nothing ∉ groups && allunique(groups)
end

function ordered_control_status(step,readable,outside,unchanged,same_endpoint)
    !readable && return (:pending,:ordered_control_unread)
    !outside && return (:resolved,:ordered_control_training_group)
    step==1 && return (:resolved,unchanged ? :ordered_input_observed : :ordered_input_changed)
    return (:resolved,same_endpoint ? :same_ordered_endpoint : :different_ordered_endpoint)
end

function ordered_control_readings(agenda,contracts)
    answers=Dict{String,NamedTuple}()
    for c in contracts
        q=get(c,:public_query,nothing)
        !isnothing(q) && q.kind==:ordered_control || continue
        plan=c.subject[5]
        trial=q.trial
        current=length(agenda.samples)
        consumer=agenda.samples[plan.index]
        prefix=agenda.samples[consumer.preceding]
        baseline=agenda.samples[plan.control]
        row=agenda.samples[current]
        start=q.step==1 ? current : row.preceding
        initial=agenda.samples[start]
        a,b=prefix.effects.action,consumer.effects.action
        left,right=trial.reverse ? (b,a) : (a,b)
        plan.control<consumer.preceding<plan.index<start && relation_ref(prefix)==trial.prefix &&
            relation_ref(consumer)==trial.consumer && relation_ref(baseline)==trial.control &&
            baseline.effects.action==b && prefix.effects.before_id==trial.origin &&
            baseline.effects.before_id==trial.control_before && consumer.effects.before_id==trial.prefix &&
            initial.effects.before_id==trial.entry && initial.effects.action==left &&
            row.effects.before_id==q.before && row.effects.action==c.action &&
            (q.step==1 || (initial.unchanged && relation_ref(initial)==q.before && c.action==right)) ||
            error("Ordered comparison lost its original commands or contiguous entry")
        indices=[plan.control,consumer.preceding,plan.index,start]
        q.step==2 && push!(indices,current)
        outside=ordered_control_groups([action_key(agenda.samples[k].effects.action) for k in indices],
            [relation_trial_origin(agenda,k) for k in indices],q.step,trial.reverse)
        read(r)=isnothing(r.effects.pattern) ? nothing : receipt_window_counts(r.effects.pattern;include_edits=true)
        readable=readable_ordered_response(row)
        same_endpoint=readable && q.step==2 ? row.next_context==consumer.next_context : nothing
        same_response=readable && q.step==2 ? row.receipt==consumer.receipt : nothing
        status,reason=ordered_control_status(q.step,readable,outside,row.unchanged,same_endpoint)
        observed=(;control=read(baseline),prefix=read(prefix),consumer=read(consumer),
            initial=read(initial),followup=q.step==2 ? read(row) : nothing,outside,
            same_endpoint,same_response,causal_status=:unresolved)
        answers[c.question]=(;status,reason,observed)
    end
    return answers
end

function withdraw_omitted_outcomes!(agenda,index)
    counter = agenda.samples[index]
    withdrawn = NamedTuple[]
    filter!(agenda.outcome_relations) do witness
        prior = agenda.samples[witness.outcome]
        same_relation_response(prior,counter) || return true
        at = findfirst(witness.comparisons) do i
            compared = agenda.samples[i]
            compared.context == counter.context && action_key(compared.effects.action)==action_key(counter.effects.action) &&
                (!refined_history(history_scope(agenda,counter.context)) ||
                relation_history_key(agenda,counter.context,counter.preceding)==relation_history_key(agenda,counter.context,compared.preceding))
        end
        isnothing(at) && return true
        comparison = witness.comparisons[at]
        inputs = relation_inputs(agenda,witness.outcome)
        edge = findfirst(f->f.usage==:omission_contrast && f.comparison==comparison,inputs)
        isnothing(edge) && return true
        push!(withdrawn,(;preparation=inputs[edge].writer_event,outcome=relation_ref(prior),
            comparison=relation_ref(agenda.samples[comparison]),counterexample=relation_ref(counter),reason=:outcome_without_preparation))
        return false
    end
    return withdrawn
end

# Exact row spans outside the omitted fact footprints. Coordinates use the public zero-based frame.
function uncontrolled_spans(before,prepared,covered)
    spans = NTuple{5,Int}[]
    for y in axes(before,1)
        for x in axes(before,2)
            a,b = before[y,x],prepared[y,x]
            a == b && continue
            (x-1,y-1) in covered && continue
            if !isempty(spans)
                v,left,right,old,new = last(spans)
                if v == y-1 && right == x-2 && old == a && new == b
                    spans[end] = (v,left,x-1,old,new)
                    continue
                end
            end
            push!(spans,(y-1,x-1,x-1,Int(a),Int(b)))
        end
    end
    return spans
end

function omission_trial(agenda,index,context_writer,frame,roles,groups)
    row = agenda.samples[index]
    prior = agenda.samples[context_writer.writer]
    before = context_writer.source_frame
    size(before)==size(frame) || return nothing
    if row.effects.action["id"] == 6
        isnothing(row.binding) && return nothing
        point = action_key(row.effects.action)[2:3]
        selected = point_component(groups,point)
        isnothing(selected) && return nothing
        # Identical support plus an unchanged surrounding boundary proves the click still binds.
        footprint = effect_points(selected)
        for (x,y,color) in selected
            before[y+1,x+1] == color || return nothing
            for (dx,dy) in FOUR_NEIGHBORS
                u,v = x+dx,y+dy
                if (u,v) ∉ footprint && checkbounds(Bool,before,v+1,u+1) && before[v+1,u+1] == color
                    return nothing
                end
            end
        end
    end
    candidates = NamedTuple[]
    covered = Set{Pixel}()
    for fact in roles
        isempty(fact.patch) && continue
        all(fact.patch) do (x,y,a,b)
            before[y+1,x+1]==a && frame[y+1,x+1]==b
        end || continue
        push!(candidates,(;fact.writer,fact.output_port,fact.producer,fact.relation))
        union!(covered,((x,y) for (x,y,_,_) in fact.patch))
    end
    # The proposed context must really omit its named preparation in the final public observation.
    any(f->f.writer==context_writer.writer && f.output_port==context_writer.output_port,candidates) || return nothing
    sort!(candidates;by=f->(f.writer,f.output_port))
    spans = uncontrolled_spans(before,frame,covered)
    added = sort(setdiff(row.available,prior.available))
    removed = sort(setdiff(prior.available,row.available))
    uncontrolled = (;pixel_spans=spans,available_added=added,available_removed=removed,
        observed_before=prior.effects.before_id,prepared_before=row.effects.before_id)
    isolated = length(candidates)==1 && isempty(spans) && isempty(added) && isempty(removed)
    return (;context_writer.writer,context_writer.output_port,context_writer.producer,context_writer.relation,
        consumer=index,comparison_context=prior.context,candidates,uncontrolled,isolated)
end

function comparable_visits(agenda,context,action,writer)
    seen = get(agenda.visits,(context,action),Int[])
    isempty(agenda.uses.rebound_receipts) || (seen=filter(i->i ∉ agenda.uses.rebound_receipts,seen))
    refined_history(history_scope(agenda,context)) || return seen
    context == writer.context || return Int[]
    history = relation_history_key(agenda,context,writer.preceding)
    return filter(i->relation_history_key(agenda,context,agenda.samples[i].preceding)==history,seen)
end

function omission_inputs!(edges,agenda,index,before,contract,before_groups)
    row = agenda.samples[index]
    proposed = NamedTuple[]
    confounded = NamedTuple[]
    empty_result = (;ambiguous=false,proposed,confounded)
    action = action_key(row.effects.action)
    frame = last(before.frames)
    if row.unchanged && !row.advanced && row.state == "NOT_FINISHED"
        screen = screen_signature(agenda.uses,row.context,frame)
        push!(agenda.uses.omission_screens,(row.level,action,screen))
        return empty_result
    end
    (row.advanced || row.state=="WIN" || !isnothing(contract)) || return empty_result
    row.state == "GAME_OVER" && return empty_result
    roles = sort!(collect(values(agenda.uses.roles));by=f->(f.writer,f.output_port))
    comparisons = NamedTuple[]
    conflicted = false
    inspected = Set{String}()
    for fact in roles
        isempty(fact.patch) && continue
        writer = agenda.samples[fact.writer]
        missing = omitted_context(agenda,row,frame,fact,writer)
        if !isnothing(fact.producer) && !isnothing(missing) && missing != row.context
            seen = comparable_visits(agenda,missing,action,writer)
            at = findlast(seen) do i
                other = agenda.samples[i]
                i < index && other.level == row.level && other.unchanged && !other.advanced &&
                    other.state=="NOT_FINISHED" && !isnothing(other.binding)==!isnothing(row.binding) &&
                    (isnothing(other.binding) || other.binding.appearance==row.binding.appearance)
            end
            if !isnothing(at)
                if any(i->i<index && same_relation_response(row,agenda.samples[i]),seen)
                    conflicted = true
                else
                    push!(comparisons,input_edge(agenda,fact,0,:omission_contrast;comparison=seen[at]))
                end
            end
        end

        # Source contexts are publicly reached. A partial inverse can motivate a test there even
        # when it cannot explain the complete transition. Keep joint omissions and residuals visible.
        context = writer.context
        context == row.context && continue
        action[1] in writer.available || continue
        context in inspected && continue
        pending = get(agenda.uses.omissions,context,nothing)
        !isnothing(pending) && haskey(pending,action) && continue
        seen = comparable_visits(agenda,context,action,writer)
        !isempty(seen) && !row.advanced && row.state!="WIN" && continue
        groups = before_groups
        if action[1]==6 && isnothing(groups)
            before_groups = groups = public_components(frame)
        end
        trial = omission_trial(agenda,index,fact,frame,roles,groups)
        isnothing(trial) && continue
        push!(inspected,context)
        if isempty(seen)
            obligations = get!(Dict{PublicActionKey,NamedTuple},agenda.uses.omissions,context)
            obligations[action] = trial
            index_rebound_omission!(agenda,trial,fact.source_frame,action,groups)
            push!(proposed,(;context,action=concrete_action(action),trial.candidates,trial.isolated,
                observed_before=trial.uncontrolled.observed_before,prepared_before=trial.uncontrolled.prepared_before,
                uncontrolled_pixels=sum((r[3]-r[2]+1 for r in trial.uncontrolled.pixel_spans);init=0),
                trial.uncontrolled.available_added,trial.uncontrolled.available_removed))
        elseif !trial.isolated
            prior = last(seen)
            compared = agenda.samples[prior]
            status = same_relation_response(row,compared) ? :same_response :
                compared.unchanged ? :unchanged_observation : :other_response
            push!(confounded,(;trial,comparison=prior,event=relation_ref(compared),status))
        end
    end
    # Each admitted input must have its own single-factor omission. An alias sharing
    # one comparison or a success without the factor prevents that attribution.
    independent = allunique([agenda.samples[e.comparison].context for e in comparisons])
    if independent && !conflicted
        append!(edges,sort!(comparisons;by=e->(e.writer,e.output_port)))
    end
    return (;ambiguous=conflicted || !independent || isempty(comparisons) && !isempty(confounded),proposed,confounded)
end

function compatible_omission_history(agenda,context,previous,obligation)
    refined_history(history_scope(agenda,context)) || return true
    writer = agenda.samples[obligation.writer]
    return relation_history_key(agenda,context,previous) == relation_history_key(agenda,context,writer.preceding)
end

function omission_evidence_refs(agenda,obligation)
    sources = [obligation.writer,obligation.consumer]
    append!(sources,(fact.writer for fact in obligation.candidates))
    return unique([ref for i in unique(sources) for ref in relation_refs(agenda.samples[i])])
end

"""Rank observed contrasts; fewer changed pixels do not prove causal isolation."""
function omission_priority(trial)
    uncontrolled = trial.uncontrolled
    action_changes = length(uncontrolled.available_added) + length(uncontrolled.available_removed)
    pixel_changes = sum(span[3]-span[2]+1 for span in uncontrolled.pixel_spans;init=0)
    return (!trial.isolated,action_changes,pixel_changes,length(trial.candidates))
end

omission_order(action,trial) = (omission_priority(trial),trial.consumer,trial.writer,trial.output_port,action)

# Exact source supports are lookup keys; a protected pixel is never considered an
# external change. Keep the original public frame only once per source record.
function index_rebound_omission!(agenda,trial,reference,action,groups)
    source=agenda.samples[trial.writer]
    target=agenda.samples[trial.consumer]
    source.preceding==0 && return
    Set(source.available)==Set(target.available) || return
    parts=[agenda.samples[f.writer].effects.effects[f.output_port] for f in trial.candidates]
    any(p->isempty(p.before) || isempty(p.after),parts) && return
    selected=action[1]==6 ? point_component(groups,action[2:3]) : nothing
    action[1]==6 && isnothing(selected) && return
    protected=Set{Pixel}()
    function protect(shape)
        for (x,y,_) in shape
            push!(protected,(x,y))
            for (dx,dy) in FOUR_NEIGHBORS
                u,v=x+dx,y+dy
                checkbounds(Bool,reference,v+1,u+1) && push!(protected,(u,v))
            end
        end
    end
    for part in parts
        protect(part.before)
        protect(part.after)
    end
    isnothing(selected) || protect(selected)
    anchor=argmin(length,[p.before for p in parts])
    bucket=(source.attempt,source.level,Tuple(sort(source.available)),previous_key(agenda,source.preceding))
    by_role=get!(Dict{MotionShape,Vector{NamedTuple}},agenda.uses.rebound,bucket)
    support_id=semantic_hash([(p.before,p.after) for p in parts])
    push!(get!(Vector{NamedTuple},by_role,anchor),(;trial,reference,action,selected,protected,support_id,
        inputs=[p.before for p in parts]))
end

function unindex_rebound_omission!(agenda,trial,action)
    source=agenda.samples[trial.writer]
    bucket=(source.attempt,source.level,Tuple(sort(source.available)),previous_key(agenda,source.preceding))
    by_role=get(agenda.uses.rebound,bucket,nothing)
    isnothing(by_role) && return
    anchor=argmin(length,[agenda.samples[f.writer].effects.effects[f.output_port].before for f in trial.candidates])
    records=get(by_role,anchor,nothing)
    isnothing(records) && return
    filter!(r->r.action!=action || r.trial!==trial,records)
    isempty(records) && delete!(by_role,anchor)
    isempty(by_role) && delete!(agenda.uses.rebound,bucket)
end

function rebound_omission_experiment(agenda,obs,decision,context)
    uses=agenda.uses
    (isempty(uses.rebound) || agenda.previous==0 || obs.state!="NOT_FINISHED") && return nothing
    bucket=(agenda.attempt,obs.levels_completed,Tuple(sort(obs.available_actions)),previous_key(agenda,agenda.previous))
    by_role=get(uses.rebound,bucket,nothing)
    isnothing(by_role) && return nothing
    groups=get(decision,:groups,nothing)
    isnothing(groups) && (groups=public_components(last(obs.frames)))
    matched=[record for shape in groups for record in get(by_role,shape,())]
    isempty(matched) && return nothing
    sort!(matched;by=r->omission_order(r.action,r.trial))
    seen_groups=Set(groups)
    frame=last(obs.frames)
    best=nothing
    best_order=nothing
    for record in matched
        trial=record.trial
        # An exact trial remains available through the original scheduler.
        context==trial.comparison_context && continue
        table=get(uses.omissions,trial.comparison_context,nothing)
        (isnothing(table) || get(table,record.action,nothing)!==trial) && continue
        all(in(seen_groups),record.inputs) || continue
        size(frame)==size(record.reference) || continue
        all(p->frame[p[2]+1,p[1]+1]==record.reference[p[2]+1,p[1]+1],record.protected) || continue
        if !isnothing(record.selected)
            record.selected in seen_groups || continue
            template=shape_template(record.selected)
            count(g->length(g)==length(template) && shape_template(g)==template,groups)==1 || continue
        end
        source=agenda.samples[trial.writer]
        a,b=history_scope(agenda,source.context),history_scope(agenda,context)
        scope=RelationHistoryScope(max(a.width,b.width),a.receipts||b.receipts)
        sources=frontier_prior(agenda,source.preceding,scope.width)
        latest=frontier_prior(agenda,agenda.previous,scope.width)
        all(i->agenda.samples[i].attempt==source.attempt && agenda.samples[i].level==source.level &&
            !agenda.samples[i].advanced && agenda.samples[i].state=="NOT_FINISHED",Iterators.flatten((sources,latest))) || continue
        source_history=relation_history_key(agenda,source.context,source.preceding;scope)
        live_history=relation_history_key(agenda,context,agenda.previous;scope)
        length(source_history)==scope.width && source_history==live_history || continue
        observed_failure(agenda,context,record.action,agenda.previous) && continue
        observed_failure(agenda,source.context,record.action,source.preceding) && continue
        check=(:rebound_omission,bucket,record.support_id,record.action,live_history,context)
        check in agenda.checked_effects && continue
        # A confirmed action at this same binding and history already tested it.
        any(i->relation_history_key(agenda,context,agenda.samples[i].preceding;scope)==live_history,
            get(agenda.visits,(context,record.action),Int[])) && continue
        spans=uncontrolled_spans(record.reference,frame,record.protected)
        isempty(spans) && continue
        current=relation_ref(agenda.samples[agenda.previous])
        uncontrolled=(;pixel_spans=spans,available_added=Int[],available_removed=Int[],
            observed_before=source.effects.before_id,prepared_before=current)
        indices=[sources;latest]
        reads=unique([omission_evidence_refs(agenda,trial);relation_ref.(agenda.samples[indices]);current])
        consumer=agenda.samples[trial.consumer]
        obligation=merge(trial,(;comparison_context=context,source_context=source.context,source_event=source.effects.before_id,
            writer_event=relation_ref(source),consumer_event=relation_ref(consumer),consumer_before=consumer.effects.before_id,reads,
            paired_scope=:confounded_rebinding,uncontrolled,source_uncontrolled=trial.uncontrolled,isolated=false,
            before=current,history_width=scope.width,history_receipts=scope.receipts))
        order=omission_order(record.action,obligation)
        if isnothing(best_order) || order < best_order
            best=(;action=concrete_action(record.action),intent=:test_rebound_omission,tests=NamedTuple[],reads,obligation,
                rebound_check=check)
            best_order=order
        end
    end
    return best
end

"""An omission identifies possible writers. A paired experiment additionally
needs an actual, unambiguous input on the following receipt for every port."""
function rebound_preparation_ports(trial,written,consumed,inputs)
    ports=NamedTuple[]
    for candidate in trial.candidates
        candidate.writer==trial.writer || return nothing
        port=candidate.output_port
        checkbounds(Bool,written,port) || return nothing
        bindings=[edge.input_port for edge in inputs if edge.usage==:observed_input &&
            edge.kind==:role_support && edge.writer==trial.writer && edge.writer_event==trial.writer_event &&
            edge.output_port==port && edge.producer==candidate.producer && edge.relation==candidate.relation]
        length(bindings)==1 || return nothing
        input=only(bindings)
        checkbounds(Bool,consumed,input) || return nothing
        a,b=written[port],consumed[input]
        !isempty(a.before) && !isempty(a.after) && a.after==b.before && !isempty(b.after) || return nothing
        push!(ports,(;output_port=port,input_port=input))
    end
    !isempty(ports) && allunique(p.output_port for p in ports) &&
        allunique(p.input_port for p in ports) || return nothing
    return ports
end

# A changing background can renumber the effects. Match the entire observed
# local transformation and require its actual role write or subsequent read.
function rebound_matched_ports(reference,observed,required,linked)
    result=Int[]
    for port in required
        expected=reference[port]
        matches=findall(observed) do actual
            actual.family==expected.family && actual.before==expected.before &&
                actual.after==expected.after && actual.values==expected.values
        end
        matched=length(matches)==1 && linked(port,only(matches)) ? only(matches) : 0
        push!(result,matched)
    end
    return result
end

function rebound_preparation_key(attempt,condition,written,consumed)
    bindings=String[semantic_hash((written[p.output_port].before,written[p.output_port].after,
        consumed[p.input_port].after)) for p in condition.ports]
    return (:rebound_preparation,attempt,action_key(condition.producer),
        action_key(condition.consumer),Tuple(sort!(bindings)))
end

# Keep the two complete local transformations bound to one another. New
# event ids, output numbering and background changes are not new families.
function rebound_family(attempt,prefix,c,written,consumed)
    signature(e)=(string(e.family),e.before,e.after,e.values)
    bindings=sort!([semantic_hash((signature(written[p.output_port]),signature(consumed[p.input_port])))
        for p in c.ports])
    return semantic_hash(("rebound-family-v1",attempt,prefix,action_key(c.producer),action_key(c.consumer),bindings))
end

# Exact external changes, independent of the grouping of adjacent pixels
# into runs. Every candidate has already passed the protected-role checks.
function rebound_difference(spans)
    all(s->s[2]<=s[3],spans) || error("Inverted external change span")
    cells=NTuple{4,Int}[(x,y,a,b) for (y,left,right,a,b) in spans for x in left:right]
    sort!(cells)
    !isempty(cells) && allunique((x,y) for (x,y,_,_) in cells) &&
        all(row->row[3]!=row[4],cells) || error("Ambiguous external variation")
    return cells
end

function rebound_contrast(old,current,single_used)
    isempty(current) && return nothing
    if length(current)<length(old)
        return issubset(current,Set(old)) ? :smaller_uncontrolled : nothing
    end
    # A single substitution may interrupt the descent only once per family.
    # Moving a change to another coordinate changes at least two inputs.
    (single_used || length(old)!=length(current)) && return nothing
    swaps=0
    for (a,b) in zip(old,current)
        a[1:3]==b[1:3] || return nothing
        swaps+=(a[4]!=b[4])
    end
    return swaps==1 ? :single_change : nothing
end

rebound_binding_map(c)=[(p.output_port,p.input_port) for p in c.ports]

function rebound_matches_by_binding(bindings,ports)
    length(bindings)==length(ports) && allunique(bindings) || error("Ambiguous local role comparison")
    return Set(binding for (binding,port) in zip(bindings,ports) if port>0)
end

function rebound_anchor(ledger,family)
    return only(t for t in ledger if first(t)==:rebound_observation && t[2]==family)
end

function rebound_refinement(agenda,c,written,consumed)
    ledger=agenda.checked_effects
    trial=c.rebound
    family=rebound_family(agenda.attempt,previous_key(agenda,agenda.previous),c,written,consumed)
    cells=rebound_difference(trial.uncontrolled.pixel_spans)
    difference=semantic_hash(cells)
    (:rebound_tested,family,difference) in ledger && return nothing
    query=(;version=1,family,difference)
    (:rebound_started,family) in ledger || return (;query...,question=:initial,parent=nothing)
    # The latest confirmed dispatch, including an incomplete one, supersedes
    # the old comparison. Do not skip over it to find a favourable result.
    prior=rebound_anchor(ledger,family)
    _,_,index,parent,spans=prior
    parent.outcome in (:rebound_repeated,:rebound_mismatch) &&
        parent.first==c.first && parent.second==c.second && parent.origin!=c.origin &&
        Set(parent.bindings)==Set(rebound_binding_map(c)) && index<=agenda.previous &&
        index ∉ agenda.uses.rebound_receipts || return nothing
    # Newly refined history invalidates the old comparability premise.
    any(s->refined_history(history_scope(agenda,s)),(parent.origin,parent.context)) && return nothing
    sample=agenda.samples[index]
    relation_ref(sample)==parent.event && sample.attempt==agenda.attempt &&
        relation_trial_origin(agenda,index)==last(parent.groups) || return nothing
    if parent.phase==:consumer
        earlier=sample.preceding
        earlier==index-1 && earlier ∉ agenda.uses.rebound_receipts &&
            relation_ref(agenda.samples[earlier])==parent.preparation &&
            relation_trial_origin(agenda,earlier)==first(parent.groups) || return nothing
    end
    question=rebound_contrast(rebound_difference(spans),cells,(:rebound_single,family) in ledger)
    isnothing(question) && return nothing
    return (;query...,question,parent)
end

function remember_rebound!(agenda,c,index,preparing,status,ports)
    refinement=c.refinement
    (;family,difference,question,parent)=refinement
    ledger=agenda.checked_effects
    sample=agenda.samples[index]
    phase=preparing ? :producer : :consumer
    preparation=preparing ? index : sample.preceding
    groups=[relation_trial_origin(agenda,i) for i in preparation:index]
    # Bound stored pixel spans to one checkpoint per family. The original
    # public outcomes and all tested differences retain their own identities.
    if (:rebound_started,family) in ledger
        delete!(ledger,rebound_anchor(ledger,family))
    end
    if preparing
        push!(ledger,(:rebound_started,family),(:rebound_tested,family,difference))
        question==:single_change && push!(ledger,(:rebound_single,family))
    end
    push!(ledger,(:rebound_group,family,last(groups)))
    bindings=rebound_binding_map(c)
    record=(;c.first,c.second,c.origin,before=c.rebound.before,context=sample.context,
        preparation=relation_ref(agenda.samples[preparation]),event=relation_ref(sample),
        phase,outcome=status,bindings,ports=copy(ports),groups,difference)
    push!(ledger,(:rebound_observation,family,index,record,copy(c.rebound.uncontrolled.pixel_spans)))
    comparison=status==:effect_boundary ? :unread : isnothing(parent) ? :initial :
        phase!=parent.phase ? :different_phase :
        rebound_matches_by_binding(bindings,ports)==rebound_matches_by_binding(parent.bindings,parent.ports) ?
            :same_matches : :changed_matches
    return (;family,difference,question,parent=isnothing(parent) ? nothing : parent.event,phase,comparison)
end

function rebound_response_readings(agenda,contracts,pattern;endpoint_view=nothing)
    results=Dict{String,NamedTuple}()
    isnothing(pattern) && return results
    for c in contracts
        query=get(c,:public_query,nothing)
        (!isnothing(query) && query.kind==:rebound_response) || continue
        trial=c.subject[5]
        writer,consumer=agenda.samples[trial.writer],agenda.samples[trial.consumer]
        current=last(agenda.samples)
        writer.effects.before_id==query.source_event && relation_ref(writer)==query.writer_event &&
            trial.writer<trial.consumer<length(agenda.samples) && relation_ref(consumer)==query.consumer_event &&
            consumer.effects.before_id==query.consumer_before &&
            consumer.effects.action==current.effects.action==c.action &&
            current.context==query.comparison_context && current.effects.before_id==query.before &&
            pattern.event==relation_ref(current) && pattern.before==query.before ||
            error("Rebound observation changed its original paired receipt or binding")
        original=consumer.effects.pattern
        isnothing(original) && continue
        source=receipt_window_counts(original;include_edits=true)
        response=receipt_window_counts(pattern;include_edits=true,endpoint_view)
        results[c.question]=(;source,response,query.uncontrolled,scope=:confounded_rebinding,isolated=false)
    end
    return results
end

function omitted_preparation_experiment(agenda,obs,decision,context)
    pending = get(agenda.uses.omissions,context,nothing)
    isnothing(pending) && return nothing
    for (action,obligation) in sort!(collect(pending);by=item->omission_order(first(item),last(item)))
        compatible_omission_history(agenda,context,agenda.previous,obligation) || continue
        source = agenda.samples[obligation.consumer]
        action[1] in obs.available_actions || continue
        if action[1]==6 && !checkbounds(Bool,last(obs.frames),action[3]+1,action[2]+1)
            continue
        end
        actual = concrete_action(action)
        matches_outcome_binding(source,actual,decision.groups) || continue
        observed_failure(agenda,context,action,agenda.previous) && continue
        reads = omission_evidence_refs(agenda,obligation)
        return (;action=actual,intent=:test_preparation_omission,tests=NamedTuple[],reads,obligation)
    end
    return nothing
end

function invalidate_relation_facts!(agenda,sample,before,after,after_groups,after_regions)
    lost = NamedTuple[]
    entry(fact,status,frame) = (;writer_event=relation_ref(agenda.samples[fact.writer]),
        fact.kind,fact.output_port,fact.action,fact.producer,fact.relation,status,frame,event=relation_ref(sample))
    boundary = sample.advanced || sample.state!="NOT_FINISHED"
    final_groups = nothing
    if !isempty(agenda.uses.roles)
        for (i,frame) in enumerate(after.frames)
            isempty(agenda.uses.roles) && break
            same_domain = size(frame) == size(last(before.frames))
            region_view = isnothing(after_regions) ? nothing : after_regions.frames[i]
            groups = if !boundary && same_domain && isnothing(region_view)
                Set(i==length(after.frames) && !isnothing(after_groups) ? after_groups : public_components(frame))
            end
            i==length(after.frames) && (final_groups=groups)
            for (shape,fact) in agenda.uses.roles
                if same_domain && !boundary && !isnothing(region_view)
                    x,y,_ = first(shape)
                    region_view.groups[region_view.owner[y+1,x+1]] == shape && continue
                elseif !isnothing(groups) && shape in groups
                    continue
                end
                status = boundary ? :scope_ended : !same_domain || i<length(after.frames) ? :unknown : :destroyed
                push!(lost,entry(fact,status,i))
                delete!(agenda.uses.roles,shape)
            end
        end
    end
    for (action,fact) in agenda.uses.permissions
        !boundary && action in after.available_actions && continue
        push!(lost,entry(fact,boundary ? :scope_ended : :destroyed,length(after.frames)))
        delete!(agenda.uses.permissions,action)
    end
    return lost,final_groups
end

function record_relation_use!(agenda,index,before,after,proposal,contract,feedback,before_groups,after_groups,after_regions)
    sample = agenda.samples[index]
    task_inputs = isnothing(proposal) ? NamedTuple[] : get(proposal,:fact_reads,NamedTuple[])
    eligible_before = length(agenda.uses.roles) + length(agenda.uses.permissions)
    unresolved_conditions = !isnothing(proposal) &&
        any(test->test.scope==:unverified,proposal.tests)
    edges = observed_inputs!(copy(task_inputs),agenda,sample)
    rebound = !isnothing(proposal) && proposal.intent==:test_rebound_omission
    omissions = if rebound
        push!(agenda.uses.rebound_receipts,index)
        push!(agenda.checked_effects,proposal.rebound_check)
        (;ambiguous=true,proposed=NamedTuple[],confounded=NamedTuple[])
    else
        omission_inputs!(edges,agenda,index,before,contract,before_groups)
    end
    (sample.advanced || sample.state!="NOT_FINISHED") && empty!(agenda.uses.rebound)
    ambiguous_omission = omissions.ambiguous
    unresolved_conditions |= ambiguous_omission
    isempty(edges) || (agenda.uses.inputs[index]=edges)
    lost,groups = invalidate_relation_facts!(agenda,sample,before,after,after_groups,after_regions)
    created = NamedTuple[]
    if sample.state=="NOT_FINISHED" && !sample.advanced
        isolated = length(sample.effects.effects)==1 && sample.effects.complete &&
            isempty(sample.effects.residual) && Set(before.available_actions)==Set(after.available_actions)
        function write_fact(kind,port,producer,relation,action,key,table,patch)
            fact = (;kind,writer=index,output_port=port,producer,relation,action)
            patch_delta = foldl(patch;init=zero(UInt)) do delta,row
                x,y,old,new=row
                delta ⊻ hash((x,y,old)) ⊻ hash((x,y,new))
            end
            table[key] = merge(fact,(;patch,patch_delta,isolated,source_frame=kind==:role_support ? last(before.frames) : nothing))
            push!(created,merge(fact,(writer_event=relation_ref(sample),)))
        end
        for id in observed_action_gain(sample)
            write_fact(:available_action,0,nothing,"available_action",id,id,agenda.uses.permissions,PixelChange[])
        end
        # Independently observed local bindings may motivate an experiment
        # even when a different role in the same response remains ambiguous.
        partial = isnothing(contract)
        if !isempty(sample.effects.effects)
            for (port,effect) in enumerate(sample.effects.effects)
                effect.family in (:pigment,:translation) && local_output_observed(sample.effects,effect) || continue
                if !isnothing(after_regions)
                    view = last(after_regions.frames)
                    x,y,_ = first(effect.after)
                    view.groups[view.owner[y+1,x+1]] == effect.after || continue
                elseif isnothing(groups)
                    groups = Set(isnothing(after_groups) ? public_components(last(after.frames)) : after_groups)
                end
                isnothing(groups) || effect.after in groups || continue
                a,b = last(before.frames),last(after.frames)
                patch = PixelChange[(x,y,a[y+1,x+1],b[y+1,x+1]) for (x,y) in effect.changed]
                producer = partial ? nothing : contract.key
                relation = partial ? effect_relation(effect.family,shape_template(effect.before),effect.values) :
                    contract.relations[port]
                write_fact(:role_support,port,producer,relation,nothing,
                    effect.after,agenda.uses.roles,patch)
            end
        end
    end
    pending = get(agenda.uses.omissions,sample.context,nothing)
    if !isnothing(pending) && !rebound
        action = action_key(sample.effects.action)
        trial = get(pending,action,nothing)
        if !isnothing(trial) && compatible_omission_history(agenda,sample.context,sample.preceding,trial)
            unindex_rebound_omission!(agenda,trial,action)
            delete!(pending,action)
        end
        isempty(pending) && delete!(agenda.uses.omissions,sample.context)
    end
    confirmed_task = if !isnothing(proposal)
        (;intent=proposal.intent,result=feedback.result,state=sample.state,advanced=sample.advanced,
            tests=[(;row.producer,row.status) for row in feedback.tests])
    end
    return (;established=created,invalidated=lost,inputs=edges,confirmed_task,eligible_before,
        unresolved_conditions,ambiguous_omission,proposed_omissions=omissions.proposed,
        confounded_omissions=omissions.confounded)
end

