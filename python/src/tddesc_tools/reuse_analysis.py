"""Analyze completed, scope-local substitutions. No access to actions or solver state."""

from collections import Counter
import hashlib
import json


# The vocabulary describes precisely the body covered by each key. Logical
# outputs, their individual permissions and later eligibility checks survive.
BODIES = {
    "program_root": "rank_without_click_cursor",
    "numeric_term": "term_within_one_operand_binding",
    "method_cover": "cover_result_within_one_generator_call",
    "goal_producer": "effect_and_preconditions_on_one_action_and_model",
    "guard_components": "owner_and_groups_within_one_ranked_frame",
    "mechanism_identity": "version_and_meaning_within_frozen_program_offers",
}


def analyze_reuse(work):
    """Return outstanding evidence or verified local reuse, never extrapolated elapsed time."""
    counts = ("scopes", "requests", "first", "same", "eligible", "reused", "compared", "declined",
              "unlicensed", "unbound", "invalidations", "executions")
    if set(work) != {*counts, "largest"} or any(type(work[k]) is not int or work[k] < 0 for k in counts):
        raise ValueError("Invalid reuse counters")
    n = Counter(work)
    if not (n["requests"] > 0 and n["scopes"] > n["invalidations"]
            and n["same"] == n["eligible"] + n["unlicensed"]
            and n["eligible"] == n["reused"] + n["compared"] + n["declined"]
            and n["requests"] == n["first"] + n["same"] + n["unbound"]
            and n["executions"] == n["requests"] - n["reused"]):
        raise ValueError("Inconsistent reuse accounting")
    witness = work["largest"]
    if n["same"]:
        if not (n["first"] and isinstance(witness, dict) and set(witness) == {"scope", "source", "last_use", "uses"}
                and all(type(i) is int and i > 0 for i in witness.values())
                and witness["scope"] <= n["scopes"] and witness["last_use"] <= n["requests"]
                and 1 < witness["uses"] <= min(n["same"]+1, witness["last_use"]-witness["source"]+1)
                and witness["uses"] * n["first"] >= n["same"] + n["first"]):
            raise ValueError("Invalid repeated input group")
    elif witness is not None:
        raise ValueError("Invented repeated input group")
    # Multiple conditions can coexist. A mandatory control contributes work
    # without becoming a substitution opportunity.
    return dict(avoidable=n["declined"], executed=n["executions"], saved_calls=n["reused"],
                controls=n["compared"], protected=n["unlicensed"], unknown=n["unbound"],
                gap="eligible_repeated_execution" if n["declined"] else
                    "unresolved_binding" if n["unbound"] else "no_witness_in_scope",
                saved_ns=None)


def inspect_reuse(previous, current):
    """Observe the stage just completed, even at a command boundary."""
    if "reuse_version" not in current and "reuse_version" not in previous:
        return ()
    if (current.get("reuse_version") != 1 or previous.get("reuse_version") != 1
            or not isinstance(current.get("reuse"), dict) or current["generation"] != previous["generation"]):
        raise ValueError("Missing or changed reuse protocol")
    counters = Counter(current["counters"])
    work = current["reuse"]
    if (work.get("numeric_term", {}).get("requests", 0) != counters["numeric_read_requests"]
            or work.get("program_root", {}).get("first", 0) != counters["program_root_rankings_computed"]
            or work.get("program_root", {}).get("reused", 0) != counters["program_root_rankings_reused"]
            or work.get("program_root", {}).get("unbound", 0) != counters["program_root_cursor_dependent"]):
        raise ValueError("Reuse scope does not match producer costs")
    goal = Counter(work.get("goal_producer", {}))
    if (goal["requests"] != counters["goal_producer_applications"]
            or goal["executions"] != counters["goal_producer_evaluations"]
            or goal["scopes"] != goal["first"] or goal["unbound"] or goal["unlicensed"] or goal["invalidations"]):
        raise ValueError("Inconsistent goal producer scope")
    nodes = current.get("reuse_nodes")
    if ("reuse_nodes_version" in current or "reuse_nodes_version" in previous or nodes is not None):
        if (current.get("reuse_nodes_version") != 1 or previous.get("reuse_nodes_version") != 1
                or type(nodes) is not dict or nodes.keys() != work.keys()):
            raise ValueError("Incomplete reuse node channel")
    evidence = []
    for op, item in sorted(work.items()):
        evidence.append(dict(generation=previous["generation"], command=previous["command"], before=previous["before"],
                             sequence=previous["sequence"], stage=previous["stage"], operation=op, body=BODIES[op],
                             accounting=item, diagnosis=analyze_reuse(item)))
        if nodes is not None:
            blob = json.dumps(nodes[op], sort_keys=True, separators=(",", ":")).encode()
            evidence[-1]["nodes_sha256"] = hashlib.sha256(blob).hexdigest()
    return evidence


class CompressionReview:
    """Combine completed scopes, without equating inputs from different calls.

    A repeated operand, a mechanism version and a ranking are different
    physical units. Never add them, or infer an elapsed saving from a count.
    """

    def __init__(self):
        self.operations = {}
        self.witnesses = {}

    def include(self, interval):
        for op, group in interval["reuse"].items():
            diagnosis = analyze_reuse(group)
            counts = self.operations.setdefault(op, Counter())
            counts.update(requests=group["requests"], first=group["first"], scopes=group["scopes"],
                          **{k: diagnosis[k] for k in ("executed", "saved_calls", "controls", "protected",
                                                       "avoidable", "unknown")})
            witness = group["largest"]
            if witness and witness["uses"] > self.witnesses.get(op, {}).get("uses", 0):
                self.witnesses[op] = dict(close=interval["sequence"], **witness)

    def report(self):
        rows = {op: dict(totals, largest=self.witnesses.get(op)) for op, totals in sorted(self.operations.items())}
        missing = [op for op, values in rows.items() if values["unknown"]]
        targets = [op for op, values in rows.items() if values["avoidable"]]
        # A mandatory equality control, a legally protected use and an
        # unbound call cannot be counted as a missing substitution.
        finding = ("eligible_repeated_execution" if targets else
                   "unresolved_binding" if missing else "no_witness_in_scope" if rows else "unmeasured")
        return dict(finding=finding, targets=targets, unresolved=missing, by_operation=rows, saved_ns=None)
