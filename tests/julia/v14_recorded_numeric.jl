# Only accepts existing original Public25 commands and confirmed raw replies.
include("v14_recorded_click_programs.jl")

function recorded_numeric(public,limit,catalog)
    game,entries=confirmed_prefix(public,limit,catalog)
    meter=T.MeterContext()
    agenda=T.RelationAgenda()
    memory=agenda.transitions
    knowledge=T.OnlineKnowledge()
    rules=Dict{Tuple,T.JointMechanism}()
    trials=T.PublicTrial[]
    history=Int[]
    counts=Dict{String,Int}()
    events_by_result=Dict{String,Set{String}}()
    event=first(entries).event["event_id"]
    witnesses=Dict{String,Any}()
    function note(label,events)
        counts[label]=get(counts,label,0)+1
        push!(get!(Set{String},events_by_result,label),event)
        get!(witnesses,label,events)
    end
    for (a,b) in zip(entries,Iterators.drop(entries,1))
        b.observation.action["id"]==0 && continue
        old,new=a.observation,b.observation
        event=b.event["event_id"]
        prev=a.event["event_id"]
        sample=T.motion_example(a,b;history)
        groups,after=T.public_components(sample.before),T.public_components(sample.after)
        effects=T.observed_effects(a,b;meters=meter)
        scene=T.receipt_query_boundary(old,new)
        action=new.action
        live=T.trial_meters(effects)
        # Every declaration below uses only the prefix through a. Receipt b
        # is bound afterwards against the frozen value or records unknown.
        view=T.EndpointView(sample.before,groups)
        context=T.relation_context(old)
        if !haskey(counts,"large_bound_role")
            for g in groups
                length(g)>96 || continue
                binding=T.bind_motion(sample.before,T.shape_template(g))
                isnothing(binding) && continue
                @assert binding.support==g
                note("large_bound_role",[prev])
                break
            end
        end
        if !isempty(memory.candidates) && !haskey(counts,"all_endpoint_offers")
            public_actions=T.public_action_candidates(old,16)
            decision=(;groups,ranked=[(;action=command) for command in public_actions.actions])
            size_before=(length(memory.derivations),length(memory.candidates),length(memory.joint_assignments))
            options=T.transition_experiments(agenda,old,decision,context)
            @assert size_before==(length(memory.derivations),length(memory.candidates),length(memory.joint_assignments))
            for x in options
                @assert x.action["id"] in old.available_actions
                @assert x.separation==maximum((c.separation for c in x.comparisons);init=0)
            end
            if length(options)>1
                @assert T.transition_experiment(agenda,old,decision,context).separation==maximum(x.separation for x in options)
                note("all_endpoint_offers",[prev])
            end
        end
        offers=T.transition_trials(memory,old,action,view,context)
        for t in offers
            !isnothing(t.transfer) && !haskey(memory.candidates,t.key) && @assert !t.supported_here
        end
        frozen=[T.freeze_endpoint_trial(memory,t,context,prev,action) for t in offers]
        response=T.observe_transitions!(memory,old,new,event,prev,(transitions=frozen,),groups,after;context)
        for t in frozen
            if !isnothing(t.transfer)
                @assert t.transfer.source_level!=old.levels_completed
                @assert t.transfer.rule!=nothing && !isempty(t.transfer.source_reads)
                note("cross_level_rebound",[first(t.transfer.source_reads),prev,event])
            end
        end
        for check in response.checks
            any(q->q.observable,check.queries) || continue
            candidate=T.transition_candidate(memory,only(t for t in frozen if t.key==check.key))
            candidate.rule isa T.EdgeTransform || continue
            note("edge_receipt",[prev,event])
            isempty(candidate.numeric_guard) || note("edge_guarded_receipt",[first(candidate.witnesses),event])
        end
        T.expand_transition_frontier!(memory,4)
        seen=Set{Tuple}()
        for (key,rule) in rules
            first(key)==old.levels_completed && rule.action_id==action["id"] || continue
            # The prospective binding cannot use calibrations first learned at b.
            available=[m for m in live if m.calibrated_at!=event]
            chosen=T.evaluate_joint_rule(rule,sample.before,groups,T.enclosure_pairs(groups),action;
                meters=available,history)
            # Exercise the production condition, dispatch ticket and settlement
            # chain against the subsequent actual command. No test label limits
            # which expressions the live constructors can propose.
            numeric_slots=findall(e->!isnothing(e.numeric),rule.effects)
            if !isempty(numeric_slots) && any(i->!haskey(counts,string(rule.effects[i].family)*"_frozen_receipt"),numeric_slots) && !isempty(trials)
                fitted=T.fit_joint_condition(rule,trials,(;association=false,context_radii=(1,),history_lengths=(1,),
                    allow_full_frame=false,guard_work=1))
                candidates=T.candidate_evaluation(fitted,sample.before,groups,T.enclosure_pairs(groups),action,history;
                    meters=available,source=prev)
                qs=T.frozen_effect_queries(fitted,candidates,sample.before,history,context,knowledge.query_feedback;
                    source=prev,transients=sample.previous_transients,components=T.color_components(sample.before),action)
                judgments=T.settle_effect_queries!(knowledge,[(choice=(model=fitted.rule,fragments=candidates.fragments),claims=qs)],
                    sample.after,effects,after;boundary=scene)
                for (q,v) in zip(qs,judgments)
                    @assert q.before_ref==prev && v.event==event
                    (!v.observable || isnothing(q.holds)) && @assert v.status ∉ (:supported,:refuted)
                    q.port in numeric_slots && v.observable && v.status in (:supported,:refuted) &&
                        note(string(rule.effects[q.port].family)*"_frozen_receipt",[rule.training_event,prev,event])
                end
                if !isempty(qs) && isempty(knowledge.observed_conditions)
                    knowledge.observed_conditions[T.relation_condition_key(fitted.rule)]=fitted
                    before_work=sum(m.numeric.cursor for m in fitted.rule.effects if !isnothing(m.numeric))
                    T.continue_numeric_construction!(knowledge,2)
                    continued=only(values(knowledge.observed_conditions))
                    @assert sum(m.numeric.cursor for m in continued.rule.effects if !isnothing(m.numeric))==before_work+2
                    note("continued_published_grammar",[prev])
                end
            end
            measured=T.measure_joint((;model=rule,fragments=chosen.fragments),sample.after;
                effects,groups=after,boundary=scene)
            for part in chosen.fragments
                (isnothing(part) || !hasproperty(part,:operand)) && continue
                definition=(rule.id,part.instance)
                definition in seen && continue
                push!(seen,definition)
                reference=T.scope_key(part)
                family=string(part.family)
                actor=T.effect_role(part)
                cells=Set(c for g in part.operand.members for c in g)
                @assert isempty(cells) ? isnothing(actor.binding) : Set(actor.binding.support)==cells
                @assert T.numeric_consensus(part.images)==part.expected
                if length(part.images)>1
                    note(family*"_competing",[rule.training_event,prev,event])
                end
                actual=get(measured.actual,reference,nothing)
                isnothing(actual) && continue
                # Verify each readable output using an independent count of
                # full components or a direct read of the calibrated display.
                if part.family==:measurement
                    @assert actual==T.read_meter(sample.after,part.binding)
                    # Project resource successors from a pre-action reading
                    # through the same expression identities as this port.
                    slot=findfirst(x->x===part,chosen.fragments)
                    f=rule.effects[slot].numeric
                    charge=((part.instance,(part.basis,)),)
                    state=T.resource_numeric_state(part.basis,action["id"],charge)
                    options=T.numeric_images(f,state,part.basis;upper=part.operand.capacity)
                    scope=(id=part.instance,binding=part.binding,capacity=part.operand.capacity,domains=Dict(),reads=String[],
                        model=(gains=Set(),frontiers=Dict(action["id"]=>f)))
                    result=T.visual_meter_prediction(nothing,(scopes=[scope],),action["id"],(),charge,false)
                    grounded=T.visual_meter_prediction(nothing,(scopes=[scope],),action["id"],(),charge,false;
                        frame=sample.before,previous_action=old.action["id"])
                    if !isnothing(grounded)
                        @assert all(i->i.value in last(only(grounded.value)),filter(i->!isnothing(i.value),part.images))
                        note("current_resource_successors",[rule.training_event,prev])
                    end
                    if all(i->i.applicable!=T.proven,options) || any(i->isnothing(i.value),options)
                        @assert isnothing(result)
                        note("unknown_resource_paused",[rule.training_event,prev])
                    else
                        @assert Set(last(only(result.value)))==Set(i.value for i in options)
                        @assert Set(result.definitions)==Set(T.semantic_hash([part.instance,i.expression]) for i in options)
                        note("shared_resource_successors",[rule.training_event,prev])
                    end
                else
                    slot=findfirst(x->x===part,chosen.fragments)
                    model=rule.effects[slot]
                    members=[g for g in after if T.shape_template(g)==model.template &&
                        (model.count_domain.include_displays ||
                        !any(m->T.in_display(g,m),T.count_exclusions(model.count_domain,model.template)))]
                    @assert length(members)==actual
                end
                images=filter(i->i.applicable==T.proven && !isnothing(i.value),part.images)
                if length(unique(i.value for i in images))>1 && any(i->i.value==actual,images) && any(i->i.value!=actual,images)
                    note(family*"_heldout_discrimination",[rule.training_event,prev,event])
                end
                any(i->!isempty(i.expression.guard),images) &&
                    note(family*"_guarded_prediction",[rule.training_event,prev,event])
            end
        end
        trial=T.PublicTrial(sample,action,effects)
        push!(trials,trial)
        if scene.reason==:continuous && !isempty(effects.effects)
            original=T.observed_joint_model(effects,sample.before,sample.after;before_groups=groups)
            worlds=T.competing_count_domains(original,effects,sample.before,sample.after;groups)
            isempty(worlds) || note("competing_domains",[prev,event])
            for r in [original;worlds]
                for model in r.effects
                    isnothing(model.numeric) && continue
                    id=model.family==:count ? T.count_domain_ref(model.count_domain,model.template) : T.meter_identity(model.measurement)
                    key=(old.levels_completed,r.action_id,id)
                    haskey(rules,key) || (rules[key]=r)
                end
            end
        end
        for (key,r) in collect(rules)
            first(key)==old.levels_completed && r.action_id==action["id"] || continue
            updated=T.refine_measurement_scope(r,trials)
            rules[key]=updated
            for model in updated.effects
                isnothing(model.numeric) && continue
                f=model.numeric
                for ((expression,guard),claim) in f.claims
                    for (e,answer) in claim.answers
                        row=f.rows[e]
                        @assert T.numeric_verdict(expression,guard,row)==answer
                    end
                    if !isempty(guard) && :positive in values(claim.answers) && :counterexample ∉ values(claim.answers)
                        plain=f.claims[(expression,())].answers
                        if :counterexample in values(plain)
                            note(string(model.family)*"_conditional_after_unconditional_failure",collect(keys(plain)))
                        end
                    end
                end
            end
        end
        push!(history,action["id"])
        old.levels_completed==new.levels_completed || (empty!(trials);empty!(history))
    end
    for f in values(memory.frontiers)
        isempty(f.rows) && continue
        saved=T.parse_json(T.JSON.json(T.scalar_checkpoint(f)))
        restored=T.restore_scalar(saved)
        @assert restored.claims==f.claims && restored.cursor==f.cursor && restored.work==f.work
        note("edge_frontier_restored",f.order)
        break
    end
    return (;game,receipts=length(entries)-1,counts,independent_interventions=Dict(k=>length(v) for (k,v) in events_by_result),witnesses)
end

if abspath(PROGRAM_FILE)==@__FILE__
    length(ARGS)>=2 || error("Provide a command limit and original public session directories")
    catalog=T.read_json(normpath(joinpath(@__DIR__,"../../config/official-public25-sources.json")))
    for path in ARGS[2:end]
        println(T.JSON.json(recorded_numeric(abspath(path),parse(Int,ARGS[1]),catalog)))
        flush(stdout)
    end
end
