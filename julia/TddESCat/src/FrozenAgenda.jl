# The frozen evaluator deliberately has no live worker. This path is
# also an independent reference for same-input native comparisons.
function frozen_domain(admissible,competing,grouped,priority,service_ready,service_index,comparison_inputs)
    scopes=sort!(unique(p.comparison_scope for p in admissible if competing(p)))
    rotate_scopes!(scopes,admissible,get(comparison_inputs,:scope_rotation_version,0);eligible=competing)
    scope=scopes[mod1(service_index+1,length(scopes))]
    eligible(p)=p.comparison_scope==scope && competing(p)
    leaders=Dict{PublicActionKey,NamedTuple}()
    counts=Dict{PublicActionKey,Int}()
    for p in admissible
        eligible(p) || continue
        key=action_key(p.action)
        if !haskey(leaders,key) || offer_choice_rank(p)>offer_choice_rank(leaders[key])
            leaders[key]=p
        end
    end
    # Binding depends on this round's readiness, never just the command.
    plans=Dict{PublicActionKey,NamedTuple}()
    function service_for(key)
        get!(plans,key) do
            planning_service(grouped[key],leaders[key],service_ready)
        end
    end
    for (key,leader) in leaders
        compatible=comparison_inputs.compatible
        counts[key]=service_vote_count(grouped[key],leader,priority,service_ready;
            compatible,plan=compatible ? service_for(key) : nothing)
    end
    keys_in_order=sort!(collect(keys(leaders)))
    (;scope,scopes,leaders,counts,plans,keys_in_order,diagrams=0)
end

frozen_service_order(commands,scores,counts)=
    sortperm(eachindex(commands);by=i->(-scores[i],-counts[commands[i]],commands[i]))

function frozen_front(admissible,priority,service_ready,offers,grouped,comparison_inputs)
    opportunities=start=deadline=nothing
    cover=false
    recheck=if get(comparison_inputs,:control_routing,false) && isnothing(opportunities) &&
            !cover && isnothing(start) && (isnothing(deadline) || isempty(deadline.due))
        recheck_front(admissible,priority)
    end
    if !isnothing(recheck)
        admissible=recheck.front
    elseif isnothing(opportunities) && isnothing(start) && !cover &&
            (isnothing(deadline) || isempty(deadline.due))
        admissible,priority=project_exploration(admissible,priority,service_ready,comparison_inputs)
    end
    operational_experiment=false
    common_experiment=false
    permutation_experiment=false
    slot_experiment=false
    pulse_experiment=false
    shared_guides=nothing
    operator_experiment=false
    # Only a previously blocked, now measurable question can take this
    # turn. Protected continuations, deadlines and control retain priority.
    if isnothing(opportunities) && isnothing(recheck) && isnothing(start) && !cover &&
            (isnothing(deadline) || isempty(deadline.due))
        active=filter(p->p.question in priority,admissible)
        # A new visual experiment has no paid continuation yet. Give an
        # outstanding discrimination a turn before opening another chain.
        fresh_visual=!isempty(active) && all(p->spatial_start_candidate(p) &&
            p.reason!="test_unbound_spatial_action" && !hasproperty(p,:contact_retry),active)
        eligible_round=fresh_visual ? filter(p->p.question in service_ready,admissible) : active
        if !any(p->p.control || p.source==:repeat_confirmation,eligible_round)
            reopened=filter(p->p.source==:relation && p.reason=="probe_blocked_query" &&
                !isempty(last(p.subject).reopened),eligible_round)
            if !isempty(reopened)
                fresh_visual && (priority=service_ready)
                admissible=reopened
            elseif isempty(get(comparison_inputs,:branches,())) && isempty(get(comparison_inputs,:history,()))
                tests=get(comparison_inputs,:operational_experiments,true) ?
                    filter(p->hasproperty(p,:operational_probe),eligible_round) : NamedTuple[]
                if !isempty(tests)
                    # Only rank within this unrestricted trial domain. CAP
                    # commitments and protected opportunities have already
                    # restricted eligibility. Retain all equal frontiers.
                    best=maximum(p.operational_probe.priority for p in tests)
                    filter!(p->p.operational_probe.priority==best,tests)
                    operational_experiment=true
                elseif get(comparison_inputs,:common_experiments,true)
                    tests=filter(p->hasproperty(p,:common_probe),eligible_round)
                    common_experiment=!isempty(tests)
                end
                isempty(tests) && (tests=filter(p->hasproperty(p,:endpoint_repetition),eligible_round))
                if isempty(tests) && get(comparison_inputs,:permutation_experiments,true)
                    tests=filter(p->hasproperty(p,:permutation_probe),eligible_round)
                    permutation_experiment=!isempty(tests)
                end
                if isempty(tests) && get(comparison_inputs,:slot_experiments,true)
                    tests=filter(p->hasproperty(p,:slot_probes),eligible_round)
                    slot_experiment=!isempty(tests)
                end
                if isempty(tests) && get(comparison_inputs,:pulse_experiments,true)
                    tests=filter(p->hasproperty(p,:pulse_probe),eligible_round)
                    if isempty(tests) && isempty(get(comparison_inputs,:pulse_reopened,())) &&
                            any(p->hasproperty(p,:pulse_probe) && hasproperty(p.pulse_probe,:same_command),offers)
                        tests,shared_guides=transferred_contrasts(grouped,eligible_round)
                    end
                    pulse_experiment=!isempty(tests)
                end
                if isempty(tests) && !isempty(get(comparison_inputs,:operator_reopened,()))
                    tests=filter(p->hasproperty(p,:operator_probe) && p.question in comparison_inputs.operator_reopened,eligible_round)
                    operator_experiment=!isempty(tests)
                end
                if !isempty(tests)
                    fresh_visual && (priority=service_ready)
                    admissible=tests
                end
            end
        end
    end
    (;admissible,priority,recheck,operational_experiment,common_experiment,permutation_experiment,
        slot_experiment,pulse_experiment,shared_guides,operator_experiment)
