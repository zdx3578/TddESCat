"""One confirmed attempt at a bound relation, with distinct public outcomes."""
struct GoalSample
    contact::ContactSample
    entered::Bool
    advanced::Bool
    won::Bool
    attempt::Int
end

function goal_sample(contact::ContactSample, before, after;attempt=0)
    contact.before == before.event["event_id"] && contact.event == after.event["event_id"] ||
        error("Goal sample differs from its public intervention")
    contact.level == before.observation.levels_completed &&
        contact.action == after.observation.action["id"] ||
        error("Goal sample has the wrong binding or action")
    advanced = after.observation.levels_completed > before.observation.levels_completed
    advanced == (contact.outcome == :progress) || error("Contact and public advancement disagree")
    return GoalSample(contact,contact.outcome in (:entered,:progress),advanced,
        after.observation.state == "WIN",attempt)
end

function goal_sample_record(sample::GoalSample)
    return (;event=sample.contact.event,before=sample.contact.before,
        source=sample.contact.motion_event,site=sample.contact.site.event,
        entered=sample.entered,advanced=sample.advanced,won=sample.won,attempt=sample.attempt)
end

"""Fit an advancement relation from confirmed contacts before this decision."""
function learned_advancement(control, previous_action, before_ref)
    model = fit_progress_relations([row.contact for row in control.goal_samples if row.entered])
    isnothing(model.model) && return nothing
    facts = contact_facts(control,previous_action)
    isempty(facts.remaining) && return nothing
    # Instances are bindings, and never part of the learned relation's identity.
    reads = unique([model.reads;facts.domain_reads])
    return (;relation="public_advancement",model=model.model,fit=model,facts,before=before_ref,
        reads,scope=facts.domain_version,targets=Set(first.(facts.remaining)))
end

function learned_goal_record(goal)
    return (;relation=goal.relation, model=goal.model, scope=goal.scope, before=goal.before,
        examples=goal.fit.samples, rules=goal.fit.rules, induction=goal.fit.induction, reads=goal.reads)
end

"""Score a previously frozen judgment only on an untrained, comparable entry.

An unseen outcome in the same trajectory is a later prefix. It supplies no
independent intervention or control authority. Keep the alternative predictions
even when the consensus abstained.
"""
function check_progress_holdout(forecast,training,event,observed;exclusion=nothing)
    reason = event in training ? :overlap : !isnothing(exclusion) ? exclusion :
        observed ∉ (:progress,:enter_only) ? :unobserved : nothing
    score(prediction) = !isnothing(reason) ? reason : prediction == :unknown ? :unresolved :
        prediction == observed ? :supported : :refuted
    return (;event,prediction=forecast.judgment,observed,status=score(forecast.judgment),
        alternatives=[(;prediction,status=score(prediction)) for prediction in forecast.predictions],
        comparable=isnothing(reason),independent_intervention=false)
end

function settle_progress_prediction(plan,before,after,sample;domain=CONTACT_DOMAIN)
    p = plan.progress
    first_ref,event = before.event["event_id"],after.event["event_id"]
    a,b = before.observation,after.observation
    advanced = b.levels_completed > a.levels_completed
    forecast = progress_forecast(p.rules,progress_inputs(p.facts,p.action))
    exclusion = if plan.selected_at != first_ref || after.event["before_ref"] != first_ref ||
            contact_session(a) != contact_session(b) || a.state != "NOT_FINISHED" ||
            b.full_reset === true || b.levels_completed < a.levels_completed ||
            p.action ∉ 1:5 || b.action["id"] != p.action
        :outside_window
    elseif p.judgment != forecast.judgment || p.facts.previous_action != a.action["id"] ||
            p.facts.domain_version != domain
        :changed_prediction
    elseif isnothing(sample)
        :unobserved
    elseif sample.before != first_ref || sample.event != event || sample.session != contact_session(a) ||
            sample.level != a.levels_completed || sample.action != p.action || sample.site != plan.site ||
            sample.field != plan.field || sample.point != plan.point || sample.context != plan.context ||
            sample.facts.remaining != p.facts.remaining || sample.facts.domain_version != p.facts.domain_version ||
            sample.facts.previous_action != p.facts.previous_action || sample.facts.domain_reads != p.facts.domain_reads ||
            (sample.point,sample.site) ∉ sample.facts.remaining
        :changed_binding
    elseif sample.outcome ∉ (:entered,:progress)
        :not_entered
    elseif advanced != (sample.outcome == :progress) || sample.public_state != b.state
        :conflict
    end
    observed = isnothing(exclusion) ? (advanced ? :progress : :enter_only) : :unknown
    result = check_progress_holdout(forecast,union(p.sample_events,p.reads),event,observed;exclusion)
    return (;result...,before=first_ref,model=p.model,advanced,won=b.state=="WIN",terminal=b.state,
        window=:this_receipt)
end

function observed_site_status(frame, site::VisualSite, point, role)
    box = site.field.box
    checkbounds(Bool,frame,box.y+1,box.x+1) &&
        checkbounds(Bool,frame,box.y+box.height,box.x+box.width) || return nothing
    any(((x,y,_),)->in_window(box,point[1]+x,point[2]+y),role) && return nothing
    observed = visual_value(frame,site.field)
    if isnothing(observed)
        return all(==(site.field.background),@view frame[box.y+1:box.y+box.height,box.x+1:box.x+box.width]) ?
            :disappeared : nothing
    end
    return observed == site.value ? :unchanged : :changed
end

"""A site remains an obligation until its post-contact state is visible."""
function update_contact_sites!(control, spatial, resulting)
    isempty(control.site_entries) && return NamedTuple[]
    frame = last(resulting.observation.frames)
    role = spatial.role
    here = locate_role(frame,role)
    isnothing(here) && return NamedTuple[]
    source = resulting.event["event_id"]
    changes = NamedTuple[]
    for point in sort!(collect(keys(control.site_entries)))
        entry = control.site_entries[point]
        site = get(control.targets,point,nothing)
        isnothing(site) && continue
        status = observed_site_status(frame,site,here,role)
        isnothing(status) && continue
        if status in (:disappeared,:changed)
            point in control.matched && continue
            push!(control.matched,point)
        elseif point ∉ control.matched
            delete!(control.site_entries,point)
            continue
        else
            delete!(control.matched,point)
            delete!(control.site_entries,point)
            status = :reopened
        end
        control.site_status[point] = source
        push!(changes,(;point,entered=entry,observed=source,status,site,role))
        status in (:disappeared,:changed) && (control.site_completions[entry] = last(changes))
    end
    return changes
end


"""A witnessed preparation for a public goal. Its observation is a separate query from WIN or advancement."""
struct PublicPreparation
    definition::String
    level::Int
    actions::Vector{Int}
    outcome_action::Dict{String,Int}
    condition::NamedTuple
    reads::Vector{String}
    domain
    source_level::Int
end
PublicPreparation(id,level,actions,action,condition,reads,domain) =
    PublicPreparation(id,level,actions,action,condition,reads,domain,level)

