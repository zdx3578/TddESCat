# Replay only genuine commands from an original public capture, with the successor unavailable to the chooser.
include("audit_partial_public_queries.jl")

function audit_offers(public,limit)
    game = pinned_source(public)
    previous = nothing
    agenda, memory, service = T.RelationAgenda(),T.InterventionMemory(),T.ServiceRound()
    knowledge = T.OnlineKnowledge()
    search = T.PublicFrontier()
    schedule = T.ExperimentSchedule()
    attempts = Dict{T.PublicActionKey,Int}()
    history = Int[]
    offers = matched = max_interventions = max_relations = 0
    checked = String[]
    each_receipt(public,limit) do current
        if isnothing(previous) || current.observation.action["id"]==0
            previous = current
            empty!(history); push!(history,0)
            return
        end
        prior = previous
        obs = prior.observation
        prefix = prior.event["event_id"]
        scene = T.relation_context(obs)
        decision = T.ranked_public_actions(knowledge,obs,history,attempts,24;
            guard_source=T.GuardQueryFrame(prefix,last(obs.frames)))
        regions = T.receipt_regions(prior)
        clicks = T.intervention_scene(last(obs.frames),decision.groups)
        choices = T.intervention_offers(memory,clicks,obs,decision.ranked,attempts;
            explore=true,goal_learning=true,confirmed_count=length(checked),agenda,groups=decision.groups)
        related = T.relation_experiments(agenda,obs,decision,choices,scene)
        append!(related,T.partition_experiments(agenda,clicks,obs,scene,regions))
        endpoints = T.transition_experiments(agenda,obs,decision,scene)
        max_interventions = max(max_interventions,length(choices))
        max_relations = max(max_relations,length(related))
        base = first(decision.ranked)
        prior_coverage = T.frozen_context_coverage(search,agenda,obs)
        saved_options = deepcopy(search.options)
        frontier=(;search,agenda,observation=obs,decision,context=scene)
        cell = prior_coverage.history
        experiments=T.scheduled_experiments(schedule,decision.ranked,obs.available_actions,prefix;level=obs.levels_completed,history,cell)
        append!(experiments,T.mixed_prefix_experiments(schedule,obs.levels_completed,obs.available_actions,history;cell))
        ticket = T.task_arbitration(base,nothing,choices,related,experiments;program=false,continuing_contact=false,
            conditional=false,object_probes=true,service,endpoint=endpoints,frontier)
        @assert saved_options==search.options && isequal(prior_coverage,T.frozen_context_coverage(search,agenda,obs))
        @assert all(c->any(p->p.source==:intervention && p.action==c.action && p.reason==c.reason,ticket.candidates),choices)
        @assert all(c->any(p->p.source==:experiment && p.action==c.action,ticket.candidates),experiments)
        @assert all(c->any(p->p.source==:relation && p.action==c.action && p.reason==string(c.intent),ticket.candidates),related)
        illegal = [(p.source,p.reason,p.action) for p in ticket.candidates if p.action["id"] ∉ obs.available_actions]
        isempty(illegal) || error("Invalid public proposals at $prefix for $(obs.available_actions): $illegal")
        offers += length(ticket.candidates)
        action = current.observation.action
        if ticket.choice.action==action
            matched += 1
            sample = decision.evaluate_action(action)
            contracts = T.freeze_question_contracts(ticket,sample,prefix,NamedTuple[],ticket.relation_offer)
            result = T.settle_service!(service,merge(ticket,(;contracts)),current.event)
            @assert Set(r.question for r in result.questions)==Set(ticket.served)
        end
        pick = T.executed_intervention(nothing,clicks,action)
        effects = T.observed_effects(prior,current)
        T.observe_intervention!(memory,pick,prior,current,effects;ordinal=length(checked)+1)
        T.observe_relations!(agenda,prior,current,effects,nothing,[],nothing;groups=decision.groups)
        T.record_experiment_prefix!(schedule,obs.levels_completed,obs.available_actions,history,action,current.event["event_id"];cell)
        T.frontier_options!(search,scene,decision.ranked,choices)
        T.frontier_observe!(search,agenda)
        attempts[T.action_key(action)]=get(attempts,T.action_key(action),0)+1
        push!(checked,current.event["event_id"])
        push!(history,action["id"])
        previous=current
    end
    return (;game,ordinary=length(checked),offers,max_interventions,max_relations,matched,checked)
end

for directory in ARGS[2:end]
    audit=audit_offers(directory,parse(Int,first(ARGS)))
    println(T.JSON.json(audit)); flush(stdout)
end
