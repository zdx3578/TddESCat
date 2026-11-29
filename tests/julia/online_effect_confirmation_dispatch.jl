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
        knowledge.controlled_absence && return (;item=nothing,cursor=nothing,note=nothing)
        return (;item=nothing,cursor=(;node=(;dependencies=Dict())),note=Dict("status"=>"ready"))
    end
    function confirm_goal_step(args...)
        called(:confirm_goal_step)
        return (;status="continue",next=:confirmed_goal_suffix,invalidation=nothing)
    end
    function ranked_public_actions(knowledge,obs,args...;kwargs...)
        called(:ranked_public_actions)
        observed = length(knowledge.observations)
        id = knowledge.controlled_absence ? (3 <= observed <= 5 ? 2 : 1) :
            observed >= knowledge.switch_after ? 2 : 1
        action = Dict("id"=>id)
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

function online_confirmation_run(;unknown_at=nothing,metadata_seed=false,transient_shape=false,
                                 controlled_absence=false,metadata_refutation=false)
    empty!(TddESCat.helper_calls)
    empty!(TddESCat.goal_inputs)
    store = mktempdir()
    observation = public_observation(Dict("id"=>0))
    event = Dict("event_id"=>"event-0","before_ref"=>nothing,"command_ref"=>"reset",
        "completion"=>"confirmed","action"=>Dict("id"=>0))
    TddESCat.atomic_json(TddESCat.store_path(store,"events","event-0.json"),event)
    function respond(step,action,before)
        if controlled_absence || metadata_refutation
            frame = fill(UInt8(0),2,2)
            if step <= 3
                pulse = copy(frame)
                pulse[1,1] = 1
                return public_observation(action;frames=[pulse,frame])
            end
            frame[2,2] = 1
            frames = if metadata_refutation && step == 11
                pulse = copy(frame)
                pulse[1,1] = 1
                [pulse,frame]
            else
                [frame]
            end
            observation = public_observation(action;frames)
            return metadata_refutation && step >= 10 ? merge(observation,(;win_levels=4)) : observation
        end
        if transient_shape
            frames = step == 1 ? [fill(UInt8(0),2,2),fill(UInt8(0),3,3),fill(UInt8(0),2,2)] :
                [fill(UInt8(0),2,2)]
            return public_observation(action;frames)
        end
        value = step <= 2 ? (metadata_seed ? 0 : 1) : 2
        observation = public_observation(action;value)
        return metadata_seed ? merge(observation,(;win_levels=4)) : observation
    end
    limit = metadata_refutation ? 13 : controlled_absence ? 10 : 4
    rec = TddESCat.Recorder(store,1,observation,"event-0",false,"card",limit,
        Dict{String,Int}[],Any[(;event,observation)],respond,unknown_at)
    knowledge = (;active=Any[],programs=Any[:present],policies=Any[],receipt=nothing,
        definition_depths=Dict{String,Int}(),observations=Dict{String,Any}(),
        observed_conditions=Dict(),projections=(;scopes=Dict()),switch_after=transient_shape ? 1 : 3,
        controlled_absence=controlled_absence || metadata_refutation)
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
    second = TddESCat.read_json(TddESCat.store_path(rec.store,"checks",TddESCat.command_id(2) * ".json"))
    third = TddESCat.read_json(TddESCat.store_path(rec.store,"checks",TddESCat.command_id(3) * ".json"))
    @test second["effect_comparison"]["status"] == "confirmation_without_study"
    @test third["effect_comparison"]["status"] == "confirmation_without_study"
    @test second["effect_comparison"]["actual"]["changed"] == false
    @test third["effect_comparison"]["actual"]["changed"] == true
    @test isnothing(second["effect_comparison"]["conditional_result"])
    @test isnothing(third["effect_comparison"]["conditional_result"])
end

@testset "Transient observation-domain change ends both confirmation components" begin
    # Defensive controller-boundary fixture: public protocol decoding normally
    # rejects mixed frame shapes before they reach this dispatch layer.
    rec,result = online_confirmation_run(;transient_shape=true)
    first_check = TddESCat.read_json(TddESCat.store_path(rec.store,"checks",TddESCat.command_id(1) * ".json"))
    @test first_check["repeat_confirmation"]["status"] == "interrupted"
    @test first_check["repeat_confirmation"]["reason"] == "observation_domain_changed"
    @test first_check["repeat_confirmation"]["confirmed_repeats"] == 0
    @test first_check["effect_comparison"]["status"] == "scene_boundary"
    @test getindex.(rec.calls,"id") == [1,2,2,2]
    @test all(!haskey(decision(rec,step),"repeat_confirmation") for step in 2:4)
    @test all(!haskey(decision(rec,step),"effect_comparison") for step in 2:4)
    @test all(decision(rec,step)["reason"] == "test_baseline" for step in 2:4)
    @test result.effect_confirmations.groups == 1
    @test result.effect_confirmations.completed == 0
    @test result.effect_confirmations.unfinished == 1
    @test group(rec)["remaining"] == 2