function observed_effect_control(agenda,at,action,since;history=true)
    source=agenda.samples[at]
    if action["id"] ∉ source.available
        return (;origin=source.context,anchor=relation_ref(source),baseline=nothing,reads=String[])
    end
    visits=get(agenda.visits,(source.context,action_key(action)),Int[])
    j=findlast(k->since<=k<at,visits)
    isnothing(j) && return nothing
    baseline=agenda.samples[visits[j]]
    baseline.next_context==source.context && baseline.state=="NOT_FINISHED" && !baseline.advanced || return nothing
    reads=relation_refs(baseline)
    if history && haskey(agenda.history_scopes,source.context)
        original=public_history_cell(agenda,source.context,source.preceding)
        contrast=public_history_cell(agenda,source.context,baseline.preceding)
        original.value==contrast.value || return nothing
        union!(reads,original.reads,contrast.reads)
    end
    return (;origin=source.context,anchor=relation_ref(source),baseline=relation_ref(baseline),reads)
end

"""The old part of a refined input must already match. For the rest,
freeze the required public receipt traces and check each as it arrives."""
function effect_prefix_history(agenda,start,at)
    context=agenda.samples[at].context
    scope=get(agenda.history_scopes,context,nothing)
    isnothing(scope) && return (;binding=nothing,reads=String[])
    prefix=RelationHistoryScope(max(0,scope.width-(at-start)),scope.receipts)
    source=public_history_cell(agenda,context,agenda.samples[start].preceding;scope=prefix)
    current=public_history_cell(agenda,context,agenda.previous;scope=prefix)
    source.value==current.value || return nothing
    required=[(;stage=k-start,receipt=agenda.samples[k].receipt)
        for k in max(start,at-scope.width):at-1 if scope.receipts]
    binding=(;scope.width,scope.receipts,prefix=source.value,source=source.reads,current=current.reads,required)
    return (;binding,reads=union(source.reads,current.reads))
end

function effect_trace_matches(goal,receipt)
    stage=get(goal,"stage",0)
    conditions=haskey(goal,"chain") ? [link.condition for link in goal["chain"]] : (goal["condition"],)
    return all(conditions) do c
        !hasproperty(c,:use_history) || all(r->r.stage!=stage || r.receipt==receipt,c.use_history.required)
    end
end

function effect_demonstration_current(agenda,index,context,action,expected)
    return all(get(agenda.visits,(context,action_key(action)),Int[])) do j
        row=agenda.samples[j]
        j<=index || row.next_context==expected && row.state=="NOT_FINISHED" && !row.advanced
    end
end

"""Extend an observed preparation only while each later command has an
omission comparison at *every* earlier input. Overlapping pairs share
the same real event. No skip, alternative order or causal necessity is
inferred from this chain. A later contradiction truncates it."""
function effect_preparation_chain(agenda,start,first,since)
    chain=NamedTuple[first]
    seen=Set([first.condition.origin,first.condition.prepared])
    for j in start+1:length(agenda.samples)
        use,producer=agenda.samples[j],agenda.samples[j-1]
        use.preceding==j-1 && use.state=="NOT_FINISHED" && !use.advanced &&
            use.level==producer.level && use.attempt==producer.attempt==agenda.attempt && use.context==producer.next_context &&
            use.context ∉ seen && use.context!=use.next_context && use.next_context ∉ seen &&
            use.effects.before_id==relation_ref(producer) || break
        action=use.effects.action
        effect_demonstration_current(agenda,j,use.context,action,use.next_context) || break
        controls=NamedTuple[]
        for k in start-1:j-1
            control=observed_effect_control(agenda,k,action,since)
            isnothing(control) && break
            effect_demonstration_current(agenda,j,control.origin,action,control.origin) || break
            push!(controls,control)
        end
        length(controls)==j-start+1 || break
        future=effect_prefix_history(agenda,start-1,j)
        isnothing(future) && break
        condition=(;producer=producer.effects.action,consumer=action,origin=producer.context,
            prepared=use.context,expected=use.next_context,baseline=last(controls).baseline,
            first=relation_ref(producer),second=relation_ref(use))
        isnothing(future.binding) || (condition=(;condition...,use_history=future.binding))
        reads=unique([relation_refs(producer);relation_refs(use);[ref for c in controls for ref in c.reads];future.reads])
        push!(chain,(;condition,controls,reads))
        push!(seen,use.context)
    end
    return chain
end

function effect_chain_consistent(chain)
    origins=Set{Any}()
    prior=nothing
    for (i,link) in pairs(chain)
        c=link.condition
        c.origin ∉ origins && c.prepared!=c.expected || return false
        push!(origins,c.origin)
        c.prepared ∉ origins && c.expected ∉ origins && length(link.controls)==i || return false
        for (j,control) in pairs(link.controls)
            control.origin==chain[j].condition.origin && control.anchor==chain[j].condition.first || return false
        end
        c.baseline==last(link.controls).baseline || return false
        if !isnothing(prior)
            (prior.consumer,prior.prepared,prior.expected,prior.second)==
                (c.producer,c.origin,c.prepared,c.first) || return false
        end
        prior=c
    end
    return length(chain)>1
end

function effect_chain_goal(chain,confirmed)
    stage=length(confirmed)
    0<=stage<=length(chain) && effect_chain_consistent(chain) && allunique(confirmed) ||
        error("Invalid effect preparation prefix")
    condition=chain[max(stage,1)].condition
    reads=unique(String[ref for link in chain for ref in link.reads])
    isdisjoint(confirmed,reads) || error("The effect experiment reused its own demonstration")
    append!(reads,confirmed)
    path=semantic_hash(["public-effect-preparation-v2",chain])
    definition=semantic_hash([path,stage])
    return (;definition,condition,reads,path,chain,stage,confirmed)
end

function next_effect_preparation(note,event)
    feedback=note["public_goal_feedback"]
    query=note["goal"]
    rebound=hasproperty(query["condition"],:rebound)
    feedback.query_status==(rebound ? :rebound_prepared : :effect_prepared) &&
        feedback.event==event && feedback.scope==query["definition"] ||
        error("Effect continuation lacks its own confirmed preparation")
    capability=if haskey(query,"chain")
        effect_chain_goal(query["chain"],[query["confirmed"];event])
    else
        (definition=query["definition"],condition=query["condition"],reads=query["reads"])
    end
    return rebound ? (;capability,event,prepared_context=feedback.rebound.context) : (;capability,event)
end

