# Run directly with one or more immutable official public session directories.
using TddESCat
const TC = TddESCat

function check_measurements(public)
    source = TC.read_json(joinpath(public, "arc-source.json"))
    source["environment"] == "official_offline_http" || error("Expected an official public receipt archive")
    entries = TC.recover_run(TC.RunStore(public); read_only=true)
    all(e -> e.observation.game_id == source["game_id"], entries) || error("Game identity mismatch")
    context = TC.MeterContext()
    trials = TC.PublicTrial[]
    rules = TC.JointMechanism[]
    partial = measured = stable = ambiguous = 0
    for (before, after) in zip(entries, Iterators.drop(entries, 1))
        after.observation.action["id"] == 0 && continue
        effect = TC.observed_effects(before, after; meters=context)
        sample = TC.motion_example(before, after)
        trial = TC.PublicTrial(sample, after.observation.action, effect)
        push!(trials, trial)
        groups = TC.public_components(sample.before)
        meters = TC.trial_meters(effect)
        for rule in rules
            rule.action_id == trial.action["id"] || continue
            selected = TC.evaluate_joint_rule(rule, sample.before, groups, TC.enclosure_pairs(groups), trial.action; meters)
            questions = TC.measurement_trials(rule, selected.fragments)
            expected = filter(p -> !isnothing(p) && p.family in (:count,:measurement) && (!isempty(p.images) || !isempty(p.numeric_obligations.missing) || !isempty(p.numeric_obligations.indistinguishable)), selected.fragments)
            @assert length(questions) == length(expected)
            for (question, part) in zip(questions, expected)
                if part.family==:measurement
                    @assert question.instance == TC.meter_identity(part.binding)
                    @assert question.input == TC.read_meter(sample.before,part.binding)
                else
                    @assert question.instance == part.operand.instance
                    @assert question.input == length(part.operand.members)
                    @assert all(member->member in groups,part.operand.members)
                end
                @assert Set(a.value for a in question.alternatives) == Set(a.value for a in part.images)
                measured += 1
                ambiguous += length(unique(a.value for a in part.images)) > 1
            end
            updated = TC.refine_measurement_scope(rule, trials)
            for model in updated.effects
                model.family == :measurement || continue
                @assert allunique(r.event for r in model.readings)
                for row in model.readings
                    original = only(t for t in trials if t.sample.event_id == row.event)
                    @assert (row.before, row.after) == (TC.read_meter(original.sample.before, model.measurement),
                        TC.read_meter(original.sample.after, model.measurement))
                    stable += row.before == row.after && row.event == sample.event_id
                end
                if TC.meter_identity(model.measurement) in effect.uncertain_meters
                    @assert all(r -> r.event != sample.event_id, model.readings)
                end
            end
        end
        isempty(effect.effects) || push!(rules, TC.observed_joint_model(effect, sample.before, sample.after))
        # Include the final pre-dispatch ranking, where a missing port previously
        # aborted the chooser before it could record another command.
        candidates = TC.public_action_candidates(after.observation, 64)
        for action in candidates.actions, rule in rules
            rule.action_id == action["id"] || continue
            selected = TC.evaluate_joint_rule(rule, sample.after, candidates.groups, candidates.enclosure,
                action; meters=collect(values(context.bindings)))
            any(isnothing, selected.fragments) || continue
            partial += 1
            questions = TC.measurement_trials(rule, selected.fragments)
            expected = filter(p -> !isnothing(p) && p.family in (:count,:measurement) && (!isempty(p.images) || !isempty(p.numeric_obligations.missing) || !isempty(p.numeric_obligations.indistinguishable)), selected.fragments)
            @assert getproperty.(questions, :instance) == getproperty.(expected, :instance)
        end
    end
    return (;game=source["game_id"], receipts=length(entries), partial, measured, stable, ambiguous)
end

isempty(ARGS) && error("Provide a real public session directory")
for public in ARGS
    println(check_measurements(public))
end
