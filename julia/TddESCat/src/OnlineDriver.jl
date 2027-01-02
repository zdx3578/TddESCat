# The orchestration loop dispatches hundreds of independent, optional services.
# Compile this loop without walking their full call graphs before the first
# receipt. Each service keeps the package's normal inference and optimization.
module OnlineDriver
Base.Experimental.@compiler_options infer=false optimize=0

import ..TddESCat
using ..TddESCat: GeneratedRoutes
using ..TddESCat: freeze_generated_methods
using ..TddESCat: unsent_revisions, resolve_response_round, preview_operational, freeze_response_commitment, verify_response_prefix
using ..TddESCat: GeneratedReads, freeze_generated_reads, generated_prediction_pair, freeze_portfolio
using ..TddESCat: recover_positions!, position_readout, retire_trial_memos!
using ..TddESCat: revisit_projection, prepare_response_prefix!, admit_response_roles, freeze_response_domain
using ..TddESCat: NativeActionCategory, AdjacentEffects, adjacent_selection, ranking_input, adjacent_commitment, CommonControl, COMMON_ACTION_VERSION
using ..TddESCat: bind_self_forecast!, bind_read_generation, bind_member_journal!, open_member_command!, record_member_decision!
using ..TddESCat: bind_effect_completion!
using ..TddESCat: record_effect_task!, effect_menu, bind_effect_menu, EFFECT_CONSTRUCTION_VERSION
using ..TddESCat: blocked_goal_reason, register_dispatch!, seal_dispatch_inventory!, read_repaint_precedent, click_withdrawal, cognitive_run_protocol, cognitive_run_record
using ..TddESCat: policy_confirmation_snapshot, check_policy_sources
using ..TddESCat: project_operator, projection_modifier, regulate_operator, ProjectionCache
using ..TddESCat: regulation_research, regulation_offer, regulation_intervention
using ..TddESCat: OperatorMonitor, paired_operator_judgment, primitive_experiments, bind_operator_probes!, timing_experiment, timing_initial, OPERATOR_MONITOR_VERSION
using ..TddESCat: bind_slot_probes!, SLOT_PROBE_VERSION, bind_pulse_probes!, bind_guide_probes!, PERMUTATION_PLAN_VERSION
using ..TddESCat: TEMPORAL_INPUT_VERSION, NUMERIC_HISTORY_VERSION, METER_GOAL_VERSION
using ..TddESCat: ENDPOINT_HISTORY_VERSION, PREFIX_HISTORY_VERSION, register_click_query!, freeze_receipt_dimensions, measured_response_operator, RESPONSE_OPERATOR_VERSION, slot_source_seal, slot_route_sources, QUERY_ROLE_VERSION, query_batch, query_experiments!, query_requires_endpoint, freeze_query_batch, ACTIVE_EXECUTION, ExecutionTrace, execution_stage!, arbitration_phase!,
    joint_method_state, joint_method_offer!, freeze_joint_method, joint_method_reads,
    BindingMethodState, binding_probe_index!, CognitiveEpoch, ComputeWorker, EffectComparisons, ExperimentSchedule, FrontierBranchRoute, GoalCursor,
    GuardQueryFrame, InterventionClosure, InterventionMemory, JSON, MeterContext, OnlineKnowledge,
    ProgramCursor, ProgramRankingRoot, ProjectedState, PublicFrontier, PublicPreparation, RelationAgenda, RelationPredicate,
    PublicActionKey, ResponseLearning, ServiceRound, SpatialLearning, Truth, VisualControl, abstraction_followup, action_key,
    activate_trial_domain!, screen_control_grants!, active_id, active_policy,
    active_window_construction_request, active_window_history_request, add_response_prediction,
    adopted_control_proofs, advancement_task, append_forecast_reads!, append_live_projection_reads!,
    atomic_json, attach_phase_response, available_window_requests, bind_observed_goal,
    bind_public_goal_commands!, bind_relation_reads, bind_transition_trials, binding_view,
    parent_checkpoint_timing, certified_condition_change, checkpoint_cognition!, choose_observed_goal_step, circuit_change_process,
    has_pending_count, restore_count_identities!, claim_definitions, forecast_claims, route_role_readouts!, freeze_family_searches!,
    circuit_comparison_receipt, circuit_design_scores, circuit_information_proposals, click_binding_view,
    information_design, comparable_information_scores,
    close_confirmation_boundary!, close_scorecard!, cognitive_build, collect_history_model!,
    collect_online_job!, command_id, compact_effect_prediction, comparable_circuit_design_scores,
    comparison_record, compile_sequence_corpus, confirmation_distinction_reader, confirmed_history_read,
    construction_observation_offers, contact_goal_domain, content_hash, context_transfer_offers,
    control_observation_forecasts, control_refutation, control_use_context, controlled_response,
    current_program_step, delayed_history_offers, discovery_offers, dispatch_cognitive_action!,
    dispatch_proofs, disproved_projection, disproven, effect_choice_rechecks, effect_preparation_offers,
    effect_preparation_reads, endpoint_preparation_note, evaluate_circuit_designs, executed_intervention,
    experiment_entry, experiment_event, failure_retry!, family_control, finalize_learning!, finish_startup!,
    frame_key, freeze_circuit_prediction, freeze_construction_use_lineage, freeze_control_use,
    CONFIRMATION_SOURCE_VERSION, SCOPED_USE_VERSION, freeze_scoped_uses, attach_scoped_history!, finalize_scoped_uses!,
    UNCLAIMED_VERSION, OBSERVATION_SERVICE_VERSION, pending_observations, served_observations, member_forecast, member_reads, frontier_forecast, frontier_reads, freeze_exact_response,
    freeze_control_uses, freeze_spatial_replications!, freeze_effect_choice_adoptions, freeze_effect_values!, freeze_history_prediction,
    freeze_parent_predictions, freeze_policy_inputs, freeze_prefix_responses, freeze_program_probe,
    freeze_action_opportunities, freeze_question_contracts, freeze_residual_omissions, frontier_preparation, frontier_preparation_reads,
    frozen_click_domain, frozen_context_coverage, frozen_effect_alternatives, frozen_effect_primary,
    frozen_knowledge_digest, goal_control_use, goal_history_width, goal_producer_batch, goal_program,
    GoalProducerAudit, goal_producer_record, register_goal_program!, goal_program_record, goal_query_record, goal_truth, guard_leaves, has_pending_effect_choices,
    history_dispatch_ticket, history_experiment, history_preparation_reads, history_program_offer,
    inner_predicate, interrupt_effect_confirmation!, intervention_offers, intervention_record,
    intervention_scene, learned_advancement, load_learning_input, may_retry_visual_attempt!,
    mechanism_limits, meter_context!, mixed_prefix_experiments, next_effect_comparison,
    next_effect_definition_prefix!, record_count_plan!, settle_computation_plan!, next_program_corpus, open_effect_questions, open_repair_offers,
    output_distinction_comparison, output_distinction_proposals, output_observation, partition_experiments,
    peek_visual_plan, pending_learning_work, pending_program_jobs, persist_effect_confirmation!,
    persist_pending_confirmation!, persist_projection_scopes!, persist_sequence_corpus,
    phase_response_reader, planned_contact_step, policy_interface_gap, policy_task_record, predicate_record,
    predict_public, prepare_effect_learning!, prepare_policy_learning!, prepare_program_learning!,
    prepare_relation_learning!, prepare_relation_tests, program_application, program_attempt_key,
    program_binding_offers, program_cohort_ledger, program_corpus_key, program_establishes_goal,
    program_execution_ref, program_input, program_interface_probe, program_interface_read,
    program_numeric_contract, program_numeric_probes, program_prepares_contact, program_relation_contract,
    program_repair_guards, program_repair_offers, program_repair_ready, program_use_scope,
    programs_for_relations, projected_contract, projected_distinction_marker, projected_effect_proofs,
    projected_receipt_dependencies, projected_receipt_goal,
    projected_refutation_event, projected_support_reads!, projected_trace, projection_allowed,
    projection_record, projection_review_reads, propose_condition_plan, prospective_effect_claim_keys,
    proven, public_budget_available, public_goal_offers, public_goal_recheck, public_preparations,
    publish_receipt_regions!, qualified_history_read, ranked_public_actions, rank_public!, selected_scalar_supplement!, raw_cognitive_experiment,
    read_json, read_published_stitch, rebound_effect_preparation, receipt_action_item,
    receipt_dispatch_inputs, receipt_successor_readers, recheck_condition_plan, record_startup_point!,
    recovery_reads, refresh_visual_facts!, register_evidence_obligation!, relation_condition_view,
    relation_context, relation_experiments, relation_policy_choice, relation_prediction,
    relation_task_record, remaining_public_actions, repeat_confirmation_candidate!, reset!,
    residual_omission_probe, response_artifact_refs, response_digest, restore_online_job,
    restore_response_artifacts!, resume_closed_source_fits!, resume_public_goal,
    save_learning_input, scheduled_experiments, semantic_hash, service_response_fitting!,
    vary_spatial_probe, stationary_opportunity, settle_cognitive_reset!, scope_contact_probe, bind_contact_trial, spatial_control_use, spatial_control_services, metered_spatial_use, metered_prefix, eligible_metered_prefix!, spatial_experiment, spatial_probe_contract,
    start_effect_confirmations!, start_policy_synthesis, store_path, summarize_learning!,
    sync_support_language!, take_site_surveys!, task_arbitration, terminal_residual_omission_route,
    timed_dispatch_exception, train_program_corpus!, transition_experiments,
    typed_prediction_training_reader, unknown_truth, visual_exhaustion_proven, wait_worker,
    write_public_decision, freeze_relation_reads!

# The wire contains available facts, never a pre-selected list of tasks.
# These two orders are part of the public_domain protocol.
const CONTROLLER_INPUTS=(:composing,:visual,:continuation,:program,:policy,:confirmation,
    :common,:primitive,:operator,:monitor,:slot,:information,:circuit,:goal_batch,:recursive,:family)
const CONTROLLER_TASKS=(:unlocked,:objects,:primitive,:common,:slots,:pulse,:monitor,
    :positions,:information,:circuit,:producer,:discovery,:families)

function public_tasks(menu,facts)
    keys(facts)==CONTROLLER_INPUTS && all(x->x isa Bool,facts) || error("Unbound public services")
    worker=NativeActionCategory.CHANNEL[]
    isnothing(worker) && error("Live controller without GAP")
    request=IOBuffer()
    println(request,length(menu))
    println(request,"-5 ",length(facts)," 0 0 0 0 0")
    println(request,join(menu,' '))
    println(request,join(Int.(Tuple(facts)),' '))
    codes=NativeActionCategory.exchange(worker,request,"public_domain")
    length(codes)==length(CONTROLLER_TASKS) && all(x->-18<=x<=18,codes) ||
        error("Incomplete controller response")
    blocked=NamedTuple{CONTROLLER_TASKS}(Tuple(codes))
    allow=map(iszero,blocked)
    (;allow,proof=(;version=1,menu=collect(menu),facts,blocked))
end

cursor_inputs(continuation,program,policy)=(;continuation=!isnothing(continuation),
    program=!isnothing(program),policy=!isnothing(policy))

function controller_inputs(composing,visual,cursors,confirmation,session,backends,recursive)
    (;composing,visual=!isnothing(visual),cursors...,confirmation=!isnothing(confirmation),
        common=get(session,"common_action_version",0)==COMMON_ACTION_VERSION,
        primitive=get(session,"primitive_probe_version",0)===1,
        operator=get(session,"response_operator_version",0)===RESPONSE_OPERATOR_VERSION,
        monitor=get(session,"operator_monitor_version",0)===OPERATOR_MONITOR_VERSION,
        slot=get(session,"slot_probe_version",0)===SLOT_PROBE_VERSION,
        information=get(session,"information_route_version",0)==1,
        circuit=haskey(backends,"circuit_query"),goal_batch=get(session,"goal_batch_version",0)==1,
        recursive=recursive>=1,family=get(session,"family_audit_version",0)==1)
end

# The action ticket's world projection is consumed by check_projection!
# after dispatch. Operator rates belong exclusively to the frozen judgment.
function regulate_dispatch!(lookup,record,monitor,epoch)
    judgment=project_operator(lookup,monitor,record["operator_judgment"],record["response_operator"],epoch)
    record["operator_judgment"]=regulate_operator(monitor,judgment)
    return nothing
end

# Before a relation, response or spatial experiment creates the first prediction,
# no forecast has carried the selected plan's shared evidence into the payload.
function freeze_late_plan_reads!(prediction,plan_reads)
    isnothing(prediction) || isempty(plan_reads) || union!(prediction.payload["event_reads"],plan_reads)
    return prediction
end

function run_online_recorded!(rec, entry, config, repo_root; session_contract, kwargs...)
    get(session_contract,"execution_trace_version",0)==1 ||
        return run_traced!(rec,entry,config,repo_root;session_contract,kwargs...)
    Base.ScopedValues.with(ACTIVE_EXECUTION=>ExecutionTrace(rec.store)) do
        execution_stage!("startup",rec)
        try
            result=run_traced!(rec,entry,config,repo_root;session_contract,kwargs...)
            execution_stage!("closed")
            result
        catch err
            execution_stage!(err isa InterruptException ? "cancelled" : "failed")
            rethrow()
        end
    end
end

