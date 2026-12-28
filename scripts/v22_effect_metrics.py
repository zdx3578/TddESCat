"""Shared names and denominators. Importing the live catalogue must not load an offline solver."""

EVIDENCE = {
    "02": {"issue_once": ("matched", "sent"), "withdraw_invalid": ("withdrawn", "invalid")},
    "03": {"record_once": ("recorded", "confirmed"), "support_exact": ("right_groups", "confirmed")},
    "05": {"duty_checked": ("checked", "due")},
    "06": {"handoff_exact": ("exact", "handoffs")},
    "75": {"receipt_trace": ("traced", "expected")},
}

MEASURES = {
    "08": ("clock_phase", "delay_due", "lag_signature", "command_signature"),
    "11": ("numeric_exact", "boundary_hit", "numeric_read"),
    "12": ("direction_agree", "direction_unsafe", "direction_members"),
    "16": ("omission_open", "omission_first_read", "omission_removed", "omission_answer"),
    "17": ("deletion_witness", "families_agree", "families_effect"),
    "19": ("conflict_reopen", "dimension_separates", "dimension_stale"),
}

READINGS = {task: {"rd_"+name: ("rd_"+name+"_hits", "rd_"+name+"_trials") for name in names}
              for task, names in MEASURES.items()}

GOALS = {
    "26": {"distinction_execution": ("executed", "reachable"),
           "distinction_success": ("distinguished", "comparable"),
           "distinction_reselection": ("reselected", "distinguished")},
    "27": {"intervention_planning": ("scheduled", "eligible"),
           "object_stability": ("stable", "independent_repeats"),
           "independent_group_comparison": ("paired", "scheduled")},
    "28": {"joint_adoption": ("adopted", "solvable"),
           "joint_settlement": ("fulfilled", "compared"),
           "joint_member_accuracy": ("member_hits", "members"),
           "joint_required_writes": ("written", "writes"),
           "joint_required_holds": ("held", "holds"),
           "joint_plan_receipt": ("plan_fulfilled", "plan_due"),
           "joint_process_accuracy": ("process_hits", "process_compared"),
           "joint_whole_command": ("complete", "compared"),
           "joint_repair": ("repaired", "independent_reuses")},
    "39": {"producer_recall": ("recalled_producers", "feasible_producers"),
           "producer_joint_conflict": ("joint_unsatisfied", "joint_questions"),
           "producer_joint_check": ("joint_verified", "joint_questions"),
           "planning_goal_consumption": ("planning_used", "planning_goals")},
    "78": {"early_command_change": ("changed", "known_ablations"),
           "early_comparison_coverage": ("paired", "changed"),
           "early_distinct_control": ("selected_only", "paired")},
}

PROOFS = {
    "04": {
        "scoped_reduction": ("correct_reductions", "reductions"),
        "scoped_missed_retraction": ("missed_retractions", "should_close"),
        "scoped_false_retraction": ("false_retractions", "should_keep"),
        "scoped_stale_use": ("stale_uses", "history_reads"),
    },
    "42": {
        "proof_withdrawal": ("confirmed_withdrawals", "withdrawals"),
        "proof_missed_retraction": ("missed_retractions", "should_close"),
        "proof_false_retraction": ("false_retractions", "should_keep"),
        "proof_stale_cache": ("stale_cache", "subsequent_reads"),
    },
    "60": {
        "source_false_admission": ("false_admissions", "ineligible"),
        "source_missed_admission": ("missed_admissions", "eligible"),
        "phase_source_false_admission": ("phase_false_admissions", "phase_ineligible"),
        "phase_source_missed_admission": ("phase_missed_admissions", "phase_eligible"),
        "source_new_group": ("new_groups", "later_groups"),
    },
    "61": {
        "grounding_complete": ("bound", "applicable"),
        "grounding_valid": ("valid", "selected"),
        "grounding_realized": ("realized", "comparable"),
        "grounding_repaired": ("repaired", "independent_reuses"),
        "phase_problem_revised": ("with_revision", "failure_uses"),
        "phase_problem_verified": ("closed_problems", "failure_uses"),
        "phase_problem_reopened": ("reopened", "ever_verified"),
        "phase_member_verified": ("verified_members", "failed_members"),
        "phase_revision_reuse": ("reused_versions", "eligible_versions"),
    },
}

