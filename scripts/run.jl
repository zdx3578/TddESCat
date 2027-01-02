using TddESCat
import JSON
import TOML

const ROOT = normpath(joinpath(@__DIR__, ".."))

function check_solver_launch(config, public_dir)
    launch = TddESCat.read_json(joinpath(public_dir, "supervision.json"))
    mode = config.execution["memory_enforcement"]
    get(launch, "execution_mode", nothing) == "native_host" &&
        get(launch, "memory_enforcement", nothing) == mode && launch["state"] == "RUNNING" ||
        error("Native supervisor identity differs from the configured launch")
    uid, gid = ccall(:geteuid, Cuint, ()), ccall(:getegid, Cuint, ())
    uid != 0 && uid == launch["solver_uid"] && gid == launch["solver_gid"] ||
        error("Solver process credentials differ from the configured host identity")
    expected = get(config.execution, "solver_memory_bytes", nothing)
    launch["solver_memory_bytes"] == expected || error("Supervisor memory budget differs from the solver configuration")
    mode == "native_process" || error("Supervised runs require native_process")
    if !isnothing(expected)
        limits = match(r"^Max address space\s+(\S+)\s+(\S+)\s+bytes\s*$"m, read("/proc/self/limits", String))
        !isnothing(limits) && all(v -> tryparse(Int,v) == expected, limits.captures) ||
            error("Native address space limit differs from the configured budget")
    end
end

function launch_supervisor(config, args; recovery=false,resume=false)
    python = TddESCat.configured_host_python("python"; root=ROOT)
    options = recovery ? ["--recover-learning"] : resume ? ["--resume-online"] : String[]
    append!(options, ["--config", config.path])
    length(args) == 4 && append!(options, ["--public-dir", abspath(last(args))])
    runner = joinpath(ROOT,"scripts","run.py")
    return run(ignorestatus(Cmd([python,"-I","-B",runner,"public-run",options...]))).exitcode
end