"""The paired arm of a confounded omission question. It tests whether the
same local uses can recur. It supplies neither an omission result nor a
prediction of the full successor, even if both observed roles recur."""
function rebound_effect_preparation(agenda,obs,omission;rebound_refinement_version=0,all_levels=true)
    isnothing(omission) && return nothing
    all_levels || obs.levels_completed==0 || return nothing
    obs.state=="NOT_FINISHED" && omission.intent==:test_rebound_omission ||
        return nothing
    trial=omission.obligation
    trial.history_width==1 && !trial.history_receipts && trial.consumer==trial.writer+1 &&
        trial.writer>agenda.start && trial.consumer<=agenda.previous || return nothing
    a,b=agenda.samples[trial.writer],agenda.samples[trial.consumer]
    producer,consumer=a.effects.action,b.effects.action
    producer!=consumer && consumer==omission.action &&
        producer["id"] in obs.available_actions && consumer["id"] in obs.available_actions || return nothing
    if producer["id"]==6 || consumer["id"]==6
        all_levels && rebound_click_matches(a,obs) && rebound_click_matches(b,obs) || return nothing
    end
    a.effects.complete && b.effects.complete && a.attempt==b.attempt==agenda.attempt &&
        a.effects.before_id==trial.source_event && relation_ref(a)==trial.writer_event==b.effects.before_id &&
        relation_ref(b)==trial.consumer_event && b.preceding==trial.writer &&
        a.next_context==b.context && trial.before==relation_ref(agenda.samples[agenda.previous]) &&
        trial.comparison_context==relation_context(obs) || return nothing
    any(i->i in agenda.uses.rebound_receipts,(trial.writer,trial.consumer)) && return nothing
    distinct_trial_groups(agenda,(trial.writer,trial.consumer)) || return nothing
    for i in trial.writer-1:agenda.previous
        row=agenda.samples[i]
        row.level==obs.levels_completed && row.attempt==agenda.attempt && !row.advanced && row.state=="NOT_FINISHED" &&
            (!all_levels || row.effects.action["id"] in 1:6) &&
            !haskey(row.effects.public_delta,"object_boundary") || return nothing
    end
    origin=trial.comparison_context
    any(c->refined_history(history_scope(agenda,c)),(origin,a.context,b.context)) && return nothing
    isempty(get(agenda.visits,(origin,action_key(producer)),())) &&
        !observed_failure(agenda,origin,action_key(producer),agenda.previous) || return nothing
    written,consumed=a.effects.effects,b.effects.effects
    ports=rebound_preparation_ports(trial,written,consumed,relation_inputs(agenda,trial.consumer))
    isnothing(ports) && return nothing
    condition=(;producer,consumer,origin,prepared=b.context,expected=b.next_context,baseline=nothing,
        first=relation_ref(a),second=relation_ref(b),rebound=trial,ports)
    if rebound_refinement_version===1
        refinement=rebound_refinement(agenda,condition,written,consumed)
        isnothing(refinement) && return nothing
        condition=merge(condition,(;refinement))
        reads=trial.reads
        if !isnothing(refinement.parent)
            p=refinement.parent
            reads=unique([reads;p.before;p.preparation;p.event])
        end
        definition=semantic_hash(["public-effect-rebound-v2",parse_json(JSON.json(condition))])
        return (;definition,condition,reads)
    end
    rebound_refinement_version===0 || error("Unknown rebound refinement protocol")
    rebound_preparation_key(agenda.attempt,condition,written,consumed) in agenda.checked_effects && return nothing
    definition=semantic_hash(["public-effect-rebound-v1",parse_json(JSON.json(condition))])
    return (;definition,condition,reads=trial.reads)
end

function settle_rebound_preparation!(agenda,note,action,previous,next,event)
    goal=note["goal"]
    c=goal["condition"]
    trial=c.rebound
    preparing=note["operation"]=="prepare_observed_effect"
    index=length(agenda.samples)
    row=agenda.samples[index]
    a,b=agenda.samples[trial.writer],agenda.samples[trial.consumer]
    relation_ref(row)==event && row.context==relation_context(previous) &&
        row.next_context==relation_context(next) && action==row.effects.action==(preparing ? c.producer : c.consumer) &&
        relation_ref(a)==c.first && relation_ref(b)==c.second && row.attempt==a.attempt==b.attempt &&
        row.effects.before_id==(preparing ? trial.before : note["prepared_by"]) ||
        error("Rebound preparation changed its receipt, command or input")
    written,consumed=a.effects.effects,b.effects.effects
    groups=[trial.writer,trial.consumer,index]
    if preparing
        row.context==c.origin && isnothing(note["prepared_by"]) || error("Rebound preparation changed its source")
        hasproperty(c,:refinement) || push!(agenda.checked_effects,rebound_preparation_key(agenda.attempt,c,written,consumed))
    else
        prior=agenda.samples[row.preceding]
        row.preceding==index-1 && relation_ref(prior)==row.effects.before_id &&
            prior.effects.before_id==trial.before && prior.effects.action==c.producer &&
            prior.next_context==row.context || error("Rebound use lost its actual predecessor")
        push!(groups,row.preceding)
    end
    ports=Int[]
    readable=next.state=="NOT_FINISHED" && receipt_query_boundary(previous,next).reason==:continuous &&
        row.effects.complete && distinct_trial_groups(agenda,groups) &&
        !refined_history(history_scope(agenda,row.context))
    if hasproperty(c,:refinement)
        readable &= (:rebound_group,c.refinement.family,relation_trial_origin(agenda,index)) ∉ agenda.checked_effects
        parent=c.refinement.parent
        if !isnothing(parent)
            readable &= !any(s->refined_history(history_scope(agenda,s)),(parent.origin,parent.context))
        end
    end
    if preparing && readable
        readable=!refined_history(history_scope(agenda,row.next_context)) &&
            !observed_failure(agenda,row.next_context,action_key(c.consumer),index)
    end
    status=if !readable
        :effect_boundary
    elseif preparing
        function established(_,port)
            fact=get(agenda.uses.roles,row.effects.effects[port].after,nothing)
            return !isnothing(fact) && fact.writer==index && fact.output_port==port
        end
        ports=rebound_matched_ports(written,row.effects.effects,[p.output_port for p in c.ports],established)
        all(>(0),ports) && Set(next.available_actions)==Set(b.available) && rebound_click_matches(b,next) ?
            :rebound_prepared : :rebound_mismatch
    else
        preceding=agenda.samples[row.preceding].effects.effects
        outputs=rebound_matched_ports(written,preceding,[p.output_port for p in c.ports],(_,_) -> true)
        writers=Dict(p.input_port=>output for (p,output) in zip(c.ports,outputs))
        function used(source,port)
            return any(relation_inputs(agenda,index)) do edge
                edge.usage==:observed_input && edge.kind==:role_support && edge.writer==row.preceding &&
                    edge.writer_event==row.effects.before_id && edge.output_port==writers[source] && edge.input_port==port
            end
        end
        ports=rebound_matched_ports(consumed,row.effects.effects,[p.input_port for p in c.ports],used)
        all(>(0),ports) ? :rebound_repeated : :rebound_mismatch
    end
    rebound=(;before=row.effects.before_id,context=row.next_context,ports,isolated=false)
    if hasproperty(c,:refinement)
        rebound=merge(rebound,(refinement=remember_rebound!(agenda,c,index,preparing,status,ports),))
    end
    note["public_goal_feedback"]=(;scope=goal["definition"],event,action,query_status=status,
        observed_advance=next.state=="WIN" || next.levels_completed>previous.levels_completed,
        terminal=next.state,window=:this_receipt,rebound)
end