FEEDBACK = {
    "30": {"wake_once": ("awakened", "wake_due"), "reissue_closed": ("closed", "reissued")},
    "67": {"top_served": ("top_served", "eligible_rounds")},
    "68": {"queue_changed": ("queue_changed", "consumed"),
           "candidate_changed": ("candidate_changed", "candidate_compared"),
           "question_changed": ("question_changed", "question_compared"),
           "command_changed": ("command_changed", "consumed"),
           "publication_used": ("publication_used", "first_publications")},
    "69": {"target_equivalent": ("equivalent", "comparable"),
           "target_authorized": ("authorized", "uses"), "target_delivered": ("delivered", "checked")},
    "77": {"windows_reviewed": ("reviewed", "due"), "requests_handled": ("handled", "submitted"),
           "independent_replies": ("independent", "with_opportunity"), "gap_resolved": ("resolved", "independent")},
}

CONSTRUCT = {
    "43": {"construct_reachable": ("reachable_correct", "reachable"),
           "construct_unreachable": ("unreachable_correct", "unreachable"),
           "construct_delivered": ("consumed", "reachable"),
           "construct_removed_equal": ("removed_equal", "removed_compared")},
    "44": {"construct_join_pairs": ("correct", "expected"),
           "construct_join_consumed": ("consumed", "complete"),
           "construct_join_coverage": ("audited", "requests")},
    "45": {"construct_closed": ("seed_hits", "seeds"),
           "construct_rank": ("rank_hits", "matrices"),
           "construct_concept_hit": ("hits", "comparable"),
           "construct_concept_reuse": ("reuse_hits", "reuses")},
    "46": {"construct_solution": ("verified", "returned"),
           "construct_all_minima": ("matched", "closed_small"),
           "construct_search_used": ("selected", "solved"),
           "construct_search_hit": ("hits", "comparable")},
}

NUMERIC = {
    "47": {
        "numeric_guard_verified": ("verified", "eligible"),
        "numeric_guard_adopted": ("used_guards", "verified"),
        "numeric_guard_permitted_failure": ("permitted_failed", "permitted_compared"),
        "numeric_guard_false_refusal": ("refused_success", "refused_controls"),
    },
    "48": {
        "numeric_projected_cursor": ("projected_valid", "projected_compared"),
        "numeric_projected_completion": ("projected_completed", "projected_due"),
        "numeric_common_dispatched": ("common_dispatched", "common_fragments"),
        "numeric_common_cursor": ("common_valid", "common_compared"),
        "numeric_common_completion": ("common_completed", "common_due"),
    },
    "49": {
        "numeric_integer_binding": ("bound", "selected_calculations"),
        "numeric_integer_first": ("first_exact", "first_compared"),
        "numeric_integer_reuse": ("reused_exact", "reused_compared"),
    },
}

SPECIAL = {
    "50": {"special_role_coverage": ("compared", "duties"),
           "special_role_correct": ("correct", "compared"),
           "special_role_false_accept": ("false_accept", "negative"),
           "special_role_false_reject": ("false_reject", "positive"),
           "special_role_blocked": ("blocked", "eligible"),
           "special_role_consumed": ("consumed", "accepted"),
           "special_role_realized": ("realized", "comparable")},
    "51": {"special_literal_exact": ("matched", "returned_slots"),
           "special_literal_delivery": ("delivered", "requested"),
           "special_literal_reader": ("read", "delivered"),
           "special_literal_served": ("paid", "read"),
           "special_literal_changed": ("changed", "reranked"),
           "special_literal_distinction": ("distinguished", "comparable")},
    "52": {"special_circuit_frozen": ("declared_frozen", "due"),
           "special_circuit_scored": ("scored", "frozen"),
           "special_circuit_brier_win": ("better", "paired"),
           "special_circuit_selected_win": ("selected_better", "selected_paired"),
           "special_circuit_fallback": ("fallback", "selected_paired"),
           "special_circuit_independent_gain": ("independent_better", "independent_reuse"),
           "special_circuit_independent_loss": ("independent_worse", "independent_reuse"),
           "special_circuit_realized": ("hits", "scored"),
           "special_circuit_overconfidence": ("overconfident", "scored"),
           "special_circuit_changed": ("changed", "alternatives"),
           "special_circuit_revision_win": ("revision_win", "revision_paired"),
           "special_circuit_reuse": ("reused", "reusable")},
    "54": {"special_risk_review": ("reviewed", "requested"),
           "special_risk_false_admission": ("false_admission", "ineligible"),
           "special_risk_fulfilled": ("realized", "due"),
           "special_risk_failure": ("failed", "comparable"),
           "special_risk_independent_failure": ("independent_failed", "independent_due"),
           "special_risk_verified": ("comparable", "due")},
}

