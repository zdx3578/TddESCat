# A winner may first enter the ranking during the scalar supplement, or
# already be there and move. Bind the order before arbitration and keep just
# its digest plus the winner's original slot. No second full menu is stored.
function competition_stamp(commands,selected)
    allunique(commands) || error("Duplicate proposal command")
    (;version=1,slot=something(findfirst(==(selected),commands),0),seal=T.semantic_hash(commands))
end

# Called before projecting the decision into a compact recovery ticket.
function supplement_proof(record)
    extra=get(record,"scalar_supplement",nothing)
    isnothing(extra) && return nothing
    initial,work=record["scalar_work"],extra.work
    order=record["search_experiment"]
    initial.before==work.before==order.before && length(work.competition)==1 &&
        only(work.competition).action==order.selected &&
        all(c->c.action!=order.selected,initial.competition) ||
        error("Unbound post-arbitration command")
    (;order.before,order.selected)
end

function proposal_commands(ranked,selected,before,stamp,record)
    allunique(ranked) && selected in ranked && stamp.version===1 &&
        stamp.slot isa Int && 0<=stamp.slot<=length(ranked) || error("Invalid proposal inventory")
    extra=get(record,"search_supplement",nothing)
    commands=ranked
    if !isnothing(extra)
        extra==(;before,selected) || error("Unbound post-arbitration command")
        commands=filter(!=(selected),ranked)
        iszero(stamp.slot) || insert!(commands,stamp.slot,selected)
    end
    competition_stamp(commands,selected)==stamp || error("Proposal inventory changed before issue")
    commands
end

# Replay one new binding before admission. All other suppliers, including
# the original generated route, remain in the ballot. "changed" can be
# indirect and is never used as a label for the unissued counterfactual.
function freeze(plan,ar,contracts;readers=nothing,forecast=nothing)
    selected=T.action_key(ar.choice.action)
    first(selected)==7 && return nothing
    probes=findall(c->hasproperty(c,:search_probe),ar.candidates)
    paid=[c for c in contracts if hasproperty(c,:search_probe)]
    replay=get(ar,:source_replay,nothing)
    trials=isnothing(replay) ? () : filter(r->r.source===:search_experiment,replay.contrasts)
    question=without=nothing
    changed=ranked=served=changed_question=false
    if isempty(plan.offers)
        isempty(probes) && isempty(paid) && isempty(trials) || error("Unexpected experimental vote")
    else
        expected=only(plan.offers)
        probe=expected.search_probe
        index=only(probes)
        candidate=ar.candidates[index]
        trial=only(trials)
        question=probe.question
        ranked=question in ar.ranking_ready
        served=question in ar.served
        without=T.action_key(trial.replay.choice.action)
        changed=selected!=without
        changed_question=ar.choice.question!=trial.replay.choice.question
        passive=!ranked && ar.compatible_service_votes && !changed && !changed_question &&
            selected==probe.command && ar.choice.question!=question
        candidate.search_probe==probe && !candidate.control && candidate.ready &&
            candidate.question==question && candidate.action==expected.action &&
            trial.removed==[index] && trial.changed_command==changed &&
            trial.changed_question==changed_question && length(paid)==Int(served) &&
            (served && !ranked)==passive && (!served || (selected==probe.command &&
            question in ar.ready && only(paid).search_probe==probe)) ||
            error("Detached experimental comparison")
    end
    competition=competition_stamp(plan.proposal_inventory,selected)
    body=(;Base.structdiff(plan,(;offers=nothing,proposal_inventory=nothing,revision_preview=nothing))...,competition,
          selected,question,ranked,served,without,
          changed,changed_question,authority=false)
    served && !ranked && (body=merge(body,(;companion=true)))
    whole=T.RecursiveWholes.admission(plan,ar,contracts)
    isnothing(whole) || (body=merge(body,(;whole_admission=whole)))
    revision=T.RevisionTrials.freeze(plan,ar,contracts)
    isnothing(revision) || (body=merge(body,(;revision)))
    factor=T.FactorUses.admission(plan,ar,contracts)
    isnothing(factor) || (body=merge(body,(;factor_admission=factor)))
    predictions=extra_predictions(plan,selected,readers)
    isnothing(predictions) || (body=merge(body,(;predictions)))
    recursive=compose_predictions(plan,selected,readers,predictions,forecast)
    isnothing(recursive) || (body=merge(body,(;recursive)))
    placements=place_predictions(plan,selected,readers,predictions,recursive,forecast)
    isnothing(placements) || (body=merge(body,(;placements)))
    (;body...,seal=T.semantic_hash(body))
end

function passive_search(order)
    order.served && !order.ranked && order.status=="proposal" && !order.changed &&
        !order.changed_question && order.without==order.selected==order.choice.command