function resume_session(config,public_dir)
    check_solver_launch(config,public_dir)
    return TddESCat.with_knowledge_run(public_dir) do store
        launch = TddESCat.read_json(TddESCat.store_path(store,"supervision.json"))
        launch["launch_mode"]=="online_resume" || error("Online resume requires an exclusive native supervisor")
        session = TddESCat.read_json(TddESCat.store_path(store,"learning","session.json"))
        get(session,"numeric_history_version",nothing)===TddESCat.NUMERIC_HISTORY_VERSION ||
            error("Cannot resume a different numeric history protocol")
        get(session,"unified_cognition_version",nothing)===1 || error("Cannot resume a different cognition protocol")
        get(session,"confirmation_source_version",nothing)===TddESCat.CONFIRMATION_SOURCE_VERSION ||
            error("Cannot resume a different confirmation source protocol")
        get(session,"scoped_use_version",nothing)===TddESCat.SCOPED_USE_VERSION ||
            error("Cannot resume a different scoped use protocol")
        get(session,"quotient_path_version",nothing)===1 || error("Cannot resume different quotient paths")
        (get(session,"origin_derivations_version",0) in (2,TddESCat.ORIGIN_FORECAST_VERSION))===get(config.execution,"measure_origin_prices",false) ||
            error("Cannot change source pricing policy on resume")
        get(session,"withdraw_scoped_use",nothing)==get(config.execution,"withdraw_scoped_use",nothing) ||
            error("Cannot change scoped intervention on resume")
        get(session,"temporal_input_version",nothing)===TddESCat.TEMPORAL_INPUT_VERSION ||
            error("Cannot resume a different program and circuit history protocol")
        get(session,"prefix_history_version",nothing)===TddESCat.PREFIX_HISTORY_VERSION ||
            error("Cannot resume a different experiment history protocol")
        get(session,"endpoint_history_version",nothing)===TddESCat.ENDPOINT_HISTORY_VERSION ||
            error("Cannot resume a different endpoint history protocol")
        get(session,"receipt_dimensions_version",nothing)===TddESCat.RECEIPT_DIMENSIONS_VERSION ||
            error("Cannot resume a different receipt dimension protocol")
        get(session,"observation_service_version",nothing)===(session["frozen"] ? 0 : TddESCat.OBSERVATION_SERVICE_VERSION) ||
            error("Different paid observation services")
        get(session,"unclaimed_version",nothing)===TddESCat.observation_version(config,session["frozen"]) ||
            error("Cannot resume with different observation readers")
        get(session,"regulation_experiment_version",nothing)===(session["frozen"] ? 0 : 1) ||
            error("Unknown regulation experiment contract")
        get(session,"policy_evidence_version",nothing)===(session["frozen"] ? 0 : 1) ||
            error("Cannot resume another policy evidence protocol")
        get(session,"information_route_version",nothing)===(session["frozen"] ? 0 : 1) ||
            error("Cannot resume another information comparison protocol")
        get(session,"source_route_version",nothing)===(session["frozen"] ? 0 : 1) ||
            error("Cannot resume another proposal comparison protocol")
        TddESCat.join_pair_protocol(session)
        TddESCat.component_key_protocol(session,session["frozen"])
        transport=get(session,"effect_transport_version",0)
        transport===0 || (!session["frozen"] && TddESCat.supported_effect_transport(transport) &&
            get(session,"confirmation_source_version",0)===TddESCat.CONFIRMATION_SOURCE_VERSION) ||
            error("Cannot resume another effect transport protocol")
        read_generation=get(session,"read_generation_version",0)
        read_generation===0 || (!session["frozen"] && read_generation===TddESCat.READ_GENERATOR_VERSION) ||
            error("Cannot resume another read generation protocol")
        factor=get(session,"read_factor_version",0)
        factor===0 || (factor===1 && read_generation===TddESCat.READ_GENERATOR_VERSION) ||
            error("Cannot resume another read computation protocol")
        TddESCat.read_opportunity_contract(session)
        phase_route=get(session,"phase_route_version",0)
        phase_route===0 || (!session["frozen"] && phase_route===1) ||
            error("Cannot resume another generated relation comparison protocol")
        get(session,"count_capability_version",nothing)===(session["frozen"] ? 0 : 1) ||
            error("Cannot resume another count producer protocol")
        get(session,"dispatch_inventory_version",nothing)===1 || error("Cannot resume another command inventory")
        get(session,"goal_probability_version",nothing)===1 || error("Cannot resume another goal probability protocol")
        get(session,"motion_priority_version",nothing)===(session["frozen"] ? 0 : 1) ||
            error("Cannot resume another motion priority protocol")
        get(session,"motion_application_version",nothing)===(session["frozen"] ? 0 : 3) ||
            error("Cannot resume another applied motion protocol")
        get(session,"motion_experiment_version",nothing)===2 || error("Cannot resume another motion experiment protocol")
        get(session,"metered_motion_version",nothing)===1 || error("Cannot resume another metered motion protocol")
        get(session,"dispatch_registration_version",nothing)===1 ||
            error("Cannot resume a different public dispatch contract")
        get(session,"primitive_probe_version",nothing)===TddESCat.primitive_probe_version(config,session["frozen"]) ||
            error("Cannot resume a different primitive experiment protocol")
        get(session,"operator_monitor_version",nothing)===TddESCat.OPERATOR_MONITOR_VERSION ||
            error("Cannot resume a different operator monitor")
        get(session,"relation_receipt_version",nothing)===(session["frozen"] ? 0 : 1) ||
            error("Cannot resume a different relation receipt protocol")
        get(session,"withhold_regulation_sequence",nothing)===get(config.execution,"withhold_regulation_sequence",nothing) ||
            error("Cannot change a regulation exclusion on resume")
        get(session,"withhold_motion_priority_sequence",nothing)===get(config.execution,"withhold_motion_priority_sequence",nothing) ||
            error("Cannot change the motion priority exclusion on resume")
        get(session,"withhold_motion_grant_sequence",nothing)===get(config.execution,"withhold_motion_grant_sequence",nothing) ||
            error("Cannot change a motion grant exclusion on resume")
        get(session,"withdraw_click_sequence",nothing)===get(config.execution,"withdraw_click_sequence",nothing) ||
            error("Cannot change the click-domain intervention on resume")
        get(session,"member_observer_version",0)===(session["frozen"] ? 0 : TddESCat.MEMBER_OBSERVER_VERSION) ||
            error("Cannot change membership observation on resume")
        pair_version=get(session,"member_pair_version",0)
        pair_version===0 || (!session["frozen"] && pair_version===1) ||
            error("Cannot resume a different member pricing protocol")
        checkpoint=get(session,"member_checkpoint_version",0)
        checkpoint===0 || (!session["frozen"] && checkpoint===1) ||
            error("Cannot change membership settlement protocol on resume")
        review=get(session,"member_review_version",0)
        review===0 || (!session["frozen"] && review===TddESCat.MEMBER_REVIEW_VERSION) ||
            error("Cannot change membership review on resume")
        revision=get(session,"member_revision_version",0)
        revision===0 || (revision===TddESCat.MEMBER_REVISION_VERSION && review===TddESCat.MEMBER_REVIEW_VERSION &&
            checkpoint===1 && pair_version===1) || error("Cannot resume observer revision without dependencies")
        scalar=get(session,"cardinality_request_version",0)
        scalar===0 || (scalar===TddESCat.CARDINALITY_REQUEST_VERSION &&
            revision===TddESCat.MEMBER_REVISION_VERSION) || error("Cannot resume changed count method")
        gates=get(session,"cardinality_gate_version",0)
        gates===0 || (gates===TddESCat.CARDINALITY_GATE_VERSION &&
            scalar===TddESCat.CARDINALITY_REQUEST_VERSION) || error("Cannot resume changed count gate")
        phase_version=get(session,"phase_branch_version",nothing)
        phase_version===1 || (!session["frozen"] && phase_version===2) || error("Cannot resume different phase branches")
        get(session,"effect_invention_version",nothing)===TddESCat.EFFECT_CONSTRUCTION_VERSION ||
            error("Cannot resume a different phase relation protocol")
        get(session,"action_effect_task_version",nothing)===TddESCat.ACTION_EFFECT_TASK_VERSION ||
            error("Cannot resume a different action effect task contract")
        get(session,"response_operator_version",nothing)===TddESCat.RESPONSE_OPERATOR_VERSION ||
            error("Cannot resume a different response operator protocol")
        get(session,"common_action_version",nothing)===(session["frozen"] ? 0 : TddESCat.COMMON_ACTION_VERSION) ||
            error("Cannot resume a different common action protocol")
        get(session,"unified_search_version",nothing)===(session["frozen"] ? 0 : TddESCat.UNIFIED_SEARCH_VERSION) &&
            get(session,"unified_search_mode",nothing)==String(TddESCat.configured_search_mode(config)) ||
            error("Changed unified search protocol")
        !haskey(session,"step_review_version") ||
            session["step_review_version"]===(session["frozen"] ? 0 : 1) ||
            error("Changed step review protocol")
        TddESCat.ExperimentSearch.session(session,session["frozen"];expected=TddESCat.configured_search_mode(config))
        TddESCat.ReverseExperiments.protocol(session)
        get(session,"reverse_experiment",nothing)==get(config.execution,"reverse_experiment",nothing) ||
            error("Changed directed search protocol")
        !haskey(session,"fibre_invention_version") ||
            session["fibre_invention_version"]===(session["frozen"] ? 0 : 1) ||
            error("Cannot resume a different method generator")
        get(session,"controller_tasks_version",nothing)===(session["frozen"] ? 0 : 2) ||
            error("Cannot resume a different controller task protocol")
        get(session,"native_action_category",nothing)==TddESCat.NativeActionCategory.contract(session["frozen"]) ||
            error("Cannot resume a different native action backend")
        get(session,"transport_library",nothing)==TddESCat.V22Transfer.contract(config,session["frozen"]) ||
            error("Cannot resume a different transport library")
        get(session,"timing_effect_version",nothing)===TddESCat.TIMING_EFFECT_VERSION ||
            error("Cannot resume a different timing comparison")
        get(session,"timing_probe_version",nothing)===TddESCat.primitive_probe_version(config,session["frozen"]) ||
            error("Cannot resume a different timing probe plan")
        get(session,"timing_origin_version",nothing)===TddESCat.TIMING_ORIGIN_VERSION ||
            error("Cannot resume a different timing origin plan")
        get(session,"permutation_plan_version",nothing)===TddESCat.PERMUTATION_PLAN_VERSION ||
            error("Cannot resume a different permutation planner")
        get(session,"slot_probe_version",nothing)===TddESCat.SLOT_PROBE_VERSION ||
            error("Cannot resume a different slot probe protocol")
        get(session,"exact_response_version",nothing)===TddESCat.exact_response_version(config,session["frozen"]) ||
            error("Changed response circuit budget")
        get(session,"receipt_guard_version",nothing)===TddESCat.receipt_guard_version(config,session["frozen"]) ||
            error("Receipt guard solver changed")
        get(session,"reader_derivation_version",session["receipt_guard_version"])===session["receipt_guard_version"] ||
            error("Fold transport budget changed")
        get(session,"generator_lineage_version",nothing)===TddESCat.GENERATOR_LINEAGE_VERSION ||
            error("Generator inheritance contract changed")
        get(session,"query_role_version",nothing)===TddESCat.QUERY_ROLE_VERSION ||
            error("Query role contract changed")
        get(session,"cover_modifier_version",nothing)===TddESCat.COVER_MODIFIER_VERSION ||
            error("Cover modifier contract changed")
        get(session,"method_pair_version",nothing)===TddESCat.METHOD_PAIR_VERSION ||
            error("Cannot resume a different method comparison protocol")
        if get(session,"click_binding_version",0)===1
            get(session,"click_grid_version",nothing)===TddESCat.CLICK_GRID_VERSION ||
                error("Cannot resume a different public click mapping protocol")
        end
        get(session,"click_query_version",nothing)===1 ||
            error("Cannot resume a different click question protocol")
        get(session,"endpoint_evidence_version",nothing)===TddESCat.ENDPOINT_EVIDENCE_VERSION ||
            error("Cannot resume a different endpoint evidence protocol")
        get(session,"effect_query_version",nothing)===2 ||
            error("Cannot resume missing per-effect measurements")
        get(session,"meter_goal_version",nothing)===TddESCat.METER_GOAL_VERSION ||
            error("Cannot resume a different meter preparation protocol")
        get(session,"projected_distinction_version",nothing)===8 ||
            error("Cannot resume a different preimage successor protocol")
        events = recover_run(store)
        current = TddESCat.resume_recorder(store,config,events)
        rec = current.rec
        entry = last(events)
        frozen = session["frozen"]
        restored = TddESCat.recover_cognitive_watermarks!(store,events,config;frozen)
        isnothing(restored) && error("Missing original cognitive transaction")
        restored.report.watermark==rec.before_ref && restored.state.count==rec.ordinary_sent ||
            error("Restored learner and transport disagree on the confirmed prefix")
        id = TddESCat.command_id(rec.next_sequence)
        if !isnothing(restored.ticket)
            # A sent command was either recovered into events or classified unknown
            # by recover_run. Only a never-sent proposal remains at this point.
            restored.ticket.before==rec.before_ref || error("Unresolved dispatched intervention")
            for dir in ("predictions","decisions")
                path = TddESCat.store_path(store,dir,id*".json")
                if isfile(path)
                    blob = TddESCat.write_blob(store,read(path))
                    TddESCat.atomic_json(TddESCat.store_path(store,"learning","unsent",id*"-"*dir*"-"*blob*".json"),(;blob))
                end
            end
        end
        journal = TddESCat.read_json(TddESCat.store_path(store,"learning","cognitive-current.json"))["manifest"]
        marker = (;schema_version=1,resume_id=launch["resume_id"],watermark=rec.before_ref,pending=restored.report.pending_questions,
            command=id,cognitive_manifest=journal,transport=current.proof,supervision=launch["interrupted_supervision"],
            supervisor=launch["supervisor_pid"],reprocessed=restored.report.reprocessed,
            continued_interventions=restored.report.continued_interventions)
        TddESCat.atomic_json(TddESCat.store_path(store,"learning","online-resumes",id*".json"),marker)
        learned = TddESCat.with_compute(config) do backends
            Base.invokelatest(TddESCat.run_online!,rec,entry,config,ROOT;frozen,backends,restored)
        end
        rec.frozen || isnothing(rec.card_id) || close_scorecard!(rec)
        entries = recover_run(store)
        audit = TddESCat.recover_effect_confirmations!(store,entries)
        output = (;recorded=length(entries),requested_game_id=entry.observation.game_id,quarantined=rec.frozen,
            learned,sequence=learned.sequence,effect_confirmation_audit=audit,resumed=marker.watermark)
        TddESCat.atomic_json(TddESCat.store_path(store,"public-run.json"),output)
        return output
    end