TRANSFER = {
    "34": {
        "transfer_rebinding": ("rebound", "questions"),
        "transfer_adoption": ("used", "rebound"),
        "transfer_members_and_holds": ("exact", "compared"),
        "transfer_recheck": ("withdrawn", "vetoes"),
    },
    "62": {
        "transfer_pair_coverage": ("comparable", "aligned"),
        "transfer_sealed_only": ("sealed_only", "comparable"),
        "transfer_cold_only": ("cold_only", "comparable"),
        "transfer_adopted_gain": ("beneficial", "used_comparable"),
    },
    "63": {
        "transfer_attribution": ("evaluated", "issued"),
        "transfer_knowledge_only": ("knowledge_unique", "evaluated"),
        "transfer_method_only": ("method_unique", "evaluated"),
        "transfer_joint": ("joint", "evaluated"),
        "transfer_shared": ("redundant", "evaluated"),
        "transfer_method_reuse": ("reuse_gain", "reuses"),
    },
}

GROWTH = {
    "53": {
        "growth_information_rank": ("ranked", "scored"),
        "growth_information_choice": ("selected", "scored"),
        "growth_information_command": ("changed_command", "scored"),
        "growth_information_pairs": ("excluded", "comparable_pairs"),
        "growth_information_revision_use": ("reused", "later_ranking_opportunities"),
        "growth_information_revision_coverage": ("reused", "updated"),
    },
    "56": {
        "growth_pattern_replay": ("exact", "generated"),
        "growth_pattern_read": ("used_patterns", "patterns"),
        "growth_pattern_answered": ("declarations", "queries"),
        "growth_pattern_visible": ("compared", "declarations"),
        "growth_pattern_predicate": ("correct", "compared"),
        "growth_pattern_joint": ("intact", "decided"),
        "growth_pattern_issued_coverage": ("issued_decided", "issued"),
        "growth_pattern_issued": ("issued_intact", "issued_decided"),
        "growth_pattern_group": ("hits", "applications"),
        "growth_pattern_revision_use": ("reused", "qualified_opportunities"),
        "growth_pattern_repair": ("repaired", "reused"),
    },
    "57": {
        "growth_sequence_search": ("terminal", "submitted"),
        "growth_sequence_fixed": ("fixed", "submitted"),
        "growth_sequence_expansion": ("exact", "replacements"),
        "growth_sequence_use": ("used", "published"),
    },
    "70": {
        "growth_gap_diagnosis": ("located", "requests"),
        "growth_gap_release": ("released", "supplied"),
        "growth_gap_retry": ("retried", "ready"),
        "growth_gap_reuse": ("independent", "consumers"),
    },
}

REWRITE = {"38": {
    "rewrite_fidelity": ("preserved", "comparable"),
    "rewrite_withdrawal": ("cuts_preserved", "cuts"),
    "rewrite_consumption": ("consumed", "requests"),
    "rewrite_coverage": ("settled", "consumed"),
    "rewrite_effect": ("hits", "requests"),
    "rewrite_accuracy": ("hits", "settled"),
    "rewrite_revision": ("repaired", "revision_reuses"),
}}

INCREMENTAL = {
    "58": {
        "incremental_count_exact": ("exact", "rebuildable"),
        "incremental_count_used": ("used", "delivered"),
        "incremental_proof_read": ("revision_reads", "proof_revisions"),
        "incremental_rebind_read": ("rebound_reads", "rebound"),
        "incremental_ticket_exact": ("ticket_exact", "ticket_checked"),
        "incremental_ticket_coverage": ("ticket_checked", "ticket_due"),
    },
}

SELF = {"65": {
    "self_forecast_used": ("answers", "opportunities"),
    "self_forecast_correct": ("correct", "answers"),
    "self_forecast_precision": ("true_alarm", "alarms"),
    "self_forecast_recall": ("true_alarm", "failures"),
    "self_forecast_waste_recall": ("flagged_empty", "empty"),
    "self_forecast_settled": ("settled", "due"),
    "self_forecast_revised": ("addressed", "errors"),
    "self_forecast_reused": ("reused", "reusable"),
    "self_forecast_repaired": ("improved", "reused"),
}}

EXTENSIONS = {
    "construct_effects": CONSTRUCT,
    "numeric_effects": NUMERIC,
    "special_effects": SPECIAL,
    "transfer_effects": TRANSFER,
    "growth_effects": GROWTH,
    "rewrite_effects": REWRITE,
    "incremental_effects": INCREMENTAL,
    "self_effects": SELF,
}

SOURCES = {
    **EXTENSIONS,
    "evidence": EVIDENCE,
    "reading_effects": READINGS,
    "goal_effects": GOALS,
    "proof_effects": PROOFS,
    "feedback_effects": FEEDBACK,
}
