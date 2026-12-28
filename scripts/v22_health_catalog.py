"""Bind every diagnostic to the existing capability obligations. Execution is not evidence of gain."""
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path

from scripts.v21_action_category import ACTION_OPERATIONS
from scripts.v22_capabilities import AUTHORITY_TASKS, TRAFFIC_TASKS, WORKPLAN
from scripts.v22_effect_metrics import SOURCES
from scripts.v22_foundation import READINGS as FOUNDATION
from scripts.v22_health import identity, rate, rates, require

CONFIG = Path(__file__).resolve().parents[1]/"config"

# Each denominator is a single declared population. Absence yields no verdict.
READINGS = {
    **FOUNDATION,
    "first_action_multi": ("first_action_multi_exact", "first_action_multi"),
    "new_parameter_multi": ("new_parameter_multi_exact", "new_parameter_multi"),
    "known_command_new_input_multi": ("known_command_new_input_multi_exact", "known_command_new_input_multi"),
    "same_query_multi": ("same_query_multi_exact", "same_query_multi"),
    "prefix_intact": ("prefix_intact", "prefix_compared"),
    "prefix_members": ("prefix_members", "prefix_compared"),
    "prefix_valid": ("prefix_valid", "prefix_compared"),
    "prefix_exact": ("prefix_exact", "prefix_known"),
    "prefix_coverage": ("prefix_known", "prefix_compared"),
    "goal_due": ("goal_reached", "planned_end"),
    "plan_adoption": ("plan_adopted", "plan_offered"),
    "joint_support": ("joint_supported", "joint_questions"),
    "click_multi": ("click_multi_exact", "click_multi"),
    "click_targets": ("click_control_hits", "click_control_compared"),
    "retry_group": ("retest_hits", "retest_compared"),
    "program_reuse": ("use_again_hits", "use_again"),
    "program_retry": ("use_retry_hits", "use_retry"),
    "member_preservation": ("retained_without_members", "exact_without_members"),
    "local_preservation": ("retained_local", "exact_local"),
    "menu_reporting": ("menu_reported", "issued"),
    "parameter_offering": ("parameter_offered", "parameter_legal"),
    "parameter_admission": ("parameter_ready", "parameter_offered"),
    "changed_objects": ("object_changed_hits", "object_changed"),
    "coverage_dispatch": ("coverage_dispatched", "coverage_offered"),
    "process_support": ("process_supported", "process_questions"),
    "process_retest": ("process_confirmed", "process_retested"),
    "process_reuse": ("process_hits", "process_used"),
    "repeat_trace_agreement": ("same_trace", "repeated_input"),
    "repeat_repaired": ("repeat_fixed", "repeat_miss_opportunity"),
    "receipt_comparability": ("continuous", "issued"),
    "vector_dispatch": ("role_vector_issued", "role_vector_consumed"),
    "vector_members": ("role_vector_intact_slots", "role_vector_checked_slots"),
    "vector_binding": ("role_vector_complete", "role_vector_comparable"),
    "vector_reuse": ("role_vector_reused", "role_vector_consumed"),
    "position_read": ("role_position_consumed", "role_position_opportunity"),
    "position_offer": ("role_position_proposed", "role_position_consumed"),
    "position_chosen": ("role_position_chosen", "role_position_proposed"),
    "position_dispatch": ("role_position_issued", "role_position_chosen"),
    "position_feedback": ("role_position_answered", "role_position_issued"),
    "position_reuse": ("role_position_reused", "role_position_consumed"),
}


# These require the settled witness, the independently replayed computation or a closed job.
# Keep them separate from what was observable when the action arrived.
REVIEWED = {
    "order_separation": ("order_separated", "order_compared"),
    "order_reordered": ("order_reordered", "order_verified"),
    "order_changed_first": ("order_changed_first", "order_verified"),
    "role_attempt": ("role_attempted", "role_opportunities"),
    "role_available": ("role_consumed", "role_attempted"),
    "role_shared_reads": ("role_repeated_reads", "role_reads"),
    "role_reordered": ("role_wire_reordered", "role_wire_occurrences"),
    "source_shared": ("source_shared_proofs", "source_proofs"),
    "source_reuse": ("source_reused", "source_eligible"),
    "source_comparison": ("source_reused_compared", "source_reused"),
    "source_not_slower": ("source_not_slower", "source_timed"),
    "method_opportunity": ("method_opportunities", "method_assessed"),
    "method_application": ("method_used", "method_question_events"),
    "method_reduced": ("method_reduced", "method_comparable"),
    "method_regressed": ("method_regressed", "method_comparable"),
    "method_activation": ("method_activated", "method_eligible"),
    "method_local_reuse": ("method_local_reuse", "method_used"),
    "method_local_descendant": ("method_local_descendant_uses", "method_descendant_uses"),
}


def reviewed_rates(counts):
    result = {}
    for key, (hit, trials) in REVIEWED.items():
        numerator, denominator = counts.get(hit, 0), counts.get(trials, 0)
        require(type(numerator) is int and type(denominator) is int and 0 <= numerator <= denominator,
                "invalid independent population "+key)
        result[key] = rate(numerator, denominator)
    return result


def live_rates(counts):
    result = rates(counts)
    for key, (hit, trials) in READINGS.items():
        result[key] = rate(counts.get(hit, 0), counts.get(trials, 0))
    return result