end

function checked(order)
    order.version===VERSION && order.authority===false &&
        (order.served && !order.ranked ? get(order,:companion,false)===true && passive_search(order) :
            !hasproperty(order,:companion)) &&
        order.seal==T.semantic_hash(Base.structdiff(order,(;seal=nothing))) ||
        error("Changed experimental commitment")
end

# Recompute the winning typed relation, its actual sources and the response
# program at the final effect-free edge, including the restored-ticket path.
function authorize(knowledge,book,history,groups,ticket,obs,before,action)
    record=ticket.decision_record
    order=record["search_experiment"]
    checked(order)
    control=ticket.dispatch_scope
    order.before==before && order.selected==T.action_key(action) &&
        order.reads==D.source_ids(history) && isdisjoint(order.reads,knowledge.dependencies.invalid) &&
        order.mode==string(T.search_mode()) && control.remaining==order.protection.remaining ||
        error("Stale experimental authority")
    ranked=Command[T.action_key(r.action) for r in ticket.decision.ranked]
    commands=proposal_commands(ranked,order.selected,before,order.competition,record)
    limited=representatives(history,commands,obs)
    if order.selected in commands && order.selected ∉ limited && G.admissible(order.selected,obs)
        push!(limited,order.selected)
    end
    forecasts=D.forecasts(history,obs,before,limited)
    route=record["generated_route"]
    if !isnothing(route.offer) && route.offer.kind=="prepare"
        p=route.offer
        row=only(r for r in route.predictions if r.command==p.command)
        plan=p.plan
        points=only(G.support_index([row]).by_point)
        witness=G.witnesses(points,plan.wanted,plan.holds)
        profile=G.source_coverage(G.originals(history.samples),(p.command,),history.frame,plan,witness)
        !witness.damage && !profile.damage && (p.command in plan.covered)==profile.covered &&
            plan.protected==filter(q->q[1:2] ∉ p.effect.members,plan.holds) ||
            error("Search invalidated original handoff coverage")
    end
    readers=Ref{Any}(nothing)
    plan=prepare(knowledge,history,book,obs,commands,forecasts,route,
        control.remaining,groups,order.build;readers)
    signed=get(order,:predictions,nothing)
    signed==extra_predictions(plan,order.selected,readers[];recorded=isnothing(signed) ? nothing : signed.cost) ||
        error("Detached selected-command predictions")
    recursive=get(order,:recursive,nothing)
    final=get(record,"adjacent_effect",nothing)
    forecast=isnothing(final) ? nothing : final.forecast
    recursive==compose_predictions(plan,order.selected,readers[],signed,forecast;
        recorded=isnothing(recursive) ? nothing : recursive.cost) ||
        error("Detached selected-command composition")
    placements=get(order,:placements,nothing)
    placements==place_predictions(plan,order.selected,readers[],signed,recursive,forecast;
        recorded=isnothing(placements) ? nothing : placements.cost) || error("Detached placement program")
    Base.structdiff(order,(;revision=nothing,whole_admission=nothing,factor_admission=nothing,placements=nothing,predictions=nothing,recursive=nothing,companion=nothing,competition=nothing,selected=nothing,question=nothing,ranked=nothing,served=nothing,
        without=nothing,changed=nothing,changed_question=nothing,authority=nothing,seal=nothing))==
        Base.structdiff(plan,(;offers=nothing,proposal_inventory=nothing,revision_preview=nothing)) || error("Experimental binding changed before issue")
    T.FactorUses.check_admission(order,ticket.arbitration)
    T.RecursiveWholes.check_admission(order,ticket.arbitration)
    T.RevisionTrials.authorize(plan,order,ticket.arbitration)
    paid=filter(c->hasproperty(c,:search_probe),ticket.arbitration.contracts)
    question=isempty(plan.offers) ? nothing : only(plan.offers).search_probe.question
    question==order.question && order.served==(question in ticket.arbitration.served) &&
        order.ranked==(question in ticket.arbitration.ranking_ready) &&
        length(paid)==Int(order.served) &&
        (!order.served || (only(paid).search_probe==only(plan.offers).search_probe &&
            order.selected==order.choice.command && (order.ranked || passive_search(order)))) ||
        error("Changed experimental service")
    true
end