"""Find an experimental precondition of a previously observed *use*.

The same full command was unavailable or left the final public context
unchanged before preparation. An adjacent pair subsequently enabled an
observable change. Replaying that order is a test, not causal attribution.
"""
function effect_preparations!(candidates,agenda,obs;all_levels=true)
    all_levels || obs.levels_completed==0 || return
    obs.state=="NOT_FINISHED" || return
    current=relation_context(obs)
    seen=Set{Tuple}()
    since=agenda.start
    for i in length(agenda.samples):-1:since
        row=agenda.samples[i]
        if row.level==obs.levels_completed && row.attempt==agenda.attempt && !row.advanced &&
                row.state=="NOT_FINISHED" && (!all_levels || row.effects.action["id"] in 1:6) &&
                !haskey(row.effects.public_delta,"object_boundary")
            continue
        end
        since=i+1
        break
    end
    for i in since+1:length(agenda.samples)
        use=agenda.samples[i]
        use.preceding==i-1 && use.state=="NOT_FINISHED" && !use.advanced &&
            use.level==obs.levels_completed && use.context!=use.next_context || continue
        producer=agenda.samples[i-1]
        producer.context==current && producer.next_context==use.context!=current &&
            producer.attempt==use.attempt==agenda.attempt && producer.state=="NOT_FINISHED" &&
            !producer.advanced && relation_ref(producer)==use.effects.before_id || continue
        a,b=producer.effects.action,use.effects.action
        # No repeated proposal from a spent demonstration, even if a later
        # attempt at the producer failed or the follower was not selected.
        control=observed_effect_control(agenda,i-1,b,since;history=false)
        isnothing(control) && continue
        # A successful repeat is evidence about this pair. It must not turn
        # into a permanently renewable continuation on a two-state cycle.
        pattern=(action_key(a),action_key(b),use.context,use.next_context)
        pattern in seen && continue
        push!(seen,pattern)
        last(get(agenda.visits,(current,action_key(a)),[0]))==i-1 || continue
        effect_demonstration_current(agenda,i,use.context,b,use.next_context) &&
            effect_demonstration_current(agenda,i,current,b,current) || continue
        control=observed_effect_control(agenda,i-1,b,since)
        origin=effect_prefix_history(agenda,i-1,i-1)
        future=effect_prefix_history(agenda,i-1,i)
        any(isnothing,(control,origin,future)) && continue
        condition=(;producer=a,consumer=b,origin=current,prepared=use.context,
            expected=use.next_context,baseline=control.baseline,first=relation_ref(producer),second=relation_ref(use))
        isnothing(origin.binding) || (condition=(;condition...,origin_history=origin.binding))
        isnothing(future.binding) || (condition=(;condition...,use_history=future.binding))
        definition=semantic_hash(["public-effect-preparation-v1",condition])
        reads=unique([relation_refs(producer);relation_refs(use);control.reads;origin.reads;future.reads])
        chain=effect_preparation_chain(agenda,i,(;condition,controls=[control],reads),since)
        candidate=(;definition,condition,reads)
        push!(candidates,length(chain)==1 ? candidate : (;candidate...,chain))
    end
end

function append_live_projection_reads!(refs,live)
    # A newly refuted competitor can leave the accepted outcomes unchanged.
    for row in live.outcomes
        append!(refs,row.support_reads)
        append!(refs,row.review_reads)
        witness=row.receipt_successor
        isnothing(witness) && continue
        for group in get(witness,:partition,(witness,)), source in group.sources
            push!(refs,source.before,source.event)
        end
    end
    append!(refs,(row.event for row in live.census.refuted))
    return refs
end

function effect_preparation_reads(capability)
    reads=capability.goal.reads
    if hasproperty(capability,:route)
        route=capability.route
        refs=projected_support_reads!([reads;route.confirmed],route.steps)
        hasproperty(capability,:live) && append_live_projection_reads!(refs,capability.live)
        return unique!(refs)
    end
    return isnothing(capability.previous) ? reads : unique([reads;capability.previous])
end

function bind_effect_command!(decision,action)
    idx=findfirst(it->it.action==action,decision.ranked)
    isnothing(idx) || return decision.ranked[idx]
    item=decision.evaluate_action(action)
    item.action==action || error("Experimental preparation changed the public command")
    push!(decision.ranked,item)
    sort!(decision.ranked;by=it->it.rank,alg=Base.Sort.MergeSort)
    return item
end

function effect_preparation_offers(candidates,pending,decision,obs,before_ref,remaining;routes=nothing)
    offers=NamedTuple[]
    function offer(goal,previous)
        preparing=isnothing(previous)
        action=preparing ? goal.condition.producer : goal.condition.consumer
        action["id"] in obs.available_actions || return
        item=bind_effect_command!(decision,action)
        operation=preparing ? "prepare_observed_effect" : "test_prepared_effect"
        capability=(;goal,previous)
        reads=effect_preparation_reads(capability)
        query=Dict{String,Any}(string(k)=>v for (k,v) in pairs(goal))
        query["relation"]="experimental_effect"
        note=Dict{String,Any}("operation"=>operation,"status"=>"experimental","goal"=>query,
            "event_reads"=>reads,"prepared_by"=>previous)
        push!(offers,(;item=merge(item,(;reason=operation)),note,cursor=nothing,capability))
    end
    if hasproperty(pending,:effect_route)
        isnothing(routes) && error("Effect route outlived its session contract")
        pending.event==before_ref || error("Effect route lost its original predecessor")
    elseif hasproperty(pending,:capability)
        pending.event==before_ref || error("Effect preparation lost its original predecessor")
        expected=hasproperty(pending.capability.condition,:rebound) ?
            pending.prepared_context : pending.capability.condition.prepared
        relation_context(obs)==expected && offer(pending.capability,before_ref)
    end
    if remaining>1
        for candidate in candidates
            if hasproperty(candidate,:chain)
                if remaining>2
                    offer(effect_chain_goal(first(candidate.chain,min(length(candidate.chain),remaining-1)),String[]),nothing)
                else
                    offer((;candidate.definition,candidate.condition,candidate.reads),nothing)
                end
            else
                offer(candidate,nothing)
            end
        end
    end
    if hasproperty(pending,:effect_route)
        next=resume_effect_route(routes,pending,decision,obs,remaining)
        isnothing(next) || pushfirst!(offers,next)
    end
    if !isnothing(routes) && remaining>2
        # Finish binding any public coordinates before freezing the root menu.
        for i in eachindex(offers)
            g=offers[i]
            goal=g.capability.goal
            isnothing(g.capability.previous) && !hasproperty(goal,:chain) &&
                !hasproperty(goal.condition,:rebound) &&
                !hasproperty(goal.condition,:use_history) && !isempty(get(g.item,:effect_sources,())) || continue
            planned=plan_effect_route(routes,goal,decision,obs,before_ref,remaining)
            isnothing(planned) || (offers[i]=planned)
        end
    end
    return offers
end

function public_preparation_definition(level,source_level,actions,action,condition,reads)
    # Hash the condition as the public reader sees it. The live predicate
    # retains its Symbol tags, including the phase of joint outputs.
    public_condition = parse_json(JSON.json(condition))
    return semantic_hash([level,source_level,sort(actions),action,public_condition,sort(reads)])
end