end

function capture(config, public_dir; supervised=false, collect_only=false)
    supervised || error("Public capture requires the configured native supervisor")
    check_solver_launch(config, public_dir)
    # Validate the actual loaded packages before opening a scorecard or sending
    # RESET. run_online! checks the same seal and reuses this one worker.
    disabled = isnothing(config.learning) || collect_only || get(config.execution,"frozen_evaluation",false)
    native = TddESCat.NativeActionCategory.contract(disabled)
    return TddESCat.NativeActionCategory.with_backend(native;frozen=disabled) do
        disabled || TddESCat.active_search_inventory()
        capture_ready(config,public_dir,collect_only,native)
    end
end

function capture_ready(config,public_dir,collect_only,native)
    return TddESCat.with_knowledge_run(public_dir) do store
        rec = Recorder(store, config)
        prior = TddESCat.prior_trials(config)
        TddESCat.before_session!(rec,prior.events)
        knowledge = TddESCat.OnlineKnowledge()
        TddESCat.initialize_trial_evidence!(knowledge,prior)
        prepared = nothing
        frozen = collect_only || get(config.execution,"frozen_evaluation",false)
        scoped_withdrawal=get(config.execution,"withdraw_scoped_use",nothing)
        price_origins=get(config.execution,"measure_origin_prices",false)
        frozen && price_origins && error("Cannot price sources during frozen evaluation")
        frozen && !isnothing(scoped_withdrawal) && error("Cannot withdraw scoped evidence during frozen evaluation")
        skip_study=get(config.execution,"withhold_regulation_sequence",nothing)
        frozen && !isnothing(skip_study) && error("Cannot withhold regulation during frozen evaluation")
        deferred=get(config.execution,"withhold_motion_priority_sequence",nothing)
        frozen && !isnothing(deferred) && error("Cannot withhold motion priority during frozen evaluation")
        withheld=get(config.execution,"withhold_motion_grant_sequence",nothing)
        frozen && !isnothing(withheld) && error("Cannot withhold motion grants during frozen evaluation")
        withdrawal=get(config.execution,"withdraw_click_sequence",nothing)
        frozen && !isnothing(withdrawal) && error("Cannot withdraw click evidence during frozen evaluation")
        fitted_counts=frozen ? 0 : 1
        transfer=frozen && !collect_only && !isempty(prior.trials) && get(config.learning,"association",false)
        only_policies=!isnothing(config.learning) && get(config.learning,"prior_relation_policies_only",false)
        only_policies && !transfer && error("Policy-only transfer needs confirmed source actions and target evaluation")
        if !isnothing(config.learning)
            slot_sources=(!frozen || transfer) && !only_policies && get(config.learning,"association",false) ?
                TddESCat.seal_slot_sources!(store,config,prior) : []
            TddESCat.atomic_json(TddESCat.store_path(store,"learning","session.json"),Dict(
                (isnothing(skip_study) ? () : ("withhold_regulation_sequence"=>skip_study,))...,
                (isnothing(withheld) ? () : ("withhold_motion_grant_sequence"=>withheld,))...,
                (isnothing(deferred) ? () : ("withhold_motion_priority_sequence"=>deferred,))...,
                (isnothing(withdrawal) ? () : ("withdraw_click_sequence"=>withdrawal,))...,
                (isnothing(scoped_withdrawal) ? () : ("withdraw_scoped_use"=>scoped_withdrawal,))...,
                "slot_progress_sources"=>slot_sources,
                "unified_cognition_version"=>config.learning["unified_cognition_version"],
                "temporal_input_version"=>TddESCat.TEMPORAL_INPUT_VERSION,
                "prefix_history_version"=>TddESCat.PREFIX_HISTORY_VERSION,
                "endpoint_history_version"=>TddESCat.ENDPOINT_HISTORY_VERSION,
                "receipt_dimensions_version"=>TddESCat.RECEIPT_DIMENSIONS_VERSION,"click_query_version"=>1,
                "relation_receipt_version"=>(frozen ? 0 : 1),
                "action_effect_task_version"=>TddESCat.ACTION_EFFECT_TASK_VERSION,
                "member_observer_version"=>(frozen ? 0 : TddESCat.MEMBER_OBSERVER_VERSION),
                "member_review_version"=>(frozen ? 0 : TddESCat.MEMBER_REVIEW_VERSION),
                "member_checkpoint_version"=>(frozen ? 0 : 1),
                "member_pair_version"=>(frozen ? 0 : 1),
                "member_revision_version"=>(frozen ? 0 : TddESCat.MEMBER_REVISION_VERSION),
                "cardinality_request_version"=>(frozen ? 0 : TddESCat.CARDINALITY_REQUEST_VERSION),
                "cardinality_gate_version"=>(frozen ? 0 : TddESCat.CARDINALITY_GATE_VERSION),
                "join_pair_version"=>TddESCat.INDEXED_PAIR_VERSION,
                "component_key_version"=>(frozen ? 0 : TddESCat.COMPONENT_KEY_VERSION),
                "effect_invention_version"=>TddESCat.EFFECT_CONSTRUCTION_VERSION,
                "phase_branch_version"=>(frozen ? 1 : 2),
                "effect_transport_version"=>(frozen ? 0 : TddESCat.EFFECT_TRANSPORT_VERSION),
                "response_operator_version"=>TddESCat.RESPONSE_OPERATOR_VERSION,
                "common_action_version"=>(frozen ? 0 : TddESCat.COMMON_ACTION_VERSION),
                "fibre_invention_version"=>(frozen ? 0 : 1),
                "step_review_version"=>(frozen ? 0 : 1),
                "unified_search_version"=>(frozen ? 0 : TddESCat.UNIFIED_SEARCH_VERSION),
                "unified_search_mode"=>String(TddESCat.configured_search_mode(config)),
                "unified_search_build"=>TddESCat.read_json(joinpath(public_dir,"supervision.json"))["learning_build"]["source_sha256"],
                (haskey(config.execution,"reverse_experiment") ?
                    ("reverse_experiment"=>config.execution["reverse_experiment"],) : ())...,
                "search_experiment_version"=>(frozen ? 0 : 1),
                "search_experiment_mode"=>(frozen ? "disabled" : string(TddESCat.configured_search_mode(config))),
                "controller_tasks_version"=>(frozen ? 0 : 2),
                "window_carry_version"=>(frozen ? 0 : 3),
                "self_forecast_version"=>(frozen ? 0 : TddESCat.SELF_FORECAST_VERSION),
                "native_action_category"=>native,
                "transport_library"=>TddESCat.V22Transfer.contract(config,frozen),
                "timing_effect_version"=>TddESCat.TIMING_EFFECT_VERSION,
                "timing_origin_version"=>TddESCat.TIMING_ORIGIN_VERSION,
                "timing_probe_version"=>TddESCat.primitive_probe_version(config,frozen),
                "operator_monitor_version"=>TddESCat.OPERATOR_MONITOR_VERSION,
                "regulation_experiment_version"=>fitted_counts,
                "primitive_probe_version"=>TddESCat.primitive_probe_version(config,frozen),
                "slot_probe_version"=>TddESCat.SLOT_PROBE_VERSION,
                "permutation_plan_version"=>TddESCat.PERMUTATION_PLAN_VERSION,"permutation_route_version"=>1,"source_route_version"=>fitted_counts,
                "phase_route_version"=>fitted_counts,
                "read_generation_version"=>(frozen ? 0 : TddESCat.READ_GENERATOR_VERSION),
                "read_factor_version"=>(frozen ? 0 : 1),
                "read_opportunity_version"=>(frozen ? 0 : 1),
                "information_route_version"=>fitted_counts,"policy_evidence_version"=>fitted_counts,
                "method_pair_version"=>TddESCat.METHOD_PAIR_VERSION,
                "method_factor_version"=>TddESCat.METHOD_FACTOR_VERSION,
                "cover_reader_version"=>TddESCat.COVER_READER_VERSION,
                "exact_response_version"=>TddESCat.exact_response_version(config,frozen),
                "receipt_guard_version"=>TddESCat.receipt_guard_version(config,frozen),
                "reader_derivation_version"=>TddESCat.receipt_guard_version(config,frozen),
                "generator_lineage_version"=>TddESCat.GENERATOR_LINEAGE_VERSION,
                "query_role_version"=>TddESCat.QUERY_ROLE_VERSION,
                "cover_modifier_version"=>TddESCat.COVER_MODIFIER_VERSION,
                "endpoint_evidence_version"=>TddESCat.ENDPOINT_EVIDENCE_VERSION,
                "effect_query_version"=>2,
                "meter_goal_version"=>TddESCat.METER_GOAL_VERSION,
                "frozen"=>frozen,"frozen_relation_version"=>Int(transfer),"native_online_precompile"=>TddESCat.PRECOMPILE_ONLINE,"online_startup_version"=>1,
                "prior_relation_policies_only"=>only_policies,"julia_opt_level"=>Int(Base.JLOptions().opt_level),
                "julia_trace_compile"=>(Base.JLOptions().trace_compile != C_NULL && Base.JLOptions().trace_compile_timing==1),
                "terminal_timing_version"=>1,"control_routing_version"=>1,"count_plan_version"=>fitted_counts,
                "count_pair_version"=>fitted_counts,"count_capability_version"=>fitted_counts,
                "source_semantics_version"=>1,"indexed_residual_version"=>1,"history_input_carrier_version"=>2,"history_projection_version"=>2,
                "ordered_control_version"=>1,"preservation_feedback_version"=>1,"control_components_version"=>2,
                "knowledge_release_version"=>1,"relation_image_version"=>1,"base_model_service_version"=>1,
                "typed_output_revalidation_version"=>2,"cognitive_closure_version"=>32,"residual_omission_contract"=>4,
                "scoped_control_ranking_version"=>1,"typed_prediction_training_version"=>1,"typed_control_validation_version"=>2,
                "parent_prediction_comparison_version"=>1,"projected_effect_qualification_version"=>1,
                "goal_probability_version"=>1,"projected_receipt_successor_version"=>3,"public_goal_plan_version"=>3,"public_goal_binding_version"=>1,
                "stationary_spatial_effect_version"=>1,
                "raw_action_dispatch_version"=>1,"effect_read_dependencies_version"=>8,"effect_choice_rechecks_version"=>4,
                "effect_read_grouping_version"=>1,"source_capability_version"=>1,"execution_trace_version"=>1,
                "paid_check_version"=>TddESCat.PAID_CHECK_VERSION,
                "origin_derivations_version"=>(price_origins ? TddESCat.ORIGIN_FORECAST_VERSION : 1),
                "phase_response_contract_version"=>2,"action_object_contract_version"=>6,"control_object_proof_version"=>1,"spatial_replication_version"=>1,"family_audit_version"=>1,"binding_method_version"=>2,
                "action_object_stability_version"=>1,"confirmation_source_version"=>TddESCat.CONFIRMATION_SOURCE_VERSION,"joint_role_method_version"=>1,
                "receipt_endpoint_reuse_version"=>1,
                "count_dependency_version"=>2,"join_dependency_version"=>2,"query_cost_version"=>1,
                "distinction_cover_version"=>TddESCat.DISTINCTION_COVER_VERSION,
                "numeric_history_version"=>TddESCat.NUMERIC_HISTORY_VERSION,
                "session_execution_version"=>1,"dispatch_registration_version"=>1,"dispatch_inventory_version"=>1,"metered_motion_version"=>1,"motion_experiment_version"=>2,
                "motion_application_version"=>(frozen ? 0 : 3),"motion_priority_version"=>fitted_counts,
                "numeric_guard_cover_version"=>1,"count_expression_reads_version"=>1,"numeric_relevance_version"=>1,
                "numeric_role_demand_version"=>1,"count_branch_demand_version"=>fitted_counts,"count_guard_plan_version"=>fitted_counts,"count_partition_version"=>fitted_counts,"scalar_work_version"=>2,"meter_activation_version"=>3,
                "sequence_phase_dependency_version"=>1,"visual_preparation_version"=>2,"spatial_start_version"=>4,"stationary_opportunity_version"=>1,"scope_rotation_version"=>1,"literal_routing_version"=>1,"goal_batch_version"=>1,
                "open_query_rechecks_version"=>2,"frontier_preparation_version"=>2,"projected_distinction_version"=>8,
                "action_comparison_version"=>3,"control_use_collection_version"=>2,"history_protocol_learning_version"=>2,
                "repeated_input_version"=>(frozen ? 0 : 1),
                "coverage_predecessor_version"=>1,"action_domain_coverage_version"=>1,"coverage_service_version"=>1,"survey_history_version"=>1,
                "self_diagnosis_version"=>3,"window_history_routing_version"=>3,"construction_use_audit_version"=>1,
                "scoped_use_version"=>TddESCat.SCOPED_USE_VERSION,
                "quotient_path_version"=>1,
                "phase_partition_version"=>fitted_counts,"unclaimed_version"=>TddESCat.observation_version(config,frozen),
                "observation_service_version"=>(frozen ? 0 : TddESCat.OBSERVATION_SERVICE_VERSION),
                "open_program_version"=>fitted_counts,"role_resolution_version"=>fitted_counts,
                "window_effect_reference_version"=>1,
                "guard_method_generation_version"=>1,
                "guard_method_search_version"=>3,"guard_repair_cover_version"=>1,"guard_attribution_version"=>1,"guard_direction_version"=>1,
                "projected_prefix_version"=>1,"experiment_deadline_version"=>1,"future_distinction_version"=>1,"recursive_discovery_version"=>7,
                "revision_service_version"=>4,"context_source_version"=>1,"request_order_version"=>1,
                "joint_count_reads_version"=>1,"rebound_refinement_version"=>1,
                "policy_conflict_refinement_version"=>3,"effect_preparation_version"=>5,
                "click_grid_version"=>TddESCat.CLICK_GRID_VERSION,
                "literal_distinction_version"=>1,"joint_distinction_version"=>2,"service_vote_version"=>1,"role_binding_version"=>4,"click_binding_version"=>1))
        end
        if !isempty(prior.trials) && !only_policies
            prepared = Base.invokelatest(TddESCat.online_learn!,knowledge,config,store,prior.pairs,ROOT)
            frozen && isnothing(prepared) && error("Frozen evaluation has no proved publication")
            get(config.learning,"association",false) &&
                Base.invokelatest(TddESCat.train_prior_relations!,knowledge,config,store,ROOT)
            get(config.learning,"sequences",false) &&
                Base.invokelatest(TddESCat.train_prior_programs!,knowledge,config,store,ROOT)
        end
        if transfer
            sources=Base.invokelatest(TddESCat.train_prior_relation_policies!,knowledge,config,store,ROOT,prior)
            TddESCat.atomic_json(TddESCat.store_path(store,"learning","source-policies.json"),sources)
            if only_policies
                index=findlast(s->s.result=="published",sources)
                isnothing(index) && error("No verified source relation policy for the requested evaluation")
                prepared=sources[index].publication
                any(p->p.publication==prepared,knowledge.policies) || error("Source policy publication was lost")
            end
        end
        games = list_games(rec.client)
        requested = get(config.environment, "game_id", nothing)
        game_id = if isnothing(requested)
            isempty(games) && error("Public game list is empty")
            first(games)
        else
            requested in games || error("Configured game is absent from the public list")
            requested
        end
        learned = nothing
        if open_scorecard!(rec)["completion"] == "confirmed"
            if reset!(rec, game_id)["completion"] == "confirmed"
                if isnothing(config.learning)
                    explore!(rec)
                else
                    if frozen
                        publication = TddESCat.read_published_stitch(TddESCat.store_path(store,"publication"))
                        TddESCat.atomic_json(TddESCat.store_path(store,"learning","evaluation-boundary.json"),
                            Dict("publication"=>isnothing(publication) ? nothing : publication.publication,
                                "knowledge_sha256"=>TddESCat.frozen_knowledge_digest(knowledge)))
                    end
                    event = TddESCat.read_json(TddESCat.store_path(store, "events", rec.before_ref * ".json"))
                    learned = TddESCat.with_compute(config) do backends
                        isempty(backends) || TddESCat.atomic_json(
                            TddESCat.store_path(store,"learning","backends.json"),
                            Dict(name=>worker.capabilities for (name,worker) in backends))
                        TddESCat.with_startup_measurement() do
                            TddESCat.with_timed_play(rec,config,ROOT) do
                                Base.invokelatest(TddESCat.run_online!,rec,
                                    (event=event,observation=rec.observation),config,ROOT;
                                    knowledge,frozen,backends)
                            end
                        end
                    end
                end
            end
            rec.frozen || isnothing(rec.card_id) || close_scorecard!(rec)
        end
        events = recover_run(store)
        confirmation_audit = TddESCat.recover_effect_confirmations!(store,events)
        sequence = isnothing(learned) ? nothing : learned.sequence
        output = (recorded=length(events), requested_game_id=game_id, quarantined=rec.frozen, learned,
            prior_publication=prepared, sequence,effect_confirmation_audit=confirmation_audit)
        TddESCat.atomic_json(TddESCat.store_path(store, "public-run.json"), output)
        return output
    end
