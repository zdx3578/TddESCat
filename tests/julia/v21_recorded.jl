# Run the V21 suites in one process. The optional five arguments name
# original public directories and a new file for offline predictions.
function v21_suites(paths)
    length(paths) in (0,5) || error("Expected TRAIN HELDOUT SECOND_CONTROL REBIND OUTPUT, or no paths")
    if !isempty(paths)
        all(isdir,paths[1:4]) && !ispath(paths[5]) ||
            error("Use existing public captures and a fresh output path")
    end
    try
        for file in (
            "control_components","dispatch_inventory","scope_rotation","capability_meaning","phase_partitions","scoped_claims","goal_settlements","recovery_protocol","generator_publication","generator_lineage","relation_receipts","computation_requests","handler_synthesis","relation_demand","membership_observation","membership_learning","generator_edits","cover_modifiers","modifier_publication","origin_derivations","origin_prices","paid_checks","method_pairs","method_factors","cover_revisions","cover_generator","extent_inversion","role_occurrences","scene_clocks",
            "temporal_inputs","sequence_history_recovery","numeric_history","goal_write_support","query_roles","cover_cost","click_queries","click_grid",
            "meter_goal_preparation","scene_method_fit","contrast_revision","gap_dimensions","policy_conflicts","lift_conflicts","lift_cursor","lift_successors","lift_dimensions","lift_trajectories",
            "driver_bindings","effect_tasks","effect_invention","reuse_analysis","program_outputs","program_interface_cache","response_operator","operator_monitor","operator_projection","operator_regulation","permutation_effects","permutation_plans","response_clocks","stroke_clocks","response_composites","placement_effects","click_domains","repaint_transfer","reversible_effects","sweep_probes","motion_companions","slot_probes","pulse_probes","read_routing","joint_refinements","contact_guards","receipt_dimensions","guard_history","spatial_crossing","stationary_probe","time_coverage",
            "common_actions","common_control","slot_continuation","separate_motion","openings",
            "prefix_isolation","port_conditions","revision_evidence","contact_control",
            "projected_dimensions","preimage_refutation","cover_rebinding","planning_mechanisms","endpoint_contact",
            "effect_reentry","effect_replay","dependency_reproof","contrast_dimensions",
            "local_refinements","effect_readers","role_bindings","optional_meters",
            "sparse_role_cover","policy_projection","online_role_cover","control_service",
            "slot_routes","role_scale","role_cover","group_translation",
            "composed_support","contact_obligations","phase_occupation","discovery_evidence",
            "endpoint_repetition","endpoint_outcomes","order_invalidation","order_relations",
            "order_domains","order_programs","order_context","order_transfer","role_vectors","role_functions","planning_partitions","dimensions",
            "count_settlement","count_comparisons","count_recovery","common_policy","slot_progress",
            "inverse_control","progress","progress_archive","control","queries",
            "query_endpoints","synthesis",
        )
            empty!(ARGS)
            if !isempty(paths)
                file=="control" && append!(ARGS,paths[2:3])
                file=="queries" && push!(ARGS,paths[4])
                file=="synthesis" && append!(ARGS,paths[[1,5,2]])
            end
            include("v21_"*file*".jl")
            flush(stdout)
        end
    finally
        empty!(ARGS)
        append!(ARGS,paths)
    end
end

v21_suites(copy(ARGS))