# The group and its sources are checked independently of the forecast.
# A missing origin is unknown. A confirmation of a training occurrence can
# be informative to a caller but cannot certify out-of-sample improvement.
function measure(order,entry,resulting,groups)
    checked(order)
    receipt=resulting.event
    after=resulting.observation
    event=receipt["event_id"]
    event!=order.before && order.before==entry.event["event_id"]==receipt["before_ref"] &&
        receipt["completion"]=="confirmed" && receipt["action"]==after.action &&
        order.selected==T.action_key(after.action) &&
        order.protection.image==G.route_image(entry.observation) ||
        error("Unbound experimental receipt")
    boundary=string(T.receipt_query_boundary(entry.observation,after).history)
    actual=Int[]
    errors=Int[]
    reference=net=feedback=separation=withdrawn=retained=nothing
    status=order.served ? "unknown" : "not_issued"
    if order.served
        use=order.choice
        order.status=="proposal" && order.question==offer(order.before,use).search_probe.question &&
            (order.ranked || passive_search(order)) && order.selected==use.command && G.admissible(use.command,entry.observation) &&
            issubset(use.sources,order.reads) && event ∉ order.reads &&
            order.origins==[T.confirmation_group(groups,s) for s in use.sources] ||
            error("Experimental role no longer matches its sources")
        if boundary=="continuous"
            basis=T.assess_source_independence(groups,event,use.sources)
            related=!isnothing(basis.group) && any(r->T.confirmation_group(groups,r)==basis.group,order.reads)
            separation=related ? "overlap" : string(basis.status)
            actual=Int[D.ink(last(after.frames),k) for k in use.sites]
            errors=Int[count(!=(v),actual) for v in use.values]
            reference=count(!=(use.reference),actual)
            if separation=="separate"
                net=reference-first(errors)
                isnothing(use.fallback) || (feedback=count(!=(use.fallback),actual)-first(errors))
                (;status,retained)=trial_decision(use.ports,findfirst(iszero,errors))
                status=="refuted" && (withdrawn=use.binding)
            end
        end
    end
    payment=(;version=VERSION,event,order.before,order.seal,order.served,order.selected,order.question,
      status,boundary,separation,actual,errors,reference,net,feedback,withdrawn,retained)
    if hasproperty(order,:whole_trial)
        trial=T.RecursiveWholes.payment(order,event,last(entry.observation.frames),after,groups,boundary)
        payment=merge(payment,(;whole_trial=trial))
    end
    if hasproperty(order,:revision)
        revision=T.RevisionTrials.payment(order,event,last(entry.observation.frames),after,groups,boundary)
        payment=merge(payment,(;revision))
    end
    if hasproperty(order,:factor_trial)
        trial=T.FactorUses.payment(order,event,after,groups,boundary)
        payment=merge(payment,(;factor_trial=trial))
    end
    if !isempty(order.frontier.extensions)
        extensions=observe_extensions(order,groups,event,after,boundary)
        payment=merge(payment,(;extensions))
    end
    if hasproperty(order,:predictions)
        predictions=observed_predictions(order,groups,event,after,boundary)
        payment=merge(payment,(;predictions))
    end
    if hasproperty(order,:recursive)
        recursive=observed_recipes(order,groups,event,after,boundary)
        payment=merge(payment,(;recursive))
    end
    if hasproperty(order,:placements)
        placements=observed_placements(order,groups,event,last(entry.observation.frames),after,boundary)
        payment=merge(payment,(;placements))
    end
    payment
end

function pay!(knowledge,book,order,entry,resulting,groups,measured;route=nothing,generated=nothing)
    origin=resulting.event["event_id"]
    snap=(;prefix=origin,order.anchor,phase=:after,order.menu,order.protection,
        generation=T.semantic_hash(order.reads),permissions=(;control=false,order.mode),
        order.build,order.catalog)
    data=(;book,order,entry,resulting,groups,measured,route,generated)
    T.advance_search!(knowledge,snap,ExperimentEvent(:receipt,origin,data))
end

# Only remember the first sealed request. Its confirming event is a cursor
# in the prefix, never a successful prediction or an independent payment.
function settle_prerequisites!(book,order,event)
    frontier=order.frontier
    for r in frontier.resumed
        get(book.stats,WAIT*r.problem,nothing)==r.previous || error("Expired missing-input request")
    end
    for r in frontier.resumed
        delete!(book.stats,WAIT*r.problem)
    end
    opened=(;order.before,event,slot=length(order.reads),order.seal)
    for r in frontier.pending
        get!(book.stats,WAIT*r.problem,opened)
    end
end