function public_preparations(agenda,obs,learned,domain;access=nothing,capabilities=nothing,all_levels=true)
    goals = PublicPreparation[]
    isnothing(capabilities) || effect_preparations!(capabilities,agenda,obs;all_levels)
    function remember(action,condition,refs;model=nothing,source_level=obs.levels_completed)
        reads = unique(collect(String,refs))
        scope = public_preparation_definition(obs.levels_completed,source_level,obs.available_actions,action,condition,reads)
        push!(goals,PublicPreparation(scope,obs.levels_completed,sort(obs.available_actions),action,condition,reads,model,source_level))
    end
    if !isnothing(learned) && !isnothing(domain)
        for action in sort(domain.actions)
            condition = (;kind=:admissible_contact,model=learned.model,targets=sort!(collect(learned.targets)))
            remember(Dict("id"=>action),condition,learned.reads;model=domain)
        end
    end
    for outcome in agenda.outcomes
        outcome.result in (:advancement,:win) || continue
        row = agenda.samples[outcome.index]
        row.available == obs.available_actions || Set(row.available) == Set(obs.available_actions) || continue
        action = row.effects.action
        key = action_key(action)
        key[1] in obs.available_actions || continue
        source = relation_ref(row)
        # Exact context is an observable experimental preparation, not a
        # sufficiency claim about every scene sharing a learned output.
        if row.level == obs.levels_completed
            remember(action,(kind=:observed_context,context=row.context),[row.effects.before_id,source])
        end
        if hasproperty(outcome,:slot_progress) && row.context!=relation_context(obs)
            proof=outcome.slot_progress
            chosen=progress_slot_choice(proof,obs)
            if !isnothing(chosen)
                f=proof.fields[chosen]
                condition=(;kind=:solid_rectangle,f.box,f.color,slot_progress=(;proof.id,column=chosen))
                remember(action,condition,proof.refs;source_level=row.level)
            end
        end
        for witness in agenda.outcome_relations
            witness.outcome == outcome.index || continue
            for (at,producer) in witness.steps
                sample = agenda.samples[at]
                sample.next_context == row.context || continue
                refs = unique([relation_ref(sample);source;relation_ref.(agenda.samples[witness.comparisons])])
                if !isnothing(access)
                    recorded=get(access.output_events,relation_ref(sample),())
                    for model in unique([r.model for r in recorded if r.status==:supported])
                        rows=[(;r.interface,r.operand,r.value) for r in recorded if r.model==model && r.status==:supported]
                        remember(action,(kind=:joint_effect_values,rows,phase=:final,producer=model),refs;source_level=row.level)
                    end
                end
                # Preserve jointly observed output rows on the original producer and phase.
                # A new definition can produce these rows independently of its operator family.
                outputs=[e for e in sample.effects.effects if local_output_observed(sample.effects,e)]
                cells=sort!(unique([cell for e in outputs for cell in e.after]))
                if !isempty(cells)
                    remember(action,(kind=:joint_public_rows,columns=("x","y","color"),rows=cells,
                        phase=:final,producer),refs;source_level=row.level)
                end
                for effect in sample.effects.effects
                    local_output_observed(sample.effects,effect) || continue
                    !isempty(effect.after) && effect.family in (:translation,:pigment,:selection) || continue
                    remember(action,(kind=:role_output,role=effect.after,producer),refs;source_level=row.level)
                end
            end
        end
        # A checked final endpoint has its own scope even when a whole-frame
        # projection is unavailable. Rebind the public click-relative origin.
        row.preceding > 0 || continue
        prior = agenda.samples[row.preceding]
        prior.attempt == row.attempt && prior.next_context == row.context || continue
        origin = prior.effects.action["id"] == 6 ? (prior.effects.action["x"],prior.effects.action["y"]) : (0,0)
        for ((trigger,phase,color,edge,fixed),readings) in agenda.transitions.readings
            phase == 0 || continue
            reading = get(readings,relation_ref(prior),nothing)
            isnothing(reading) && continue
            box = offset_box(reading.output,origin)
            remember(action,(kind=:solid_rectangle,box,color=Int(color)),[reading.refs;source];source_level=row.level)
        end
    end
    return unique(g->g.definition,goals)
end

goal_target(goal::PublicPreparation) = goal.condition
goal_binding(goal::PublicPreparation) = (;goal.definition,goal.level,goal.actions,goal.condition,goal.outcome_action)
goal_query_record(goal::PublicPreparation) = Dict("relation"=>"public_advancement","definition"=>goal.definition,
    "preparation"=>goal.condition,"goal_action"=>goal.outcome_action,"reads"=>goal.reads,
    "outcome_query"=>"level_increased_or_win","source_level"=>goal.source_level,"level"=>goal.level)

# Every required value must belong to the same original interpretation.
function joint_output_membership(target,rows)
    isempty(target) && return unknown_truth
    missing=false
    for wanted in target
        found=[r.value for r in rows if r.interface==wanted.interface && r.operand==wanted.operand]
        if isempty(found) || !allequal(found)
            missing=true
        elseif first(found)!=wanted.value
            return disproven
        end
    end
    return missing ? unknown_truth : proven
end

function confirmed_output_membership(target,rows)
    answers=[joint_output_membership(target,[r for r in rows if r.model==model]) for model in unique([r.model for r in rows])]
    return proven in answers ? proven : !isempty(answers) && all(==(disproven),answers) ? disproven : unknown_truth
end

"""Read the whole target from one event of a single bound rule.

An absent, ambiguous, or outdated port leaves the entire witness open.
The query order is the target order, independent of the receipt index.
"""
function joint_goal_source_queries(target,rows,binding,before,action)
    queries=String[]
    for wanted in target
        matching=[r for r in rows if r.model==binding.rule && r.interface==wanted.interface &&
            r.operand==wanted.operand]
        length(matching)==1 || return String[]
        r=only(matching)
        source=get(r,:goal_source,nothing)
        !isnothing(source) && r.status==:supported && r.value==wanted.value &&
            source.definition_version==binding.mechanism && source.before_ref==before && source.action==action &&
            r.port in eachindex(binding.bindings) && binding.bindings[r.port]==r.operand &&
            haskey(binding.expected,source.channel) && binding.expected[source.channel]==r.value &&
            r.query isa AbstractString && !isempty(r.query) && r.query ∉ queries || return String[]
        push!(queries,r.query)
    end
    return queries
end

function public_row_membership(frame,rows;pixels=nothing)
    isempty(rows) && return unknown_truth
    unread=false
    for (x,y,color) in rows
        if !checkbounds(Bool,frame,y+1,x+1) || !isnothing(pixels) && (x,y) ∉ pixels
            unread=true
        elseif frame[y+1,x+1]!=color
            return disproven
        end
    end
    return unread ? unknown_truth : proven
end

function observed_goal_relations(goal::PublicPreparation,frame,history=Int[];available_actions=goal.actions,state_history=nothing)
    c = goal.condition
    fact = if c.kind == :observed_context
        isnothing(available_actions) && return (preparation=unknown_truth,)
        current = relation_context((levels_completed=goal.level,frames=[frame],available_actions))
        current == c.context ? proven : disproven
    elseif c.kind == :joint_effect_values
        unknown_truth
    elseif c.kind == :joint_public_rows
        public_row_membership(frame,c.rows)
    elseif c.kind == :interface_query
        known=qualified_history_read(state_history)
        prior=guard_input(history,goal.outcome_action["id"])
        program_condition_value(c,program_interface_snapshot(frame;previous_action=isempty(prior) ? nothing : last(prior),state_history=known))
    elseif c.kind == :template_membership
        template_holds(c,program_shape_facts(frame)) ? proven : disproven
    elseif c.kind == :role_output
        c.role in public_components(frame) ? proven : disproven
    elseif c.kind == :solid_rectangle
        box_in_frame(c.box,frame) ? (get(EndpointView(frame,public_components(frame)).rectangles,c.box,nothing) ==
            c.color ? proven : disproven) : unknown_truth
    else
        (isempty(history) || isnothing(available_actions)) && return (preparation=unknown_truth,)
        for target in c.targets
            reachable = feasible_contact(goal.domain,frame,last(history),goal.definition;
                target=(point=target,action=goal.outcome_action["id"]),available_actions)
            !isnothing(reachable) && reachable.rank == 0 && return (preparation=proven,)
        end
        unknown_truth
    end
    return (preparation=fact,)
