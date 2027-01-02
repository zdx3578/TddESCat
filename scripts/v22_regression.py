"""Native V22 regression and immutable-input comparisons, with per-command evidence."""
from builtins import ExceptionGroup
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import os
import re
import subprocess
import sys
from threading import Lock
from time import time_ns

from scripts.v21_capture_identity import file_digest, ROOT
from scripts.v21_collect import save
from tddesc_tools.resource_watch import watch_resources
from tddesc_tools.run import julia_command, julia_environment

PY = [sys.executable, "-B"]
IMPORTS = 'import sys;sys.path[:0]=["python/src","scripts","."];'
SYNTAX = """function check(path)
    expr=Meta.parseall(read(path,String);filename=path)
    ok(e)=!(e isa Expr) || (e.head ∉ (:error,:incomplete) && all(ok,e.args))
    ok(expr) || error(path)
end
foreach(check,ARGS)
println("syntax ",length(ARGS))"""
PYTHON = """import json,unittest
from pathlib import Path
program=unittest.defaultTestLoader.discover("tests/python",pattern="test_*.py")
program.addTests(unittest.defaultTestLoader.loadTestsFromName("tests.bench.test_v22_meta_contract"))
def flatten(tests):
    for t in tests:
        if isinstance(t,unittest.TestSuite):
            yield from flatten(t)
        else:
            yield t
names=[case.id() for case in flatten(program)]
if not names or len(names)!=len(set(names)):
    raise ValueError("Missing or repeated test")
result=unittest.TextTestRunner(verbosity=2).run(program)
skipped=dict((case.id(),reason) for case,reason in result.skipped)
required=("test_v22_day.", "test_v22_prospective.", "test_v22_meta_sources.", "test_v22_meta_preconditions.",
          "test_v22_meta_history.", "test_v22_method_preview.", "test_v22_meta_projection.",
          "test_v22_method_delivery.", "test_v22_meta_choice.", "test_v22_prefix_costs.",
          "tests.bench.test_v22_meta_contract.",
          "test_v22_meta_contribution.", "test_v22_meta_kernel.", "test_v22_view_construction.", "test_v22_failure_algebra.",
          "test_v22_health.", "test_v22_foundation.", "test_v22_live_health.", "test_v22_prefix_review.",
          "test_v22_settled_effects.", "test_v22_evidence_effects.", "test_v22_case_review.", "test_v22_goal_effects.",
          "test_v22_review_consumers.", "test_v22_chain_review.", "test_v22_window_chain.",
          "test_v22_recurrence_blind.",
          "test_v22_collection_io.",
          "test_v22_proof_effects.ScopedProofs.", "test_v22_proof_effects.Sources.", "test_v22_proof_effects.Grounding.",
          "test_v22_feedback_effects.", "test_v22_reading_effects.", "test_v22_repair_review.", "test_v22_health_catalog.", "test_v22_process_health.", "test_v22_phase_consumption.",
          "test_v22_construct_effects.", "test_v22_generated_reads.", "test_v22_generated_methods.", "test_v22_finite_capabilities.",
          "test_v22_finite_lineage.", "test_v22_finite_feedback.", "test_v22_query_branches.",
          "test_v22_numeric_effects.", "test_v22_joint_settlement.", "test_v22_component_settlement.", "test_v22_window_blocks.", "test_v22_policy_snapshots.", "test_v22_blind_reads.", "test_v22_blind_evidence.", "test_v22_outcome_history.", "test_v22_paid_chain.", "test_v22_frame_sources.", "test_v22_generated_history.", "test_v22_archive_review.",
          "test_v19_count_demand_audit.", "test_v19_cognitive_pages.", "test_v22_fork_review.", "test_v22_fork_identity.", "test_v22_special_effects.",
          "test_v22_response_calibration.",
          "test_v22_transfer_effects.",
          "test_v22_construction_review.", "test_v22_transfer_scope.", "test_v22_transfer_plan.", "test_v22_partial_roles.",
          "test_v22_generated_experiments.", "test_v22_generated_follow.", "test_v22_choice_growth.", "test_v22_route_scope.",
          "test_v22_generated_control.", "test_v22_generated_routes.", "test_v22_generated_utility.",
          "test_v22_generated_outcome.", "test_v22_handoff_arms.", "test_v22_handoff_scope.",
          "test_v22_handoff_candidates.", "test_v22_handoff_dispute.", "test_v22_handoff_limits.",
          "test_v22_handoff_refinement.", "test_v22_phase_regions.", "test_v22_phase_contract.", "test_v22_ordered_payments.",
          "test_v22_whole_role.", "test_v22_command_regions.", "test_v22_fresh_regions.",
          "test_v22_region_feedback.", "test_v22_context_regions.", "test_v22_capacity.",
          "test_v22_revision_constraints.", "test_v22_projection_limits.", "test_v22_visible_maps.",
          "test_v22_guarded_preparations.", "test_v22_generated_successors.", "test_v22_generated_delay.",
          "test_v22_method_chains.", "test_v22_method_witnesses.", "test_v22_relational_learner.", "test_v22_revision_binding.", "test_v22_lifecycle.",
          "test_v22_paid_revisions.", "test_v22_ordered_revisions.", "test_v22_revision_contract.",
          "test_v22_binding_order.", "test_v22_phase_trials.", "test_v22_phase_questions.", "test_v22_phase_followup.",
          "test_v22_reversible_arms.", "test_v22_reversible_opportunities.", "test_v22_reversible_delay.",
          "test_v22_growth_effects.", "test_revision_terms.", "test_v22_issued_circuit.",
          "test_v22_joint_revision.", "test_v18_numeric_dispatch.",
          "test_v22_branch_search.", "test_v22_branch_transfer.",
          "test_v22_fibre_invention.", "test_v22_fibre_contract.", "test_v22_fibre_runtime.", "test_v22_fibre_controls.",
          "test_v22_fibre_sdk.", "test_v22_fibre_results.", "test_v22_fibre_reproof.",
          "test_v22_rebind_public.", "test_v22_rebind_results.", "test_v22_branch_complete.",
          "test_v22_rebind_archive.", "test_v22_rebind_trials.", "test_v22_branch_dependency.",
          "test_v22_dispatch_continuations.", "test_v22_dispatch_meeting.", "test_v22_dispatch_paths.",
          "test_v22_dispatch_schedule.", "test_v22_public_control_protocol.",
          "test_v22_generated_objects.", "test_v22_observation_blind.", "test_v22_observation_colours.",
          "test_v22_observation_order.", "test_v22_reader_semantics.", "test_v22_receipt_contracts.",
          "test_v22_step_recheck.", "test_v22_waiting_prices.",
          "test_v22_fibre_policy.", "test_v22_ranking_attempts.", "test_v22_generated_value.", "test_v22_value_continuity.",
          "test_v21_preparation_omission.", "test_v21_restart_contracts.", "test_v22_revision_input.",
          "test_v22_step_contract.", "test_v22_unified_search.", "test_v22_search_experiments.", "test_v22_effect_completion.",
          "test_v22_read_requirements.", "test_v22_factor_uses.", "test_v22_binding_semantics.", "test_v22_motion_revisions.",
          "test_v22_member_quotients.", "test_v22_motion_equations.", "test_v22_motion_composition.", "test_v22_motion_relations.",
          "test_v22_revision_trials.RevisionTrials.", "test_v22_paid_consumers.Consumers.",
          "test_v22_recursive_wholes.", "test_v22_whole_trials.WholeTrials.", "test_v22_residual_processes.",
          "test_v22_finite_discovery.", "test_v22_finite_maps.",
          "test_v22_finite_methods.", "test_v22_reconstructed_images.", "test_v22_fibre_withdrawal.",
          "test_v22_terminal_archive.", "test_v22_inverse_reads.", "test_v22_inverse_public.", "test_v22_guard_choices.",
          "test_v22_entry_dependencies.", "test_v22_inverse_roots.", "test_v22_inverse_sites.",
          "test_v22_site_trials.", "test_v22_site_controls.", "test_v22_member_responses.",
          "test_v22_finite_transports.", "test_v22_transport_reversal.",
          "test_v22_pure_programs.",
          "test_v22_search_arms.", "test_v22_search_methods.",
          "test_v22_autonomous_growth.", "test_v22_growth_evidence.", "test_v22_experiment_shadow.", "test_v22_experiment_admission.",
          "test_v22_experiment_factor.",
          "test_v22_growth_report.", "test_v22_posterior_domains.",
          "test_v22_method_holdout.", "test_v22_observed_long.",
          "test_v22_public_trajectory.", "test_v22_public_comparisons.", "test_v22_handoff_continuity.",
          "test_v22_failed_cases.", "test_v22_waiting_check.", "test_v22_waiting_trials.",
          "test_v22_conditional_prices.", "test_v22_circuit_grouping.",
          "test_v22_conditional_live.", "test_v22_conditional_opening.", "test_v22_conditional_plan.",
          "test_v22_conditional_proof.", "test_v22_conditional_report.", "test_v22_conditional_trials.",
          "test_v22_public_control_forks.", "test_v22_public_control_measure.", "test_v22_public_control_prior.",
          "test_v22_public_control_sources.", "test_v22_public_control_study.",
          "test_v22_public_control_outcomes.", "test_v22_public_control_value.", "test_v22_object_recurrence.",
          "test_v22_domain_reads.", "test_v22_domain_trials.", "test_v22_domain_evidence.",
          "test_v22_dispatch_readers.", "test_v22_purpose_followers.", "test_v22_purpose_influence.",
          "test_v22_purpose_readers.",
          "test_v22_public_archive.PublicArchive.test_real_bytes_random_order_and_exact_restoration",
          "test_v22_public_archive.PublicArchive.test_index_is_pinned_and_member_integrity_is_independent",
          "test_v22_public_archive.PublicArchive.test_original_codec_has_no_native_library_dependency",
          "test_v22_public_archive.PublicArchive.test_fail_closed_on_races_foreign_blobs_symlinks_and_non_regular_files",
          "test_v22_public_archive.PublicArchive.test_running_prefix_has_no_future_mutable_root_or_claim_to_full_recovery",
          "test_v22_public_archive.PublicArchive.test_published_but_uncommitted_journal_and_pending_payment_are_invalid",
          "test_v22_branch_audit.", "test_v22_branch_resume.",
          "test_v22_branch_cost.", "test_v22_branch_extension.", "test_v22_branch_outcomes.",
          "test_v22_guard_absence.", "test_v22_guard_feedback.", "test_v22_guard_next.", "test_v22_guard_signal.",
          "test_v22_purpose_arms.", "test_v22_purpose_queue.", "test_v22_purpose_results.", "test_v22_purpose_review.",
          "test_v22_guard_blind.", "test_v22_guard_objects.", "test_v22_guard_orders.", "test_v22_guard_review.",
          "test_v22_phase_opening.", "test_v22_phase_recovery.", "test_v22_ordered_blind.",
          "test_v22_cold_accounting.", "test_v22_cold_method.", "test_v22_cold_sdk.",
          "test_v22_dispatch_audit.", "test_v22_dispatch_follow.", "test_v22_dispatch_probes.",
          "test_v22_dispatch_rebuild.", "test_v22_dispatch_review.", "test_v22_dispatch_rounds.",
          "test_v22_dispatch_sources.", "test_v22_dispatch_witnesses.", "test_v22_phase_menu_withdrawal.",
          "test_v22_source_reproof.", "test_v22_transfer_source_rule.",
          "test_v22_phase_menu.", "test_v22_phase_menu_review.", "test_v22_phase_holdout.",
          "test_v22_phase_availability.", "test_v22_availability_contract.", "test_v22_observation_trials.",
          "test_v22_phase_native.", "test_v22_phase_projection.", "test_v22_projection_contract.",
          "test_v22_projection_receipts.", "test_v22_ordered_query.", "test_v22_unpaid_questions.", "test_v22_unpaid_extension.",
          "test_v22_self_effects.",
          "test_v21_order_replay.", "test_v21_origin_derivations.", "test_v22_origin_routes.", "test_v22_fibre_synthesis.",
          "test_v22_relation_review.", "test_v19_action_category.", "test_v22_read_applications.",
          "test_v22_role_health.", "test_v22_guard_recovery.", "test_v22_guard_images.",
          "test_v22_scoped_programs.", "test_v21_review_delivery.","test_v21_review_cadence.","test_v22_reflection.","test_v21_operator_monitor.","test_v21_projection.","test_v21_control_sufficiency.","test_v21_quotient_live.",
          "test_v21_quotient_control.","test_v22_kernel.","test_v22_protocol.", "test_v22_extension.", "test_v22_role_prefix.","test_v22_operational.",
          "test_v22_capability_sources.", "test_v22_regression_commands.",
          "test_v22_current_probes.", "test_v22_capabilities.", "test_v22_reader_runtime.", "test_v22_object_history.", "test_v22_object_closure.", "test_v22_handoffs.", "test_v22_role_fit.",
          "test_v22_transfer.", "test_v22_notebook.", "test_v22_transfer_runtime.","test_v22_transfer_seal.","test_v22_transfer_kernel.","test_v22_transfer_sequences.", "test_v22_transfer_methods.", "test_v22_method_review.",
          "test_v22_repair_interventions.", "test_v22_frame_transfer.",
          "test_v22_acceptance.","test_v22_receipts.","test_v22_circuit_audit.","test_v22_policy_question.","test_v22_motion_votes.","test_v22_producer_nodes.","test_v22_native_traffic.","test_v22_authority.","test_v22_constructions.","test_v22_scope.")
groups={g:[s for s in names if s.startswith(g)] for g in required}
Path(sys.argv[1]).write_text(json.dumps(dict(tests=names,skipped=skipped,required=groups),indent=2))
sys.exit(not result.wasSuccessful() or any(not rows or set(rows)&skipped.keys() for rows in groups.values()))
"""