end

function explore!(rec)
    attempts = zeros(Int, 7)
    click_cursor = 0
    history = [rec.observation.action["id"]]
    confirmations = TddESCat.start_effect_confirmations!(rec.store)
    entry = (event=TddESCat.read_json(TddESCat.store_path(rec.store,"events",rec.before_ref * ".json")),
        observation=rec.observation)
    while TddESCat.public_budget_available(rec) && !rec.frozen
        obs = rec.observation
        origin = confirmations.pending
        TddESCat.close_confirmation_boundary!(confirmations,obs,rec.before_ref)
        confirmation = TddESCat.repeat_confirmation_candidate!(confirmations,obs,rec.before_ref)
        TddESCat.persist_pending_confirmation!(rec.store,confirmations,origin)
        available = obs.available_actions
        if isempty(available) || obs.state in ("WIN", "GAME_OVER")
            break
        end
        action = if isnothing(confirmation)
            selected = first(sort(available; by=candidate -> (attempts[candidate], candidate)))
            selected == 6 ? Dict("id"=>6,"x"=>mod(click_cursor,64),"y"=>mod(div(click_cursor,64),64)) :
                Dict("id"=>selected)
        else
            copy(confirmation.action)
        end
        id = action["id"]
        command = TddESCat.command_id(rec.next_sequence)
        decision = Dict("schema_version" => 1, "command_id" => command,
            "before_ref" => rec.before_ref,
            "reason" => isnothing(confirmation) ? "least_attempted_public_action" : "confirm_changed_action",
            "available_actions" => available, "action" => copy(action))
        isnothing(confirmation) || (decision["repeat_confirmation"] = confirmation)
        TddESCat.atomic_json(TddESCat.store_path(rec.store, "decisions", command * ".json"), decision)
        dispatched = TddESCat.dispatch_recorded_action!(rec,entry.event["event_id"],action)
        result = dispatched.command
        if isnothing(dispatched.resulting)
            TddESCat.persist_effect_confirmation!(rec.store,
                TddESCat.interrupt_effect_confirmation!(confirmations,result["completion"];
                    command=result["command_id"],status=:blocked))
            break
        end
        after = dispatched.resulting
        feedback = TddESCat.observe_effect_confirmation!(confirmations,entry,after,action;selected=confirmation,history)
        TddESCat.append_command_history!(history,entry,after)
        TddESCat.persist_effect_confirmation!(rec.store,feedback)
        TddESCat.atomic_json(TddESCat.store_path(rec.store,"checks",command * ".json"),
            (;event_ref=rec.before_ref,action=copy(action),repeat_confirmation=feedback))
        attempts[id] += 1
        # Repeating the same click does not visit the next untested coordinate.
        id == 6 && isnothing(confirmation) && (click_cursor += 1)
        entry = after
    end
    reason = rec.frozen ? "session_quarantined" :
        !TddESCat.public_budget_available(rec) ? "public_action_limit" : "collection_loop_stopped"
    TddESCat.persist_effect_confirmation!(rec.store,
        TddESCat.interrupt_effect_confirmation!(confirmations,reason;status=:blocked))