end

projected_goal_relations(goal::PublicPreparation,after) = observed_goal_relations(goal,after.frame,after.history;
    available_actions=after.available_actions,state_history=get(after,:state_history,nothing))

# A component claim reads its support and adjacent pixels in the *same*
# successor. Unknown cells in the cached rendering cannot prove an absence.
function preparation_observation(goal::PublicPreparation,item,projection,history;observation=nothing,history_agenda=nothing)
    isnothing(projection) && return unknown_truth
    frame=projection.frame
    full=projection_allowed(projection)
    c=goal.condition
    facts=if full
        prior=something(observation,(levels_completed=goal.level,))
        successor=projected_program_state(projection,prior,[history;item.action["id"]];
            action=item.action,state_history=get(item,:state_history,nothing),history_agenda)
        only(projected_goal_relations(goal,successor))
    elseif c.kind==:joint_public_rows && projection.status in ("witnessed_base","conditioned_projection")
        public_row_membership(frame,c.rows;pixels=projection.coverage.known_pixels)
    elseif c.kind==:role_output || c.kind==:solid_rectangle ||
            c.kind==:template_membership && c.present
        groups=public_components(frame)
        candidates=if c.kind==:role_output
            filter(==(c.role),groups)
        elseif c.kind==:solid_rectangle
            x,y,u,v=c.box
            filter(g->length(g)==(u-x+1)*(v-y+1) &&
                all(t->x<=t[1]<=u && y<=t[2]<=v && t[3]==c.color,g),groups)
        else
            filter(g->semantic_hash(shape_template(g))==c.template,groups)
        end
        witnessed=any(candidates) do g
            required=Set((x+dx,y+dy) for (x,y,_) in g for (dx,dy) in ((0,0),(1,0),(0,1),(-1,0),(0,-1))
                if checkbounds(Bool,frame,y+dy+1,x+dx+1))
            projection_allowed(projection;pixels=required)
        end
        witnessed ? proven : unknown_truth
    else
        unknown_truth
    end
    return facts
end

function joint_effect_contract(choice,action,gate,reads)
    rule=choice.model.rule
    rows=NamedTuple[]
    for (port,(effect,fragment)) in enumerate(zip(rule.effects,choice.fragments))
        head=typed_output_interface(effect)
        (isnothing(head) || isnothing(fragment) || isnothing(fragment.expected)) && continue
        push!(rows,(;interface=head,operand=program_input(fragment),value=fragment.expected,port))
    end
    return (;rule=rule.id,version=active_id(choice.model),action,gate,rows,
        conditions=predicate_record.(choice.model.condition.atoms),parameters=producer_relations(rule,choice.fragments),
        outputs=plan_channels(choice.fragments),definitions=copy(rule.references),reads=unique([rule.training_event;reads]))
end

include("GoalProbability.jl")

function preparation_preimage(goal,item,projections,history;observation=nothing,history_agenda=nothing,
                             contracts=(),open=String[],weights=nothing,threshold=nothing,review=nothing)
    typed=goal.condition.kind==:joint_effect_values
    readings=typed ? [joint_output_membership(goal.condition.rows,c.rows) for c in contracts] :
        [preparation_observation(goal,item,p,history;observation,history_agenda) for p in projections]
    reads=unique(vcat(String[],[r for c in contracts for r in c.reads],
        [r for p in projections if !isnothing(p) for r in [p.training;p.reads;p.coverage.reads]]))
    if !isnothing(review)
        union!(reads,projection_review_reads(review))
        for row in review.outcomes
            union!(reads,row.reads)
        end
    end
    scope=SuccessorScope(Set(eachindex(readings)),proven,isempty(open),Set{String}(reads);weights)
    answer=effect_preimage(scope,findall(==(proven),readings);unread=findall(==(unknown_truth),readings),threshold)
    return (;answer,open,contracts,readings,reads,weights=isnothing(answer.mass) ? nothing : [weights[i] for i in eachindex(readings)],
        projections=typed ? [c.version for c in contracts] : [isnothing(p) ? nothing : p.version for p in projections])
end

# A local effect can stay qualified after its predicted frame or menu failed.
# Only whole, fully readable successors can be excluded. Keep a partial
# projection in the census, even when it has the same mechanism as a failure.
function preparation_successors(memory,item,history,observation,sources,review)
    frame=last(observation.frames)
    projections=[projected_contract(memory,s,frame,history;action=item.action,public_input=observation) for s in sources]
    isnothing(review) && (review=get(item,:review_successors,true) && !isempty(memory.abstraction_trials) &&
        action_key(item.action) in projection_refutation_actions(memory,observation))
    review || return (;sources,projections,review=nothing)
    command=action_key(item.action)
    state=ProjectedState(frame,sort(observation.available_actions),collect(history))
    state_history=get(item,:state_history,nothing)
    outcomes=map(eachindex(sources)) do i
        source,p=sources[i],projections[i]
        rule=source.model.rule.id
        mechanism=active_id(source.model)
        projection=isnothing(p) ? nothing : p.version
        successor=event=nothing
        reads=String[]
        if projection_allowed(p;require_actions=true)
            successor=observable_successor(p.frame,p.coverage.next_actions)
            reads=sort!(unique(p.coverage.reads))
            event=disproved_projection(memory,observation,state,command,rule,mechanism,p.frame;
                next_actions=successor.actions,state_history,verified=true)
        end
        return (;rule,mechanism,projection,successor,event,reads)
    end
    kept=findall(r->isnothing(r.event),outcomes)
    history_version=planning_history_version(qualified_history_read(state_history))
    return (sources=[sources[i] for i in kept],projections=projections[kept],review=(;state.history,history_version,outcomes))
end