end

@testset "A real one-condition no-change trial receives exactly two core confirmations" begin
    # ACTION1 first produces a reversible pulse at (0,0). After its confirmations,
    # ACTION2 changes only (1,1), outside that response footprint. The real
    # comparison component finds the one-condition ACTION1 test, whose response
    # is now absent; neither the proposal nor the confirmation group is injected.
    rec,result = online_confirmation_run(;controlled_absence=true)
    @test getindex.(rec.calls,"id") == [1,1,1,2,2,2,1,1,1,1]
    @test decision(rec,7)["effect_comparison"]["stage"] == "one_condition"
    @test decision(rec,7)["effect_comparison"]["condition"]["pixels"] == 1
    @test !haskey(decision(rec,7),"repeat_confirmation")
    absence = TddESCat.read_json(TddESCat.store_path(rec.store,"effect-confirmations","event-7.json"))
    @test absence["trigger"] == "controlled_absence"
    @test absence["confirmed_repeats"] == 2
    @test absence["remaining"] == 0
    @test absence["status"] == "completed"
    @test all(!observation["changed"] for observation in absence["observations"])
    @test decision(rec,8)["repeat_confirmation"]["ordinal"] == 1
    @test decision(rec,9)["repeat_confirmation"]["ordinal"] == 2
    @test all(decision(rec,step)["reason"] == "confirm_changed_action" for step in 8:9)
    @test !haskey(decision(rec,10),"repeat_confirmation")
    last_confirmation = TddESCat.read_json(TddESCat.store_path(rec.store,"checks",TddESCat.command_id(9) * ".json"))
    @test last_confirmation["effect_comparison"]["judgments"] == ["same_no_change","same_no_change"]
    @test decision(rec,10)["controlled_response"]["expected"]["changed"] == false
    last_check = TddESCat.read_json(TddESCat.store_path(rec.store,"checks",TddESCat.command_id(10) * ".json"))
    @test last_check["effect_comparison"]["conditional_result"]["verdict"] == "same_no_change"
    @test result.effect_confirmations.groups == 3
    @test result.effect_confirmations.completed == 3
    @test TddESCat.recover_effect_confirmations!(rec.store,rec.entries).completed == 3
end

@testset "Metadata-only confirmations verify and withdraw an existing controlled prediction" begin
    rec,result = online_confirmation_run(;metadata_refutation=true)
    @test getindex.(rec.calls,"id") == [1,1,1,2,2,2,1,1,1,1,1,1,1]
    @test decision(rec,10)["controlled_response"]["expected"]["changed"] == false
    @test !haskey(decision(rec,10),"repeat_confirmation")
    @test decision(rec,11)["repeat_confirmation"]["ordinal"] == 1
    @test decision(rec,11)["controlled_response"]["expected"]["changed"] == false
    @test !haskey(decision(rec,11),"effect_comparison")
    counterexample = TddESCat.read_json(TddESCat.store_path(rec.store,"checks",TddESCat.command_id(11) * ".json"))
    @test counterexample["effect_comparison"]["status"] == "confirmation_without_study"
    @test counterexample["effect_comparison"]["actual"]["changed"] == true
    @test counterexample["effect_comparison"]["conditional_result"]["verdict"] == "different"
    @test counterexample["effect_comparison"]["conditional_result"]["pairs"] == ["event-7"]
    @test decision(rec,12)["repeat_confirmation"]["ordinal"] == 2
    @test !haskey(decision(rec,12),"controlled_response")
    @test !haskey(decision(rec,12),"effect_comparison")
    @test !haskey(decision(rec,13),"controlled_response")
    @test !haskey(decision(rec,13),"repeat_confirmation")
    @test result.effect_confirmations.groups == 4
    @test result.effect_confirmations.completed == 4
    @test result.effect_confirmations.unfinished == 0
end