function run_traced!(rec, entry, config, repo_root; session_contract,knowledge=OnlineKnowledge(), frozen=false,
                     visual_state=nothing, backends=Dict{String,ComputeWorker}(),restored=nothing)
    record_startup_point!()
    attempts = Dict{Tuple{Int,Int,Int},Int}()
    history = [0]
    pairs = []
    experiments = ExperimentSchedule()
    service = ServiceRound()
    intervention_closure = InterventionClosure()
    intervention_memory = InterventionMemory()
    binding_methods=get(session_contract,"binding_method_version",0)==2 && !frozen ?
        (isnothing(restored) ? BindingMethodState() : restored.state.binding_methods) : nothing
    joint_version=get(session_contract,"joint_role_method_version",0)
    joint_version===0 || (joint_version===1 && get(session_contract,"click_binding_version",0)===1 &&
        get(session_contract,"confirmation_source_version",0)===CONFIRMATION_SOURCE_VERSION) || error("Unknown joint role method protocol")
    joint_methods=joint_version==1 && !frozen ?
        (isnothing(restored) ? joint_method_state() : restored.state.joint_methods) : nothing
    get(session_contract,"unified_cognition_version",nothing)===1 ||
        error("The current solver requires a V21 session with bound query evidence")
    get(session_contract,"prefix_history_version",nothing)===PREFIX_HISTORY_VERSION ||
        error("The current solver requires isolated experiment histories")
    get(session_contract,"endpoint_history_version",nothing)===ENDPOINT_HISTORY_VERSION ||
        error("The current solver requires isolated endpoint histories")
    get(session_contract,"temporal_input_version",nothing)===TEMPORAL_INPUT_VERSION ||
        error("The current solver requires isolated program and circuit histories")
    get(session_contract,"numeric_history_version",nothing)===NUMERIC_HISTORY_VERSION ||
        error("The current solver requires isolated numeric histories")
    get(session_contract,"meter_goal_version",nothing)===METER_GOAL_VERSION ||
        error("The current solver requires versioned meter preparation queries")
    relations = RelationAgenda()
    transfer_version=get(session_contract,"frozen_relation_version",0)
    transfer_version===0 || (transfer_version===1 && frozen) || error("Invalid frozen relation protocol")
    transfer=transfer_version==1
    slot_seal=slot_source_seal(session_contract,restored)
    slot_sources=slot_route_sources(rec.store,session_contract)
    if !isnothing(restored)
        get(restored.state,:unified_cognition_version,nothing)===1 ||
            error("Cannot resume without V21 blocked-query evidence")
        get(restored.state,:prefix_history_version,nothing)===PREFIX_HISTORY_VERSION ||
            error("Cannot resume with a different experiment history protocol")
        get(restored.state,:endpoint_history_version,nothing)===ENDPOINT_HISTORY_VERSION ||
            error("Cannot resume with a different endpoint history protocol")
        get(restored.state,:temporal_input_version,nothing)===TEMPORAL_INPUT_VERSION ||
            error("Cannot resume a different program and circuit history protocol")
        get(restored.state,:numeric_history_version,nothing)===NUMERIC_HISTORY_VERSION ||
            error("Cannot resume a different numeric history protocol")
        get(restored.state,:meter_goal_version,nothing)===METER_GOAL_VERSION ||
            error("Cannot resume a different meter preparation protocol")
        get(restored.state,:transfer_version,0)===transfer_version || error("Target protocol changed on resume")
    end
    target_withdrawals=isnothing(restored) ? Set{String}() : get(restored.state,:target_withdrawals,Set{String}())
    # The target has its own empty transition index. No source grant may be consumed.
    transfer || (relations.transitions.dependencies=knowledge.dependencies)
    confirmations = isnothing(restored) ? start_effect_confirmations!(rec.store) : restored.state.confirmations
    membership=bind_member_journal!(confirmations.seen,knowledge.dependencies.invalid)
    read_generation=bind_read_generation(session_contract,restored)
    effect_comparisons = frozen ? nothing : EffectComparisons()
    history_widths = get(something(config.search,Dict()),"history_lengths",[1,2,4])
    exploration_frontier = PublicFrontier(history_widths)
    responses = ResponseLearning()
    factor_role_memo = Dict{Tuple,NamedTuple}()
    role_backend = isnothing(config.learning) ? :native : Symbol(get(config.learning,"competing_role_backend","native"))
    publications = String[]
    count = 0
    continuation = nothing
    goal_pending = nothing
    contact_pending = nothing
    program_cursor = nothing
    program_attempts = Set{Tuple{String,String,String}}()
    program_frontier = Dict{String,ProgramCursor}()
    program_refutations = Dict{String,NamedTuple}()
    inflight = nothing
    sequence_enabled = !frozen && get(config.learning,"sequences",false)
    sequence_events = sequence_enabled ? Any[entry] : Any[]
    measurement = MeterContext()
    program_jobs = Dict{String,Any}[]
    submitted_programs = Set{String}()
    completed_cohorts = Set{String}()
    submitted_policies = Set{String}()
    policy_needs_review = false
    policy_refutations = Dict{String,String}()
    pending_policy = nothing
    policy_counterexample = nothing
    relation_policy_cursor = nothing
    attempted_relation_policies = Set{Tuple{String,String}}()
    policy_experiment_after = nothing
    last_relation_policy_check = 0
    pending_synthesis = nothing
    last_sequence_check = 0
    last_job = :program
    background = !frozen && get(config.learning,"background_search",false)
    composing = !isnothing(config.planning) && haskey(config.planning,"goal")
    relation_goals = !isnothing(config.planning) && get(config.planning,"relation_goals",false)
    spatial = !isnothing(config.planning) && get(config.planning,"autonomous",false) ? SpatialLearning() : nothing
    spatial_origin = isnothing(spatial) ? nothing : relation_context(rec.observation)
    visual = isnothing(spatial) ? nothing : isnothing(visual_state) ? VisualControl() : visual_state
    relation_tasks = !frozen
    scoped_control_ranking=relation_tasks && get(session_contract,"scoped_control_ranking_version",0)==1
    policy_evidence=relation_tasks && get(session_contract,"policy_evidence_version",0)==1
    typed_control_sources=relation_tasks && get(session_contract,"cognitive_closure_version",0)>=30
    control_validation_version=get(session_contract,"typed_control_validation_version",0)
    control_validation=typed_control_sources && control_validation_version in (1,2)
    joint_control_receipt=control_validation && control_validation_version>=2
    prediction_training=typed_control_sources && get(session_contract,"typed_prediction_training_version",0)==1 ?
        typed_prediction_training_reader(store_path(rec.store,"publication")) : nothing
    qualify_projected_effects=typed_control_sources && get(session_contract,"projected_effect_qualification_version",0)==1
    projected_receipt_successor_version=get(session_contract,"projected_receipt_successor_version",0)
    read_projected_receipts=qualify_projected_effects && projected_receipt_successor_version in (1,2,3)
    adopt_projected_receipts=read_projected_receipts && projected_receipt_successor_version>=2
    public_goal_plan_version=get(session_contract,"public_goal_plan_version",0)
    learned_goal_plans=qualify_projected_effects && public_goal_plan_version in (2,3)
    joint_goal_plans=learned_goal_plans && public_goal_plan_version==3 && read_projected_receipts
    compare_parent_predictions=!isnothing(prediction_training) && get(session_contract,"parent_prediction_comparison_version",0)==1
    residual_omission_version=get(session_contract,"residual_omission_contract",0)
    residual_omissions=typed_control_sources && residual_omission_version in (1,2,3,4)
    residual_omission_experiments=residual_omissions && residual_omission_version in (2,3,4)
    residual_preparations=residual_omission_experiments && residual_omission_version in (3,4) && !frozen
    learn_circuit_output=relation_tasks && get(session_contract,"cognitive_closure_version",0)>=31
    public_output_contract=get(session_contract,"cognitive_closure_version",0)>=32 ? 2 : 1
    stationary_spatial_effects=relation_tasks && get(session_contract,"stationary_spatial_effect_version",0)==1
    effect_dependency_version=get(session_contract,"effect_read_dependencies_version",0)
    effect_dependency_version in 0:8 || error("Unsupported effect read dependency version")
    alternate_effect_controls=relation_tasks && effect_dependency_version>=4
    effect_choice_version=get(session_contract,"effect_choice_rechecks_version",0)
    complete_effect_choices=effect_choice_version>=2
    compatible_service_votes=get(session_contract,"service_vote_version",0)==1
    preservation_feedback_version=get(session_contract,"preservation_feedback_version",0)
    preservation_feedback_version in (0,1) || error("Unknown preservation feedback version")
    action_comparison_version=get(session_contract,"action_comparison_version",0)
    action_comparison=relation_tasks && action_comparison_version in (1,2,3)
    literal_routing_version=get(session_contract,"literal_routing_version",0)
    literal_routing_version===0 || literal_routing_version===1 || error("Unknown literal routing contract")
    scope_rotation_version=action_comparison && !frozen ? get(session_contract,"scope_rotation_version",0) : 0
    projected_prefix_version=get(session_contract,"projected_prefix_version",0)
    projected_prefix_version===0 || projected_prefix_version===1 || error("Unknown projected prefix contract")
    scalar_work_version=get(session_contract,"scalar_work_version",0)
    scalar_work_version===0 || scalar_work_version===1 || scalar_work_version===2 || error("Unknown scalar work contract")
    meter_activation_version=get(session_contract,"meter_activation_version",0)
    meter_activation_version===0 || (meter_activation_version in (1,2,3) && meter_activation_version isa Int) && scalar_work_version===2 ||
        error("Unsupported meter activation contract")
    meter_activation=frozen ? 0 : meter_activation_version
    compact_version=get(session_contract,"joint_distinction_version",0)
    compact_version===0 || compact_version===1 || compact_version===2 || error("Unsupported joint distinction contract")
    compact_distinction=action_comparison && compact_version>=1
    public_goal_binding_version=get(session_contract,"public_goal_binding_version",0)
    public_goal_binding_version===0 || public_goal_binding_version===1 || error("Unknown public goal binding version")
    bind_public_goals=action_comparison && action_comparison_version==3 && public_goal_plan_version==3 &&
        public_goal_binding_version==1 && !frozen && !composing
    effect_preparation_version=get(session_contract,"effect_preparation_version",1)
    effect_preparation_version isa Int && effect_preparation_version in 1:5 ||
        error("Unsupported effect preparation contract")
    effect_route_planning=action_comparison && action_comparison_version==3 && !frozen && !composing &&
        effect_preparation_version in (3,4,5)
    rebound_preparation=effect_route_planning && effect_preparation_version>=4
    rebound_refinement_version=get(session_contract,"rebound_refinement_version",0)
    rebound_refinement_version===0 || (rebound_refinement_version===1 && effect_preparation_version>=4) ||
        error("Unknown effect recheck contract")
    recursive_discovery_version=get(session_contract,"recursive_discovery_version",0)
    control_components_version=get(session_contract,"control_components_version",0)
    control_components_version isa Int && control_components_version in (0,1,2) &&
        (control_components_version==0 || recursive_discovery_version==7) || error("Invalid control component version")
    recursive_discovery_version isa Int && recursive_discovery_version in 0:7 ||
        error("Unknown recursive discovery contract")
    window_effect_reference_version=get(session_contract,"window_effect_reference_version",0)
    window_effect_reference_version===0 || (window_effect_reference_version===1 &&
        get(session_contract,"self_diagnosis_version",0)===3 && recursive_discovery_version>=5) ||
        error("Unknown window effect reference contract")
    revision_service_version=get(session_contract,"revision_service_version",2)
    revision_service_version===2 || ((revision_service_version===3 || revision_service_version===4) &&
        recursive_discovery_version>=6) ||
        error("Unknown revision service contract")
    future_distinction_version=get(session_contract,"future_distinction_version",0)
    future_distinction_version===0 || future_distinction_version===1 || error("Unknown shared-command conflict contract")
    coverage_service_version=relation_tasks ? get(session_contract,"coverage_service_version",0) : 0
    deadline_protocol=get(session_contract,"experiment_deadline_version",0)
    deadline_protocol===0 || deadline_protocol===1 || error("Unknown experiment deadline protocol")
    experiment_deadline_version=coverage_service_version==1 && compatible_service_votes && !frozen &&
        action_comparison && action_comparison_version==3 ? deadline_protocol : 0
    control_collection_version=relation_tasks ? get(session_contract,"control_use_collection_version",0) : 0
    control_collection=control_collection_version>=1
    routing_version=get(session_contract,"control_routing_version",0)
    routing_version===0 || (routing_version===1 && (frozen || control_collection)) ||
        error("Control routing requires a complete control collection")
    control_routing=routing_version===1 && control_collection && !frozen
    receipt_frontier_routes=get(session_contract,"frontier_preparation_version",0)==2
    projected_distinction_version=get(session_contract,"projected_distinction_version",0)
    observable_successors=projected_distinction_version>=2
    check_preparation_receipts=projected_distinction_version>=7
    role_version=get(session_contract,"role_binding_version",0)
    scoped_role_controls=role_version>=2
    click_evidence=get(session_contract,"click_binding_version",0)==1
    grid_version=get(session_contract,"click_grid_version",0)
    grid_version===0 || grid_version===1 && click_evidence || error("Unsupported public click grid protocol")
    action_object_contract_version=get(session_contract,"action_object_contract_version",0)
    action_object_stability_version=get(session_contract,"action_object_stability_version",0)
    action_object_stability_version===0 || (action_object_stability_version===1 && action_object_contract_version===6 &&
        get(session_contract,"cognitive_closure_version",0)>=29) || error("Unsupported action–object stability contract")
    history_projection_version=get(session_contract,"history_projection_version",0)
    visual_preparation_version=relation_tasks ? get(session_contract,"visual_preparation_version",0) : 0
    spatial_start_version=relation_tasks && !frozen ? get(session_contract,"spatial_start_version",0) : 0
    goal = composing && isnothing(restored) ? bind_observed_goal(last(rec.observation.frames),config.planning["goal"]) : nothing
    limits = mechanism_limits(config)
    coordinates = isnothing(config.search) ? 4096 : config.search["max_action_coordinates"]
    consumed_depth = 0
    if isnothing(restored)
        frozen || activate_trial_domain!(knowledge,rec.observation,limits)
        register_evidence_obligation!(rec.store,entry;frozen)
        publish_receipt_regions!(knowledge,rec.store,entry)
    else
        (;knowledge,relations,attempts,history,pairs,experiments,service,intervention_memory,
          confirmations,effect_comparisons,exploration_frontier,intervention_closure,count,continuation,goal_pending,contact_pending,
          program_cursor,program_attempts,program_frontier,program_refutations,sequence_events,measurement,
          policy_needs_review,policy_refutations,pending_policy,policy_counterexample,relation_policy_cursor,
          attempted_relation_policies,policy_experiment_after,spatial,spatial_origin,visual,consumed_depth,goal) = restored.state
        jobs = restored.jobs
        (;publications,submitted_programs,completed_cohorts,submitted_policies,last_sequence_check,
          last_relation_policy_check,last_job,program_jobs) = jobs
        inflight = restore_online_job(rec.store,jobs.inflight)
        if !isnothing(jobs.synthesis_input)
            source = load_learning_input(rec.store,store_path(rec.store,"learning","policy-inputs",jobs.synthesis_input))
            source.snapshot*".json"==jobs.synthesis_input || error("Changed policy synthesis job")
            check_policy_sources(source,confirmations.seen,policy_evidence;prefix=sequence_events)
            !isnothing(get(backends,"policy_synthesis",nothing)) || error("Missing original policy backend")
            pending_synthesis = start_policy_synthesis(source,backends["policy_synthesis"])
        end
        restore_response_artifacts!(responses,rec.store,relations,get(backends,"circuit_python",nothing);
            refs=restored.response_refs,change_process=circuit_change_process(config))
        knowledge.receipt.event == entry.event["event_id"] == rec.before_ref || error("Restored observation watermark mismatch")
    end
    frozen_version = frozen ? frozen_knowledge_digest(knowledge) : nothing
    frozen_publication = frozen ? read_published_stitch(store_path(rec.store,"publication")) : nothing
    build = cognitive_build(rec.store,config)
    generator=isnothing(restored) ? Dict{String,String}() : get(restored.state,:generator,Dict{String,String}())
    projection_cache=ProjectionCache()
    adjacent_memory=AdjacentEffects.Memory(;solve=NativeActionCategory.solve)
    discovery=!frozen && get(session_contract,"common_action_version",0)==COMMON_ACTION_VERSION ?
        GeneratedReads.History() : nothing
    if !isnothing(TddESCat.SEARCH_HISTORY[])
        isnothing(discovery) && error("Search without a live consumer")
        discovery=TddESCat.SEARCH_HISTORY[]
    end
    position_cache=Ref{Any}(nothing)
    generated_enabled=!isnothing(discovery)
    step_review=get(session_contract,"step_review_version",0)===1
    search_enabled=TddESCat.ExperimentSearch.session(session_contract,frozen)
    step_fields=if step_review
        generated_enabled || error("Missing discovery on active step review")
        (;step_followup=isnothing(restored) ? TddESCat.StepFollowup.book() : restored.state.step_followup)
    else
        (;)
    end
    reverse_fields=TddESCat.ReverseExperiments.fields(session_contract,restored)
    generated_routes=isnothing(restored) ? GeneratedRoutes.Memory() :
        get(restored.state,:generated_routes,GeneratedRoutes.Memory())
    common_control=isnothing(restored) ? CommonControl.Memory() :
        get(restored.state,:common_control,CommonControl.Memory())
    operator_monitor=isnothing(restored) ? OperatorMonitor() : get(restored.state,:operator_monitor,OperatorMonitor())
    current_state() = (;step_fields...,reverse_fields...,knowledge,relations,generator,operator_monitor,membership,read_generation,unified_cognition_version=1,prefix_history_version=PREFIX_HISTORY_VERSION,endpoint_history_version=ENDPOINT_HISTORY_VERSION,transfer_version,slot_seal,target_withdrawals,binding_methods,joint_methods,attempts,history,pairs,experiments,service,intervention_memory,
        common_control,generated_routes,numeric_history_version=NUMERIC_HISTORY_VERSION,
        meter_goal_version=METER_GOAL_VERSION,
        temporal_input_version=TEMPORAL_INPUT_VERSION,
        confirmations,effect_comparisons,exploration_frontier,intervention_closure,count,continuation,goal_pending,
        contact_pending,program_cursor,program_attempts,program_frontier,program_refutations,sequence_events,
        measurement,policy_needs_review,policy_refutations,pending_policy,policy_counterexample,
        relation_policy_cursor,attempted_relation_policies,policy_experiment_after,spatial,
        spatial_origin,visual,consumed_depth,goal)
    current_jobs() = (;publications,submitted_programs,completed_cohorts,submitted_policies,
        last_sequence_check,last_relation_policy_check,last_job,program_jobs,
        inflight=isnothing(inflight) ? nothing : basename(inflight.job),
        synthesis_input=isnothing(pending_synthesis) ? nothing : pending_synthesis.snapshot*".json")
    epoch = isnothing(restored) ? CognitiveEpoch() : restored.epoch
    protocol=cognitive_run_protocol(session_contract,frozen)
    function checkpoint(entry,ticket=nothing;state=current_state(),intervention=nothing,diagnosis_final=false)
        run=cognitive_run_record(protocol,state,current_jobs(),ticket,intervention;diagnosis_final)
        digest=checkpoint_cognition!(rec.store,entry.event,(;run),build;response_refs=response_artifact_refs(responses),epoch)
        # Only the successful publication knows the complete active and
        # suspended owners. Keep pending duties and archived models alive.
        retire_trial_memos!(state.knowledge.trials,epoch.objects)
        for trials in values(state.knowledge.trial_archive)
            retire_trial_memos!(trials,epoch.objects)
        end
        return digest
    end
    commit_intervention(entry,state,work) = checkpoint(entry;state,intervention=work)
    startup_measurement=if isnothing(restored) || !isnothing(restored.ticket)
        record_startup_point!()
        initial_manifest=checkpoint(entry)
        finish_startup!(initial_manifest)
    end
    ready_at = time_ns()
    withdrawn_before_dispatch=NamedTuple[]
    operator_index=IdDict()
    slot_probe_cache=Dict{String,Any}()
    guide_cache=Dict{String,Any}()
    repeat_index=!frozen && get(session_contract,"repeated_input_version",0)==1 ?
        TddESCat.RepeatedInputs() : nothing
    while public_budget_available(rec) && !rec.frozen && TddESCat.play_available()
        open_member_command!(entry,rec.next_sequence)
        if !isempty(intervention_closure.unfinished)
            state=current_state()
            may_interleave=frozen || all(timed_dispatch_exception,values(intervention_closure.unfinished))
            probe=may_interleave ? raw_cognitive_experiment(rec,entry,state,coordinates,ready_at;
                session_contract,frozen,click_evidence,grid_version,compatible_service_votes,action_object_contract_version,
                action_object_stability_version,control_routing,rebound_preparation,rebound_refinement_version,
                visual_preparation_version,all_levels=effect_preparation_version>=5) : nothing
            if isnothing(probe)
                resume_closed_source_fits!(rec.store,entry,state,commit_intervention)
            else
                TddESCat.play_admission!() || break
                execution_stage!("probe_checkpoint",rec)
                checkpoint(entry,probe.ticket)
                settled=dispatch_cognitive_action!(rec,entry,state,probe.ticket,probe.prediction,config,responses,backends;
                    frozen,commit=commit_intervention)
                isnothing(settled) && break
                if hasproperty(settled,:withdrawal)
                    checkpoint(entry)
                    continue
                end
                (;entry,count,continuation,goal_pending,contact_pending,program_cursor,policy_needs_review,
                    pending_policy,policy_counterexample,relation_policy_cursor,policy_experiment_after,spatial,
                    spatial_origin,consumed_depth)=settled
                limit=public_budget_available(rec) ? get(config.execution,"required_cognition_seconds",nothing) : nothing
                resume_closed_source_fits!(rec.store,entry,current_state(),commit_intervention;
                    except=entry.event["event_id"],limit,interleave=public_budget_available(rec))
                execution_stage!("ready")
                ready_at=time_ns()
                continue
            end
        end
        if !isnothing(inflight) && isfile(joinpath(inflight.job,"worker-status.json"))
            status = read_json(joinpath(inflight.job,"worker-status.json"))
            collect_online_job!(knowledge,config,rec,inflight,status,publications,program_jobs,completed_cohorts;
                live_agenda=relations)
            inflight = nothing
        end
        if relation_tasks
            sync_support_language!(relations.transitions,knowledge.role_language)
            worker=get(backends,"circuit_python",nothing)
            if !isnothing(worker)
                service_response_fitting!(responses,rec.store,relations,worker,config.learning["batch_confirmed_events"];
                    policy=get(config.learning,"circuit_policy",nothing))
            end
            collect_history_model!(responses,rec.store,relations)
        end
        execution_stage!("observation",rec)
        decision_started = time_ns()
        obs = rec.observation
        confirmation_origin = confirmations.pending
        close_confirmation_boundary!(confirmations,obs,rec.before_ref)
        current_scene = relation_context(obs)
        declared_history=haskey(relations.history_scopes,current_scene)
        effect_history=declared_history || !isnothing(effect_comparisons) ?
            confirmed_history_read(relations,obs,rec.before_ref;context=current_scene) : nothing
        live_history=declared_history ? effect_history : nothing
        confirmation = repeat_confirmation_candidate!(confirmations,obs,rec.before_ref;history_cell=qualified_history_read(live_history))
        persist_pending_confirmation!(rec.store,confirmations,confirmation_origin)
        if !isnothing(confirmation_origin) && isnothing(confirmation) && !isnothing(effect_comparisons)
            effect_comparisons.pending = nothing
        end
        meter_context!(measurement,obs)
        meters = collect(values(measurement.bindings))
        obs.state == "WIN" && break
        failed = obs.state == "GAME_OVER"
        retry = failed && relation_tasks ? failure_retry!(relations;frontier=exploration_frontier) : nothing
        failed && isnothing(retry) && break
        exhausted = !isnothing(visual) && visual_exhaustion_proven(visual,obs)
        if failed || (exhausted && isnothing(confirmation))
            failed || may_retry_visual_attempt!(visual,spatial,obs.levels_completed) || break
            resume_closed_source_fits!(rec.store,entry,current_state(),commit_intervention)
            persist_effect_confirmation!(rec.store,interrupt_effect_confirmation!(confirmations,"public_reset"))
            TddESCat.play_admission!() || break
            ticket = (;kind=:reset,before=entry.event["event_id"],failed,retry)
            checkpoint(entry,ticket)
            reset = reset!(rec,obs.game_id)
            reset["completion"] == "confirmed" || break
            event = read_json(store_path(rec.store,"events",rec.before_ref * ".json"))
            reset_entry = (;event,observation=rec.observation)
            settled = settle_cognitive_reset!(rec.store,entry,reset_entry,current_state(),ticket,config,responses;frozen)
            (;entry,history,effect_comparisons,continuation,goal_pending,program_cursor,contact_pending,pending_policy,
        policy_counterexample,relation_policy_cursor,policy_experiment_after,spatial,spatial_origin,measurement) = settled
            checkpoint(entry)
            ready_at = time_ns()
            continue
        end
        if composing && isnothing(goal)
            goal = bind_observed_goal(last(obs.frames),config.planning["goal"])
        end
        isnothing(confirmation) && !isnothing(goal) && goal_truth(goal,last(obs.frames)) == proven && break
        programs_pending = !isempty(knowledge.programs)
        prefix_cursors=cursor_inputs(continuation,program_cursor,relation_policy_cursor)
        task_inputs=frozen ? nothing : controller_inputs(composing,visual,prefix_cursors,confirmation,session_contract,
            backends,recursive_discovery_version)
        services=frozen ? nothing : public_tasks(obs.available_actions,task_inputs)
        object_probes=frozen ? (!isnothing(visual) && !composing && 6 in obs.available_actions) : services.allow.objects
        knowledge.receipt.event != rec.before_ref &&
            error("Decision would consume a different grounded receipt")
        execution_stage!("ranking")
        ranking_started = time_ns()
        next_effect_definition_prefix!()
        # These local cursors and explanations are chosen tentatively. Only
        # a receipt may consume them. Derived views are rebuilt after refusal.
        original_cursors=(;continuation,goal_pending,contact_pending,program_cursor,policy_needs_review,
            pending_policy,policy_counterexample,relation_policy_cursor,policy_experiment_after,
            spatial,spatial_origin,consumed_depth)
        # A confirmation is a required legal candidate, not necessarily a
        # paid continuation. Keep its click protected and let the service
        # round test readiness before assigning any experiment priority.
        role_locked=!frozen && !services.allow.unlocked
        role_prefix=frozen ? nothing : prepare_response_prefix!(adjacent_memory,knowledge,entry,attempts;
            locked=role_locked,require_sources=services.allow.common)
        role_points=frozen ? Tuple{Int,Int}[] : role_prefix.points
        competition = (worker=get(backends,"factor_kernel",nothing),memo=factor_role_memo,
            backend=role_backend,snapshot=rec.before_ref)
        guard_source = GuardQueryFrame(rec.before_ref,last(obs.frames))
        suspended = (r.suspended for r in values(program_refutations) if
            hasproperty(r,:suspended) && !isnothing(r.suspended.repair))
        program_continuations = Iterators.flatten((values(program_frontier),suspended))
        successor_readers=read_projected_receipts || check_preparation_receipts ? receipt_successor_readers(relations,
            ref->experiment_event(rec.store,ref),e->experiment_entry(rec.store,e),rec.next_sequence,goal_history_width(knowledge);
            partitioned=projected_receipt_successor_version>=3) : nothing
        receipt_successors=read_projected_receipts ? successor_readers.successor : nothing
        receipt_census=check_preparation_receipts ? successor_readers.preparation : nothing
        effect_evidence=(;sequence_by_event=rec.sequence_by_event,
            review_successors=projected_distinction_version>=4,
            confirmation_groups=typed_control_sources ? confirmations.seen : nothing,prediction_training,receipt_successors)
        projected_effect_evidence=qualify_projected_effects ? effect_evidence : (;effect_evidence.review_successors)
        projected_guard_source=qualify_projected_effects ? guard_source : nothing
        producer_audit=!frozen && services.allow.producer ? GoalProducerAudit() : nothing
        goal_versions=programs_pending && !isnothing(producer_audit) ? producer_audit.ranked : nothing
        decision = ranked_public_actions(knowledge,obs,history,attempts,coordinates;role_points,effect_evidence...,scalar_work_version,meter_activation,goal_versions,
            guard_source,state_history=live_history,composing,programs_pending,program_cursor,meters,object_probes,regions=knowledge.receipt,competition,
            program_continuations,include_program_starts=true,observe_unseen_outputs=relation_tasks && !frozen,
            trace_effect_choices=!frozen,complete_effect_choices,compare_residual_omissions=residual_omission_experiments,
            committed_effect_refits=effect_choice_version>=3 ? intervention_closure.verdicts : nothing,
            required_action=isnothing(confirmation) ? nothing : confirmation.action)
        condition_view = relation_tasks ? relation_condition_view(knowledge,rec,history,obs) : nothing
        isnothing(condition_view) || (condition_view = merge(condition_view,(;competition,source=guard_source)))
        program_binding_history=(store=rec.store,cutoff=rec.next_sequence,memo=Dict{String,Any}(),
            role_index=Ref{Union{Nothing,Dict{String,Vector{String}}}}(nothing))
        decision = merge(decision,(;condition_view,control_routing,program_binding_history,projected_effect_evidence,projected_prefix_version,
                                    future_distinction_version,recursive_discovery_version=frozen ? 0 : recursive_discovery_version))
        query_obligations=NamedTuple[]
        if !frozen && services.allow.discovery
            decision=merge(decision,(discovery_obligations=NamedTuple[],role_binding_version=role_version,
                scene_queries=query_obligations,lift_reviews=NamedTuple[],lift_comparisons=NamedTuple[]))
            if services.allow.families
                decision=merge(decision,(family_searches=String[],family_proofs=Dict{String,NamedTuple}(),
                    family_before=rec.before_ref,contact_boundary_version=spatial_start_version==4 ? 1 : 0))
            end
        end
        click_sites=click_evidence && 6 in obs.available_actions ?
            click_binding_view(last(knowledge.receipt.frames),decision.enclosure) : nothing
        click_scene = object_probes ? intervention_scene(last(obs.frames),decision.groups) : NamedTuple[]
        isempty(decision.ranked) && break
        # Record retries even if a final permission check later vetoes this slot.
        projection=frozen ? nothing : (;locked=role_locked,events=[r.event for r in role_prefix.histories],
            sample=role_prefix.plan.projection,tasks=services.proof,ranking=ranking_input(decision.ranked))
        execution_stage!("spatial";projection)
        spatial_started = time_ns()
        role_admission=frozen ? nothing :
            admit_response_roles(role_prefix,adjacent_memory,knowledge,entry,decision,coordinates)
        adjacent_proposal=frozen ? nothing : adjacent_selection(adjacent_memory,knowledge,entry,decision.ranked;
            locked=role_locked,prefix=role_prefix,force_baseline=!isnothing(confirmation),ranking=projection.ranking)
        initial_restriction=frozen ? nothing : adjacent_proposal.restriction
        item = frozen ? first(decision.ranked) : adjacent_proposal.item
        policy_note = nothing
        goal_cursor = nothing
        if composing
            observed_pending=goal_pending isa GoalCursor ? goal_pending : nothing
            selection = choose_observed_goal_step(rec,knowledge,goal,history,decision,observed_pending,coordinates;
                meters,history_agenda=relations,observable_successors,receipt_census)
            item = isnothing(selection.item) ? item : selection.item
            if isnothing(goal)
                request = argmin(candidate->(get(attempts,action_key(candidate.action),0),
                    action_key(candidate.action)),decision.ranked)
                item = merge(request,(reason="observe_goal_binding",))
            end
            goal_cursor = selection.cursor
            policy_note = selection.note
            isnothing(observed_pending) || (goal_pending = nothing)
        elseif !isnothing(continuation)
            restored = recheck_condition_plan(knowledge,continuation,decision.ranked)
            policy_note = Dict("operation"=>"revalidate_suffix","status"=>restored.status,
                "parent_command"=>continuation.command,"action"=>continuation.target.action)
            if !isnothing(restored.item)
                item = merge(restored.item,(reason="revalidated_policy_step",))
            end
            continuation = nothing
        end
        learned_goal = if relation_goals && !isnothing(visual)
            learned_advancement(visual,obs.action["id"],rec.before_ref)
        end
        selected_policy = isnothing(pending_policy) ? active_policy(knowledge.policies,learned_goal) : nothing
        policy_scope = if !isnothing(selected_policy)
            semantic_hash([selected_policy.policy.definition,selected_policy.policy.publication,
                learned_goal.model,relation_context(obs),last(history,min(length(history),maximum(history_widths))),
                sort!(collect(learned_goal.targets))])
        end
        haskey(policy_refutations,something(policy_scope,"")) && (selected_policy = nothing)
        visual_ticket = if !isnothing(spatial)
            refresh_visual_facts!(visual,spatial,obs,rec.before_ref)
            plan_options=(;goal=learned_goal,preparation_version=visual_preparation_version,
                relationship=isnothing(selected_policy) ? nothing : selected_policy.relation,refuted=policy_counterexample)
            peek_visual_plan(visual,spatial,obs,decision,rec.before_ref;plan_options...)
        end
        if spatial_start_version==3 && !isnothing(visual_ticket)
            proposal=scope_contact_probe(spatial,visual_ticket.proposal,obs)
            visual_ticket=merge(visual_ticket,(;proposal))
        end
        spatial_choice = if !isnothing(visual_ticket)
            isnothing(visual_ticket.proposal) ? spatial_experiment(spatial,obs,decision;regions=knowledge.receipt) :
                visual_ticket.proposal
        end
        spatial_review=nothing
        stationary_input=if spatial_start_version==4 && get(session_contract,"stationary_opportunity_version",0)==1
            stationary_opportunity(spatial,spatial_choice,obs,rec.before_ref)
        end
        if spatial_start_version>=4 && !isnothing(visual_ticket)
            comparison=vary_spatial_probe(visual,spatial,obs,decision,rec.before_ref,visual_ticket,spatial_choice,
                knowledge.observations;regions=knowledge.receipt,plan_options...)
            visual_ticket,spatial_choice,spatial_review=comparison.ticket,comparison.choice,comparison.review
        end
        spatial_baseline = spatial_choice
        baseline_action = isnothing(spatial_choice) ? item.action : Dict("id"=>spatial_choice.id)
        continuing_contact = false
        contact_domain = if relation_goals && !isnothing(spatial)
            contact_goal_domain(visual,spatial,obs)
        end
        capabilities=NamedTuple[]
        shared_goals = relation_tasks ?
            public_preparations(relations,obs,learned_goal,contact_domain;access=knowledge.access,
                capabilities=action_comparison_version==3 && !composing ? capabilities : nothing,
                all_levels=effect_preparation_version>=5) : PublicPreparation[]
        public_goal_bindings=if bind_public_goals
            pending_binding=hasproperty(goal_pending,:link) &&
                !isnothing(blocked_goal_reason(knowledge.dependencies,rec.before_ref)) ? nothing : goal_pending
            bind_public_goal_commands!(decision,shared_goals,pending_binding,obs.available_actions,rec.before_ref)
        end
        remaining = remaining_public_actions(rec)
        effect_routes=if effect_route_planning
            (;knowledge,agenda=relations,history,coordinates,meters,root_command=command_id(rec.next_sequence),
                proofs=Dict{String,NamedTuple}(),rejections=NamedTuple[])
        end
        effect_offers=effect_preparation_offers(capabilities,goal_pending,decision,obs,rec.before_ref,remaining;
            routes=effect_routes)
        resumed_goal=resume_public_goal(goal_pending,relations,knowledge,obs,history,decision,coordinates,meters,remaining;
            before_ref=rec.before_ref,observable_successors,explain=bind_public_goals,current_goals=shared_goals)
        # An empty public goal set cannot supply an offer. Pending and effect
        # offers are appended independently below, including on the first action.
        goal_offers = isempty(shared_goals) ? NamedTuple[] : public_goal_offers(shared_goals,relations,knowledge,obs,history,decision,
            coordinates,meters,remaining;before_ref=rec.before_ref,observable_successors,receipt_census,
            plan_command=learned_goal_plans ? command_id(rec.next_sequence) : nothing,compare_actions=action_comparison,
            query_obligations=frozen ? nothing : query_obligations,joint_goal_plans,
            open_contrasts=get(session_contract,"policy_conflict_refinement_version",0)>=3)
        isnothing(resumed_goal.offer) || pushfirst!(goal_offers,resumed_goal.offer)
        append!(goal_offers,effect_offers)
        if composing && !isnothing(get(selection,:distinction,nothing))
            push!(goal_offers,selection.distinction)
        end
        if !frozen
            followup=abstraction_followup(knowledge,decision,obs,history,rec.before_ref;remaining,receipt_census)
            if !isnothing(followup)
                filter!(g->get(g.note,"question",nothing)!=followup.note["question"],goal_offers)
                pushfirst!(goal_offers,followup)
            end
        end
        if !isnothing(contact_pending)
            verified_contact = planned_contact_step(contact_domain,contact_pending,obs,rec.before_ref)
            if !isnothing(verified_contact)
                spatial_choice = verified_contact
                continuing_contact = true
            end
            contact_pending = nothing
        end
        if spatial_start_version>=4
            spatial_choice=bind_contact_trial(spatial,spatial_choice,obs)
            if continuing_contact
                continuing_contact=!isnothing(spatial_choice)
            elseif !isnothing(visual_ticket) && spatial_baseline===visual_ticket.proposal
                visual_ticket=merge(visual_ticket,(proposal=spatial_choice,))
                spatial_baseline=spatial_choice
                baseline_action=isnothing(spatial_choice) ? item.action : Dict("id"=>spatial_choice.id)
            end
        end
        execution_stage!("programs")
        programs_started = time_ns()
        program_note = nothing
        program_forecast = nothing
        program_attempt = nothing
        program_offers = NamedTuple[]
        if programs_pending
            goals = isnothing(goal) ? shared_goals : [goal;shared_goals]
            goals_and_needs = goal_producer_batch(knowledge,goals,obs,history,coordinates,meters;
                state_history=live_history,audit=producer_audit)
            needs = [n for g in goals_and_needs for n in g.needs]
            state = semantic_hash([obs.levels_completed,frame_key(last(obs.frames)),obs.available_actions,
                last(history,min(length(history),maximum(history_widths)))])
            function offer(cursor,forecast,first_item;experimental=false)
                next = isnothing(forecast) ? first_item : first(forecast.path).item
                scope = program_use_scope(cursor,next,obs,history,maximum(history_widths))
                haskey(program_refutations,scope) && return
                p = cursor.program
                applied=get(next,:program_application,nothing)
                inherited=get(next,:program_interface,nothing)
                key = program_attempt_key(cursor,next,scope,state;experimental)
                cursor.next_step == 1 && key in program_attempts && return
                note = Dict{String,Any}("definition"=>p.definition,"publication"=>p.publication,"depth"=>p.depth,
                    "index"=>cursor.next_step,"length"=>length(p.steps),"training_events"=>p.sources,
                    "available_after"=>p.available_after,"ordinary_action"=>first(decision.ranked).action,
                    "baseline_action"=>baseline_action,"use_scope"=>scope,
                    "service_question"=>[p.publication,p.definition,program_execution_ref(cursor),cursor.next_step,
                        isnothing(inherited) ? nothing : inherited.revision.version],
                    "purpose"=>experimental ? "test_program_interface" : "execute_program")
                isnothing(applied) || (note["parameter_binding"]=applied)
                command=get(next,:program_command,nothing)
                role=get(something(command,(;)),:observation,nothing)
                isnothing(role) || (note["command_role_read"]=role)
                if !isnothing(inherited)
                    note["interface_read"]=program_interface_read(inherited)
                end
                if !isnothing(forecast)
                    note["goal"] = goal_program_record(forecast)
                    note["relation_contract"] = program_relation_contract(p,forecast)
                end
                push!(program_offers,(item=next,note=note,cursor=cursor,forecast=forecast,attempt=key))
            end
            cursors = isnothing(program_cursor) ? ProgramCursor[] : [program_cursor]
            for c in values(program_frontier)
                any(==(c),cursors) || push!(cursors,c)
            end
            for prior in values(program_refutations)
                hasproperty(prior,:suspended) || continue
                open = prior.suspended
                isnothing(open.repair) && continue
                any(c->!isnothing(c.repair) && c.repair.scope == open.repair.scope,cursors) ||
                    push!(cursors,open)
            end
            for p in programs_for_relations(knowledge,needs)
                !isnothing(program_cursor) && p === program_cursor.program && continue
                push!(cursors,ProgramCursor(p,1,Any[]))
            end
            ranking_root=ProgramRankingRoot()
            for cursor in cursors
                if !isnothing(cursor.binding_gap)
                    get(cursor.binding_gap,:reason,nothing) in
                        (:confirmed_waiting_observation,:historical_step_requires_replan) ||
                        append!(goal_offers,program_binding_offers(cursor,decision))
                    continue
                end
                next=current_program_step(cursor,decision;inspect_interface=true)
                interface=isnothing(next) ? nothing : get(next,:program_interface,nothing)
                repair=isnothing(interface) ? cursor.repair : interface.revision
                if !isnothing(repair)
                    append!(goal_offers,program_repair_offers(cursor,relations,knowledge,obs,history,decision,
                        coordinates,meters,remaining;repair,observable_successors))
                    ready=isnothing(interface) ? program_repair_ready(cursor,last(obs.frames)) : interface.ready
                    if !ready
                        isempty(program_repair_guards(repair)) && append!(goal_offers,program_binding_offers(cursor,decision))
                        continue
                    end
                end
                if isnothing(next)
                    probe = program_interface_probe(cursor,decision,knowledge)
                    if isnothing(probe)
                        append!(goal_offers,program_binding_offers(cursor,decision))
                        for numeric in program_numeric_probes(cursor,decision,knowledge,meters;
                                source=guard_source,transients=knowledge.receipt.transients,
                                components=last(knowledge.receipt.frames))
                            offer(cursor,nothing,numeric;experimental=true)
                        end
                    else
                        offer(cursor,nothing,probe;experimental=true)
                    end
                    continue
                end
                if !isnothing(interface) && !interface.qualified || !isnothing(cursor.repair)
                    offer(cursor,nothing,merge(next,(reason="test_repaired_program_interface",));experimental=true)
                    continue
                end
                previous_count = length(program_offers)
                for (index,target) in enumerate(goals_and_needs)
                    all(==(proven),target.initial) && continue
                    offer_count=length(program_offers)
                    result = program_establishes_goal(knowledge,target.goal,obs,history,cursor,
                        coordinates,meters,remaining,target.needs;initial=target.initial,state_history=live_history,history_agenda=relations,
                        effect_evidence=projected_effect_evidence,guard_source=projected_guard_source,ranking_root)
                    if !isnothing(result)
                        if target.goal isa PublicPreparation
                            reads = unique([result.regression.reads;target.goal.reads])
                            result = merge(result,(public_goal=target.goal,regression=merge(result.regression,(;reads)),))
                        end
                        offer(cursor,result,next)
                    end
                    if !isnothing(producer_audit)
                        start=length(program_offers)>offer_count ? last(program_offers) : nothing
                        register_goal_program!(producer_audit,index,cursor,result,start)
                    end
                end
                if !isnothing(contact_domain)
                    baseline = isnothing(spatial_choice) ? nothing : get(spatial_choice,:contact,nothing)
                    result = program_prepares_contact(knowledge,contact_domain,obs,history,cursor,coordinates,
                        meters,remaining,rec.before_ref,baseline;state_history=live_history,history_agenda=relations,
                        effect_evidence=projected_effect_evidence,guard_source=projected_guard_source,ranking_root)
                    isnothing(result) || offer(cursor,result,next)
                end
                if length(program_offers) == previous_count
                    if !isnothing(goal) || !isnothing(spatial_choice)
                        preview = isnothing(visual_ticket) ? nothing : visual_ticket
                        result = goal_program(knowledge,obs,history,cursor,coordinates,meters,goal,spatial,
                            preview,spatial_choice,remaining,goal_cursor;state_history=live_history,history_agenda=relations,
                            effect_evidence=projected_effect_evidence,guard_source=projected_guard_source,ranking_root)
                        if isnothing(result)
                            offer(cursor,nothing,next;experimental=true)
                        else
                            offer(cursor,result,next)
                        end
                    else
                        full = length(cursor.program.steps)-cursor.next_step+1 <= remaining
                        offer(cursor,nothing,next;experimental=!isempty(goals) || !full)
                    end
                end
            end
            close(ranking_root)
            if !isnothing(program_cursor) && isnothing(program_cursor.repair) &&
                    !any(p->p.cursor === program_cursor,program_offers)
                p = program_cursor.program
                program_note = Dict{String,Any}("definition"=>p.definition,"publication"=>p.publication,"depth"=>p.depth,
                    "index"=>program_cursor.next_step,"length"=>length(p.steps),"training_events"=>p.sources,
                    "available_after"=>p.available_after,"ordinary_action"=>first(decision.ranked).action,
                    "baseline_action"=>baseline_action,"feedback"=>"withdrawn_before_unproved_step",
                    "observation_obligation"=>"rebind_required_program_inputs",
                    "withdrawn_suffix"=>collect(program_cursor.next_step:length(p.steps)))
                program_cursor = nothing
            end
        end
        execution_stage!("arbitration")
        tasks_started = time_ns()
        primitive_menu=nothing
        # This index lives only between the two immutable reads of this
        # observation. It never enters selected offers, replanning or dispatch.
        empty_followups=object_probes && relation_tasks ? Set{PublicActionKey}() : nothing
        interventions = if object_probes
            intervention_offers(intervention_memory,click_scene,obs,decision.ranked,attempts;
                explore=!frozen,goal_learning=relation_goals,confirmed_count=count,adaptive=generated_enabled,
                agenda=relation_tasks ? relations : nothing,groups=decision.groups,
                meters,condition_view,empty_followups)
        elseif !frozen && services.allow.primitive
            measured=primitive_experiments(intervention_memory,operator_monitor,obs,decision.ranked,
                attempts,count,knowledge.trials,rec.before_ref,operator_index;
                timing=get(session_contract,"timing_probe_version",0)===1)
            primitive_menu=measured.evidence
            measured.options
        end
        # A repeat candidate may be waiting for a future service round.
        # service_domain and select_action_group protect *active* repeats,
        # paid branches, deadlines and committed control. Mere presence
        # must not suppress learning or recording the competing proposal.
        arbitration_phase!("common")
        task_review=nothing
        common_offer=if !frozen && services.allow.common
            # A revalidated or withdrawn continuation can change this lock
            # while the original object and position prefix remains frozen.
            current_cursors=cursor_inputs(continuation,program_cursor,relation_policy_cursor)
            current_services=current_cursors==prefix_cursors ? services :
                public_tasks(obs.available_actions,merge(task_inputs,current_cursors))
            task_review=(;locked=!current_services.allow.unlocked,
                changed=current_cursors==prefix_cursors ? nothing : current_services.proof)
            CommonControl.attach!(interventions,common_control,adjacent_memory.history,obs,
                click_scene,rec.before_ref,get(backends,"factor_kernel",nothing),knowledge.dependencies.invalid;
                binding_mode=:repeated,binding_proof=NativeActionCategory.binding_proof,
                schedule=intervention_memory.primitive_schedule,ordinal=count,
                locked=task_review.locked)
        end
        arbitration_phase!("operator_probes")
        if !frozen && services.allow.slots
            bind_slot_probes!(interventions,relations.outcomes,obs,knowledge.trials,rec.before_ref,
                operator_index,slot_probe_cache,ref->experiment_entry(rec.store,experiment_event(rec.store,ref));
                composition=get(session_contract,"permutation_plan_version",0)===PERMUTATION_PLAN_VERSION,scene=click_scene)
        end
        if !frozen && services.allow.pulse
            bind_pulse_probes!(interventions,obs,knowledge.trials,rec.before_ref,operator_index)
            bind_guide_probes!(interventions,relations.outcomes,obs,operator_index,guide_cache,rec.store;
                trials=knowledge.trials,before=rec.before_ref)
            services.allow.monitor &&
                bind_operator_probes!(interventions,operator_monitor,rec.before_ref;
                    trials=knowledge.trials,frame=last(obs.frames),index=operator_index,
                    delays=(ranked=decision.ranked,schedule=intervention_memory.primitive_schedule,
                        level=obs.levels_completed,ordinal=count))
        end
        arbitration_phase!("experiments")
        experiment_offers = if frozen
            NamedTuple[]
        else
            offered = object_probes ? mixed_prefix_experiments(experiments,obs.levels_completed,obs.available_actions,history;cell=live_history) : NamedTuple[]
            append!(offered,scheduled_experiments(experiments,decision.ranked,obs.available_actions,rec.before_ref;
                level=obs.levels_completed,history,cell=live_history))
        end
        context = relation_tasks || transfer ? current_scene : nothing
        phase_version = relation_tasks ? get(session_contract,"phase_response_contract_version",0) : 0
        interpretation_index=action_object_contract_version>=3 ? knowledge.dependencies : nothing
        phase_reader = phase_version>=2 ? phase_response_reader(relations,obs,context;
            interpretation_index,dynamic_interpretations=action_object_contract_version>=5) : nothing
        information_routing=!frozen && services.allow.information
        arbitration_phase!("circuit")
        circuit_designs = !frozen && services.allow.circuit ?
            evaluate_circuit_designs(responses,relations,context,decision,backends["circuit_query"];
                before_ref=rec.before_ref,public_output_contract,information_routing) : Dict()
        circuit_scores = circuit_design_scores(circuit_designs)
        circuit_offers = relation_tasks ? circuit_information_proposals(decision,circuit_scores,responses.scope;designs=circuit_designs) : NamedTuple[]
        distinguish_outputs = if !isempty(circuit_scores)
            controls->output_distinction_proposals(responses,decision,circuit_designs,backends["circuit_query"];controls)
        end
        relation_scores = information_routing ? comparable_information_scores(circuit_designs,circuit_scores) :
            comparable_circuit_design_scores(circuit_designs,circuit_scores)
        relation_comparison = isempty(relation_scores) ? nothing : Ref{Any}(nothing)
        information_order=information_routing ? Ref{Any}(nothing) : nothing
        arbitration_phase!("relation")
        position_bank = !frozen && services.allow.positions ?
            recover_positions!(position_cache,rec.store,entry,role_admission,adjacent_memory) : nothing
        position_trace=isnothing(position_bank) ? nothing : NamedTuple[]
        isnothing(repeat_index) || TddESCat.sync_repeat_inputs!(repeat_index,rec.store,entry.event)
        repeated_inputs=TddESCat.repeat_input_proof(repeat_index,rec.store,obs.levels_completed)
        passive=NamedTuple[]
        relation_offers = if relation_tasks
            proposed = relation_experiments(relations,obs,decision,interventions,context;meters,empty_followups,
                allow_failure_revision=TddESCat.live_revision(rec,knowledge.dependencies,relations.restart),
                position_bank,position_trace,position_method=:direct,uncertainty=relation_scores,
                circuit_ref=isnothing(relation_comparison) ? nothing : responses.scope,
                circuit_comparison=relation_comparison,information_order,
                history_model=history_experiment(responses,relations,context,obs.levels_completed;before_ref=rec.before_ref,
                    repeats=isnothing(repeated_inputs) ? nothing : repeat_index,passive),
                frontier=exploration_frontier,role_control_index=scoped_role_controls ? knowledge.dependencies : nothing,
                click_sites,joint_roles=role_version>=3,phase_responses=phase_version>=1,phase_reader,
                role_interpretation_index=action_object_contract_version>=5 ? knowledge.dependencies : nothing,
                before_ref=rec.before_ref)
            if !frozen && recursive_discovery_version>=1 && !isnothing(exploration_frontier)
                append!(proposed,delayed_history_offers(relations,obs,decision,rec.before_ref))
                recursive_discovery_version>=2 &&
                    append!(proposed,context_transfer_offers(relations,obs,decision,rec.before_ref;
                        until_observed=revision_service_version==4))
                if recursive_discovery_version>=5
                    program=history_program_offer(relations,obs,decision,rec.before_ref,remaining)
                    isnothing(program) || push!(proposed,program)
                end
            end
            append!(proposed,partition_experiments(relations,click_scene,obs,context,knowledge.receipt))
        end
        if rebound_preparation && remaining>1
            # Keep B-alone in the original relation stream. The paired A→B
            # arm competes as an ordinary experimental goal, never a control.
            for omission in relation_offers
                omission.intent==:test_rebound_omission || continue
                candidate=rebound_effect_preparation(relations,obs,omission;rebound_refinement_version,
                    all_levels=effect_preparation_version>=5)
                isnothing(candidate) || append!(goal_offers,effect_preparation_offers(
                    [candidate],nothing,decision,obs,rec.before_ref,remaining))
            end
        end
        arbitration_phase!("policy")
        batch=query_batch(rec.before_ref,obs,context,transfer;goals=shared_goals,
            share_roles=get(session_contract,"query_role_version",0)===QUERY_ROLE_VERSION)
        decision=merge(decision,(query_batch=batch,))
        guard_context=policy_evidence ? (;event=rec.before_ref,groups=confirmations.seen) : nothing
        relation_policy = if (relation_tasks || transfer) && isnothing(relations.restart)
            relation_policy_choice(knowledge.policies,relation_policy_cursor,attempted_relation_policies,
                relations,obs,decision;meters,relation=relation_offers,
                revalidate=transfer,withdrawn=target_withdrawals,guard_context)
        end
        policy_gap = if !isnothing(relation_policy_cursor) && isnothing(relation_policy)
            prior = relation_policy_cursor
            policy_interface_gap(prior,obs,decision,relations;guard_context)
        end
        if !isnothing(policy_gap) && isnothing(relations.restart)
            alternatives = filter(p->p !== relation_policy_cursor.policy,knowledge.policies)
            relation_policy = relation_policy_choice(alternatives,nothing,attempted_relation_policies,
                relations,obs,decision;meters,relation=relation_offers,
                revalidate=transfer,withdrawn=target_withdrawals,guard_context)
        end
        arbitration_phase!("endpoint")
        endpoint_projections=frozen || get(session_contract,"common_action_version",0)<54 ? nothing : NamedTuple[]
        revisits=isnothing(endpoint_projections) ? nothing : revisit_projection(adjacent_memory,knowledge,entry;
            version=session_contract["common_action_version"]>=55 ? 2 : 1)
        if !isnothing(revisits)
            adjacent_proposal=merge(adjacent_proposal,(;revisits))
        end
        endpoint = relation_tasks ? transition_experiments(relations,obs,decision,context;
            service,before_ref=rec.before_ref,projections=endpoint_projections) : NamedTuple[]
        if (relation_tasks || transfer) && isnothing(relations.restart)
            isnothing(relation_offers) && (relation_offers=NamedTuple[])
            append!(relation_offers,query_experiments!(relations,obs,decision,meters;endpoint,service,slot_sources,
                click_sites,click_offers=relation_offers))
        end
        arbitration_phase!("comparison")
        policy_yield = !isnothing(policy_experiment_after) && !isnothing(relation_policy) &&
            isnothing(relation_policy_cursor)
        comparison_context = isnothing(effect_comparisons) ? nothing : (isnothing(context) ? relation_context(obs) : context)
        contrast_reader=action_comparison && !isnothing(effect_comparisons) ?
            confirmation_distinction_reader(relation_offers,rec.before_ref,entry.event["sequence"],comparison_context;compact=compact_distinction) : nothing
        comparison = isnothing(effect_comparisons) ? nothing :
            next_effect_comparison(effect_comparisons,obs,decision.groups;context=comparison_context,confirmation,
                distinction=contrast_reader,compact=compact_distinction,condition_change=()->certified_condition_change(rec.store,entry))
        arbitration_phase!("observations")
        declared_proofs=dispatch_proofs(backends,obs,rec.before_ref,factor_role_memo)
        contrast_rows = filter(row->row.separation>0,decision.ranked)
        residual_observations=residual_omission_experiments ? knowledge.constructions.residual_omission_observations : nothing
        prepared_residual=residual_preparations && !isnothing(exploration_frontier) ?
            terminal_residual_omission_route(exploration_frontier,relations,obs,rec.before_ref) : nothing
        observe_omissions=relation_tasks && get(session_contract,"unclaimed_version",0) in 1:UNCLAIMED_VERSION
        observation_services=observe_omissions && get(session_contract,"observation_service_version",0)===OBSERVATION_SERVICE_VERSION ?
            Dict{NTuple{3,Int},Vector{NamedTuple}}() : nothing
        observation_readers=observe_omissions ? pending_observations(knowledge.dependencies,obs,rec.before_ref;
            rebind=get(session_contract,"unclaimed_version",0)>=4,services=observation_services) : ()
        open_questions = relation_tasks ? open_effect_questions(decision,knowledge.query_feedback;
            residual_observations,prepared_residual,control_validation,confirmation_groups=confirmations.seen,confirmation,
            observation_readers) : ()
        research=if observe_omissions && get(session_contract,"regulation_experiment_version",0)==1
            study=regulation_research(operator_monitor,rec.before_ref,obs,confirmations.seen;confirmation)
            study=regulation_intervention(study,rec.next_sequence,get(session_contract,"withhold_regulation_sequence",nothing))
            study.status==:offered && push!(open_questions,regulation_offer(study))
            study
        end
        if !isnothing(binding_methods)
            binding_lookup=binding_probe_index!(binding_methods,relations,confirmations.seen,
                knowledge.dependencies.invalid,obs)
            decision=merge(decision,(;binding_lookup))
        end
        arbitration_phase!("frontier")
        frontier = if relation_tasks && !isnothing(exploration_frontier)
            residual_search=if residual_preparations
                observations=Dict{String,NamedTuple}()
                read_target(ref)=get!(() -> experiment_entry(rec.store,experiment_event(rec.store,ref)),observations,ref)
                current=Set(q.residual_omission_probe.scope for q in open_questions if hasproperty(q,:residual_omission_probe))
                (;knowledge,history,current,read=read_target,groups=confirmations.seen,sequences=rec.sequence_by_event,
                    before=rec.before_ref,cutoff=entry.event["sequence"],branching=residual_omission_version==4)
            end
            (;search=exploration_frontier,agenda=relations,observation=obs,decision,context,residual_search)
        end
        repair_offers=frozen || isempty(knowledge.open_repairs) ? () :
            open_repair_offers(knowledge,decision,obs,history,meters,rec.before_ref)
        arbitration_phase!("spatial_controls")
        spatial_offer=spatial_choice
        science_scope=(before_ref=rec.before_ref,cutoff=entry.event["sequence"],context)
        spatial_use=!relation_tasks || isnothing(spatial) || isnothing(visual) ? nothing :
            spatial_control_use(knowledge.dependencies,spatial,spatial_offer,visual.field,obs)
        withheld_motions=NamedTuple[]
        spatial_services=if control_routing && scoped_control_ranking && spatial_start_version==4
            function read_motion(ref,seed)
                trial=experiment_event(rec.store,ref)
                prior=experiment_event(rec.store,seed)
                trial["event_id"]==ref && trial["before_ref"]==prior["event_id"]==seed &&
                    prior["completion"]==trial["completion"]=="confirmed" &&
                    prior["sequence"]<trial["sequence"]<=entry.event["sequence"] || return nothing
                return (experiment_entry(rec.store,prior).observation,experiment_entry(rec.store,trial).observation)
            end
            prefix=if get(session_contract,"metered_motion_version",0)==1
                excluded=get(session_contract,"withhold_motion_grant_sequence",nothing)
                u->eligible_metered_prefix!(withheld_motions,u,excluded,
                    metered_prefix(u,rec.store,rec.before_ref,entry.event["sequence"]),knowledge.dependencies)
            end
            if !isnothing(prefix)
                spatial_use=metered_spatial_use(knowledge.dependencies,spatial,visual,obs,spatial_use,prefix)
            end
            ref=!frozen && get(session_contract,"motion_experiment_version",0)==2 ? rec.before_ref : nothing
            spatial_control_services(knowledge.dependencies,spatial,visual,obs,entry.event["sequence"],spatial_offer,read_motion;
                prefix,before_ref=ref,remaining)
        else
            ()
        end
        arbitration_phase!("constructions")
        search_boundary=search_enabled ? TddESCat.ExperimentSearch.boundary(
            knowledge.dependencies,obs,rec.before_ref,remaining,build.build) : nothing
        construction_offers=action_comparison ? construction_observation_offers(knowledge,obs,rec.before_ref,decision.ranked) : ()
        if relation_tasks && !isempty(goal_offers)
            before_outputs=get(knowledge.access.output_events,rec.before_ref,())
            preparations=Dict{String,Truth}()
            goal_context=control_use_context(obs,live_history)
            goal_offers=map(goal_offers) do offer
                use=goal_control_use(knowledge.dependencies,offer,obs;state_history=live_history,history,
                    typed_observations=before_outputs,context=goal_context,preparations)
                return isnothing(use) ? offer : merge(offer,(control_use=use,))
            end
            if !isnothing(resumed_goal.offer)
                resumed=findfirst(g->g.note===resumed_goal.offer.note,goal_offers)
                use=isnothing(resumed) ? nothing : get(goal_offers[resumed],:control_use,nothing)
                if !isnothing(use)
                    filter!(g->g.note===resumed_goal.offer.note || get(get(g,:control_use,(;)),:scope,nothing)!=use.scope,
                        goal_offers)
                end
            end
        end
        arbitration_phase!("windows")
        receipt_goal=adopt_projected_receipts ? projected_receipt_goal(goal_cursor,item) : nothing
        window_requests=available_window_requests(rec.store,epoch.parent,
            !frozen && get(session_contract,"self_diagnosis_version",0) in (1,2,3))
        preservation=[r for r in window_requests if r["owner"]=="preservation"]
        if !isempty(preservation)
            present_context=response_digest(control_use_context(obs,live_history))
            filter!(r->r["context"]==present_context,preservation)
        end
        history_routing_version=get(session_contract,"window_history_routing_version",1)
        window_history=relation_tasks ? active_window_history_request(window_requests,relations,obs,context;
            routing_version=history_routing_version) : nothing
        joint_trial=isnothing(joint_methods) ? nothing : joint_method_offer!(joint_methods,relations,
            confirmations.seen,knowledge.dependencies,obs,click_sites,rec.before_ref,decision.ranked)
        if !isnothing(joint_trial) && !isnothing(joint_trial.offer)
            push!(relation_offers,joint_trial.offer)
        end
        if !isnothing(discovery)
            GeneratedReads.refresh!(discovery,knowledge,obs,rec.before_ref)
        end
        arbitration_phase!("effect_invention")
        generated=if generated_enabled
            commands=[action_key(r.action) for r in decision.ranked]
            GeneratedRoutes.align!(generated_routes,discovery.anchor)
            forecasts=TddESCat.discovery_forecasts(discovery,obs,rec.before_ref,commands)
            needs=remaining>1 ? TddESCat.discovery_requirements(discovery,obs,rec.before_ref) : ()
            GeneratedRoutes.prepare(generated_routes,obs,rec.before_ref,commands,forecasts,needs,remaining;
                invalid=knowledge.dependencies.invalid,observations=discovery.samples,assess_value=step_review,
                review_sources=search_enabled)
        end
        generated_offers=isnothing(generated) ? () : generated.offers
        search_readers=search_enabled ? Ref{Any}(nothing) : nothing
        search_plan=search_enabled ? TddESCat.ExperimentSearch.prepare(knowledge,discovery,generated_routes,
            obs,commands,forecasts,generated,remaining,confirmations.seen,build.build;frozen=search_boundary,readers=search_readers) : nothing
        search_questions=isnothing(search_plan) || isempty(search_plan.offers) ? open_questions :
            (open_questions...,search_plan.offers...)
        reverse_preview=if hasproperty(reverse_fields,:reverse_journal)
            TddESCat.ReverseExperiments.preview(reverse_fields.reverse_journal,discovery,commands,
                obs,search_boundary.build,remaining,knowledge.dependencies.invalid)
        end
        if !isnothing(reverse_preview)
            question=TddESCat.ReverseExperiments.ballot(reverse_preview.plan)
            isnothing(question) || (search_questions=(search_questions...,question))
        end
        if hasproperty(search_plan,:whole_trial)
            question=TddESCat.RecursiveWholes.ballot(rec.before_ref,search_plan.whole_trial)
            search_questions=(search_questions...,question)
        end
        if hasproperty(search_plan,:revision_preview) && !isnothing(search_plan.revision_preview.trial)
            question=TddESCat.RevisionTrials.ballot(rec.before_ref,search_plan.revision_preview.trial)
            search_questions=(search_questions...,question)
        end
        if hasproperty(search_plan,:factor_trial)
            question=TddESCat.FactorUses.ballot(rec.before_ref,search_plan.factor_trial)
            search_questions=(search_questions...,question)
        end
        phase_methods=get(session_contract,"effect_invention_version",0)===EFFECT_CONSTRUCTION_VERSION ?
            effect_menu(knowledge,entry,decision.ranked;frozen,release=get(session_contract,"effect_transport_version",0)===6,
                admitted_only=get(session_contract,"phase_branch_version",0) in (1,2),
                repair_probes=get(session_contract,"phase_branch_version",0)===2) : nothing
        effect_offers=isnothing(phase_methods) ? () : phase_methods.offers
        # Only recompute the service domain and the winner's commitment.
        # Neither selection nor a rejected preview consumes the service.
        choose_round = (base,operational_offers)->task_arbitration(base,spatial_choice,interventions,relation_offers,experiment_offers;
            operational_offers,
            contrast=contrast_rows,circuit=circuit_offers,distinguish_outputs,
            information_routing,information_order=information_routing ? information_order[] : nothing,
            qualify=p->declared_proofs(p).admitted,assess_use=declared_proofs,evidence_frame=last(obs.frames),
            program=false,program_offers,goal_offers,continuing_contact,open_questions=search_questions,repair_offers,
            conditional=!isnothing(goal_cursor) || !isnothing(base.follow) ||
                get(something(policy_note,Dict()),"status",nothing) == "ready",
            object_probes,policy=isnothing(relation_policy) ? nothing : relation_policy.proposal,
            continuing_policy=!transfer && !isnothing(relation_policy_cursor) && isnothing(policy_gap),
            policy_yield=transfer || policy_yield,frontier,confirmation,
            comparison,endpoint,service,science_scope,qualify_control_uses=relation_tasks,spatial_use,spatial_services,
            control_index=scoped_control_ranking ? knowledge.dependencies : nothing,
            literal_worker=get(backends,"factor_kernel",nothing),literal_available=relation_tasks ? obs.available_actions : nothing,
            receipt_goal,projected_predecessor=!frozen && projected_distinction_version>=3 ? rec.before_ref : nothing,
            compatible_service_votes,receipt_frontier_routes,action_comparison,compact_distinction,
            finite_route=action_comparison && compact_version==2,action_tradeoffs=action_comparison_version>=2,
            protect_opportunities=action_comparison && action_comparison_version==3,remaining_actions=remaining,
            joint_service=!frozen && revision_service_version>=3,
            control_collection,construction_offers,effect_offers,generated_offers,window_history,preservation,preservation_feedback_version,
            service_projection=isnothing(endpoint_projections) ? nothing : NativeActionCategory.projection,
            control_routing,revisits,repeated_inputs,endpoint_preview=action->bind_transition_trials(relations,nothing,obs,action,
                decision.groups;context,before_ref=rec.before_ref,required_endpoint=true),
            share_observations=observe_omissions && get(session_contract,"unclaimed_version",0)>=3,
            source_routes=!frozen && get(session_contract,"source_route_version",0)==1,
            phase_routes=!frozen && get(session_contract,"phase_route_version",0)===1,
            motion_priority=get(session_contract,"motion_priority_version",0)===1,
            withhold_priority=get(session_contract,"withhold_motion_priority_sequence",nothing),
            scope_rotation_version,permutation_routes=!frozen && get(session_contract,"permutation_route_version",0)==1,
            coverage_service=coverage_service_version==1 && !frozen,experiment_deadline_version,spatial_start_version)
        arbitration_phase!("global_vote")
        response_round=nothing
        if !frozen && !isnothing(adjacent_memory.quotient)
            preview=(ar,live,proposal)->preview_operational(adjacent_memory,knowledge,entry,ar,live,proposal,common_offer)
            restore_base=()->begin
                role_locked && error("Cannot substitute an authorized continuation")
                baseline=adjacent_selection(adjacent_memory,knowledge,entry,decision.ranked;
                    locked=false,prefix=role_prefix,force_baseline=true,ranking=projection.ranking)
                isnothing(revisits) || (baseline=merge(baseline,(;revisits)))
                baseline.item,baseline
            end
            response_round=resolve_response_round(choose_round,preview,item,adjacent_proposal,
                role_admission.allowed,restore_base)
            item=response_round.item
            adjacent_proposal=response_round.proposal
        end
        arbitration=isnothing(response_round) ? choose_round(item,()) : response_round.ar
        arbitration_phase!("attachment")
        arbitration = attach_phase_response(arbitration,phase_reader)
        output_distinctions=something(arbitration.output_distinctions,(;compared=Dict(),prepared=Dict(),sources=Dict()))
        execution_stage!("prediction")
        prediction_started = time_ns()
        selected = arbitration.choice
        generated_record=isnothing(generated) ? nothing : GeneratedRoutes.freeze(generated,arbitration;
            lookup=extra->TddESCat.discovery_forecasts(discovery,obs,rec.before_ref,extra))
        if !isnothing(comparison) && selected.action != comparison.action
            comparison = nothing
        end
        certified_repeat = !isnothing(confirmation) && selected.action == confirmation.action ? confirmation : nothing
        comparison_task = isnothing(comparison) ? nothing : comparison_record(comparison,obs)
        program_selected = !isnothing(arbitration.program_offer)
        goal_selected = !isnothing(arbitration.goal_offer)
        shared_branches = if !goal_selected && !isnothing(goal_cursor) && :base in arbitration.sources &&
                selected.action==item.action && hasproperty(item,:projected_choices)
            item.projected_choices
        end
        learned_preparation=nothing
        if goal_selected
            g = arbitration.goal_offer
            # An experimental route may accompany a base command. Its
            # disjunction must not replace the base owner's selected ports.
            if !(hasproperty(g,:effect_cursor) && selected.source==:base && selected.control)
                item=g.item
            end
            policy_note,goal_cursor = g.note,g.cursor
            haskey(g.note,"goal_plan") && (learned_preparation=g.preparation)
            hasproperty(g,:repair_cursor) && (program_cursor = g.repair_cursor)
        end
        if program_selected
            p = arbitration.program_offer
            item,program_note,program_cursor,program_forecast,program_attempt = p.item,p.note,p.cursor,p.forecast,p.attempt
            if hasproperty(item,:program_numeric_probe)
                program_note["numeric_step"] = program_numeric_contract(item,rec.before_ref)
            end
            if !isnothing(program_forecast)
                if hasproperty(program_forecast,:contact_target) && !(selected.source==:spatial && !isnothing(arbitration.control_use))
                    spatial_choice = nothing
                end
                if !goal_selected
                    goal_cursor = nothing
                    policy_note = nothing
                end
            end
        end
        scalar_supplement=meter_activation==3 ? selected_scalar_supplement!(decision,selected.action) : nothing
        relation_choice = selected.source == :frontier ? arbitration.frontier_task : arbitration.relation_offer
        if selected.action != item.action || (!program_selected && !goal_selected && selected.source != :base)
            choice = findfirst(row->row.action == selected.action,decision.ranked)
            if isnothing(choice)
                meter_activation==3 && error("Selected command missing after scalar arbitration")
                push!(decision.ranked,decision.evaluate_action(selected.action))
                rank_public!(decision.ranked)
                choice = findfirst(row->row.action == selected.action,decision.ranked)
            end
            item = merge(decision.ranked[choice],(reason=selected.reason,))
        end
        # A co-served terminal probe still predicts the landing when the
        # program owns the same command. An unserved proposal cannot do so.
        if !isnothing(spatial_offer) && spatial_offer.reason=="inspect_unseen_neighborhood" &&
                !any(p->p.source==:spatial && p.ready && p.question in arbitration.served,arbitration.candidates)
            spatial_choice=nothing
        end
        if spatial_start_version>=4 && !isnothing(spatial_offer) && !isnothing(get(spatial_offer,:contact,nothing))
            spatial_choice=any(p->p.source==:spatial && p.question in arbitration.served,arbitration.candidates) ?
                spatial_offer : nothing
        end
        if !isnothing(spatial_choice) && selected.action != Dict("id"=>spatial_choice.id)
            spatial_choice = nothing
        end
        if !goal_selected && (:base ∉ arbitration.sources || !isnothing(projected_distinction_marker(policy_note)))
            policy_note = nothing
            goal_cursor = nothing
        end
        if !isnothing(goal_cursor) && !isnothing(shared_branches)
            # A different owner may dispatch the same command. Its own
            # prediction cannot stand in for the policy's complete branches.
            item=merge(item,(projected_choices=shared_branches,))
        end
        experiment = arbitration.experiment_offer
        intervention = arbitration.intervention_offer
        object_probes && (intervention = executed_intervention(intervention,click_scene,item.action))
        intervention_goal = isnothing(intervention) ? nothing : intervention.goal
        target_offer=transfer ? relation_policy : nothing
        (:relation_policy in arbitration.sources) || (relation_policy = nothing)
        circuit_index = findfirst(c->c.action==selected.action,circuit_offers)
        circuit_offer = isnothing(circuit_index) ? nothing : circuit_offers[circuit_index]
        served_circuit = !isnothing(circuit_offer) && any(p->p.source==:circuit && p.action==selected.action &&
            p.question in arbitration.served && !hasproperty(p,:output_distinction),arbitration.candidates)
        relation_proposal = if transfer
            isnothing(relation_policy) ? nothing : relation_policy.proposal
        elseif relation_tasks
            if !isnothing(relation_policy)
                relation_policy.proposal
            elseif served_circuit && arbitration.choice.source==:circuit && !hasproperty(selected,:output_distinction)
                circuit_offer
            elseif !isnothing(relation_choice) && relation_choice.action == selected.action
                relation_choice
            else
                tests = isnothing(intervention) ? nothing : get(intervention,:tests,nothing)
                isnothing(tests) && (tests = prepare_relation_tests(relations,context,obs,decision.groups,
                    item.action;meters,condition_view))
                isempty(tests) ? nothing : (action=item.action,intent=:apply_relation,tests,reads=String[],obligation=nothing)
            end
        end
        required_endpoint=selected.source==:public_goal && endpoint_preparation_note(policy_note)
        if relation_tasks
            relation_proposal = bind_transition_trials(relations,relation_proposal,obs,item.action,decision.groups;
                context,before_ref=rec.before_ref,required_endpoint=required_endpoint || :endpoint in arbitration.sources ||
                    query_requires_endpoint(batch,arbitration))
        end
        relation_proposal = bind_relation_reads(relations,relation_proposal,obs,item.action)
        frontier_preparation_proposal=!receipt_frontier_routes && hasproperty(arbitration.frontier_task,:route) &&
            (!hasproperty(relation_proposal,:route) || arbitration.frontier_task.route isa FrontierBranchRoute) ?
            arbitration.frontier_task : nothing
        checked = isnothing(relation_proposal) ? (role=nothing,resource=nothing) : declared_proofs(relation_proposal)
        role_proof,resource_proof = checked.role,checked.resource
        relation_task = isnothing(relation_proposal) ? nothing : relation_task_record(relation_proposal)
        task = advancement_task(learned_goal,visual,spatial,obs,spatial_choice)
        policy_task = policy_task_record(selected_policy,learned_goal,spatial_choice)
        isnothing(policy_task) || (policy_task = merge(policy_task,(use_scope=policy_scope,)))
        plan_reads = isnothing(goal_cursor) ? String[] : reduce(vcat,
            (recovery_reads(rec,model) for model in knowledge.active if haskey(goal_cursor.node.dependencies,model.rule.id));
            init=String[])
        isnothing(generated_record) || union!(plan_reads,generated_record.reads)
        effect_cursor=goal_selected ? get(arbitration.goal_offer,:effect_cursor,nothing) : nothing
        if !isnothing(effect_cursor)
            for model in knowledge.active
                haskey(effect_cursor.node.dependencies,model.rule.id) && append!(plan_reads,recovery_reads(rec,model))
            end
            append!(plan_reads,projected_receipt_dependencies(effect_cursor.node.dependencies))
            for alternative in get(arbitration.goal_offer.item,:projected_choices,())
                append!(plan_reads,alternative.contract.coverage.reads)
            end
        end
        reviews=[it.successor_review for it in decision.ranked if !isnothing(it.successor_review)]
        for review in reviews
            union!(plan_reads,projection_review_reads(review))
        end
        # Even an unserved preimage can affect arbitration. Keep its actual
        # support and exclusions with the dispatch that compared it.
        for p in arbitration.candidates
            hasproperty(p,:preparation_probe) || continue
            witness=p.preparation_probe.preimage
            (hasproperty(witness.preimage,:successor_review) || hasproperty(witness.preimage,:distribution)) &&
                union!(plan_reads,witness.reads)
        end
        if !isnothing(goal_cursor) && qualify_projected_effects
            for ref in keys(goal_cursor.node.dependencies)
                event=something(projected_refutation_event(ref),ref)
                haskey(knowledge.projections.abstraction_trials,event) && push!(plan_reads,event)
            end
            trace=isnothing(learned_preparation) ? projected_trace(goal_cursor) : policy_note["steps"]
            projected_support_reads!(plan_reads,trace)
            # A suffix can acquire new witnesses for the same visible classes.
            # Retain both the original proof and the current dispatch evidence.
            branches=get(item,:projected_choices,())
            if any(b->hasproperty(get(b.contract,:receipt_successor,nothing),:partition),branches)
                for branch in branches
                    append!(plan_reads,branch.contract.coverage.reads)
                end
                if !isnothing(policy_note) && !haskey(policy_note,"projected_choices")
                    policy_note["projected_choices"]=[projection_record(b.contract,last(obs.frames)) for b in branches]
                end
            end
            if !isnothing(policy_note)
                policy_note["projected_state"]=goal_cursor.state
                policy_note["projected_steps_sha256"]=semantic_hash(trace)
                hasproperty(selected,:receipt_goal) && (policy_note["receipt_goal"]=selected.receipt_goal)
            end
        end
        for obligation in query_obligations
            hasproperty(obligation.gap.query,:scene_dimension) && union!(plan_reads,obligation.reads)
        end
        for comparison in get(decision,:lift_comparisons,())
            union!(plan_reads,comparison.reads)
        end
        # Ranking may defer a confirmed consumer. Its recheck still read
        # the live survey, motion and progress sources on this dispatch.
        contact_review=get(resumed_goal,:contact_current,nothing)
        change=get(resumed_goal,:change,nothing)
        if hasproperty(change,:contact_boundary)
            contact_review=change.current
        end
        if !isnothing(contact_review)
            union!(plan_reads,contact_review.scope.sources,contact_review.row.reads)
        end
        isnothing(live_history) || append!(plan_reads,live_history.reads)
        experiment_sources=get(output_distinctions.sources,action_key(item.action),())
        for source in experiment_sources
            union!(plan_reads,source.reads)
        end
        if any(p->p.action==item.action && p.question in arbitration.served && hasproperty(p,:output_distinction),
                arbitration.candidates)
            evidence=output_distinctions.compared[action_key(item.action)].conditions
            union!(plan_reads,evidence.weight_events)
        end
        for p in arbitration.candidates
            p.action==item.action && p.question in arbitration.served || continue
            if p.source==:intervention && p.reason=="distinguish_changed_object_context"
                union!(plan_reads,last(p.subject).reads)
            end
            p.source==:relation || continue
            if p.reason in ("distinguish_changed_context","test_context_suffix","test_context_transfer","test_conditional_history")
                union!(plan_reads,last(p.subject).reads)
            elseif p.reason=="prepare_history_response"
                union!(plan_reads,history_preparation_reads(last(p.subject),rec.before_ref))
            end
        end
        isnothing(task) || append!(plan_reads,task.reads)
        if !isnothing(joint_trial) && !isnothing(joint_trial.e.program) &&
                (item.action["id"]==6 || !isnothing(joint_trial.offer))
            union!(plan_reads,joint_method_reads(joint_trial.e.cases))
        end
        isnothing(policy_task) || append!(plan_reads,policy_task.reads)
        isnothing(intervention_goal) || append!(plan_reads,intervention_goal.reads)
        if !isnothing(experiment)
            for d in experiment.duties
                purpose=get(d.proposal,:obligation,nothing)
                isnothing(purpose) || push!(plan_reads,purpose.baseline_event)
            end
        end
        for binding in arbitration.program_binding_offers
            union!(plan_reads,binding.note["event_reads"])
        end
        isnothing(policy_counterexample) || push!(plan_reads,policy_counterexample.event)
        isnothing(policy_note) || append!(plan_reads,get(policy_note,"event_reads",String[]))
        policy_yield && push!(plan_reads,policy_experiment_after)
        if program_selected
            program = program_cursor.program
            append!(plan_reads,program.sources)
            isnothing(program.available_after) || push!(plan_reads,program.available_after)
            interface=get(program_note,"interface_read",nothing)
            if !isnothing(interface)
                union!(plan_reads,interface.reads)
                if !isnothing(interface.confirmation)
                    push!(plan_reads,interface.confirmation.event)
                    hasproperty(interface.confirmation,:recovered_at) && push!(plan_reads,interface.confirmation.recovered_at)
                end
            end
            application = something(get(item,:program_application,nothing),(;))
            for channel in (:shared_inputs,:shared_roles)
                for r in get(application,channel,())
                    push!(plan_reads,r.event)
                    hasproperty(r,:recovered_at) && push!(plan_reads,r.recovered_at)
                end
            end
            for r in values(get(application,:inputs,Dict()))
                hasproperty(r,:recovered_at) && append!(plan_reads,[r.event,r.recovered_at])
            end
            role=get(program_note,"command_role_read",nothing)
            isnothing(role) || append!(plan_reads,[role.before,role.event])
            numeric_program_step = get(program_note,"numeric_step",nothing)
            if !isnothing(numeric_program_step)
                append!(plan_reads,numeric_program_step.reads)
            end
            if !isnothing(program_forecast)
                if hasproperty(program_forecast,:regression)
                    append!(plan_reads,program_forecast.regression.reads)
                end
                for step in program_forecast.path
                    append!(plan_reads,recovery_reads(rec,step.item.chosen.model))
                    append!(plan_reads,step.item.projection_contract.reads)
                    append!(plan_reads,step.successor.coverage.reads)
                    for proof in projected_effect_proofs(step.item.chosen)
                        push!(plan_reads,proof.control_validation.event)
                    end
                end
                if !isnothing(program_forecast.continuation)
                    projected_support_reads!(plan_reads,program_forecast.continuation)
                    rules = Set(step["rule"] for step in program_forecast.continuation)
                    for model in knowledge.active
                        model.rule.id in rules && append!(plan_reads,recovery_reads(rec,model))
                    end
                end
            end
        end
        projected = item.projection_contract
        projection_choice = item.chosen
        if isnothing(projected) && !isnothing(item.projection_probe)
            projection_choice,projected = item.projection_probe
        elseif isnothing(projected) && isnothing(get(item,:successor_review,nothing)) && !isnothing(projection_choice) &&
                (composing || !isnothing(spatial) || programs_pending)
            projected = projected_contract(knowledge.projections,projection_choice,last(obs.frames),history;action=item.action,public_input=obs)
            if effect_evidence.review_successors && projection_allowed(projected;require_actions=true)
                source=ProjectedState(last(obs.frames),sort(obs.available_actions),history)
                refuted=disproved_projection(knowledge.projections,obs,source,action_key(item.action),projected.rule,
                    projected.mechanism,projected.frame;next_actions=projected.coverage.next_actions,
                    state_history=live_history,verified=true)
                isnothing(refuted) || (projected=nothing)
            end
        end
        if !isnothing(projected)
            observable_successors && (projected=merge(projected,(observable_successor_version=1,)))
            append!(plan_reads,[projected.training;projected.reads])
            (hasproperty(projected,:receipt_successor) || hasproperty(projected,:successor_review)) &&
                append!(plan_reads,projected.coverage.reads)
        end
        # No lazy recipe may cross the selected action's evidence boundary.
        for group in item.forecasts
            has_pending_count(group.claims) && restore_count_identities!(group.claims)
        end
        control_collection && (item=control_observation_forecasts(item,arbitration.control_offers))
        residual_omissions && (item=freeze_residual_omissions(item,knowledge,obs,decision.groups))
        compare_parent_predictions && (item=freeze_parent_predictions(item,prediction_training))
        claims = forecast_claims(item.forecasts)
        query_composition=append_forecast_reads!(plan_reads,claims)
        # The choice still depends on every competing formula, including
        # dormant or withdrawn ones, even when a claim has narrower evidence.
        for group in item.forecasts
            hasproperty(group.choice,:count_bases) || continue
            union!(plan_reads,only(group.choice.fragments).reads)
        end
        prediction = predict_public(rec,item;plan_reads,intervention_goal)
        if program_selected && hasproperty(item,:program_probe)
            prediction = freeze_program_probe(rec,item,plan_reads,prediction)
            if haskey(program_note,"numeric_step")
                prediction.payload["predicted_values"]["program-numeric-step"] = program_note["numeric_step"]
                push!(prediction.payload["query_scope"],"program-numeric-step")
                sort!(prediction.payload["query_scope"])
            end
        end
        claim_keys=if !isempty(claims)
            if isnothing(prediction)
                prediction = (before_ref=rec.before_ref,payload=Dict{String,Any}(
                    "model_version"=>"competing-effects-" * content_hash(JSON.json(sort!(unique(claim_definitions(claims))))),
                    "binding"=>[],"action"=>item.action,"guard_truth"=>"unknown","query_scope"=>String[],
                    "predicted_values"=>Dict{String,Any}(),"event_reads"=>unique([rec.before_ref;plan_reads]),
                    "enumeration_complete"=>false,"assumptions"=>["unverified_competing_effects"]))
            end
            forecast_values=prediction.payload["predicted_values"]
            keys_for_view=prospective_effect_claim_keys(forecast_values,claims)
            freeze_effect_values!(forecast_values,item.forecasts;inline_claims=isnothing(keys_for_view))
            prediction.payload["query_scope"] = sort!(collect(keys(forecast_values)))
            keys_for_view
        end
        needs_plan_reads = isnothing(prediction)
        isnothing(relation_task) || (prediction = relation_prediction(rec,item,prediction,relation_task;role_proof,resource_proof))
        conditional_response = isnothing(effect_comparisons) ? nothing :
            controlled_response(effect_comparisons,obs,item.action;state_history=effect_history)
        isnothing(conditional_response) || (prediction = add_response_prediction(rec,item,prediction,"controlled-response",conditional_response))
        isnothing(comparison_task) || (prediction = add_response_prediction(rec,item,prediction,"repeat-response",comparison_task))
        visual_preparation = if !isnothing(visual_ticket) && spatial_choice===visual_ticket.proposal
            visual_ticket.preparation
        end
        if !isnothing(spatial_choice)
            reads = unique([rec.before_ref;spatial_choice.reads])
            isnothing(visual_preparation) || union!(reads,visual_preparation.role_reads)
            spatial_version = "spatial-" * content_hash(JSON.json(spatial_choice))
            if isnothing(prediction)
                prediction = (before_ref=rec.before_ref,payload=Dict{String,Any}(
                    "model_version"=>spatial_version,
                    "binding"=>[], "action"=>item.action,"guard_truth"=>"unknown",
                    "query_scope"=>String[],"predicted_values"=>Dict{String,Any}(),
                    "event_reads"=>reads,"enumeration_complete"=>false,
                    "assumptions"=>[item.reason]))
            else
                prediction.payload["event_reads"] = unique([prediction.payload["event_reads"];reads])
            end
            prediction.payload["spatial_experiment"] = spatial_choice
            prediction.payload["spatial_model_version"] = spatial_version
            isnothing(visual_preparation) || (prediction.payload["visual_preparation"]=visual_preparation)
            if !isnothing(get(spatial_choice,:expected,nothing))
                prediction.payload["predicted_values"]["visual_signal"] = spatial_choice.expected
                prediction.payload["query_scope"] = sort!(collect(keys(prediction.payload["predicted_values"])))
            end
        end
        needs_plan_reads && freeze_late_plan_reads!(prediction,plan_reads)
        id = command_id(rec.next_sequence)
        plan = selected.source == :repeat_confirmation || !isnothing(comparison) || composing || required_endpoint || program_selected || goal_selected ||
            !isnothing(arbitration.control_use) || !isnothing(projected_distinction_marker(policy_note)) ||
            isnothing(config.planning) || isnothing(item.follow) ? nothing :
            propose_condition_plan(item,id)
        if !isnothing(plan)
            policy_note = Dict("operation"=>"freeze_projected_policy","status"=>"ready",
                "goal"=>"observed_condition_then_bound_effect","first"=>item.action,
                "next"=>plan.target.action,"dependencies"=>plan.policy.dependencies)
        end
        execution_stage!("seal")
        finished_decision = time_ns()
        timing_seconds = (observation=(ranking_started-decision_started)/1e9,
            action_ranking=(spatial_started-ranking_started)/1e9,
            goal_and_spatial_planning=(programs_started-spatial_started)/1e9,
            program_selection=(tasks_started-programs_started)/1e9,
            task_arbitration=(prediction_started-tasks_started)/1e9,
            action_binding_and_prediction=(finished_decision-prediction_started)/1e9)
        decision_record = Dict("command_id"=>id,"before_ref"=>rec.before_ref,"action"=>item.action,
            "query_composition"=>query_composition,
            "reason"=>item.reason,"tried_after_previous"=>get(attempts,action_key(item.action),0),
            "decision_seconds"=>(finished_decision-decision_started)/1e9,
            "confirmed_to_decision_seconds"=>(finished_decision-ready_at)/1e9,
            "timing_seconds"=>timing_seconds,
            "candidates"=>[Dict("action"=>x.action,"reason"=>x.reason,"rank"=>x.rank,
                "projected_sources"=>[(;rule=c.model.rule.id,mechanism=active_id(c.model),c.expected,
                    bindings=program_input.(c.fragments)) for c in get(x,:effect_sources,())],
                "relation_reads"=>x.relation_reads,"projection_conflicts"=>x.projection_conflicts) for x in decision.ranked],
            "coordinate_domain"=>Dict("visible_candidates"=>decision.click_count,
                "protocol_points"=>6 in obs.available_actions ? 4096 : 0,
                "attempted"=>sum(key[1] == 6 for key in keys(attempts);init=0)))
        isnothing(generated_record) || (decision_record["generated_route"]=generated_record)
        isnothing(task_review) || (decision_record["controller_review"]=task_review)
        if !isnothing(role_admission)
            decision_record["operational_domain"]=freeze_response_domain(role_admission,decision.ranked)
            retried=adjacent_proposal.restriction
            decision_record["adjacent_admission"]=(;version=1,initial=initial_restriction,
                retry=initial_restriction===retried ? nothing : retried)
            isnothing(position_bank) || (decision_record["position_recovery"]=position_readout(position_bank,position_trace))
        end
        if !isnothing(startup_measurement) && rec.ordinary_sent==0 && entry.event["before_ref"]===nothing
            decision_record["online_startup"]=startup_measurement
        end
        isempty(reviews) || (decision_record["projected_successor_reviews"]=reviews)
        isnothing(public_goal_bindings) || (decision_record["public_goal_bindings"]=public_goal_bindings)
        if recursive_discovery_version>=1 && !frozen
            candidates=discovery_offers(arbitration,goal_offers)
            isempty(candidates) || (decision_record["discovery_offers"]=candidates)
        end
        obligations=get(decision,:discovery_obligations,())
        if hasproperty(decision,:family_searches)
            freeze_family_searches!(decision_record,decision,arbitration,policy_note)
        elseif recursive_discovery_version>=4 && !isempty(obligations)
            filter!(r->get(r,:kind,nothing)!=:family_control || haskey(arbitration.planning_proofs,r.projection),obligations)
        end
        if !frozen && role_version>=4
            decision_record["role_readout_scopes"]=route_role_readouts!(obligations,arbitration)
        end
        isempty(obligations) || (decision_record["discovery_obligations"]=obligations)
        isempty(query_obligations) || (decision_record["abstract_query_obligations"]=unique(query_obligations))
        isempty(get(decision,:lift_reviews,())) || (decision_record["lift_reviews"]=decision.lift_reviews)
        isempty(get(decision,:lift_comparisons,())) || (decision_record["lift_comparisons"]=decision.lift_comparisons)
        if relation_tasks
            lookup=get(decision,:binding_lookup,nothing)
            isnothing(lookup) || (decision_record["binding_method"]=lookup.audit)
            isnothing(joint_trial) || (decision_record["joint_role_method"]=freeze_joint_method(joint_trial,arbitration,item.action))
            decision_record["context_coverage"] = frozen_context_coverage(exploration_frontier,relations,obs;lookup)
            history_prediction = freeze_history_prediction(responses,relations,context,item.action,rec.before_ref,id;
                selected_ticket=history_dispatch_ticket(arbitration))
            isnothing(history_prediction) || (decision_record["history_prediction"] = history_prediction)
        end
        if !isnothing(click_sites)
            coverage=get(decision_record,"context_coverage",nothing)
            prior_actions=isnothing(coverage) ? nothing : coverage.previous
            # Ordinary and revalidation decisions expose their candidates.
            # A frozen decision without arbitration exposes only the selected address.
            grid_candidates = grid_version===1 ? (relation_tasks || transfer ? arbitration.candidates : ()) : nothing
            decision_record["click_binding_domain"]=frozen_click_domain(obs,click_sites,rec.before_ref,item.action,
                prior_actions;candidates=grid_candidates)
        end
        if !isnothing(producer_audit)
            decision_record["goal_batch"]=goal_producer_record(producer_audit,rec.before_ref,obs,history,
                meters,coordinates,programs_pending,arbitration)
        end
        if !isempty(shared_goals)
            alternatives=NamedTuple[]
            for offered in goal_offers
                goal_info=get(offered.note,"goal",nothing)
                goal_info isa AbstractDict && get(goal_info,"relation",nothing)=="public_advancement" || continue
                risk=get(goal_info["preparation"],:risk,nothing)
                alternate=(;definition=isnothing(risk) ? goal_info["definition"] : risk.parent,kind=:atom,
                    action=offered.item.action,operation=offered.note["operation"],reads=get(offered.note,"event_reads",String[]))
                push!(alternatives,isnothing(risk) ? alternate : merge(alternate,(risk_reader=goal_info["definition"],)))
            end
            for offered in program_offers
                goal_info=get(something(offered.forecast,(;)),:public_goal,nothing)
                isnothing(goal_info) && continue
                push!(alternatives,(;definition=goal_info.definition,kind=:program,action=offered.item.action,
                    operation=offered.forecast.contract,program=offered.cursor.program.definition,reads=offered.forecast.regression.reads))
            end
            decision_record["goal_producers"]=(;before_ref=rec.before_ref,goals=goal_query_record.(shared_goals),alternatives)
        end
        if !isnothing(live_history)
            decision_record["state_definition"] = live_history
        end
        decision_record["adopted_proofs"] = adopted_control_proofs(selected,item,rec.before_ref,policy_note,relation_task)
        if relation_tasks && effect_dependency_version>=5
            primary=frozen_effect_primary(decision_record["adopted_proofs"],claims)
            isnothing(primary) || (decision_record["effect_control_primary"]=primary)
        end
        if alternate_effect_controls
            alternatives=frozen_effect_alternatives(decision_record["adopted_proofs"],claims,knowledge.query_feedback,
                confirmations.seen;preserve_joint_ports=effect_dependency_version>=6,
                include_planned_control=effect_dependency_version>=7)
            isempty(alternatives) || (decision_record["effect_control_alternatives"]=alternatives)
        end
        if !frozen && has_pending_effect_choices(knowledge.dependencies)
            decision_record["effect_choice_context"]=decision.effect_choice_context
            rechecks=sort!(collect(Iterators.flatten(p.effect_rechecks for p in decision.ranked));by=r->r.impact)
            if effect_choice_version>=4
                rechecks=freeze_effect_choice_adoptions(knowledge.dependencies,rechecks,item.action,
                    decision_record["adopted_proofs"],claims)
            end
            isempty(rechecks) || (decision_record["effect_choice_rechecks"]=rechecks)
        end
        if !isempty(decision_record["adopted_proofs"])
            isnothing(prediction) && error("Adopted control has no frozen prediction")
            for proof in decision_record["adopted_proofs"]
                prediction.payload["predicted_values"]["control-proof-" * proof.query_ref] = proof
                hasproperty(proof,:control_validation) &&
                    union!(prediction.payload["event_reads"],[proof.control_validation.event])
            end
            prediction.payload["query_scope"] = sort!(collect(keys(prediction.payload["predicted_values"])))
        end
        if relation_tasks && haskey(backends,"circuit_query")
            # Preserve the precondition even when the design yields no prediction.
            # Isolated probes have no access to the ensemble.
            available=!isnothing(responses.ensemble)
            response_gate=frozen ? nothing : (groups=confirmations.seen,invalid=knowledge.dependencies.invalid)
            decision_record["special_circuit_duty"]=(;version=frozen ? 1 : 2,model_available=available,
                scope=available ? responses.scope : nothing)
            design_key=action_key(item.action)
            selected_designs=haskey(output_distinctions.prepared,design_key) ? output_distinctions.prepared : circuit_designs
            control=(;choice=selected,proofs=decision_record["adopted_proofs"],program=program_note,
                preparation=get(selected,:preparation_probe,nothing))
            circuit_prediction = freeze_circuit_prediction(responses,relations,context,decision,item,
                backends["circuit_query"],rec.before_ref,id,selected_designs;
                preference=get(selected,:output_distinction,nothing),control,experiment_sources,
                change_process=circuit_change_process(config),public_output_contract,response_gate)
            isnothing(circuit_prediction) || (decision_record["circuit_prediction"] = circuit_prediction)
            isempty(experiment_sources) || (decision_record["control_experiment_sources"] = experiment_sources)
        end
        spatial_probe=isnothing(spatial_offer) || item.action!=Dict("id"=>spatial_offer.id) ? nothing :
            spatial_probe_contract(spatial,spatial_offer,obs,rec.before_ref)
        frozen_controls=control_collection ? freeze_control_uses(arbitration.control_offers,item,rec.before_ref,
            entry.event["sequence"],relation_task) : nothing
        if !isnothing(discovery)
            reader=freeze_generated_reads(discovery,knowledge.dependencies,obs,rec.before_ref,item.action;
                isolated=haskey(decision_record,"isolated_probe"))
            if !isnothing(reader)
                decision_record["generated_read_version"]=reader.version
                decision_record["generated_reads"]=reader
                if !isnothing(TddESCat.SEARCH_HISTORY[])
                    decision_record[TddESCat.SEARCH_TICKET]=TddESCat.freeze_search(knowledge,obs,reader,rec.next_sequence)
                end
                if step_review
                    decision_record["generated_objects"]=TddESCat.GeneratedObjects.freeze(
                        discovery,knowledge.dependencies,obs,rec.before_ref,reader)
                end
                if get(session_contract,"scoped_use_version",0)==6
                    forecasts=generated_prediction_pair(discovery,rec.before_ref,item.action)
                    decision_record["capability"]=freeze_portfolio(knowledge,last(obs.frames),rec.before_ref,item.action,
                        rec.next_sequence,forecasts,reader.reads)
                end
            end
        end
        member_version=get(session_contract,"unclaimed_version",0)
        members=if observe_omissions && member_version>=5
            member_forecast(knowledge.dependencies,keys(knowledge.role_language),obs,
                rec.before_ref,item.action;parts=last(knowledge.receipt.frames),
                revise=member_version>=6,reuse=member_version>=7)
        end
        isnothing(members) || (decision_record["member_forecast"]=members)
        response_circuit=if get(session_contract,"exact_response_version",0)==1
            freeze_exact_response(knowledge.dependencies,obs,rec.before_ref,item.action;
                parts=last(knowledge.receipt.frames))
        end
        isnothing(response_circuit) || (decision_record["exact_response"]=response_circuit.prediction)
        if observe_omissions && member_version>=9
            fronts=frontier_forecast(knowledge.dependencies,obs,rec.before_ref,item.action;
                isolated=haskey(decision_record,"isolated_probe"))
            isnothing(fronts) || (decision_record["frontier_forecast"]=fronts)
        end
        replication_version=get(session_contract,"spatial_replication_version",0)
        if replication_version==1 && control_collection
            motion_protocol=get(session_contract,"motion_application_version",0)
            application=motion_protocol in (1,2,3) && !frozen ?
                (index=knowledge.dependencies,groups=confirmations.seen,members=member_version>=8 ? members : nothing,
                    repaint=motion_protocol==3) : nothing
            freeze_spatial_replications!(frozen_controls.uses,rec.store;application)
        end
        control_use=control_collection ? nothing :
            freeze_control_use(arbitration.control_use,selected,item,rec.before_ref,entry.event["sequence"],relation_task)
        prefix_queries=freeze_prefix_responses(rec.store,relations,experiment,item,obs,rec.before_ref;cell=live_history)
        contracts = freeze_question_contracts(arbitration,item,rec.before_ref,decision_record["adopted_proofs"],relation_task;
            circuit=get(decision_record,"circuit_prediction",nothing),history=get(decision_record,"history_prediction",nothing),
            program_numeric=isnothing(program_note) ? nothing : get(program_note,"numeric_step",nothing),spatial_probe,prefix_queries,control_use,
            control_uses_by_question=control_collection ? frozen_controls.uses : nothing,history_projection_version)
        if control_routing
            decision_record["action_opportunities"]=freeze_action_opportunities(obs,rec.before_ref,item.action,
                arbitration,contracts,get(decision_record,"click_binding_domain",nothing);groups=decision.groups)
        end
        isnothing(research) || (decision_record["regulation_research"]=research)
        if observe_omissions
            if isnothing(observation_services)
                forecasts=[p for p in observation_readers if p.mode!="repeat" && p.action==item.action]
                isempty(forecasts) || (decision_record["observation_forecast"]=only(forecasts))
            else
                forecasts=served_observations(knowledge.dependencies,obs,item.action,rec.before_ref,contracts,
                    observation_services;rebind=member_version>=4)
                isempty(forecasts) || (decision_record["observation_forecast"]=forecasts)
            end
        end
        if !isempty(contracts) || haskey(decision_record,"capability") || haskey(decision_record,"observation_forecast")
            if isnothing(prediction)
                prediction = (before_ref=rec.before_ref,payload=Dict{String,Any}("model_version"=>"public-question",
                    "binding"=>[],"action"=>item.action,"guard_truth"=>"unknown","query_scope"=>String[],
                    "predicted_values"=>Dict{String,Any}(),"event_reads"=>unique([rec.before_ref;plan_reads]),
                    "enumeration_complete"=>false,"assumptions"=>["open_public_question"]))
            end
            if hasproperty(resumed_goal,:live)
                # A continuation was evaluated during arbitration even when
                # another owner ultimately dispatched a different command.
                reviewed=projected_support_reads!(prediction.payload["event_reads"],resumed_goal.offer.note["steps"])
                unique!(append_live_projection_reads!(reviewed,resumed_goal.live))
            end
            for key in ("circuit_prediction","history_prediction")
                haskey(decision_record,key) || continue
                prediction.payload["predicted_values"][key] = decision_record[key].digest
            end
            frozen_circuit=get(decision_record,"circuit_prediction",nothing)
            if !isnothing(frozen_circuit)
                union!(prediction.payload["event_reads"],get(frozen_circuit,:effect_history,()))
                picked=get(frozen_circuit,:response_choice,nothing)
                if !isnothing(picked) && !isnothing(picked.source)
                    union!(prediction.payload["event_reads"],[picked.source])
                end
                output=get(frozen_circuit,:output_abstraction,nothing)
                isnothing(output) || union!(prediction.payload["event_reads"],[s.event for s in get(output,:lineage,())])
            end
            for id in sort!(collect(keys(arbitration.scientific_readers)))
                union!(prediction.payload["event_reads"],arbitration.scientific_readers[id].reads)
            end
            union!(prediction.payload["event_reads"],arbitration.control_rank_reads)
            isempty(arbitration.motion_priority) || (decision_record["motion_priority"]=arbitration.motion_priority)
            if !isempty(withheld_motions)
                decision_record["withheld_motions"]=copy(withheld_motions)
                for cut in withheld_motions
                    union!(prediction.payload["event_reads"],cut.proof.reads,[cut.proof.boundary,cut.grant.event])
                end
            end
            for row in get(decision_record,"effect_choice_rechecks",())
                revisions=hasproperty(row,:use) ? get(row.use,:recomputations,()) : (get(row,:recomputation,nothing),)
                union!(prediction.payload["event_reads"],(r.event for r in revisions if !isnothing(r)))
            end
            if !isnothing(response_circuit)
                prediction.payload["predicted_values"]["exact_response"]=response_circuit.prediction
                union!(prediction.payload["event_reads"],response_circuit.reads)
            end
            if haskey(decision_record,"frontier_forecast")
                fronts=decision_record["frontier_forecast"]
                prediction.payload["predicted_values"]["frontier_forecast"]=fronts
                union!(prediction.payload["event_reads"],frontier_reads(fronts))
            end
            if haskey(decision_record,"member_forecast")
                members=decision_record["member_forecast"]
                prediction.payload["predicted_values"]["member_forecast"]=members
                union!(prediction.payload["event_reads"],member_reads(members))
            end
            if haskey(decision_record,"observation_forecast")
                outlook=decision_record["observation_forecast"]
                prediction.payload["predicted_values"]["observation_forecast"]=outlook
                for reader in (outlook isa AbstractVector ? outlook : (outlook,))
                    union!(prediction.payload["event_reads"],reader.events)
                    role=get(reader,:role_rebinding,nothing)
                    isnothing(role) || union!(prediction.payload["event_reads"],role.events)
                end
            end
            for c in contracts
                if hasproperty(c,:observation_probe)
                    union!(prediction.payload["event_reads"],c.observation_probe.events)
                    role=get(c.observation_probe,:role_rebinding,nothing)
                    isnothing(role) || union!(prediction.payload["event_reads"],role.events)
                end
                if hasproperty(c,:regulation_probe)
                    p=c.regulation_probe
                    union!(prediction.payload["event_reads"],(p.source,p.group))
                end
                TddESCat.freeze_question_prediction!(prediction.payload,c)
                if hasproperty(c,:capability)
                    # With no single forecast a relation can create the
                    # prediction first, with only that relation's own reads.
                    union!(prediction.payload["event_reads"],effect_preparation_reads(c.capability))
                    hasproperty(c.capability,:route) && union!(prediction.payload["event_reads"],plan_reads)
                end
                q=get(c,:public_query,nothing)
                if get(something(q,(;)),:kind,nothing)==:phase_response_contrast
                    union!(prediction.payload["event_reads"],(ref for s in q.sources for ref in (s.before,s.event)))
                end
                hasproperty(c,:action_object_read) && union!(prediction.payload["event_reads"],c.action_object_read.reads)
                if hasproperty(c,:repair_probe)
                    r=c.repair_probe.request
                    union!(prediction.payload["event_reads"],[r.event,r.before])
                    for port in c.repair_probe.ports
                        union!(prediction.payload["event_reads"],port.reads)
                    end
                end
                hasproperty(c,:evidence) && union!(prediction.payload["event_reads"],c.evidence.reads)
                hasproperty(c,:spatial_probe) && union!(prediction.payload["event_reads"],c.spatial_probe.reads)
                if hasproperty(c,:control_use)
                    use=c.control_use
                    union!(prediction.payload["event_reads"],use.training)
                    union!(prediction.payload["event_reads"],get(use,:replication_basis,()))
                    isnothing(use.grant) || union!(prediction.payload["event_reads"],[use.grant.event])
                end
                hasproperty(c,:output_observation) && union!(prediction.payload["event_reads"],c.output_observation.reads)
                hasproperty(c,:effect_probe) && union!(prediction.payload["event_reads"],c.effect_probe.reads)
                hasproperty(c,:construction_probe) && union!(prediction.payload["event_reads"],c.construction_probe.training)
                if hasproperty(c,:frontier_preparation)
                    union!(prediction.payload["event_reads"],frontier_preparation_reads(c.frontier_preparation))
                end
                if hasproperty(c,:prepared_residual_omission)
                    chain=c.prepared_residual_omission
                    union!(prediction.payload["event_reads"],[chain.observation],chain.executed)
                end
                if hasproperty(c,:role_binding_probe)
                    probe=c.role_binding_probe
                    union!(prediction.payload["event_reads"],probe.reads)
                    isnothing(probe.validation) || union!(prediction.payload["event_reads"],probe.validation.reads)
                    read=get(get(probe,:action_object,(;)),:read,nothing)
                    isnothing(read) || union!(prediction.payload["event_reads"],read.reads)
                end
                public_query=get(c,:public_query,nothing)
                if !isnothing(public_query) && public_query.kind==:delayed_response
                    public_query.prefix==rec.before_ref || error("Follow-up question changed its original prefix")
                    union!(prediction.payload["event_reads"],[public_query.prefix_before,public_query.prefix])
                elseif !isnothing(public_query) && public_query.kind==:history_projection
                    union!(prediction.payload["event_reads"],public_query.obligation.transfer.reads)
                elseif !isnothing(public_query) && public_query.kind in (:rebound_response,:prefix_contrast_response,:ordered_control)
                    public_query.before==rec.before_ref || error("Paired question changed its original binding")
                    union!(prediction.payload["event_reads"],public_query.reads)
                end
                if hasproperty(c,:observation) && hasproperty(c.observation,:readings)
                    union!(prediction.payload["event_reads"],c.observation.reads)
                    for m in item.meter_predictions
                        haskey(c.observation.readings,m.id) || continue
                        prediction.payload["predicted_values"]["meter-"*m.id]=m
                    end
                end
            end
            if haskey(decision_record,"capability")
                cap=decision_record["capability"]
                union!(prediction.payload["event_reads"],cap.reads,cap.proof.sources)
                prediction.payload["predicted_values"]["capability"]=(;cap.seal,cap.selected,
                    edits=isnothing(cap.selected) ? nothing : cap.edits[cap.selected])
            end
            prediction.payload["query_scope"] = sort!(collect(keys(prediction.payload["predicted_values"])))
        end
        if !frozen
            verify_response_prefix(role_prefix,adjacent_memory,knowledge,entry,role_locked)
            adjacent=isnothing(response_round) ? nothing : response_round.preview
            if isnothing(adjacent)
                control=CommonControl.commitment(common_offer,arbitration.choice,action_key(item.action))
                adjacent=adjacent_commitment(adjacent_memory,entry,item.action,adjacent_proposal,arbitration.choice.source;
                                             control,archive=knowledge)
            end
            adjacent.forecast.command==action_key(item.action) || error("Unissued adjacent command")
            if !isnothing(response_round)
                adjacent=freeze_response_commitment(adjacent_memory,knowledge,role_prefix,response_round,adjacent)
            end
            decision_record["adjacent_effect"]=adjacent
            decision_record["capacity_reading"]=AdjacentEffects.capacity_reading(
                adjacent_memory,rec.before_ref,adjacent.forecast.command)
            if !isnothing(prediction)
                union!(prediction.payload["event_reads"],adjacent.reads)
                if haskey(decision_record,"generated_reads")
                    union!(prediction.payload["event_reads"],decision_record["generated_reads"].reads)
                end
            end
        end
        decision_record["question_contracts"] = contracts
        decision_record["pending_before"] = sort!(collect(keys(service.pending)))
        if !isempty(item.forecasts)
            decision_record["effect_declarations"] = claims
            if relation_tasks && get(session_contract,"construction_use_audit_version",0)==1
                decision_record["construction_use_lineage"]=freeze_construction_use_lineage(knowledge,claims)
            end
        end
        if get(session_contract,"scoped_use_version",0)==SCOPED_USE_VERSION
            decision_record["scoped_use_version"]=SCOPED_USE_VERSION
            get(session_contract,"quotient_path_version",0)===1 && (decision_record["quotient_path_version"]=1)
            decision_record["scoped_uses"]=freeze_scoped_uses(claims,contracts,decision_record["adopted_proofs"],
                get(decision_record,"construction_use_lineage",()))
            attach_scoped_history!(decision_record,knowledge.dependencies)
        end
        comparisons = [(;row.action,row.role_comparisons) for row in decision.ranked if !isempty(row.role_comparisons)]
        isempty(comparisons) || (decision_record["competing_bindings"] = comparisons)
        isnothing(certified_repeat) || (decision_record["repeat_confirmation"] = certified_repeat)
        isnothing(conditional_response) || (decision_record["controlled_response"] = conditional_response)
        if !isnothing(comparison_task)
            decision_record["effect_comparison"] = merge(comparison_task,(;baseline=arbitration.without_comparison.action))
        end
        isnothing(policy_note) || (decision_record["policy"] = policy_note)
        goal_recheck=public_goal_recheck(goal_pending,resumed_goal.reason,selected,rec.before_ref;review=resumed_goal)
        isnothing(goal_recheck) || (decision_record["public_goal_recheck"]=goal_recheck)
        isnothing(task) || (decision_record["relation_task"] = task)
        if relation_tasks
            decision_record["grounding_read"] = (event=knowledge.receipt.event,
                response_blob=entry.event["response_blob"])
            if served_circuit
                decision_record["circuit_experiment"] = (;circuit_offer.action,circuit_offer.information,circuit_offer.obligation,
                    without_circuit=arbitration.without_circuit.action,
                    comparison=circuit_comparison_receipt(arbitration,circuit_designs))
            end
            output_comparison=output_distinction_comparison(arbitration,output_distinctions.compared)
            isnothing(output_comparison) || (decision_record["output_distinction_comparison"]=output_comparison)
            if !isnothing(relation_comparison) && !isnothing(relation_comparison[])
                decision_record["circuit_relation_order"]=(;relation_comparison[]...,
                    designs=[circuit_designs[action_key(row.action)] for row in relation_comparison[].rows])
            end
            decision_record["task_arbitration"] = (;arbitration.choice,arbitration.baseline,arbitration.candidates,arbitration.round,
                arbitration.ready,arbitration.served,arbitration.blocked,arbitration.endpoint_blocked,arbitration.control_blocked,arbitration.repair_blocked,arbitration.repair_questions,
                arbitration.retired_controls,
                arbitration.history_continuations,arbitration.history_starts,arbitration.shared_context_questions,
                arbitration.branch_continuations,
                arbitration.shared_role_controls,
                program_binding_questions=[b.question for b in arbitration.program_binding_offers],arbitration.service_index,
                arbitration.scientific_questions,arbitration.literal_comparisons)
            if !isnothing(NativeActionCategory.CHANNEL[])
                isnothing(arbitration.native_agenda) && error("Missing native service ranking")
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (;arbitration.native_agenda))
            end
            if !isnothing(repeat_index)
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (;repeated_inputs,passive_history=passive))
            end
            if !isnothing(endpoint_projections)
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (;endpoint_projections,revisits))
            end
            if !frozen && recursive_discovery_version>=6
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (;revision_service_version))
            end
            if literal_routing_version==1
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (;literal_routing_version,arbitration.literal_routes))
            elseif any(r->r.status!=:delivered,values(arbitration.literal_routes))
                error("Legacy contract cannot record an unanswered count. Dispatch withheld")
            end
            if scope_rotation_version==1
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],(;scope_rotation_version))
            end
            if observe_omissions && get(session_contract,"unclaimed_version",0)>=3
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (;arbitration.observation_companions))
            end
            if !isnothing(arbitration.circuit_routes)
                if !isempty(circuit_offers)
                    decision_record["information_designs"]=[information_design(circuit_designs[action_key(c.action)])
                        for c in circuit_offers]
                end
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],(;arbitration.circuit_routes))
            end
            if !isnothing(arbitration.source_replay)
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],(;arbitration.source_replay))
            end
            if !isnothing(arbitration.permutation_route)
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],(;arbitration.permutation_route))
            end
            if !isnothing(arbitration.common_route)
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],(;arbitration.common_route))
            end
            if compatible_service_votes
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (;service_vote_version=1,arbitration.ranking_ready))
            elseif !isempty(arbitration.retired_controls)
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],(;arbitration.ranking_ready))
            end
            if phase_version>=2
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (phase_companion=get(arbitration,:phase_companion,nothing),))
            end
            if action_comparison
                compact_distinction && (decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (;joint_distinction_version=compact_version)))
                # These proofs describe experimental preparations only. They do
                # not vote as qualified control consequences in arbitration.
                if !isnothing(effect_routes)
                    merge!(arbitration.planning_proofs,effect_routes.proofs)
                    decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                        (effect_route_rejections=effect_routes.rejections,))
                    rebound_preparation && (decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                        (;effect_preparation_version)))
                end
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (;action_comparison_version,comparison=arbitration.action_comparison_report,arbitration.planning_proofs,
                        comparison_before=rec.before_ref,remaining_actions=remaining,arbitration.goal_rejections))
            end
            if action_comparison && !isempty(preservation)
                active=(;preservation_requests=preservation)
                preservation_feedback_version==1 && (active=merge(active,(;preservation_feedback_version)))
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],active)
                review=get(arbitration.action_comparison_report,:preservation,nothing)
                if !isnothing(review)
                    request=only(r for r in preservation if r["id"]==review.id)
                    decision_record["window_preservation"]=(;request,review,selected.question)
                end
            end
            if experiment_deadline_version==1
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],(;experiment_deadline_version))
            end
            if coverage_service_version==1 && !frozen
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (;coverage_service_version,arbitration.coverage_start))
            end
            if spatial_start_version>=1
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (;spatial_start_version,arbitration.spatial_starts))
            end
            if visual_preparation_version>=1
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (;arbitration.visual_continuations))
            end
            if control_collection
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (;control_use_collection_version=control_collection_version,control_gaps=frozen_controls.gaps,
                        arbitration.goal_ticket_question))
                isnothing(arbitration.control_routing) || (decision_record["task_arbitration"]=merge(
                    decision_record["task_arbitration"],(;arbitration.control_routing)))
            end
            if !isnothing(arbitration.history_review)
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (window_history_routing_version=history_routing_version,window_history_review=arbitration.history_review))
            elseif !isnothing(arbitration.history_wait)
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (window_history_routing_version=history_routing_version,window_history_wait=arbitration.history_wait))
                if !isnothing(arbitration.history_release)
                    decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                        (history_release=arbitration.history_release,))
                end
            end
            if receipt_frontier_routes && !isempty(arbitration.frontier_routes)
                decision_record["task_arbitration"]=merge(decision_record["task_arbitration"],
                    (frontier_route_questions=getproperty.(arbitration.frontier_routes,:question),))
            end
            isnothing(relation_task) || (decision_record["public_relation_task"] = relation_task)
            isnothing(role_proof) || (decision_record["factor_role_proof"] = role_proof)
            isnothing(resource_proof) || (decision_record["resource_constraint_proof"] = resource_proof)
            isnothing(policy_gap) || (decision_record["relation_policy_gap"] = policy_gap)
            policy_yield && (decision_record["exploration_after_policy"] = policy_experiment_after)
        end
        if transfer
            candidate=isnothing(target_offer) ? nothing : target_offer.cursor.purpose
            activated=!isnothing(relation_policy)
            activated && (isnothing(candidate) || candidate.kind!=:target_revalidation ||
                item.action!=target_offer.proposal.action) && error("Unbound target experiment")
            any(p->p.source==:relation_policy && p.control,arbitration.candidates) &&
                error("A source hypothesis cannot grant control")
            decision_record["frozen_relation_version"]=transfer_version
            decision_record["query_arbitration"]=(;arbitration.candidates,arbitration.choice,arbitration.served,
                arbitration.ready,arbitration.service_index,arbitration.history_continuations,
                arbitration.history_starts,arbitration.branch_continuations,
                ranking_ready=arbitration.compatible_service_votes ? arbitration.ranking_ready : arbitration.ready,
                service_vote_version=Int(arbitration.compatible_service_votes))
            offers=[(;p.question,p.action,p.control) for p in arbitration.candidates if p.source==:relation_policy]
            decision_record["target_revalidation"]=(;source=frozen_version,context,candidate,activated,offers,
                choice=(;selected.source,selected.action,selected.question,selected.control),
                baseline=arbitration.baseline.action,action=item.action,withdrawn=sort!(collect(target_withdrawals)))
            isnothing(relation_task) || (decision_record["public_relation_task"]=relation_task)
            isnothing(policy_gap) || (decision_record["relation_policy_gap"]=policy_gap)
        end
        if !isnothing(relation_policy)
            policy = relation_policy.cursor.policy
            decision_record["relation_policy"] = (;definition=policy.definition,
                definitions=policy.body["definitions"],policy.publication,policy.available_after,
                policy.training,structure=policy.body["structure"],branches=relation_policy.branches,
                purpose=relation_policy.cursor.purpose,
                baseline_action=arbitration.baseline.action,changed_action=item.action != arbitration.baseline.action)
        end
        isnothing(policy_task) || (decision_record["learned_policy"] = policy_task)
        isnothing(primitive_menu) || (decision_record["primitive_menu"]=primitive_menu)
        isnothing(intervention) || (decision_record["intervention"] = intervention_record(intervention,rec.before_ref))
        isnothing(spatial_choice) || (decision_record["spatial_experiment"] = spatial_choice)
        isnothing(stationary_input) || (decision_record["stationary_input"]=stationary_input)
        isnothing(spatial_review) || (decision_record["spatial_probe_review"]=spatial_review)
        if spatial_start_version>=4 && !isnothing(spatial_offer) && !isnothing(get(spatial_offer,:contact,nothing))
            decision_record["contact_candidate"]=spatial_offer
        end
        isnothing(visual_preparation) || (decision_record["visual_preparation"] = visual_preparation)
        if scoped_control_ranking && !isnothing(spatial_use) && spatial_offer != spatial_choice &&
                (!isnothing(spatial_use.grant) || !isnothing(control_refutation(knowledge.dependencies,spatial_use)))
            decision_record["spatial_control_offer"] = spatial_offer
        end
        if !isnothing(spatial_baseline) && spatial_baseline != spatial_choice
            decision_record["spatial_baseline"] = spatial_baseline
        end
        isnothing(item.experiment) || (decision_record["experiment"] = item.experiment)
        if !isnothing(experiment)
            decision_record["experiment_obligation"] = merge(Base.structdiff(experiment,(;preview=nothing,duties=nothing)),
                (;duties=[(;d.question,obligation=get(d.proposal,:obligation,nothing)) for d in experiment.duties]))
        end
        isnothing(visual) || (decision_record["site_surveys"] = take_site_surveys!(visual))
        isnothing(program_note) || (decision_record["program"] = program_note)
        if !isnothing(projected)
            decision_record["projection"] = projection_record(projected,last(obs.frames))
        end
        isnothing(inflight) || (decision_record["pending_learning_job"] = basename(inflight.job))
        if !isnothing(item.chosen)
            model = item.chosen.model
            decision_record["mechanism_version"] = active_id(model)
            decision_record["binding_views"] = binding_view.(model.rule.effects)
            decision_record["condition_atoms"] = predicate_record.(model.condition.atoms)
            decision_record["relations"] = [predicate_record(p) for term in model.condition.atoms for p in guard_leaves(term) if inner_predicate(p) isa RelationPredicate]
            relation_macros = [ref for term in model.condition.atoms for p in guard_leaves(term) if inner_predicate(p) isa RelationPredicate for ref in inner_predicate(p).macro_refs]
            decision_record["definition_refs"] = unique([model.rule.references;relation_macros])
        end
        if program_selected
            decision_record["definition_refs"] = unique([get(decision_record,"definition_refs",String[]);program_cursor.program.definition])
        end
        if !isnothing(policy_task)
            decision_record["definition_refs"] = unique([get(decision_record,"definition_refs",String[]);
                policy_task.definition])
        end
        if !isnothing(relation_policy)
            decision_record["definition_refs"] = unique([get(decision_record,"definition_refs",String[]);
                relation_policy.cursor.policy.body["definitions"]])
        end
        if !isnothing(policy_counterexample)
            decision_record["policy_counterexample"] = policy_counterexample
            policy_counterexample = nothing
        end
        diagnosis_request=active_window_construction_request(window_requests,knowledge,obs;record=decision_record)
        isnothing(diagnosis_request) || (decision_record["window_construction_request"]=diagnosis_request)
        register_dispatch!(decision_record,session_contract,frozen)
        seal_dispatch_inventory!(decision_record,arbitration)
        # The isolated probe path above has its own independent dispatch.
        # Never publish an ordinary decision built before a pending fit.
        state = current_state()
        if !isempty(intervention_closure.unfinished)
            resume_closed_source_fits!(rec.store,entry,state,commit_intervention)
            continue
        end
        concerns=union(Set(arbitration.ranking_ready),arbitration.served)
        grants=sort!(unique([(p.control_use.scope,p.control_use.grant) for p in arbitration.candidates
            if p.ready && p.question in concerns && hasproperty(p,:control_use) && p.control_use.mode==:adopt]))
        if control_routing
            append!(grants,((p.control_recheck.scope,p.control_recheck.grant) for p in arbitration.candidates
                if p.ready && p.question in concerns && hasproperty(p,:control_recheck)))
            sort!(unique!(grants))
        end
        if screen_control_grants!(withdrawn_before_dispatch,rec,knowledge.dependencies,grants,frozen)
            (;continuation,goal_pending,contact_pending,program_cursor,policy_needs_review,pending_policy,
             policy_counterexample,relation_policy_cursor,policy_experiment_after,spatial,spatial_origin,
             consumed_depth)=original_cursors
            continue
        end
        cancelled=unsent_revisions(rec)
        isempty(cancelled) || (decision_record["unsent_revisions"]=cancelled)
        isempty(withdrawn_before_dispatch) || (decision_record["withdrawn_before_dispatch"]=copy(withdrawn_before_dispatch))
        empty!(withdrawn_before_dispatch)
        scalar_work_version>0 && (decision_record["scalar_work"]=decision.scalar_work)
        meter_activation==3 && (decision_record["scalar_supplement"]=scalar_supplement)
        if relation_tasks || transfer
            if !transfer && !isnothing(click_sites)
                register_click_query!(relations,obs,decision,meters,item.action,click_sites;selected=true)
            end
            decision_record["query_batch"]=freeze_query_batch(batch,arbitration)
            if !transfer && !isnothing(click_sites)
                decision_record["query_batch"]=merge(decision_record["query_batch"],(click_query_version=1,))
            end
            if !transfer
                decision_record["receipt_dimensions"]=freeze_receipt_dimensions(relations,rec.before_ref,batch.context,item.action)
                if get(session_contract,"response_operator_version",0)===RESPONSE_OPERATOR_VERSION
                    domain_excluded=click_withdrawal(knowledge.trials,rec.before_ref,
                        get(session_contract,"withdraw_click_sequence",nothing))
                    previous_repaint=ref->read_repaint_precedent(rec.store,ref)
                    timing=get(session_contract,"timing_effect_version",0)===1 ? Ref{Any}() : nothing
                    initial_reader=get(session_contract,"timing_origin_version",0)===1 ?
                        s->timing_initial(rec.store,s.before_id,s.event_id;frame=s.before) : nothing
                    decision_record["response_operator"]=measured_response_operator(knowledge.trials,
                        rec.before_ref,last(obs.frames),item.action,operator_index;previous_repaint,domain_excluded,timing,initial_reader)
                    isnothing(timing) || (decision_record["timing_effects"]=timing[])
                    if !isnothing(primitive_menu) && primitive_menu.version==2
                        test=timing_experiment(arbitration.candidates,arbitration.choice,arbitration.served)
                        isnothing(test) || (decision_record["timing_experiment"]=test)
                    end
                    if get(session_contract,"operator_monitor_version",0)===OPERATOR_MONITOR_VERSION
                        decision_record["operator_judgment"]=paired_operator_judgment(
                            operator_monitor,decision_record["response_operator"],arbitration.action_comparison_report,
                            knowledge.trials,last(obs.frames),operator_index;previous_repaint,domain_excluded,arbitration=get(decision_record,"task_arbitration",nothing))
                        if !frozen
                            regulate_dispatch!(decision_record,operator_monitor,epoch.parent) do
                                projection_modifier(projection_cache,rec.store,generator,confirmations.seen,knowledge.dependencies.invalid,obs.game_id)
                            end
                        end
                    end
                end
            end
        end
        if meter_activation==3 && get(session_contract,"count_plan_version",0)==1
            settle_computation_plan!(decision_record)
        end
        record_effect_task!(decision_record,session_contract,knowledge,entry,item.action;frozen)
        record_member_decision!(decision_record)
        if !isnothing(phase_methods)
            decision_record["effect_invention"]=bind_effect_menu(phase_methods.menu,item.action;
                primary=hasproperty(selected,:effect_probe),served=any(c->hasproperty(c,:effect_probe),contracts))
        end
        finalize_scoped_uses!(decision_record,knowledge.dependencies;memory=adjacent_memory)
        if !frozen && get(session_contract,"common_action_version",0)==COMMON_ACTION_VERSION &&
                !haskey(decision_record,"isolated_probe")
            methods=freeze_generated_methods(knowledge,last(obs.frames),rec.before_ref,
                action_key(item.action),rec.next_sequence;decision_record,
                version=get(session_contract,"fibre_invention_version",0)==1 ? 8 : nothing)
            decision_record["generated_methods"]=methods
            isnothing(prediction) || union!(prediction.payload["event_reads"],methods.reads)
        end
        if step_review
            if search_enabled && !isnothing(generated_record)
                decision_record["search_experiment"]=TddESCat.ExperimentSearch.freeze(search_plan,arbitration,contracts;
                    readers=search_readers[],forecast=decision_record["adjacent_effect"].forecast)
                if !isnothing(reverse_preview)
                    decision_record["reverse_experiment"]=TddESCat.ReverseExperiments.issue!(
                        reverse_fields.reverse_journal,reverse_preview,discovery,arbitration,contracts)
                end
                bind_effect_completion!(decision_record,entry,generated_routes,knowledge.dependencies.invalid)
                decision_record["factor_uses"]=TddESCat.FactorUses.freeze(knowledge,generated_routes,decision_record,entry;prefix=discovery)
            end
            route=isnothing(generated_record) ? nothing : GeneratedRoutes.route_contract(
                generated,generated_record,arbitration,contracts,obs,remaining;
                reads=GeneratedReads.source_ids(discovery),book=generated_routes,needs,
                lookup=extra->TddESCat.discovery_forecasts(discovery,obs,rec.before_ref,extra))
            TddESCat.StepReview.bind!(decision_record,knowledge.dependencies,obs,rec.next_sequence,false;route,grants)
        end
        bind_self_forecast!(decision_record,session_contract,rec.store,epoch.parent,state,obs)
        execution_stage!("persist_decision")
        frozen || freeze_relation_reads!(rec.store,knowledge,decision_record)
        decision_digest = write_public_decision(rec.store,id * ".json",decision_record)
        if meter_activation==3 && get(session_contract,"count_plan_version",0)==1
            execution_stage!("count_plan_feedback")
            record_count_plan!(decision_record)
            execution_stage!("persist_prediction")
        end
        stored_prediction=compact_effect_prediction(prediction,get(decision_record,"effect_declarations",()),decision_digest;claim_keys)
        execution_stage!("ticket")
        receipt = receipt_dispatch_inputs(decision_record,decision_digest,rec.before_ref,prediction,arbitration.choice)
        cognitive_independence=nothing
        dispatch_scope=(;before=rec.before_ref,command=action_key(item.action),remaining,grants)
        decision_input = (;groups=decision.groups,ranked=[(;p.action) for p in decision.ranked],state_history=live_history)
        service_ticket = (;receipt.choice,arbitration.round,arbitration.ready,arbitration.ranking_ready,
            arbitration.served,arbitration.blocked,
            arbitration.endpoint_blocked,arbitration.control_blocked,arbitration.repair_blocked,arbitration.repair_bindings,
            arbitration.program_binding_offers,arbitration.scientific_readers,arbitration.retired_controls,contracts)
        ticket = (;kind=:action,before=rec.before_ref,item=receipt_action_item(item;contracts),program_selected,program_attempt,relation_policy,
        receipt.decision_record,receipt.decision_sha256,receipt.fit_format,receipt.window_history_request,
        receipt.window_history_wait,confirmation,
        certified_repeat,comparison,experiment,intervention,spatial_choice,visual_ticket,
        relation_proposal,frontier_preparation_proposal,frontier_routes=arbitration.frontier_routes,
        policy_gap,projected,projection_choice,program_note,program_forecast,
        contact_domain,plan,policy_note,goal_cursor,learned_preparation,policy_task,comparison_context,
        control_use_collection_version=control_collection_version,goal_ticket_question=arbitration.goal_ticket_question,
        conditional_response,effect_history,receipt.read_events,task,learn_circuit_output,residual_omission_experiments,
            stationary_spatial_effects,joint_control_receipt,track_joint_validation=effect_dependency_version==8,
            learn_projected_changes=projected_distinction_version>=5,
            history_protocol_learning=get(session_contract,"history_protocol_learning_version",0),
            context_source_version=get(session_contract,"context_source_version",0),
            effect_read_grouping=get(session_contract,"effect_read_grouping_version",0)==1,
            decision=decision_input,action_object_contract_version,action_object_stability_version,visual_preparation_version,
            arbitration=service_ticket,cognitive_independence,dispatch_scope)
        joint_goal_plans && (ticket=merge(ticket,(;joint_goal_plans)))
        if goal_selected && hasproperty(arbitration.goal_offer,:effect_cursor)
            ticket=merge(ticket,(;effect_cursor))
        end
        TddESCat.play_admission!() || break
        execution_stage!("pre_dispatch_checkpoint")
        checkpoint(entry,ticket)
        settled = dispatch_cognitive_action!(rec,entry,state,ticket,stored_prediction,config,responses,backends;
            frozen,commit=commit_intervention,discovery)
        isnothing(settled) && break
        if hasproperty(settled,:withdrawal)
            (;continuation,goal_pending,contact_pending,program_cursor,policy_needs_review,pending_policy,
             policy_counterexample,relation_policy_cursor,policy_experiment_after,spatial,spatial_origin,
             consumed_depth)=original_cursors
            AdjacentEffects.boundary!(adjacent_memory)
            checkpoint(entry)
            continue
        end
        (;entry,count,continuation,goal_pending,contact_pending,program_cursor,policy_needs_review,
        pending_policy,policy_counterexample,relation_policy_cursor,policy_experiment_after,spatial,
        spatial_origin,consumed_depth) = settled
        resume_closed_source_fits!(rec.store,entry,current_state(),commit_intervention;except=entry.event["event_id"])
        execution_stage!("ready")
        ready_at = time_ns()
        if !frozen && isnothing(inflight)
            execution_stage!("learning")
            count_for_batch = config.learning["batch_confirmed_events"]
            prepared = nothing
            if !isnothing(pending_synthesis) && istaskdone(pending_synthesis.task)
                proposal = fetch(pending_synthesis.task)
                if !isnothing(proposal)
                    prepared = prepare_policy_learning!(knowledge,config,rec.store,repo_root,
                        pending_synthesis.agenda;entries=pending_synthesis.entries,
                        completed=submitted_policies,proposal,live_agenda=relations)
                end
                pending_synthesis = nothing
            end
            if isnothing(prepared) && isnothing(pending_synthesis) && sequence_enabled &&
                    relation_tasks && last_job != :policy && count-last_relation_policy_check >= count_for_batch
                if haskey(backends,"policy_synthesis")
                    worker = backends["policy_synthesis"]
                    known = Set{String}(policy.body["scope"] for policy in knowledge.policies
                        if haskey(policy.body,"tree"))
                    inputs = freeze_policy_inputs(relations,sequence_events)
                    snapshot = rec.before_ref
                    confirmation_groups=policy_evidence ? policy_confirmation_snapshot(inputs.entries,confirmations.seen) : nothing
                    source = (;inputs...,known,snapshot,confirmation_groups)
                    save_learning_input(rec.store,store_path(rec.store,"learning","policy-inputs",snapshot*".json"),source)
                    pending_synthesis = start_policy_synthesis(source,worker)
                else
                    prepared = prepare_policy_learning!(knowledge,config,rec.store,repo_root,relations;
                        entries=sequence_events,completed=submitted_policies,snapshot=rec.before_ref,
                        confirmation_groups=policy_evidence ? confirmations.seen : nothing)
                end
                last_relation_policy_check = count
            end
            if isnothing(prepared) && sequence_enabled && relation_goals && !isnothing(visual) && policy_needs_review
                prepared = prepare_policy_learning!(knowledge,config,rec.store,repo_root,visual;
                    completed=submitted_policies)
                policy_needs_review = false
            end
            if !isnothing(prepared)
                push!(submitted_policies,prepared.key)
                last_job = :policy
            end
            if isnothing(prepared) && sequence_enabled && last_job == :effect &&
                    count-last_sequence_check >= count_for_batch
                closed = compile_sequence_corpus([sequence_events];observations=knowledge.observations,
                    close_revisits=true)
                last_sequence_check = count
                corpus = next_program_corpus(closed,sequence_events,knowledge.observations,submitted_programs,completed_cohorts)
                if !isnothing(corpus) && !isempty(corpus.programs) && program_corpus_key(corpus) ∉ submitted_programs
                    prepared = prepare_program_learning!(knowledge,config,rec.store,repo_root,corpus)
                    push!(submitted_programs,prepared.key)
                    last_job = :program
                end
            end
            if isnothing(prepared) && last_job != :relation
                prepared = prepare_relation_learning!(knowledge,config,rec.store,repo_root)
                isnothing(prepared) || (last_job = :relation)
            end
            if isnothing(prepared) && length(pairs) >= count_for_batch
                batch = pairs[1:count_for_batch]
                deleteat!(pairs,1:count_for_batch)
                prepared = prepare_effect_learning!(knowledge,config,rec.store,batch,repo_root)
                last_job = :effect
            end
            if !isnothing(prepared)
                job = (; kind=last_job, job=prepared.job, prepared)
                if background
                    save_learning_input(rec.store,joinpath(job.job,"frozen-consumer.json"),
                        (;job.kind,manifest=content_hash(read(joinpath(job.job,"input","manifest.json"))),
                        input=Base.structdiff(prepared,(;job=nothing))))
                    inflight = job
                else
                    execution_stage!("learning_wait")
                    status = wait_worker(job.job,store_path(rec.store))
                    execution_stage!("learning_publication")
                    collect_online_job!(knowledge,config,rec,job,status,publications,program_jobs,completed_cohorts;
                        live_agenda=relations)
                end
            end
        end
    end
    TddESCat.play_ended!(rec)
    resume_closed_source_fits!(rec.store,entry,current_state(),commit_intervention)
    checkpoint(entry)
    stop_reason = rec.frozen ? "session_quarantined" : !public_budget_available(rec) ? "public_action_limit" : "online_loop_stopped"
    persist_effect_confirmation!(rec.store,interrupt_effect_confirmation!(confirmations,stop_reason;status=:blocked))
    if !isnothing(spatial) && !rec.frozen && !isnothing(rec.card_id)
        close_scorecard!(rec)
    end
    implicit_terminal_defer = !haskey(config.learning,"background_search") && isnothing(rec.limit) &&
        rec.observation.state in ("WIN","GAME_OVER")
    defer_tail = !frozen && (background || rec.frozen || implicit_terminal_defer)
    if !rec.frozen && !isnothing(inflight) &&
            (!defer_tail || isfile(joinpath(inflight.job,"worker-status.json")))
        status = wait_worker(inflight.job,store_path(rec.store))
        collect_online_job!(knowledge,config,rec,inflight,status,publications,program_jobs,completed_cohorts;
            live_agenda=relations)
        inflight = nothing
    end
    final = defer_tail ? (;publications=String[],pending=summarize_learning!(rec.store)) :
        finalize_learning!(knowledge,config,rec.store,pairs,repo_root;frozen)
    append!(publications,final.publications)
    sequence = nothing
    if sequence_enabled && !rec.frozen
        episodes = [sequence_events]
        corpus = compile_sequence_corpus(episodes;observations=knowledge.observations,close_revisits=true)
        artifact = store_path(rec.store,"learning","sequence-corpus.json")
        compiled = persist_sequence_corpus(episodes,artifact;corpus)
        tail = defer_tail ? nothing : next_program_corpus(corpus,sequence_events,knowledge.observations,submitted_programs,completed_cohorts)
        if !isnothing(tail) && !isempty(tail.programs) && program_corpus_key(tail) ∉ submitted_programs
            searched = train_program_corpus!(knowledge,config,rec.store,repo_root,tail;available_after=rec.before_ref)
            push!(program_jobs,searched)
            haskey(searched,"publication") && push!(publications,searched["publication"])
        end
        discovery_pending = defer_tail && !isempty(corpus.scopes)
        cohorts = discovery_pending ? Dict("discovery"=>"deferred","cutoff"=>rec.before_ref,
            "source_events"=>[item.event["event_id"] for item in sequence_events],"unsubmitted"=>nothing) :
            program_cohort_ledger(rec.store,corpus)
        atomic_json(store_path(rec.store,"learning","program-cohorts.json"),cohorts)
        sequence = merge(compiled,(search=isempty(program_jobs) ? nothing : last(program_jobs),jobs=program_jobs,
            pending_cohort_discovery=discovery_pending,unsubmitted_cohorts=cohorts["unsubmitted"]))
    end
    if defer_tail
        # Recovery can rebuild pending cohorts from the confirmed receipt ledger.
        if !isnothing(pending_synthesis)
            save_learning_input(rec.store,store_path(rec.store,"learning","deferred-policy-input.json"),
                (;pending_synthesis.agenda,pending_synthesis.entries,pending_synthesis.snapshot,
                    confirmation_groups=get(pending_synthesis,:confirmation_groups,nothing),submitted=copy(submitted_policies)))
        end
        atomic_json(store_path(rec.store,"learning","deferred-tail.json"),(;
            status="deferred",reason=stop_reason,event=rec.before_ref,public_state=rec.observation.state,
            quarantined=rec.frozen,pending_events=final.pending,jobs=pending_learning_work(rec.store),
            pending_policy=!isnothing(pending_synthesis),
            pending_cohort_discovery=!isnothing(sequence) && sequence.pending_cohort_discovery,
            unsubmitted_cohorts=isnothing(sequence) ? 0 : sequence.unsubmitted_cohorts,
            sequence_sources=sequence_enabled ? [item.event["event_id"] for item in sequence_events] : String[]))
    end
    after_version = frozen ? frozen_knowledge_digest(knowledge) : nothing
    after_version == frozen_version || error("Frozen evaluation changed the mechanism")
    if frozen
        current = read_published_stitch(store_path(rec.store,"publication"))
        (isnothing(current) ? nothing : current.publication) ==
            (isnothing(frozen_publication) ? nothing : frozen_publication.publication) ||
            error("Frozen evaluation changed the publication")
    end
    projection_scopes = frozen ? length(knowledge.projections.scopes) :
        persist_projection_scopes!(rec.store,knowledge.projections)
    execution_stage!("final_checkpoint")
    head=checkpoint(entry;diagnosis_final=true)
    if get(session_contract,"terminal_timing_version",0)==1
        # There is no descendant to carry this publication's sync interval.
        timing=parent_checkpoint_timing(epoch,head)
        isnothing(timing) && error("Final checkpoint timing is incomplete")
        atomic_json(store_path(rec.store,"learning","terminal-timing.json"),timing)
    end
    outcome = (; actions=count, publications, state=rec.observation.state, models=length(knowledge.active),
        levels_completed=rec.observation.levels_completed, win_levels=rec.observation.win_levels,
        frozen_before=frozen_version, frozen_after=after_version, consumed_definition_depth=consumed_depth,
        pending_learning_events=final.pending,pending_program_jobs=pending_program_jobs(rec.store),
        projection_scopes,sequence,effect_confirmations=(groups=length(confirmations.groups),
            completed=Base.count(g->g.status == :completed,values(confirmations.groups)),
            unfinished=Base.count(g->g.status != :completed,values(confirmations.groups))))
    composing || return outcome
    truth = isnothing(goal) ? unknown_truth : goal_truth(goal,last(rec.observation.frames))
    return merge(outcome,(goal=truth == proven ? "observed" : truth == disproven ? "not_reached" : "unknown",))
end

end