function projected_preparation(goal::PublicPreparation,item,history;observation=nothing,history_agenda=nothing,
                               memory=nothing,prepared=nothing)
    c=goal.condition
    sources=get(item,:effect_sources,())
    contracts=NamedTuple[]
    open=String[]
    review=nothing
    projections=if !isnothing(memory) && !isempty(sources) && !isnothing(observation)
        # Forecast coverage concerns the independently qualified local ports,
        # including those whose whole successor is no longer usable.
        qualified=Set(s.model.rule.id for s in sources)
        if c.kind!=:joint_effect_values
            isnothing(prepared) && (prepared=preparation_successors(memory,item,history,observation,sources,nothing))
            sources,review=prepared.sources,prepared.review
            isempty(sources) && return nothing
            chosen=get(item,:chosen,nothing)
            if !isnothing(review) && !isnothing(chosen)
                any(s->s.model.rule.id==chosen.model.rule.id && active_id(s.model)==active_id(chosen.model),sources) ||
                    return nothing
            end
        end
        for s in sources
            refs=unique([r for proof in values(s.proofs) for r in proof.reads])
            push!(contracts,joint_effect_contract(s,item.action,proven,refs))
        end
        for f in get(item,:forecasts,())
            # The open-model census depends on answer states, not proof identities.
            covered=f.choice.model.id in qualified
            any(q->q.guard!="disproven" && (!covered || isnothing(q.holds)),comparison_bodies(f.claims)) &&
                push!(open,f.choice.model.id)
        end
        c.kind==:joint_effect_values ? fill(nothing,length(sources)) : prepared.projections
    else
        p=get(item,:projection_contract,nothing)
        isnothing(p) && return nothing
        append!(open,get(p.coverage,:open_models,()))
        [p]
    end
    quantifier=get(c,:quantifier,:guaranteed)
    distribution=isnothing(prepared) ? nothing : get(prepared,:distribution,nothing)
    weights=nothing
    if !isnothing(distribution)
        !isnothing(observation) && !isnothing(memory) && c.kind!=:joint_effect_values &&
            distribution.action==item.action && distribution.game==observation.game_id &&
            distribution.context==relation_context(observation) &&
            length(distribution.history)<=length(history) &&
            Tuple(last(history,length(distribution.history)))==Tuple(distribution.history) &&
            length(projections)==length(distribution.partition) &&
            all(projection_allowed(p;require_actions=true) &&
                successor_key(observable_successor(p.frame,p.coverage.next_actions))==successor_key(g)
                for (p,g) in zip(projections,distribution.partition)) || return nothing
        weights=verified_goal_weights(distribution,prepared.weights)
    end
    preimage=preparation_preimage(goal,item,projections,history;observation,history_agenda,contracts,open=unique(open),
        weights,threshold=get(c,:threshold,nothing),review)
    isnothing(distribution) || (preimage=merge(preimage,(;distribution)))
    isnothing(review) || (preimage=merge(preimage,(;successor_review=review,)))
    quantifier in (:possible,:guaranteed,:probability) || throw(ArgumentError("Unknown preparation quantifier"))
    admissible=quantifier==:probability ? supported_goal_risk(preimage.answer,distribution) :
        getproperty(preimage.answer,quantifier)==proven
    (admissible || !isnothing(memory) && preimage.answer.possible==proven) || return nothing
    return (;projection=isempty(preimage.answer.hits) ? nothing : preimage.projections[minimum(preimage.answer.hits)],
        query=c,quantifier,control=admissible && quantifier!=:possible,preimage,
        full_frame=all(projection_allowed,projections),next_action_known=isempty(open) &&
            all(p->!isnothing(p) && p.coverage.action_complete,projections),reads=preimage.reads)
end

function preparation_template(condition)
    condition.kind==:template_membership && condition.present && return condition.template
    condition.kind==:interface_query && condition.present && condition.query["kind"]=="template_membership" &&
        return condition.query["template"]
    return nothing
end

function support_preparation_shapes(condition,frame,assigned)
    if condition.kind==:solid_rectangle
        box_in_frame(condition.box,frame) || return MotionShape[]
        x,y,u,v=condition.box
        return [ColorCell[(i,j,UInt8(condition.color)) for i in x:u for j in y:v]]
    elseif condition.kind==:role_output
        return [condition.role]
    end
    template=preparation_template(condition)
    isnothing(template) && return MotionShape[]
    partial=fill(0xff,size(frame))
    for ((x,y),value) in assigned
        partial[y+1,x+1]=UInt8(value)
    end
    return filter(g->first(g)[3]!=0xff && semantic_hash(shape_template(g))==template,public_components(partial))
end

function support_preparation_scope(shape,frame)
    isempty(shape) && return nothing
    color=Int(first(shape)[3])
    extent=Set((x,y) for (x,y,ink) in shape if ink==color && checkbounds(Bool,frame,y+1,x+1))
    length(extent)==length(shape) || return nothing
    neighbors=Set(point.+d for point in extent for d in FOUR_NEIGHBORS)
    filter!(p->checkbounds(Bool,frame,p[2]+1,p[1]+1),neighbors)
    required=Dict(p=>(p in extent) for p in union(extent,neighbors))
    return (;color,required)
end

function conflicts_with_support_preparation(expected,scope)
    c=expected.kind
    hasproperty(expected,:frame_index) && return false
    c==:joint_support && return any(p->conflicts_with_support_preparation(p,scope),expected.claims)
    if c==:support_transform
        return any(expected.cells) do (x,y,sign,value)
            required=get(scope.required,(x,y),nothing)
            isnothing(required) && return false
            return sign==1 ? (value==scope.color)!=required : required && value==scope.color
        end
    elseif c==:edge_displacement
        return any(inside_box(expected.box,x,y) && (expected.color==scope.color)!=required for ((x,y),required) in scope.required)
    end
    return false
end

function support_preparation_offer(goal,item,frame,trials)
    candidates=NamedTuple[]
    for trial in trials
        claim=trial.expected
        hasproperty(trial,:support_relation) && !hasproperty(claim,:frame_index) || continue
        assigned=Dict((x,y)=>value for (x,y,sign,value) in claim.cells if sign==1)
        for shape in support_preparation_shapes(goal.condition,frame,assigned)
            scope=support_preparation_scope(shape,frame)
            isnothing(scope) && continue
            all(haskey(assigned,p) && (assigned[p]==scope.color)==required for (p,required) in scope.required) || continue
            reads=sort!(collect(scope.required);by=first)
            ports=[("pixel",x,y,1,claim.query_color) for ((x,y),_) in reads]
            ready=trial.supported_here && hasproperty(trial,:support_validation) &&
                all(t->!conflicts_with_support_preparation(t.expected,scope),trials)
            push!(candidates,(;trial,ports,shape,reads,ready))
        end
    end
    isempty(candidates) && return nothing
    answer=first(sort!(candidates;by=r->(!r.ready,length(r.ports),r.trial.key)))
    (;trial,ports,shape,reads,ready)=answer
    ticket=(;trial.key,trial.version,trial.signature,trial.expected,required_ports=ports)
    note=Dict("operation"=>"regress_public_endpoint","status"=>ready ? "ready" : "experimental",
        "goal"=>goal_query_record(goal),"event_reads"=>unique([goal.reads;trial.reads]),"endpoint_queries"=>[ticket],
        "support_preparation"=>(;shape,requirements=[(;point,member) for (point,member) in reads]))
    return (;item=merge(item,(reason="regress_public_endpoint",)),note,cursor=nothing)
end

endpoint_preparation_note(note) = !isnothing(note) && haskey(note,"endpoint_queries") &&
    get(note,"operation",nothing) in ("regress_public_endpoint","repair_program_interface")

