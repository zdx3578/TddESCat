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

SOURCES = {
    "evidence": EVIDENCE,
    "reading_effects": READINGS,
    "goal_effects": GOALS,
    "proof_effects": PROOFS,
    "feedback_effects": FEEDBACK,
}