end

function main(args)
    # Each CLI mode receives the same argument type. Defer compilation of its
    # evidence operation until the runtime flags select that mode.
    if length(args) == 2 && first(args) == "--check-compute"
        config = load_run_config(last(args))
        capabilities = TddESCat.with_compute(config) do backends
            Dict(name=>Dict(key=>value for (key,value) in worker.capabilities if key != "session")
                for (name,worker) in backends)
        end
        println(JSON.json(capabilities))
        return 0
    end
    if length(args) == 3 && first(args) == "--compile-sequences"
        println(JSON.json(Base.invokelatest(TddESCat.compile_evidence_sequences,args[2],args[3])))
        return 0
    end
    if length(args) == 2 && first(args) == "--replay"
        isdir(last(args)) || throw(ArgumentError("Public run directory does not exist"))
        println(JSON.json(Base.invokelatest(with_run,replay_run!,last(args))))
        return 0
    end
    supervised = !isempty(args) && first(args) == "--supervised"
    supervised && (args = args[2:end])
    recovery = !isempty(args) && first(args) == "--recover-learning"
    resume = !isempty(args) && first(args) == "--resume-online"
    (recovery || resume) && (args = args[2:end])
    (recovery || resume) && length(args) != 4 && throw(ArgumentError("Recovery requires an existing public directory"))
    if !(length(args) in (2, 4) && first(args) == "--config" &&
            (length(args) == 2 || args[3] == "--public-dir"))
        throw(ArgumentError("usage: run.jl --config <file> [--public-dir <dir>] | --replay <dir>"))
    end
    cfg = load_run_config(args[2])
    cfg.execution["memory_enforcement"] == "native_process" ||
        error("Public runs require native_process supervision")
    supervised || return launch_supervisor(cfg,args;recovery,resume)
    public_dir = if length(args) == 4
        abspath(last(args))
    else
        mkpath(cfg.run_root)
        joinpath(mktempdir(cfg.run_root; prefix=cfg.run_name * "-", cleanup=false), "public")
    end
    if recovery
        check_solver_launch(cfg, public_dir)
        result = TddESCat.with_knowledge_run(public_dir) do store
            Base.invokelatest(TddESCat.recover_learning!, store, cfg, ROOT)
        end
        println(JSON.json(result))
        return isempty(result.pending) && isempty(result.programs) ? 0 : 1
    end
    # Give replay and cold protocol startup their own compilation boundary.
    result = try
        resume ? Base.invokelatest(resume_session,cfg,public_dir) : Base.invokelatest(capture,cfg,public_dir;supervised)
    catch err
        if resume && err isa TddESCat.ProtocolError && err.reason in ("resume_unknown_dispatch",
                "resume_requires_open_card","resume_public_session_unavailable","resume_missing_confirmed_observation")
            reason=(;status="BLOCKED",reason=err.reason)
            TddESCat.atomic_json(joinpath(public_dir,"learning","resume-blocked.json"),reason)
            println(JSON.json(reason))
            return 3
        end
        rethrow()
    end
    println(JSON.json(result))
    return result.quarantined || result.recorded == 0 ? 1 : 0
end

if abspath(PROGRAM_FILE) == (@__FILE__)
    exit(main(ARGS))
end

