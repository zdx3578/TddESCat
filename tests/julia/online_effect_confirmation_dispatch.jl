# This is an isolated dispatch integration check. It executes the unchanged
# production run_online! function, real arbitration and confirmation helpers.
# Visual/model/compilation services are explicit test doubles; this does not
# replace a full-dependency or real-game acceptance run.
include("collect_effect_confirmation.jl")

module ConfirmationJSON
    json(value) = repr(value)
end

@eval TddESCat begin
    using SHA
    const JSON = Main.ConfirmationJSON
    const helper_calls = Dict{Symbol,Int}()
    const goal_inputs = Any[]
    called(name) = (helper_calls[name] = get(helper_calls,name,0)+1)
    struct ComputeWorker end
    const unknown_truth = :unknown
    const proven = :proven
    const disproven = :disproven
    content_hash(value) = bytes2hex(sha256(value))
    const PublicActionKey = NTuple{3,Int}
    concrete_action(key::PublicActionKey) = key[1] == 6 ?
        Dict("id"=>key[1],"x"=>key[2],"y"=>key[3]) : Dict("id"=>key[1])
    continuous_scene(a,b) = a.game_id == b.game_id && a.guid == b.guid &&
        a.levels_completed == b.levels_completed && size(last(a.frames)) == size(last(b.frames))
    include(joinpath(@__DIR__,"..","..","julia","TddESCat","src","EffectConfirmation.jl"))
    ExperimentSchedule() = nothing
    InterventionMemory() = nothing
    RelationAgenda() = (;restart=nothing)
    ResponseLearning() = nothing
    MeterContext() = (;bindings=Dict())
    SpatialLearning() = (;)
    VisualControl() = (;resource=nothing,field=nothing,site_entries=Dict(),continuation=nothing)
    mechanism_limits(config) = nothing
    activate_trial_domain!(args...) = nothing
    PublicTrial(args...) = args
    archive_trial!(args...) = Dict()
    persist_relation_certificates!(args...) = nothing
    persist_projection_scopes!(args...) = 0
    summarize_learning!(args...) = String[]
    frozen_knowledge_digest(knowledge) = "frozen-test-knowledge"
    bind_observed_goal(args...) = :known_goal
    goal_truth(args...) = unknown_truth
    relation_context(obs) = string(obs.levels_completed)
    GuardQueryFrame(args...) = nothing
    read_published_stitch(args...) = nothing
    projected_trace(args...) = [nothing]
    remaining_public_actions(rec) = rec.limit-length(rec.calls)
    action_key(action) = (action["id"],get(action,"x",-1),get(action,"y",-1))
    trial_domain(obs) = (obs.game_id,obs.levels_completed,size(last(obs.frames)))
    function programs_for_relations(args...)
        called(:programs_for_relations)
        return Any[]
    end
    function choose_observed_goal_step(rec,knowledge,goal,history,decision,pending,coordinates;kwargs...)
        called(:choose_observed_goal_step)
        push!(goal_inputs,pending)
        return (;item=nothing,cursor=(;node=(;dependencies=Dict())),note=Dict("status"=>"ready"))
    end
    function confirm_goal_step(args...)
        called(:confirm_goal_step)
        return (;status="continue",next=:confirmed_goal_suffix,invalidation=nothing)
    end
    function ranked_public_actions(knowledge,obs,args...;kwargs...)
        called(:ranked_public_actions)
        action = Dict("id"=>length(knowledge.observations) >= 3 ? 2 : 1)
        item = (;action,chosen=nothing,reason="test_baseline",rejected=false,follow=nothing,
            experiment=nothing,projection=nothing,projection_contract=nothing,projection_probe=nothing,
            relation_reads=Any[],role_comparisons=Any[],rank=(3,0))
        return (;ranked=[item],groups=Any[],click_count=0)
    end
    register_evidence_obligation!(args...;kwargs...) = (called(:register_evidence_obligation!); nothing)
    meter_context!(args...;kwargs...) = (called(:meter_context!); nothing)
    active_policy(args...;kwargs...) = (called(:active_policy); nothing)
    autonomous_visual_plan(args...;kwargs...) = (called(:autonomous_visual_plan); nothing)
    spatial_experiment(args...;kwargs...) = (called(:spatial_experiment); nothing)
    bind_relation_reads(args...;kwargs...) = nothing
    advancement_task(args...;kwargs...) = nothing
    policy_task_record(args...;kwargs...) = nothing
    predict_public(args...;kwargs...) = nothing
    observe_intervention!(args...;kwargs...) = nothing
    observe_visual_contact!(args...;kwargs...) = nothing
    observe_spatial!(args...;kwargs...) = nothing
    observe_visual!(args...;kwargs...) = (called(:observe_visual!); nothing)
    policy_task_feedback(args...;kwargs...) = nothing
    advancement_feedback(args...;kwargs...) = nothing
    update_contact_sites!(args...) = NamedTuple[]
    take_site_surveys!(args...) = NamedTuple[]
    function motion_example(before,after;kwargs...)
        return (;event_id=after.event["event_id"],before_id=before.event["event_id"],
            before=last(before.observation.frames),after=last(after.observation.frames))
    end
    function observed_effects(before,after;kwargs...)
        called(:observed_effects)
        return (;event_id=after.event["event_id"],action=after.observation.action,
            effects=Any[],residual=Any[],complete=false)
    end
    public_effect_record(effects) = Dict("event_ref"=>effects.event_id)
    coverage_record(args...) = Dict("qualification"=>"test_unresolved")
    pending_program_jobs(args...) = String[]
    finalize_learning!(args...;kwargs...) = (;publications=String[],pending=String[])
    function close_scorecard!(rec)
        called(:close_scorecard!)
        rec.card_id = nothing
        return nothing
    end

    function load_function(file,name)
        syntax = Meta.parseall(read(file,String))
        terms = Expr[]
        function visit(candidate)
            candidate isa Expr || return
            if candidate.head == :function && candidate.args[1] isa Expr &&
                    candidate.args[1].head == :call && first(candidate.args[1].args) == name
                push!(terms,candidate)
            else
                foreach(visit,candidate.args)
            end
        end
        visit(syntax)
        Core.eval(@__MODULE__,only(terms))
    end
    src = joinpath(@__DIR__,"..","..","julia","TddESCat","src")
    load_function(joinpath(src,"RelationTasks.jl"),:task_arbitration)
    load_function(joinpath(src,"OnlineSession.jl"),:run_online!)