function endpoint_preparation_offers(goal,agenda,obs,decision,history)
    rectangle=goal.condition.kind==:solid_rectangle
    arbitrary=goal.condition.kind==:role_output || !isnothing(preparation_template(goal.condition))
    has_support=!isempty(agenda.transitions.support_relations.proofs)
    rectangle || arbitrary && has_support || return NamedTuple[]
    view = EndpointView(last(obs.frames),decision.groups)
    offers = NamedTuple[]
    context = relation_context(obs)
    prior=endpoint_history(agenda,context)
    condition_views=Dict{Pixel,NamedTuple}()
    for item in decision.ranked
        trials = transition_trials(agenda.transitions,obs,item.action,view,context;history=prior,condition_views)
        support=has_support ? support_preparation_offer(goal,item,view.frame,trials) : nothing
        isnothing(support) || push!(offers,support)
        rectangle || continue
        box,color = goal.condition.box,goal.condition.color
        sources=Set(t.expected.source for t in trials if t.expected.kind==:edge_displacement &&
            !hasproperty(t.expected,:frame_index) && t.expected.color==color &&
            t.expected.box==box && t.expected.source!=box)
        worlds=Dict{Tuple,Vector{NamedTuple}}()
        for t in trials
            claim=t.expected
            hasproperty(claim,:frame_index) && continue
            if claim.kind==:edge_displacement
                claim.color==color && claim.source in sources || continue
            elseif claim.kind==:slot_transfer
                any(p->p.box==box,claim.ports) || continue
            else
                continue
            end
            rule=transition_candidate(agenda.transitions,t).rule
            for port in endpoint_ports(rule,claim)
                operand=port.operand
                edge=first(operand)=="edge"
                edge || operand[3]==box || continue
                slot=endpoint_slot(t,port)
                if !isnothing(slot) && !isnothing(slot.evidence) && slot.evidence.status==:withdrawn
                    continue
                end
                role=edge ? (:edge,claim.source,claim.color) : (:slot,box)
                establishes=edge ? claim.box==box : port.expected==color
                push!(get!(Vector{NamedTuple},worlds,role),(;trial=t,port,establishes))
            end
        end
        alternatives=NamedTuple[]
        relevant=NamedTuple[]
        for role in sort!(collect(keys(worlds));by=repr)
            hypotheses=worlds[role]
            any(p->p.establishes,hypotheses) || continue
            append!(relevant,hypotheses)
            all(p->p.establishes,hypotheses) || continue
            append!(alternatives,filter(p->endpoint_port_qualified(p.trial,p.port),hypotheses))
        end
        isempty(relevant) && continue
        ready=!isempty(alternatives)
        chosen=ready ? [first(sort!(alternatives;by=p->(p.trial.key,p.trial.version)))] : filter(p->p.establishes,relevant)
        tickets=map(chosen) do answer
            t=answer.trial
            (;t.key,t.version,t.signature,t.expected,required_ports=[answer.port.operand])
        end
        reads=unique([goal.reads;[ref for p in (ready ? chosen : relevant) for ref in p.trial.reads]])
        note = Dict("operation"=>"regress_public_endpoint","status"=>ready ? "ready" : "experimental",
            "goal"=>goal_query_record(goal),"event_reads"=>reads,
            "endpoint_queries"=>tickets)
        push!(offers,(;item=merge(item,(reason="regress_public_endpoint",)),note,cursor=nothing))
    end
    return offers
end


function public_preparation_truth(query,obs;state_history=nothing,typed_observations=(),history=(),outcome=nothing)
    frame=last(obs.frames)
    if query.kind == :joint_effect_values
        return confirmed_output_membership(query.rows,typed_observations)
    elseif query.kind == :joint_public_rows
        return public_row_membership(frame,query.rows)
    elseif query.kind == :interface_query
        previous_action=isnothing(outcome) || guard_command(outcome["id"]) ?
            program_previous_action(obs,state_history,history) : nothing
        return program_condition_value(query,program_interface_snapshot(frame;previous_action,state_history))
    elseif query.kind == :template_membership
        return template_holds(query,program_shape_facts(frame)) ? proven : disproven
    elseif query.kind == :solid_rectangle
        return get(EndpointView(frame,public_components(frame)).rectangles,query.box,nothing)==query.color ? proven : disproven
    elseif query.kind == :role_output
        return query.role in public_components(frame) ? proven : disproven
    elseif query.kind == :observed_context
        return relation_context(obs)==query.context ? proven : disproven
    end
    return unknown_truth
end

function settle_public_goal!(note,action,previous,next,event;state_history=nothing,typed_observations=(),relations=nothing,
                             contact_binding=nothing)
    isnothing(note) && return
    goal = get(note,"goal",nothing)
    if goal isa AbstractDict && get(goal,"relation",nothing)=="experimental_effect"
        condition=goal["condition"]
        if hasproperty(condition,:rebound)
            settle_rebound_preparation!(relations,note,action,previous,next,event)
            return
        end
        if haskey(note,"effect_route")
            status=effect_route_outcome(note,action,previous,next)
            note["public_goal_feedback"]=(;scope=goal["definition"],event,action,query_status=status,
                observed_advance=next.state=="WIN" || next.levels_completed>previous.levels_completed,
                terminal=next.state,window=:this_receipt)
            return
        end
        preparing=note["operation"]=="prepare_observed_effect"
        action==(preparing ? condition.producer : condition.consumer) &&
            relation_context(previous)==(preparing ? condition.origin : condition.prepared) ||
            error("Effect experiment substituted its frozen input or command")
        expected=preparing ? condition.prepared : condition.expected
        continuous=next.state=="NOT_FINISHED" && receipt_query_boundary(previous,next).reason==:continuous
        more=preparing
        if haskey(goal,"chain")
            chain=effect_chain_goal(goal["chain"],goal["confirmed"])
            all(get(goal,string(k),nothing)==v for (k,v) in pairs(chain)) && preparing==(chain.stage==0) &&
                note["prepared_by"]==(preparing ? nothing : last(chain.confirmed)) ||
                error("Effect experiment changed its frozen preparation chain")
            more=chain.stage<length(chain.chain)
        end
        status=!continuous ? :effect_boundary :
            relation_context(next)!=expected || !effect_trace_matches(goal,relation_receipt(next,expected)) ? :effect_mismatch :
            more ? :effect_prepared : :effect_repeated
        note["public_goal_feedback"]=(;scope=goal["definition"],event,action,query_status=status,
            observed_advance=next.state=="WIN" || next.levels_completed>previous.levels_completed,
            terminal=next.state,window=:this_receipt)
        return
    end
    goal isa AbstractDict && get(goal,"relation",nothing) == "public_advancement" || return
    executed = get(note,"operation",nothing)
    query = goal["preparation"]
    advanced = next.state == "WIN" || next.levels_completed > previous.levels_completed
    boundary=receipt_query_boundary(previous,next)
    local_window=query_window(boundary,:final,-1;global_extent=true)
    status = if executed == "apply_public_goal_producer" && action == goal["goal_action"]
        advanced ? :public_goal_observed : :no_immediate_advancement
    elseif executed in ("repair_program_interface","regress_public_endpoint","regress_public_goal","observe_goal_preimage")
        if query.kind in (:joint_effect_values,:joint_public_rows,:interface_query,:template_membership,
                :solid_rectangle,:role_output,:observed_context)
            history=boundary.history==:continuous ? (action["id"],) : ()
            truth=local_window.readable ? public_preparation_truth(query,next;state_history,typed_observations,
                history,outcome=goal["goal_action"]) : unknown_truth
            truth==proven ? :preparation_observed : truth==disproven ? :preparation_absent : :preparation_unknown
        else
            if query.kind==:admissible_contact && !isnothing(contact_binding) &&
                    contact_binding.scope.goal==goal && executed=="regress_public_goal"
                truth=local_window.readable ? contact_receipt_truth(contact_binding,next) : unknown_truth
                truth==proven ? :preparation_observed : truth==disproven ? :preparation_absent : :preparation_unknown
            else
                local_window.readable ? :requires_contact_rebinding : :preparation_unknown
            end
        end
    else
        return
    end
    note["public_goal_feedback"] = (;scope=goal["definition"],event,action,query_status=status,
        observed_advance=advanced,terminal=next.state,binding_window=local_window,window=:this_receipt)
    if query.kind==:interface_query && query.query["kind"]=="history_cell"
        cell=qualified_history_read(state_history)
        history=isnothing(cell) ? nothing : (;cell.definition,cell.value,cell.reads,width=cell.scope.width,receipts=cell.scope.receipts)
        note["public_goal_feedback"]=merge(note["public_goal_feedback"],(;history))
    end
end