function receipt!(knowledge,snapshot,event)
    (;book,order,entry,resulting,groups,measured)=event.data
    snapshot.phase===:after && event.origin==snapshot.prefix==book.last==measured.event &&
        snapshot.anchor==order.anchor && snapshot.catalog==order.catalog==catalog() &&
        snapshot.build==order.build && snapshot.menu==order.menu &&
        snapshot.permissions==(;control=false,order.mode) && snapshot.protection==order.protection &&
        snapshot.generation==T.semantic_hash(order.reads) || error("Detached experimental settlement")
    observation=measure(order,entry,resulting,groups)
    previous=get(book.stats,HEAD,nothing)
    if !isnothing(previous) && previous.event==event.origin
        get(previous,:observed,previous.result)==observation &&
            (measured==observation || measured==previous.result) || error("Conflicting experimental payment")
        return previous.result
    end
    measured==observation || error("Detached experimental settlement")
    # A confirmed screen is still an observation when either end loses
    # authority. Preserve what was seen, but confer no price or permission.
    live=event.origin ∉ knowledge.dependencies.invalid && isdisjoint(order.reads,knowledge.dependencies.invalid)
    assessed=measured.status in ("supported","refuted")
    # Losing one old consumer cannot cancel independent readers of this command.
    permitted=live && (!assessed || revisit_live(order,book,knowledge.dependencies.invalid))
    paid=if assessed && !permitted
        merge(measured,(;status="withdrawn",net=nothing,feedback=nothing,withdrawn=nothing,retained=nothing))
    else
        measured
    end
    if hasproperty(order,:revision)
        revision=T.RevisionTrials.allowed(order,measured.revision,knowledge.dependencies.invalid)
        paid=merge(paid,(;revision))
    end
    if hasproperty(order,:predictions)
        predictions=permitted_predictions(order,measured,live,knowledge.dependencies.invalid)
        paid=merge(paid,(;predictions))
    end
    if hasproperty(order,:recursive)
        recursive=permitted_recipes(order,measured,live,knowledge.dependencies.invalid,book)
        paid=merge(paid,(;recursive))
    end
    if hasproperty(order,:placements)
        placements=allowed_placements(order,measured,live,knowledge.dependencies.invalid,book)
        paid=merge(paid,(;placements))
    end
    if measured.boundary=="continuous" && order.mode ∉ ("shadow","no_discovery","no_retention")
        book.anchor==order.anchor && (isnothing(previous) || previous.event==order.before) ||
            error("Discontinuous experimental payment")
        live && hasproperty(paid,:factor_trial) && T.FactorUses.settle_trial!(book,order,paid,knowledge.dependencies.invalid)
        live && hasproperty(paid,:whole_trial) && T.RecursiveWholes.retain!(knowledge.dependencies,book,order,paid)
        hasproperty(paid,:revision) && T.RevisionTrials.retain!(knowledge.dependencies,book,order,paid)
        if permitted && assessed
            p=order.choice
            key=ROLE*p.problem
            get(book.stats,key,nothing)==p.previous || error("Expired experimental feedback")
        end
        # Both the use and the opening it cites must still be current before
        # either can change the ledger, including after a restart.
        updates=retained_predictions(book,order,paid,event.origin)
        update_placements!(updates,book,order,paid,event.origin,knowledge.dependencies)
        update_recipes!(updates,book,order,paid,event.origin)
        update_applications!(updates,book,order,paid,event.origin)
        live && settle_prerequisites!(book,order,event.origin)
        live && keep_extensions!(book,order,event.origin)
        # Discard explicitly revoked grants even when that problem was
        # absent from the ballot. A future discovery needs a fresh proof.
        invalid=knowledge.dependencies.invalid
        if !isempty(invalid)
            filter!(book.stats) do pair
                app=startswith(pair.first,APPLICATION)
                startswith(pair.first,PLACEMENT) && return live_placement(pair.second,invalid)
                !(app || startswith(pair.first,TRANSPORT) || startswith(pair.first,PREDICTION) || startswith(pair.first,RECIPE)) ||
                    (pair.second.event ∉ invalid && pair.second.binding ∉ invalid &&
                     (!app || live_application(pair.second,invalid)))
            end
        end
        for (id,item) in updates
            book.stats[id]=item
        end
        if permitted && assessed
            valid=!isnothing(measured.retained)
            book.stats[key]=(;event=event.origin,p.binding,port=measured.retained,
                status=valid ? "retained" : "restricted",retired=measured.withdrawn)
        end
        if live && !isempty(order.frontier.eligible)
            eligibility=(;order.before,event=event.origin,slot=length(order.reads),order.seal,order.frontier.eligible)
            qualified=T.qualified_effects(order,paid)
            isempty(qualified) || (eligibility=merge(eligibility,(;qualified)))
            if order.ranked || order.served
                eligibility=merge(eligibility,(;reserved=order.question))
            end
            preparation=preparation_failure(book,order,get(event.data,:route,nothing),get(event.data,:generated,nothing),
                groups,last(entry.observation.frames),last(resulting.observation.frames),event.origin,invalid)
            isnothing(preparation) || (eligibility=merge(eligibility,(;preparation)))
            book.stats[REACH*event.origin]=eligibility
        end
        cursor=(;event=event.origin,result=paid)
        book.stats[HEAD]=paid==observation ? cursor : merge(cursor,(;observed=observation))
    end
    paid
end
