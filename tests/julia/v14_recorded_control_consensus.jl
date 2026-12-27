# Compare the control gate with exhaustive checks of forecasts grounded in original receipts.
using TddESCat
import TOML
const T = TddESCat

function recorded_consensus(public)
    source = T.read_json(joinpath(public,"arc-source.json"))
    source["environment"] == "official_offline_http" || error("Expected an original public session")
    entries = T.recover_run(T.RunStore(public);read_only=true)
    all(e->e.observation.game_id==source["game_id"],entries) || error("Game identity mismatch")
    config = TOML.parsefile(joinpath(@__DIR__,"../../config/v14_public25.toml"))
    search = config["search"]
    limits = (;context_radii=Tuple(search["context_radii"]),history_lengths=Tuple(search["history_lengths"]),
        allow_full_frame=search["allow_full_frame_context"],association=get(config["learning"],"association",false),
        guard_work=get(search,"guard_work_per_receipt",nothing))
    context = T.MeterContext()
    trials = T.PublicTrial[]
    trained = NamedTuple[]
    history = Int[]
    checked = disputed = 0
    for (before,after) in zip(entries,Iterators.drop(entries,1))
        obs = before.observation
        action = after.observation.action
        if action["id"] == 0 || obs.levels_completed!=after.observation.levels_completed
            empty!(trained); empty!(trials); empty!(history)
            context = T.MeterContext()
            continue
        end
        frame = last(obs.frames)
        groups = T.public_components(frame)
        forecasts = NamedTuple[]
        predictions = NamedTuple[]
        for entry in trained
            rule = entry.rule
            action["id"]==rule.action_id || continue
            active = T.fit_joint_condition(rule,trials,limits)
            chosen = T.candidate_evaluation(active,frame,groups,T.enclosure_pairs(groups),action,history;
                meters=collect(values(context.bindings)))
            claims = T.frozen_effect_queries(active,chosen,frame,history,before.event["event_id"],Dict();
                source=before.event["event_id"],transients=nothing,origin=entry.output,source_frame=entry.frame)
            push!(forecasts,(;claims))
            for q in claims
                q.holds===true && !isnothing(q.value) && push!(predictions,(expected=Dict(q.channel=>q.value),))
            end
        end
        wanted = Set{String}()
        for choice in predictions, (channel,value) in choice.expected
            rivals = (q for group in forecasts for q in group.claims if q.channel==channel)
            any(q -> isnothing(q.holds) ? q.semantics==:total :
                !isequal(q.holds,isequal(value,q.value)),rivals) && push!(wanted,channel)
        end
        actual = T.disputed_control_channels(predictions,forecasts)
        @assert actual == wanted == T.disputed_control_channels(reverse(predictions),reverse(forecasts))
        if !isnothing(T.NativeActionCategory.CHANNEL[])
            offers=[(;item...,model=string(i)) for (i,item) in enumerate(predictions)]
            for compose in (false,true)
                rows=reverse(offers)
                decision=T.public_support!(rows,reverse(forecasts),identity,compose,action["id"])
                @assert Set(k for (k,v) in decision.sections if v<=0)==wanted
                eligible=compose && !isempty(wanted) ? NamedTuple[] :
                    filter(s->isdisjoint(keys(s.expected),wanted),offers)
                sort!(eligible;by=s->s.model)
                @assert isequal(decision.chosen,isempty(eligible) ? nothing : first(eligible))
            end
        end
        checked += length(predictions)
        disputed += length(actual)
        output = T.observed_effects(before,after;meters=context)
        sample = T.motion_example(before,after;history)
        push!(trials,T.PublicTrial(sample,action,output))
        isempty(output.effects) || push!(trained,(rule=T.observed_joint_model(output,frame,sample.after;
            before_groups=groups),output,frame))
        push!(history,action["id"])
    end
    return (;game=source["game_id"],checked,disputed)
end

isempty(ARGS) && error("Provide original public receipt directories")
reports = if first(ARGS)=="--native"
    popfirst!(ARGS)
    T.NativeActionCategory.with_backend(T.NativeActionCategory.contract()) do
        recorded_consensus.(ARGS)
    end
else
    recorded_consensus.(ARGS)
end
foreach(println,reports)
any(r -> r.disputed>0,reports) || error("The input did not exercise competing control outcomes")