def bind(plan, configuration):
    tasks = plan["tasks"]
    assignments = {}
    for review, numbers in configuration["review"].items():
        for number in numbers:
            key = f"{number:02d}"
            require(key not in assignments and review, "duplicate or empty review requirement")
            assignments[key] = review
    require(configuration["version"] == 1 and assignments.keys() == tasks.keys()
            and configuration["readings"].keys() <= tasks.keys(), "unmonitored capability")
    after = configuration.get("reviewed", {})
    require(after.keys() <= tasks.keys() and {k for names in after.values() for k in names} == REVIEWED.keys()
            and all(names and len(set(names)) == len(names) for names in after.values()),
            "missing or unknown independent reading")
    require(configuration.get("effects") == {name: list(group) for name, group in SOURCES.items()},
            "incorrect settled consumer assignment")
    settled = {key: names for group in SOURCES.values() for key, names in group.items()}
    require(len(settled) == sum(map(len, SOURCES.values())) and settled.keys() <= tasks.keys(),
            "duplicate or unknown task in independent review")
    declared = [metric for group in settled.values() for metric in group]
    require(len(declared) == len(set(declared)) and not set(declared).intersection(REVIEWED.keys() | READINGS.keys()),
            "independent readings share a name")
    known = live_rates(Counter(final_actual=0))
    operations = defaultdict(list)
    for name, numbers in [*TRAFFIC_TASKS.items(), *(("authority."+str(mode), group)
                                                   for mode, group in AUTHORITY_TASKS.items())]:
        for number in numbers:
            require(f"{number:02d}" in tasks, "unbound kernel operation")
            operations[f"{number:02d}"].append(name)
    table = {}
    for key, task in tasks.items():
        metrics = configuration["readings"].get(key, [])
        require(task["check"] and task["owner"] and set(metrics) <= known.keys()
                and len(set(metrics)) == len(metrics), "invalid opportunity measure")
        independent = after.get(key, []) + list(settled.get(key, {}))
        require(metrics or independent, "no outcome reader for capability "+key)
        table[key] = dict(name=task["name"], owner=task["owner"], check=task["check"],
                          review=assignments[key], rates=metrics, reviewed=independent,
                          kernel=sorted(operations[key]))
    categories = plan["categories"]
    require(len({item["id"] for item in categories}) == len(categories) == 20
            and all(item["check"] and item["tasks"] and all(f"{n:02d}" in table for n in item["tasks"])
                    for item in categories), "unbound category check")
    return dict(digest=identity([plan, configuration, table, READINGS, REVIEWED, SOURCES]), tasks=table, categories=categories)


def load_catalog():
    raw = (CONFIG/"v22_workplan.json").read_bytes()
    require(sha256(raw).hexdigest() == WORKPLAN, "modified capability contract")
    return bind(json.loads(raw), json.loads((CONFIG/"v22_health_metrics.json").read_bytes()))


catalog = lru_cache(maxsize=1)(load_catalog)


def coverage(scores, requests, *, expanded=False, reviewed=None):
    """Compact live index references the exact fractions in rates. Never sum overlapping tasks."""
    inventory = catalog()
    groups = defaultdict(list)
    rows = {}
    for key, task in inventory["tasks"].items():
        readings = {name: scores[name] for name in task["rates"] if name in scores and scores[name]["trials"]}
        checks = {name: reviewed[name] for name in task["reviewed"] if reviewed and name in reviewed and reviewed[name]["trials"]}
        activity = {name: requests[name] for name in task["kernel"] if requests.get(name)}
        state = ("reading" if readings else "reviewed" if checks else "kernel_only" if activity else
                 "waiting" if task["rates"] or task["reviewed"] or task["kernel"] else "separate_check")
        groups[state].append(key)
        if expanded:
            rows[key] = dict(task, state=state, measured=readings, reconciled=checks, requests=activity)
    result = dict(contract=inventory["digest"], groups=dict(groups))
    if expanded:
        result.update(tasks=rows, categories=inventory["categories"])
    return result


def capture_native(previous, value):
    """The first snapshot includes startup. Subsequent differences include prior settlement."""
    session = value["session"]
    operations = value["operations"]
    modes = value["modes"]
    require(type(session) is int and session > 0 and set(operations) <= set(ACTION_OPERATIONS)
            and set(modes) <= {str(mode) for mode in AUTHORITY_TASKS}
            and all(type(x) is int and x >= 0 for x in [*operations.values(), *modes.values()])
            and sum(operations.values()) == value["sequence"]
            and sum(modes.values()) == operations.get("authority", 0), "inconsistent kernel readings")
    current = {key: n for key, n in operations.items() if key != "authority"}
    current.update({"authority."+key: n for key, n in modes.items()})
    old = previous["requests"] if previous and previous["session"] == session else {}
    require(all(current.get(name, 0) >= n for name, n in old.items()), "kernel counters went backwards")
    delta = {key: n-old.get(key, 0) for key, n in current.items() if n != old.get(key, 0)}
    return dict(session=session, sequence=value["sequence"], requests=current), delta


def verify_native(snapshots, traffic):
    sessions = {entry["session"]: entry for entry in traffic["sessions"]}
    missing = set(traffic["missing"])
    for session, reading in snapshots.items():
        if session in missing:
            continue
        require(session in sessions, "unrelated capacity session")
        recorded = sessions[session]
        for key, requests in reading["requests"].items():
            mode = key.startswith("authority.")
            source = recorded["authority_modes"] if mode else recorded["operations"]
            require(source[key.split(".")[-1]]["requests"] >= requests, "capacity exceeds closed session")
    return dict(confirmed=len(snapshots.keys() & sessions.keys()), missing=sorted(snapshots.keys() & missing))