end

function online_confirmation_run(;unknown_at=nothing,metadata_seed=false)
    empty!(TddESCat.helper_calls)
    empty!(TddESCat.goal_inputs)
    store = mktempdir()
    observation = public_observation(Dict("id"=>0))
    event = Dict("event_id"=>"event-0","before_ref"=>nothing,"command_ref"=>"reset",
        "completion"=>"confirmed","action"=>Dict("id"=>0))
    TddESCat.atomic_json(TddESCat.store_path(store,"events","event-0.json"),event)
    function respond(step,action,before)
        value = step <= 2 ? (metadata_seed ? 0 : 1) : 2
        observation = public_observation(action;value)
        return metadata_seed ? merge(observation,(;win_levels=4)) : observation
    end
    rec = TddESCat.Recorder(store,1,observation,"event-0",false,"card",4,
        Dict{String,Int}[],Any[(;event,observation)],respond,unknown_at)
    knowledge = (;active=Any[],programs=Any[:present],policies=Any[],receipt=nothing,
        definition_depths=Dict{String,Int}(),observations=Dict{String,Any}(),
        observed_conditions=Dict(),projections=(;scopes=Dict()))
    config = (;learning=Dict("sequences"=>false,"background_search"=>false,"batch_confirmed_events"=>1000),
        search=Dict("history_lengths"=>[1,2,4],"max_action_coordinates"=>4096),
        planning=Dict("goal"=>"test_goal","autonomous"=>true,"relation_goals"=>false))
    result = TddESCat.run_online!(rec,(;event,observation),config,"test-repository";
        knowledge,frozen=false,backends=Dict{String,TddESCat.ComputeWorker}())
    return (;rec,result)
end

@testset "Production online loop preserves pending goal and suspends candidate consumption" begin
    rec,result = online_confirmation_run()
    @test getindex.(rec.calls,"id") == [1,1,1,2]
    @test TddESCat.goal_inputs == [nothing,:confirmed_goal_suffix]
    @test result.actions == 4
    @test result.effect_confirmations.completed == 1
    @test TddESCat.helper_calls[:ranked_public_actions] == 4
    @test TddESCat.helper_calls[:observed_effects] == 4
    @test TddESCat.helper_calls[:observe_visual!] == 4
    for name in (:choose_observed_goal_step,:autonomous_visual_plan,:spatial_experiment,
            :programs_for_relations,:active_policy,:confirm_goal_step)
        @test TddESCat.helper_calls[name] == 2
    end
    @test decision(rec,2)["reason"] == "confirm_changed_action"
    @test decision(rec,3)["reason"] == "confirm_changed_action"
    @test !haskey(decision(rec,2),"policy")
    @test !haskey(decision(rec,3),"policy")
    @test decision(rec,2)["repeat_confirmation"]["ordinal"] == 1
    @test decision(rec,3)["repeat_confirmation"]["ordinal"] == 2
    @test group(rec)["confirmed_repeats"] == 2
    @test decision(rec,2)["effect_comparison"]["stage"] == "repeat"
    @test decision(rec,3)["effect_comparison"]["stage"] == "repeat"
    third = TddESCat.read_json(TddESCat.store_path(rec.store,"checks",TddESCat.command_id(3) * ".json"))
    @test third["effect_comparison"]["judgments"] == ["no_change","different"]
    @test third["effect_comparison"]["repeats"] == 2
end

@testset "Production online loop stops on an unknown confirmation" begin
    rec,result = online_confirmation_run(;unknown_at=2)
    @test getindex.(rec.calls,"id") == [1,1]
    @test result.actions == 1
    @test result.effect_confirmations.unfinished == 1
    @test TddESCat.goal_inputs == [nothing]
    @test TddESCat.helper_calls[:observed_effects] == 1
    @test group(rec)["confirmed_repeats"] == 0
    @test group(rec)["reason"] == "outcome_unknown"
    @test group(rec)["blocked_command"] == TddESCat.command_id(2)
end

@testset "Metadata-only change retains a single owner without a response series" begin
    rec,result = online_confirmation_run(;metadata_seed=true)
    @test getindex.(rec.calls,"id") == [1,1,1,2]
    @test result.effect_confirmations.completed == 1
    @test !haskey(decision(rec,2),"effect_comparison")
    @test !haskey(decision(rec,3),"effect_comparison")
    @test !haskey(decision(rec,4),"repeat_confirmation")
    @test group(rec)["confirmed_repeats"] == 2
end
