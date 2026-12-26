# Keep the original identifiers on this side of the wire. An alias can
# share a science vote, but cannot take the authorization of its source.
function native_experiment_entry(available,independent,context,early,record)
    (;history_starts,visual_continuations,committed_control,spatial_start_version,settings)=context
    spatial_start_version in 0:4 || error("Unknown spatial experiment start contract")
    sets=(independent,history_starts,settings.history,settings.branches,visual_continuations)
    questions=String[]
    index=Dict{String,Int}()
    commands=Dict{PublicActionKey,Int}()
    science=Dict{Any,Int}()
    retries=Dict{Any,Int}()
    rows=NTuple{13,Int}[ntuple(_->0,13)]
    function flags(question)
        id=get!(index,question) do
            push!(questions,question)
            length(questions)
        end
        (id,ntuple(j->Int(question in sets[j]),5)...)
    end
    function append_offer(p)
        Base.@nospecialize p
        probe=get(p,:permutation_probe,nothing)
        purpose=isnothing(probe) ? nothing : probe.purpose
        step=purpose=="test_composition" ? 1 : purpose=="seek_uncovered_site" ? 2 : 0
        domain=if hasproperty(p,:scientific_question)
            key=(p.scientific_question,p.comparison_scope,offer_merit(p))
            get!(science,key,length(science)+1)
        else
            0
        end
        command=get!(commands,action_key(p.action),length(commands)+1)
        contact=get(p,:contact_retry,nothing)
        retry=isnothing(contact) ? 0 : get!(retries,contact.before,length(retries)+1)
        repeat=0
        control=if p.source==:repeat_confirmation
            subject=something(get(p,:subject,nothing),())
            if length(subject)>=3 && subject[2]==:reproduce_response && subject[3]==:sequential
                repeat=get!(retries,subject[1],length(retries)+1)
            end
            1
        elseif !get(p,:control,false)
            0
        elseif p.source!=:base
            2
        elseif get(p,:conditional_control,false) || hasproperty(p,:receipt_goal)
            3
        else
            4
        end
        spatial=!isnothing(get(p,:subject,nothing)) && spatial_start_candidate(p)
        push!(rows,(flags(p.question)...,step,domain,Int(spatial),command,retry,repeat,control))
    end
    for p in available
        append_offer(p)
    end
    for subset in sets, question in subset
        haskey(index,question) || push!(rows,(flags(question)...,0,0,0,0,0,0,0))
    end
    n=length(questions)
    rows[1]=(0,Int(early),Int(committed_control),spatial_start_version,n,0,0,0,0,0,0,0,0)
    w=NativeActionCategory.CHANNEL[]
    answer=lock(w.kernel.guard) do
        process_running(w.kernel.process) || error("Missing native experiment worker")
        get!(w.ledger.entries,rows) do
            result=authority_request(27,rows).reply
            length(result)==n+2 && result[1]==27 && result[2]==n &&
                all(k->0<=k<=30 && k%4!=3,@view(result[3:end])) || error("Invalid native experiment domain")
            result
        end
    end
    round_ready=record ? copy(independent) : independent
    seeds=record ? Set{String}() : nothing
    propagated=record ? Set{String}() : nothing
    priority=Set{String}()
    spatial_starts=Set{String}()
    for (i,q) in enumerate(questions)
        mask=answer[i+2]
        record && mask%4==1 && push!(seeds,q)
        record && mask%4==2 && push!(propagated,q)
        (mask%4!=0 || mask>=16) && push!(round_ready,q)
        (mask & 4)!=0 && push!(priority,q)
        (mask & 8)!=0 && push!(spatial_starts,q)
    end
    return (;round_ready,seeds,propagated,priority,spatial_starts)
end