class Checks:
    def __init__(self, context):
        self.ctx = context
        self.root = context.output
        self.native = context.runtime
        self.base = context.tests
        self.gap = context.settings
        self.julia = Path(self.native["julia"]["executable"])
        self.jobs = context.jobs
        self.tree_gate = Lock()
        self.results = {}

    def run(self, name, argv, *, env=None, stdout=None):
        log = self.root/(name+".log")
        command = [str(x) for x in argv]
        path = self.root/(name+".command.json")
        if path.exists():
            raise FileExistsError(path)
        item = dict(command=command, start_ns=time_ns(), log=log.name)
        if name == "test_v21_read_generation":
            item["paired"] = {str(src.relative_to(self.root)): file_digest(src) for src in map(Path, command[-2:])}
        if name.endswith("-receipts"):
            inputs = [Path(env[key]) for key in ("TDDE_PROCESS_CASE", "TDDE_COVERAGE_CASE",
                                                "TDDE_OBSERVATION_CASE", "TDDE_TRANSLATED_ROLE",
                                                "TDDE_CONTEXT_CASE", "TDDE_PARTITION_READERS", "TDDE_LIFT_CASE",
                                                "TDDE_REWRITE_EFFECTS", "V22_INCREMENTAL_FIXTURE", "TDDE_SELF_FORECAST",
                                                "TDDE_SPECIAL_CASE", "TD_TEST_LITERAL_DESIGN",
                                                "TD_TEST_LITERAL_FAILURE", "TDDE_GOAL_PROBABILITY", "TDDE_WHOLE_CASES",
                                                "TDDE_REVISION_CASES", "TDDE_PLACEMENT_CASES",
                                                "TDDE_DIRECTED_CASES") if key in env]
            item["paired"] = {str(source.relative_to(self.root)): file_digest(source) for source in inputs}
        save(path, item)
        with log.open("xb") as stream:
            out = stdout.open("xb") if stdout else stream
            try:
                with subprocess.Popen(command, cwd=ROOT, env=env, stdout=out, stderr=stream) as proc:
                    with watch_resources(self.root, proc.pid, name, tree_gate=self.tree_gate):
                        code = proc.wait()
            finally:
                if stdout:
                    out.close()
        item.update(end_ns=time_ns(), code=code, log_sha256=file_digest(log))
        if stdout:
            item.update(result=str(stdout.relative_to(self.root)), sha256=file_digest(stdout))
        if name.startswith("julia-"):
            lines = log.read_text(errors="replace").splitlines()
            rows = [int(m[1]) for line in lines if (m := re.search(r"\|\s*(\d+)\s+\d+\s+[\dm.]+s\s*$", line))]
            item.update(passed=sum(rows), sections=len(rows))
        save(path, item)
        self.results[name] = item
        print(name, code, round((item["end_ns"]-item["start_ns"])/1e9, 2), flush=True)
        if code:
            raise RuntimeError(f"{name} failed in {log}")

    def parallel(self, tasks):
        with ThreadPoolExecutor(max_workers=self.jobs) as pool:
            results = [pool.submit(f, *args) for f, *args in tasks]
        errors = [r.exception() for r in results if r.exception()]
        if errors:
            raise ExceptionGroup("Failed independent checks", errors)

    def jl(self, name, *args):
        source = self.base["julia"]/(name+".jl")
        # Independent workers share a depot. Never queue all test processes
        # behind a writer recompiling the project for another worktree.
        argv = julia_command(ROOT, self.native, "-O0", "--compiled-modules=existing", str(source), *map(str, args))
        env = julia_environment(self.native)
        if name == "v21_process_conditions":
            env["TDDE_PROCESS_CASE"] = str(self.root/"process.json")
        elif name == "v21_unclaimed":
            env["TDDE_OBSERVATION_CASE"] = str(self.root/"observation-service.json")
        elif name == "v22_search_experiments":
            env["TDDE_PLACEMENT_CASES"] = str(self.root/"placement-orders.json")
        elif name == "v22_reverse_journal":
            env["TDDE_DIRECTED_CASES"] = str(self.root/"directed-orders.json")
        elif name == "v22_revision_trials":
            env["TDDE_REVISION_CASES"] = str(self.root/"revision-orders.json")
        elif name == "v22_whole_trials":
            env["TDDE_WHOLE_CASES"] = str(self.root/"whole-orders.json")
        elif name == "v21_role_rebinding":
            env["TDDE_TRANSLATED_ROLE"] = str(self.root/"translated-role.json")
        elif name == "v21_repeated_coverage":
            env["TDDE_COVERAGE_CASE"] = str(self.root/"coverage.json")
        elif name == "v21_lift_conflicts":
            env["TDDE_LIFT_CASE"] = str(self.root/"joint-lift.json")
        elif name == "v21_order_context":
            env["TDDE_CONTEXT_CASE"] = str(self.root/"context.json")
        elif name == "v18_partition_rewrite":
            env["TDDE_PARTITION_READERS"] = str(self.root/"partition-readers.json")
        elif name == "v14_active_control":
            env.update(TD_TEST_FACTOR_KERNEL=str(ROOT/"target/release/factor-kernel"), TD_TEST_PYTHON=sys.executable,
                       TD_TEST_LITERAL_DESIGN=str(self.root/"design.json"), TD_TEST_LITERAL_FAILURE=str(self.root/"failure.json"))
        elif name == "v21_goal_probability":
            env["TDDE_GOAL_PROBABILITY"] = str(self.root/"goal.json")
        self.run("julia-"+name, argv, env=env)

    def bench(self, name, *args):
        self.run(name, [*PY, self.base["bench"]/(name+".py"), *args],
                 stdout=self.root/(name+".json"))

    def protocol(self):
        folder = self.root/"transport"
        (folder/"grade").mkdir(parents=True)
        agent = (ROOT/"config/bench_agent.toml").read_text()
        (folder/"agent.toml").write_text(agent.replace('memory_enforcement = "cooperative"',
                                                      'memory_enforcement = "native_process"'))
        task = folder/"task.toml"
        task.write_text('schema_version = 1\nkind = "real_public"\noutput_name = "protocol"\nagent_config = "agent.toml"\n')
        code = IMPORTS+'import runpy;runpy.run_module("tests.protocol.test_faults",run_name="__main__")'
        self.run("transport", [*PY, "-c", code, task, folder])
        checked = [json.loads(s) for s in (folder/"grade/assertions.jsonl").read_text().splitlines()]
        if ([r["id"] for r in checked] != [f"P{i:02}" for i in range(1, 9)]
                or any(r["status"] != "PASS" or not r["evidence"] for r in checked)):
            raise ValueError("Unverified crash or transport behavior")

    def regression(self):
        from scripts.v22_capabilities import regression_commands
        from tests.bench.v22_inverse_support import finite_basis
        from tests.bench.v22_inverse_sites import native_basis
        _, commands = regression_commands(Path(__file__).read_bytes())
        out = self.root
        paths = sorted(str(p.relative_to(ROOT)) for directory in ("julia/TddESCat/src", "tests/bench",
                                                                  "tests/julia", "scripts")
                       for p in (ROOT/directory).rglob("*.jl"))
        runtime = self.ctx.backend
        gap = [runtime["executable"], "-l", ";".join(runtime["package_roots"]), "-b", "-q", "-r", "-A",
               "--quitonbreak", "--alwaystrace", self.base["gap"]]
        self.parallel([
            (self.run, "syntax", [self.julia, "--startup-file=no", "-O0", "-e", SYNTAX, *paths]),
            (self.run, "gap", gap),
            (self.run, "inverse-factors", [*gap[:-1], self.base["bench"]/"v22_inverse_factors.g"]),
            (self.run, "site-factors", [*gap[:-1], self.base["bench"]/"v22_site_factors.g"]),
            (self.run, "compute", [self.native["compute_python"]["executable"], "-I", "-B", "-c",
                'import sys,unittest;sys.path.insert(0,"python/compute/src");unittest.main(module=None)',
                "discover", "-s", "python/compute/tests", "-p", "test_*.py", "-v"]),
            (self.run, "unittest", [*PY, "-c", IMPORTS+PYTHON, out/"tests.json"]),
            (self.bench, "v22_partition_audit", self.gap),
            (self.bench, "v22_finite_terms", self.gap),
            (self.bench, "v22_response_audit", self.gap, "--fixture", out/"observations.txt"),
            (self.bench, "v22_role_audit", self.gap),
            (self.bench, "v22_task_cut", out/"cut"),
            (self.bench, "v22_reader_audit", self.gap),
            (self.bench, "v22_derived", self.gap),
            (self.bench, "v22_scope_audit", self.gap),
            (self.bench, "v22_authority_trial", out/"authority"),
            (self.jl, "v22_kernel"),
            (self.jl, "v22_finite_capabilities"),
            (self.jl, "v22_finite_payments"),
            (self.jl, "v22_finite_lineage"),
            (self.jl, "v22_finite_feedback"),
            (self.jl, "v22_portfolio", out/"portfolio.json"),
            (self.jl, "v22_generated_reads"),
            (self.jl, "v22_finite_presentations"),
        ])
        if json.loads((out/"portfolio.json").read_bytes()) != json.loads(
                Path("tests/fixtures/v22_portfolio.json").read_bytes()):
            raise ValueError("Current Julia capability receipts differ from the independently checked packet")
        compute = (out/"compute.log").read_text()
        if "test_design_batch." not in compute or "skipped" in compute or not compute.rstrip().endswith("OK"):
            raise ValueError("Incomplete circuit worker tests")
        finite_basis(out/"inverse-factors.log")
        native_basis(out/"site-factors.log")
        direct = (out/"gap.log").read_text().splitlines()
        if not {"finite actions checked 4369", "finite startup requirements checked 16",
                "finite term image and closure checked 5 shapes 32 predicates 3 roots",
                "rooted sections checked 27 mixed 6 withdrawals 81",
                "generated gain definitions checked 21388"}.issubset(direct):
            raise ValueError("Missing direct finite-action or generator checks")
        suites = [
            ("v17_action_object_evidence",), ("v22_window_focus",), ("v14_program_control",), ("v21_permutation_plans",),
            ("v22_role_pushout",), ("v22_rigid_ports",), ("v21_response_composites",), ("v21_rigid_supports",),
            ("v22_spatial_readings",), ("v19_numeric_relevance",), ("v19_numeric_partitions",), ("v21_phase_occupation",), ("v21_spatial_crossing",),
            ("v22_order_retrieval",), ("v21_order_invalidation",), ("v21_order_domains",),
            ("v22_whole_role",), ("v22_command_regions",), ("v22_context_regions",), ("v22_region_feedback",),
            ("v22_generated_objects",), ("v22_generated_route_audit",), ("v22_step_followup",),
            ("v22_dependency_impact",), ("v22_control_risk_admission",),
            ("v22_fibre_policy",), ("v22_generated_value",), ("v22_ranking_attempts",), ("v22_decision_json",),
            ("v22_step_review",), ("v22_unified_search",), ("v22_joint_factors",), ("v22_relation_editors",),
            ("v22_motion_revisions",), ("v22_motion_prefix",), ("v22_member_quotients",), ("v22_motion_equations",),
            ("v22_motion_composition",), ("v22_motion_relations",), ("v22_revision_trials",),
            ("v22_binding_semantics",), ("v22_binding_contracts",),
            ("v22_factor_implementations",), ("v22_factor_uses",),
            ("v22_binding_wake", out/"binding-wake.jsonl"),
            ("v22_finite_discovery", out/"finite-discovery.jsonl"),
            ("v22_finite_maps", out/"finite-maps.jsonl"),
            ("v22_finite_methods", out/"finite-methods.jsonl"),
            ("v22_reconstructed_images",), ("v22_inverse_reads",), ("v22_inverse_roots",),
            ("v22_inverse_sites",), ("v22_site_trials",), ("v22_member_responses",),
            ("v22_finite_transports",), ("v22_transport_reversal",), ("v22_guard_choices",),
            ("v22_pure_programs", out/"pure-programs.jsonl"),
            ("v22_search_experiments",), ("v22_read_requirements",),
            ("v22_structure_factors",), ("v22_operation_domains",), ("v22_experiment_definitions",),
            ("v22_directional_conditions",), ("v22_directional_prefixes",), ("v22_score_calibration",),
            ("v22_structural_obligations",), ("v22_reverse_experiments",), ("v22_reverse_journal",),
            ("v22_recursive_wholes",), ("v22_whole_substitutions",), ("v22_whole_trials",), ("v22_residual_processes",),
            ("v22_phase_availability",),
            ("v22_phase_regions",), ("v22_phase_stream",), ("v22_projection_receipts",),
            ("v19_count_demand",), ("v19_count_sources",),
            ("v19_declaration_projection",), ("v21_program_interface_cache",),
            ("v21_lift_conflicts",), ("v21_order_context",), ("v21_order_programs",), ("v21_origin_derivations",),
            ("stitch_rounds", out/"stitch-restart"), ("v22_plan_replay",), ("finite_policy",),
            ("v21_planning_mechanisms",), ("v21_planning_partitions",),
            ("v21_response_clocks",), ("v21_stroke_clocks",), ("v21_role_interfaces",),
            ("v22_rewrite_effects", out/"rewrite.json"), ("v22_incremental_effects", out/"incremental.json"),
            ("v18_partition_rewrite",), ("v21_role_vectors", out/"guard_recovery.json"), ("v21_role_functions",),
            ("v22_position_recovery", out/"position_recovery.json", out/"position_reuse.json"),
            ("v14_active_control",), ("v21_goal_probability",), ("v22_literal_batch",), ("v22_special_effects", out/"special.json"),
            ("v22_response_calibration",),
            ("v22_lineage",), ("v22_history_paths",), ("v22_history_feedback",), ("v19_history",), ("v19_conditional_history",),
            ("v22_role_review",), ("v22_role_service",),
            ("v22_transfer_scope",), ("v22_partial_roles",), ("v22_generated_control",), ("v22_generated_routes", out/"generated_routes.json"), ("v22_generated_methods",), ("v22_branch_search",), ("v22_branch_complete",), ("v22_domain_reads",), ("v22_rebind_trials",),
            ("v22_fibre_invention",), ("v22_fibre_authority",), ("v22_fibre_protocol",), ("v22_method_obligations",),
            ("v22_information_orders",), ("v22_information_routes", out/"information.json"),
            ("v21_native_projection",), ("v21_service_projection",), ("v21_recursive_quotient", self.gap),
            ("v22_gain_selection", self.gap), ("v22_frame_repair", self.gap),
            ("v22_phase_branches", out/"phase_branches.json"), ("v22_phase_menu_withdrawal",),
            ("v22_revision_conditions",), ("v22_reader_runtime", out/"reader_runtime.json"),
            ("v21_control_service",), ("v21_slot_routes",), ("v21_native_control",), ("v22_grounded",),
            ("v22_confirmation",), ("v22_payments",), ("v22_observable_goals",), ("v22_policy",), ("v22_relation_numeric_inputs",), ("v177_training_components",),
            ("v22_guard_offsets",), ("v22_grounding",), ("v22_concepts",),
            ("v22_joint_search",), ("v22_join_support",), ("v22_integer_expressions",),
            ("v22_self_forecast", out/"self-forecast.json"),
            ("v21_unclaimed",), ("v21_role_rebinding",),
            ("v22_support_image_inputs",), ("v22_unclaimed",), ("v22_anti_unify",), ("v21_process_terms",), ("v22_window_routing",), ("v14_window_diagnosis",), ("v22_producer_nodes",), ("v22_open_diagrams",), ("v21_open_programs",),
            ("v21_native_goal_fibers",), ("v21_capability_selection",), ("v13_exact",),
            ("v21_process_conditions",), ("v21_repeated_coverage",), ("v21_scoped_claims", out/"scoped_evidence.json"), ("v21_membership_learning",),
            ("v22_quotient_paths", self.gap, out/"quotient_paths.json"),
            ("v21_read_generation", out/"read_legacy.json", out/"read_screening.json"),
            ("v21_recovery_protocol",), ("v21_member_checkpoint",), ("v22_response_sources",), ("v22_scoped_programs", out/"programs.json"),
            ("v21_source_routes", out/"sources.json", out/"phases.json"),
            ("v21_dispatch_inventory", out/"inventory.json"),
            ("v22_response_incidence", self.gap, out/"observations.txt"),
            ("v22_role_contrasts", self.gap),
            ("v22_joint_preimage", self.gap), ("v22_projection_review", self.gap), ("v22_operational_round", out/"round.json"),
            ("v22_response_admission", out/"admission.json"),
            ("v19_execution_trace",), ("v19_finite_route",), ("v22_comparison",),
            ("v18_preservation",), ("v21_placement_effects",), ("v21_operator_monitor",), ("v22_ties",),
            ("v22_service_agenda",), ("v22_front",), ("v22_round_service",), ("v22_live_round", out/"live-round.json"),
            ("v19_cognitive_pages",), ("v19_trial_programs",),
            ("v19_numeric_reads",), ("v19_selective_readers",),
            ("v22_archive_frames",), ("v22_finite_resume",), ("v22_query_branches",), ("v22_checkpoint_chunks",), ("v22_checkpoint_edges",), ("v22_recovery_tuples",), ("v22_initial_prediction",), ("intervention_learning",), ("relation_use",),
            ("competitive_role_binding",), ("role_boundary_contrasts",),
            ("v22_transfer",), ("v22_transfer_runtime", out/"transfer.json"),
            ("v22_revision_input",),
            ("v22_commitment", out/"commitment.json", out/"unsent"),
        ]
        self.parallel([(self.jl, *args) for args in suites] + [(self.protocol,)])
        self.run("observation-receipts", [*PY, "-m", "unittest", "-v", "tests.python.test_v21_unclaimed",
                                          "tests.python.test_v21_role_rebinding"],
                 env=dict(os.environ, PYTHONPATH="python/src:scripts:.",
                          TDDE_OBSERVATION_CASE=str(out/"observation-service.json"),
                          TDDE_TRANSLATED_ROLE=str(out/"translated-role.json")))
        observation = (out/"observation-receipts.log").read_text()
        if "skipped" in observation or not observation.rstrip().endswith("OK"):
            raise ValueError("Missing native observation or role receipts")
        self.run("process-receipts", [*PY, "-m", "unittest", "-v", "tests.python.test_v21_process_audit",
                                      "tests.python.test_v21_repeated_coverage"],
                 env=dict(os.environ, PYTHONPATH="python/src:scripts:.", TDDE_PROCESS_CASE=str(out/"process.json"),
                          TDDE_COVERAGE_CASE=str(out/"coverage.json")))
        process = (out/"process-receipts.log").read_text()
        if "skipped" in process or not process.rstrip().endswith("OK"):
            raise ValueError("Missing native process receipts")
        self.run("relation-receipts", [*PY, "-m", "unittest", "-v", "tests.python.test_v21_order_context",
                                       "tests.python.test_v21_open_programs.HandoffMonitor",
                                       "tests.python.test_v21_open_programs.EffectDiagrams.test_protected_answers_and_deletions"],
                 env=dict(os.environ, PYTHONPATH="python/src:scripts:.", TDDE_CONTEXT_CASE=str(out/"context.json"),
                          TDDE_PARTITION_READERS=str(out/"partition-readers.json")))
        relation = (out/"relation-receipts.log").read_text()
        if "skipped" in relation or not relation.rstrip().endswith("OK"):
            raise ValueError("Missing native relation receipts")
        from scripts.v22_capabilities import paired_receipts
        self.run("placement-receipts", [*PY, "-m", "unittest", "-v", "tests.python.test_v22_native_placements.NativePlacements"],
                 env=dict(os.environ, PYTHONPATH="python/src:scripts:.", TDDE_PLACEMENT_CASES=str(out/"placement-orders.json")))
        paired_receipts(out, "placement-receipts", self.results["placement-receipts"], (out/"placement-receipts.log").read_bytes())
        self.run("directed-receipts", [*PY, "-m", "unittest", "-v", "tests.python.test_v22_directed_receipts.Directed"],
                 env=dict(os.environ, PYTHONPATH="python/src:scripts:.", TDDE_DIRECTED_CASES=str(out/"directed-orders.json")))
        paired_receipts(out, "directed-receipts", self.results["directed-receipts"], (out/"directed-receipts.log").read_bytes())
        self.run("revision-receipts", [*PY, "-m", "unittest", "-v", "tests.python.test_v22_revision_trials.NativeRevisions"],
                 env=dict(os.environ, PYTHONPATH="python/src:scripts:.", TDDE_REVISION_CASES=str(out/"revision-orders.json")))
        paired_receipts(out, "revision-receipts", self.results["revision-receipts"], (out/"revision-receipts.log").read_bytes())
        self.run("whole-receipts", [*PY, "-m", "unittest", "-v", "tests.python.test_v22_whole_trials.NativeWholes"],
                 env=dict(os.environ, PYTHONPATH="python/src:scripts:.", TDDE_WHOLE_CASES=str(out/"whole-orders.json")))
        paired_receipts(out, "whole-receipts", self.results["whole-receipts"], (out/"whole-receipts.log").read_bytes())
        self.run("lift-receipts", [*PY, "-m", "unittest", "-v", "tests.python.test_v21_lift_conflicts"],
                 env=dict(os.environ, PYTHONPATH="python/src:scripts:.", TDDE_LIFT_CASE=str(out/"joint-lift.json")))
        paired_receipts(out, "lift-receipts", self.results["lift-receipts"], (out/"lift-receipts.log").read_bytes())
        self.run("forecast-receipts", [*PY, "-m", "unittest", "-v",
                                       "tests.python.test_v22_native_effects.ForecastReceipts"],
                 env=dict(os.environ, PYTHONPATH="python/src:scripts:.", TDDE_SELF_FORECAST=str(out/"self-forecast.json")))
        forecasts = (out/"forecast-receipts.log").read_text()
        if "skipped" in forecasts or not forecasts.rstrip().endswith("OK"):
            raise ValueError("Missing native forecast receipts")
        self.run("reuse-receipts", [*PY, "-m", "unittest", "-v", "tests.python.test_v22_rewrite_effects",
                                   "tests.python.test_v22_incremental_effects"],
                 env=dict(os.environ, PYTHONPATH="python/src:scripts:.", TDDE_REWRITE_EFFECTS=str(out/"rewrite.json"),
                          V22_INCREMENTAL_FIXTURE=str(out/"incremental.json"),
                          TDDE_PARTITION_READERS=str(out/"partition-readers.json")))
        reuse = (out/"reuse-receipts.log").read_text()
        if "skipped" in reuse or not reuse.rstrip().endswith("OK"):
            raise ValueError("Missing native partition or incremental receipts")
        self.run("special-receipts", [*PY, "-m", "unittest", "-v", "tests.python.test_v22_native_effects.SpecialReceipts"],
                 env=dict(os.environ, PYTHONPATH="python/src:scripts:.", TDDE_SPECIAL_CASE=str(out/"special.json"),
                          TD_TEST_LITERAL_DESIGN=str(out/"design.json"), TD_TEST_LITERAL_FAILURE=str(out/"failure.json"),
                          TDDE_GOAL_PROBABILITY=str(out/"goal.json")))
        special = (out/"special-receipts.log").read_text()
        if "skipped" in special or not special.rstrip().endswith("OK"):
            raise ValueError("Missing native special receipts")
        self.bench("v22_commitment_audit", out/"commitment.json", "--withdrawal", out/"unsent",
                   "--mixed", out/"commitment.json.mixed")
        self.bench("v22_round_audit", out)
        self.bench("v22_generated_routes", out/"generated_routes.json")
        self.bench("v22_binding_wake", "--issued", out/"binding-wake.jsonl")
        self.bench("v22_finite_discovery", "--issued", out/"finite-discovery.jsonl")
        self.bench("v22_finite_maps", "--issued", out/"finite-maps.jsonl")
        self.bench("v22_method_receipts", "--issued", out/"finite-methods.jsonl")
        self.bench("v22_pure_programs", "--issued", out/"pure-programs.jsonl")
        self.bench("v22_phase_branches", out/"phase_branches.json")
        self.bench("test_v21_read_generation", out/"read_legacy.json", out/"read_screening.json")
        self.bench("v22_quotient_paths", "--issued", out/"quotient_paths.json")
        for sample, source in (("scoped_programs", "programs.json"), ("admission", "admission.json"), ("admission_phases", "admission.json.phases"),
                               ("admission_translated", "admission.json.translated"),
                               ("transfer", "transfer.json"), ("reader_runtime", "reader_runtime.json"),
                               ("reader_contact", "reader_runtime.json.contact"),
                               ("guard_recovery", "guard_recovery.json"), ("position_recovery", "position_recovery.json"),
                               ("position_reuse", "position_reuse.json"), ("scoped_evidence", "scoped_evidence.json")):
            if json.loads((out/source).read_bytes()) != json.loads(
                    (ROOT/"tests/fixtures"/("v22_"+sample+".json")).read_bytes()):
                raise ValueError("Stale "+sample+" fixture")
        expected = {"v21_native_projection": 84, "v21_service_projection": 33, "v21_recursive_quotient": 60}
        for suite, minimum in expected.items():
            if self.results["julia-"+suite]["passed"] < minimum:
                raise ValueError("Missing original tests in "+suite)
        if self.results.keys() != commands:
            raise ValueError(f"Changed regression command set {sorted(self.results.keys() ^ commands)}")
        inventory = json.loads((out/"tests.json").read_bytes())
        return dict(task_cut=file_digest(out/"cut"/"seal.json"),
                    compute=int(re.search(r"Ran (\d+) tests", compute)[1]), julia={k: v["passed"] for k, v in self.results.items() if k.startswith("julia-")},
                    python=dict(discovered=len(inventory["tests"]), skipped=len(inventory["skipped"]),
                                required=inventory["required"]), gap=4369, generated_definitions=21388)

    def fixed(self, mode):
        folder = self.root/mode
        folder.mkdir()
        self.run("historical-"+mode, [*PY, self.base["bench"]/"v22_role_prefix.py", self.julia, self.gap,
                                       folder/"ledger.jsonl.gz", "--mode", mode], stdout=folder/"summary.json")

    def composition(self):
        spec = self.ctx.backend
        profile = self.root/"spectator.toml"
        profile.write_text("[runtime]\njulia = "+json.dumps(str(self.julia))+"\ngap = "+json.dumps(spec["executable"])
                           +"\ngap_roots = "+json.dumps(spec["package_roots"])+"\nversions = "+json.dumps(
                               [spec["versions"][k] for k in ("gap", "cap", "finsets_for_cap")])
                           +"\n[live]\nsteps = 50\ngames = "+json.dumps(self.ctx.games)+"\n")
        self.run("composition", [*PY, "-m", "tests.bench.v21_quotient_composition",
                                  profile, self.base["archive"], self.root/"composition"])

    def replay(self):
        self.parallel([(self.fixed, "restricted"), (self.fixed, "dense"), (self.fixed, "fresh"), (self.composition,),
                       (self.bench, "v22_domain_prefix", self.root/"domain.jsonl.gz")])
        self.bench("v22_role_equivalence", self.root/"dense", self.root/"restricted")
        self.run("member-projection", [*PY, self.base["bench"]/"v22_role_equivalence.py",
                                        self.root/"fresh", self.root/"restricted"], stdout=self.root/"member-projection.json")
        return dict(projection=json.loads((self.root/"member-projection.json").read_bytes()),
                    archive=file_digest(self.base["archive"]/"summary.json"),
                    common=json.loads((self.root/"composition/summary.json").read_bytes())["counts"],
                    prefix=json.loads((self.root/"v22_domain_prefix.json").read_bytes())["totals"],
                    services=json.loads((self.root/"v22_role_equivalence.json").read_bytes()))