end

function comparable_action_scores(rows; tradeoffs=false,compact=false,finite_route=false)
    goals=[r.goal for r in rows]
    science=[r.science for r in rows]
    comparable_goals=all(g->!isnothing(g) && !isnothing(g.guaranteed) && g.domain==first(goals).domain,goals)
    comparable_science=all(s->!isnothing(s) && s.status==:compared && s.domain==first(science).domain,science)
    if finite_route
        # Service and proof eligibility have already frozen the comparison
        # scope. Never let an exploratory gain displace a shorter guarantee.
        comparable_goals && return (;unit=:guaranteed_actions,values=[-g.guaranteed for g in goals])
        any(!isnothing,goals) && return nothing
        if comparable_science
            bounds=joint_read_bound.(science)
            if any(b->b.guaranteed>0,bounds)
                # The census is shared, so minimizing the worst pair upper
                # bound and maximizing exact log2 gain give the same order.
                return (;unit=:worst_remaining_fraction,values=[-b.worst//b.population for b in bounds])
            end
        end
    end
    if tradeoffs && comparable_goals && comparable_science
        steps=[g.guaranteed for g in goals]
        exclusions=[s.guaranteed for s in science]
        values=ones(Int,length(rows))
        best=nothing
        for i in sortperm(eachindex(steps);by=i->(steps[i],-exclusions[i]))
            point=(steps[i],-exclusions[i])
            if !isnothing(best) && point[2]>=best[2] && point!=best
                values[i]=0
            elseif isnothing(best) || point[2]<best[2]
                best=point
            end
        end
        return (;unit=:goal_and_guaranteed_exclusions,values)
    elseif comparable_goals
        return (;unit=:guaranteed_actions,values=[-g.guaranteed for g in goals])
    end
    if comparable_science
        guarantees=[s.guaranteed for s in science]
        if any(>(0),guarantees)
            return (;unit=:guaranteed_exclusions,values=guarantees)
        end
        # Each bound question conditions on all its declared output families being readable.
        # Keep different completeness conditions in their own fair-service domain.
        readability(s)=sort!(unique([(r.family,r.window,r.phase) for r in s.readers]))
        if compact ? same_distinction_readers(science) : all(s->readability(s)==readability(first(science)),science)
            return (;unit=:conditional_exclusions,values=[s.conditional for s in science])
        end
    end
    return nothing
end

function frozen_scores(rows,merits;tradeoffs=false,compact=false,finite_route=false)
    measured=comparable_action_scores(rows;tradeoffs,compact,finite_route)
    !isnothing(measured) && return measured
    any(r->!isnothing(r.goal) || !isnothing(r.science),rows) &&
        return (;unit=:fair_service,values=zeros(Int,length(rows)))
    (;unit=:fair_service,values=merits)
end

function frozen_probes(leaders,tied,allow)
    motion=motion_frontier(leaders,tied)
    form=isnothing(motion) && allow ? form_frontier(leaders,tied) : nothing
    placement=isnothing(motion) && isnothing(form) && allow ? placement_frontier(leaders,tied) : nothing
    (;motion,form,placement)
end