# Decide qualification, question propagation, reopening and ranking on the
# same frozen prefix. A disabled prior never deletes the underlying offer.
function decide_experiment_round(available,independent,context;early=true,prefer=true,record=false,
                                 grouped=command_groups(available))
    (;history_starts,visual_continuations,committed_control,spatial_start_version,
        fresh,coverage_service,window_history,service_index,history_offer,settings)=context
    action_comparison=settings.enabled
    compatible_service_votes=settings.compatible
    branch_continuations=settings.branches
    history_continuations=settings.history
    if goal_authority_active()
        (;round_ready,seeds,propagated,priority,spatial_starts)=
            native_experiment_entry(available,independent,context,early,record)
    else
        round_ready=record ? copy(independent) : independent
        if early && !committed_control && isempty(history_continuations) && isempty(branch_continuations)
            union!(round_ready,(p.question for p in available if hasproperty(p,:permutation_probe) &&
                p.permutation_probe.purpose in ("test_composition","seek_uncovered_site")))
        end
        union!(round_ready,history_starts)
        seeds=record ? copy(round_ready) : nothing
        vote_domain(p)=(p.scientific_question,p.comparison_scope,offer_merit(p))
        active_science=Set(vote_domain(p) for p in available if hasproperty(p,:scientific_question) && p.question in round_ready)
        union!(round_ready,(p.question for p in available if hasproperty(p,:scientific_question) && vote_domain(p) in active_science))
        propagated=record ? setdiff(round_ready,seeds) : nothing
        priority=isempty(history_continuations) ? history_starts : history_continuations
        spatial_start_version in (0,1,2,3,4) || error("Unknown spatial experiment start contract")
        spatial_starts=Set{String}()
        if spatial_start_version>=1 && isempty(priority) && isempty(branch_continuations)
            union!(spatial_starts,(p.question for p in available if spatial_start_candidate(p)))
        end
        visual_service=isempty(visual_continuations) ? spatial_starts : visual_continuations
        if isempty(priority) && !isempty(visual_service) && issubset(branch_continuations,visual_continuations)
            commands=Set(action_key(p.action) for p in available if p.question in visual_service)
            retries=Set(p.contact_retry.before for p in available if p.question in visual_service && hasproperty(p,:contact_retry))
            function explicit_control(p)
                if p.source==:repeat_confirmation
                    return !(spatial_start_version>=2 && p.subject[1] in retries &&
                        p.subject[2]==:reproduce_response && p.subject[3]==:sequential)
                end
                return p.control && (p.source!=:base ||
                    get(p,:conditional_control,false) || hasproperty(p,:receipt_goal))
            end
            conflicting=any(p->p.question in round_ready && action_key(p.action) ∉ commands && explicit_control(p),available)
            if !conflicting
                priority=visual_service
                union!(round_ready,priority)
            else
                empty!(spatial_starts)
            end
        end
    end
    audit_prefix=(;compatible=compatible_service_votes,comparison=action_comparison,priority,
        branches=branch_continuations,committed=committed_control,fresh,window=window_history,
        continuations=history_continuations,starts=history_starts)
    (;slot_reopened,pulse_reopened,operator_reopened,release)=
        experiment_reopenings(available,round_ready,service_index;audit_prefix...,
            scope_rotation_version=get(settings,:scope_rotation_version,0))
    union!(round_ready,slot_reopened,pulse_reopened,operator_reopened)
    selection=isempty(priority) ? round_ready : priority
    coverage_start=coverage_service && fresh && isempty(priority) && isempty(branch_continuations) &&
        !any(p->p.question in round_ready && p.control,available) &&
        any(p->p.question in round_ready && unexplored_command_offer(p),available)
    comparison_inputs=merge(settings,(;slot_reopened,pulse_reopened,operator_reopened,coverage_start,
        permutation_experiments=prefer))
    ranked_group=select_action_group(available,selection,round_ready,service_index,comparison_inputs;grouped)
    history_review=nothing
    history_wait=nothing
    visit=nothing
    if !isnothing(window_history)
        (;request,visited)=window_history
        function observational_start(p)
            history=history_offer(p)
            !isnothing(history) && p.action["id"]==request["action_id"] && response_field(history,:window,0)==2 &&
                response_field(history,:answer,nothing)=="unknown" && isnothing(response_field(history,:state,nothing)) &&
                !isnothing(response_field(history,:probe,nothing)) &&
                isnothing(response_field(history,:controlled_requirement,nothing))
        end
        waiting_candidate=nothing
        reason=if !isempty(history_continuations)
            :continuing_history
        elseif committed_control
            :committed_control
        elseif isempty(history_starts)
            :no_history_start
        elseif !all(observational_start(p) for p in available if p.question in history_starts)
            :incompatible_history_start
        else
            ordinary=select_action_group(available,round_ready,round_ready,service_index,comparison_inputs;grouped)
            deferred=nothing
            if get(window_history,:routing_version,1)>=2 && ordinary.choice.question in history_starts
                ordinary_ready=setdiff(round_ready,history_starts)
                if !isempty(ordinary_ready)
                    intervention_round=select_action_group(available,ordinary_ready,round_ready,service_index,comparison_inputs;grouped)
                    if intervention_round.choice.source==:intervention && intervention_round.choice.action["id"]==request["action_id"]
                        # A mandatory continuation can spend each turn of the ordinary
                        # intervention domain. Defer only unstarted observations.
                        deferred=(;ordinary=ordinary.choice,starts=sort!(collect(history_starts)))
                        ordinary=intervention_round
                    end
                end
            end
            choice=ordinary.choice
            waiting_candidate=choice.action
            if record && choice.source==:intervention && choice.action!=ranked_group.choice.action
                visit=(;choice.action,confirmed=action_key(choice.action) in visited)
            end
            if choice.source!=:intervention
                :ordinary_not_intervention
            elseif choice.action==ranked_group.choice.action
                :same_action
            elseif action_key(choice.action) in visited
                :previously_confirmed
            else
                history_review=(;request,original=ranked_group.choice,selected=choice)
                isnothing(deferred) || (history_review=merge(history_review,(;deferred)))
                priority=isnothing(deferred) ? Set{String}() : ordinary_ready
                ranked_group=ordinary
                nothing
            end
        end
        isnothing(reason) || (history_wait=(;id=request["id"],window=request["window"],
            action_id=request["action_id"],reason,candidate=waiting_candidate))
    end
    trace=if record
        choice=ranked_group.choice
        (;seeds=sort!(collect(seeds)),propagated=sort!(collect(propagated)),priority=sort!(collect(priority)),
            reopened=[slot_reopened;pulse_reopened;operator_reopened],eligible=sort!(collect(round_ready)),
            deadline=get(something(ranked_group.comparison,(;)),:deadline,nothing),visit,coverage_start,
            choice=(;choice.question,choice.action))
    end
    return (;priority,spatial_starts,round_ready,history_review,history_wait,release,
        comparison_inputs,coverage_start,ranked_group,trace)
end

function compare_permutation_routes(available,independent,context,actual;grouped=command_groups(available))
    # If no question is admitted solely by the early exception, the two
    # disabled routes coincide. Compute the second judgment only once.
    ranked=decide_experiment_round(available,independent,context;grouped,prefer=false,record=true).trace
    additional=setdiff(actual.seeds,independent,context.history_starts)
    withdrawn=isempty(additional) ? ranked :
        decide_experiment_round(available,independent,context;grouped,early=false,prefer=false,record=true).trace
    changed(r)=(;changed_candidates=r.eligible!=actual.eligible,
        changed_question=r.choice.question!=actual.choice.question,changed_command=r.choice.action!=actual.choice.action)
    return (;version=1,independent=sort!(collect(independent)),additional,actual,
        rank_only=merge(ranked,changed(ranked)),withdrawn=merge(withdrawn,changed(withdrawn)))
end
