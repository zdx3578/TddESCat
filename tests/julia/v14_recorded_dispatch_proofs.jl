# Run the production chooser on original prefixes using an actual E-Stitch publication.
include("audit_partial_public_queries.jl")

function published_prior(directory, limits)
    pinned_source(directory)
    events = T.recover_run(T.RunStore(directory);read_only=true)
    indexed = Dict(e.event["event_id"]=>e for e in events)
    knowledge = T.OnlineKnowledge()
    T.replay_effects!(knowledge.observations,[events])
    history = Int[]
    for (before,after) in zip(events,Iterators.drop(events,1))
        isempty(history) && push!(history,before.observation.action["id"])
        action = after.observation.action
        if action["id"]==0
            empty!(history)
        else
            ref = after.event["event_id"]
            push!(knowledge.trials,T.PublicTrial(T.motion_example(before,after;history),action,knowledge.observations[ref]))
        end
        push!(history,action["id"])
    end
    jobs = joinpath(directory,"learning")
    for job in sort(readdir(jobs;join=true))
        file = joinpath(job,"assessment.json")
        isfile(file) && isfile(joinpath(job,"observations.json")) || continue
        review = T.read_json(file)
        haskey(review,"publication") || continue
        published = T.read_published_stitch(joinpath(directory,"publication");publication=review["publication"])
        batch = T.read_json(joinpath(job,"batch.json"))
        pairs = [(indexed[a],indexed[b]) for (a,b,_) in batch["inputs"]]
        corpus = T.relation_corpus(pairs;observations=knowledge.observations)
        append!(knowledge.rules,T.read_joint_mechanisms(published,corpus,pairs))
    end
    isempty(knowledge.rules) && error("No verified public effect publication")
    knowledge.active = [T.fit_joint_condition(r,knowledge.trials,limits;knowledge) for r in knowledge.rules]
    return knowledge
end

function dispatch_audit(prior, directory, limit)
    game = pinned_source(directory)
    settings = T.mechanism_limits(T.load_run_config(joinpath(ROOT,"config/v14_public25.toml")))
    knowledge = published_prior(prior,settings)
    history, seen, service = Int[],Dict{T.PublicActionKey,Int}(),T.ServiceRound()
    meters = T.MeterContext()
    prefix = nothing
    matches = proofs = closures = abstentions = 0
    next_actions = NamedTuple[]
    each_receipt(directory,limit) do current
        if isnothing(prefix) || current.event["action"]["id"]==0
            prefix = current
            empty!(history); push!(history,0)
            return
        end
        obs = prefix.observation
        ref = prefix.event["event_id"]
        source = T.GuardQueryFrame(ref,last(obs.frames))
        decision = T.ranked_public_actions(knowledge,obs,history,seen,64;
            guard_source=source,meters=collect(values(meters.bindings)))
        isempty(decision.ranked) && return
        row = first(decision.ranked)
        award = T.task_arbitration(row,nothing,nothing,nothing,nothing;program=false,
            continuing_contact=false,conditional=!isnothing(row.follow),object_probes=false,service,
            contrast=filter(r->r.separation>0,decision.ranked))
        picked = only(filter(r->r.action==award.choice.action,decision.ranked))
        adopted = T.adopted_control_proofs(award.choice,picked,ref,nothing,nothing)
        before = Set(keys(service.pending))
        contracts = T.freeze_question_contracts(award,picked,ref,adopted,nothing)
        actual_action = current.event["action"]
        if picked.action == actual_action
            matches += 1
        end
        output = T.observed_effects(prefix,current;meters)
        sample = T.motion_example(prefix,current;history)
        actual_item = decision.evaluate_action(actual_action)
        checks = T.settle_effect_queries!(knowledge,actual_item.forecasts,sample.after,output,T.public_components(sample.after);
            boundary=T.receipt_query_boundary(obs,current.observation))
        if picked.action == actual_action
            after = T.settle_service!(service,merge(award,(;contracts)),current.event;checks)
            @assert Set(after.before)==before && Set(after.after)==Set(keys(service.pending))
            @assert Set(c.question for c in contracts)==Set(r.question for r in after.questions)
            @assert all(p->p.before_ref==ref && p.action==actual_action && any(q->q.query_ref==p.query_ref,checks),adopted)
            T.settle_service!(service,merge(award,(;contracts)),current.event;checks)
            @assert Set(after.after)==Set(keys(service.pending))
            proofs += length(adopted)
            closures += count(r->r.status==:resolved,after.questions)
            abstentions += count(r->r.status==:pending,after.questions)
        end
        if T.trial_domain(obs)==T.trial_domain(current.observation)
            knowledge.observations[current.event["event_id"]]=output
            T.archive_trial!(knowledge,T.PublicTrial(sample,actual_action,output),settings)
        end
        push!(next_actions,(;before=ref,selected=picked.action,actual=actual_action,adopted=length(adopted)))
        seen[T.action_key(actual_action)] = 1+get(seen,T.action_key(actual_action),0)
        push!(history,actual_action["id"])
        prefix = current
    end
    @assert matches>0 && closures+abstentions>=matches
    println(T.JSON.json((;game,prior=abspath(prior),matches,proofs,closures,abstentions,next_actions)))
end

dispatch_audit(ARGS[1],ARGS[2],parse(Int,ARGS[3]))
