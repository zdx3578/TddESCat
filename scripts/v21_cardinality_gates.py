"""Rebind the first rejected count request in each paid window to the frozen prefix."""
import json
from collections import Counter

from scripts.v20_target_audit import require
from tests.bench.v21_join_replay import digest

REASONS = ("unseen", "nonpast", "ungrouped", "invalid", "prior", "overlap", "withdrawn")
PREFIX = "profile_gate_"


def gate_version(session):
    version = session.get("cardinality_gate_version", 0)
    require(type(version) is int and version in (0, 1)
            and (not version or (session.get("cardinality_request_version") == 1
                                 and not session.get("frozen"))), "Invalid cardinality gate protocol")
    return version


def failed_source(gate, sources, order, history):
    roots = sorted({e for pair in gate for e in pair})
    for uid in roots:
        if uid not in sources:
            return "unseen", uid
        group, position = sources[uid]
        if position >= order:
            return "nonpast", uid
        if not group:
            return "ungrouped", uid
    if history:
        for uid in roots:
            if sources[uid][1] <= history[-1]["sample"]["order"]:
                return "prior", uid
        old = {r["group"] for entry in history for r in entry["sample"]["roots"]}
        for uid in roots:
            if sources[uid][0] in old:
                return "overlap", uid
    return None


def verify_roots(audit, record, event, sources):
    gate = list(map(tuple, record["gate"]))
    operands = list(map(tuple, record["operands"]))
    require(gate and gate == sorted(set(gate)) and len(operands) == 2 and all(t in gate for t in operands)
            and all(len(t) == 2 for t in gate), "Foreign refused operands")
    seq = event["sequence"]
    for before, label in gate:
        require(before in sources and (label in sources or label == event["event_id"]),
                "Unrelated event in refused request")
        item = event if label == event["event_id"] else json.loads(
            (audit.frames.public / "events" / (label + ".json")).read_bytes())
        require(item["before_ref"] == before and item["event_id"] == label and item["completion"] == "confirmed"
                and sources[before][1] < item["sequence"] <= seq, "Unbound refused request label")
    first = failed_source(gate, sources, seq, audit.history)
    rejection, ref = record["reason"], record["ref"]
    # Private invalidation can precede a public missing reference. Without
    # a complete withdrawal record this is explicitly left undecided.
    if rejection == "invalid":
        require(any(ref in pair for pair in gate) and ref in sources and sources[ref][0]
                and (first is None or first[0] in ("prior", "overlap") or ref < first[1]),
                "Unbound invalidation")
        return "unknown_invalidation"
    if rejection == "withdrawn":
        require(first is None and ref in [h["seal"] for h in audit.history], "Foreign prior revocation")
        return "unknown_withdrawal"
    require(first == (rejection, ref), "Incorrect earliest refused input")
    return "verified"


def verify_question(audit, row):
    k, n, d, p = (row[key] for key in ("k", "n", "d", "pigment"))
    require(len(row["indices"]) == 2 and all(type(i) is int and i > 0 for i in row["indices"])
            and len(set(row["indices"])) == 2 and all(type(v) is int for v in (k, n, d, p)) and k > n == 1 and d in (4, 8) and 0 <= p < 16
            and row["reader"] in ("distinct_count", "count_guard_pattern"), "No scalar disagreement")
    bindings = row["bindings"]
    if bindings is None:
        return "unmaterialized"
    require(isinstance(bindings, list) and len(bindings) == 2, "Lost operand metadata")
    for (before, _), binding, expected in zip(row["operands"], bindings, (k, n), strict=True):
        if binding is None:
            continue
        require(binding["scope"][1] == before and binding["d"] == d and binding["pigment"] == p,
                "Rebound antecedent")
        original = audit.frames.support(binding["scope"], d, p)
        require(digest(original["operand"]) == digest(binding) and len(original["rows"]["proofs"]) == expected,
                "Unsubstantiated count in refused request")
    return "verified" if all(bindings) else "unsupported_binding"


def checked_totals(window, enabled):
    profile = window["cardinality"]
    counts = Counter({k[len(PREFIX):]: n for k, n in window["counters"].items() if k.startswith(PREFIX)})
    if not enabled:
        require("refusals" not in profile and "gate_version" not in profile and not counts,
                "Unexpected cardinality refusals")
        return counts
    require(type(profile["gate_version"]) is int and profile["gate_version"] == 1
            and isinstance(profile["refusals"], list) and set(counts) <= set(REASONS)
            and all(type(n) is int and n > 0 for n in counts.values())
            and sum(counts.values()) == window["counters"].get("profile_rejected_gates", 0)
            and sum(counts.values()) <= window["counters"].get("profile_batches", 0)
            and sum(counts.values()) <= window["counters"].get("profile_blocked", 0)
            <= window["counters"].get("profile_split", 0),
            "Changed refusal totals")
    return counts


def audit_refusals(audit, event, dispatch, review, sources):
    first = checked_totals(dispatch, audit.gates)
    final = checked_totals(review, audit.gates)
    if not audit.gates:
        return []
    a = dispatch["cardinality"]["refusals"]
    b = review["cardinality"]["refusals"]
    require(final >= first and b[:len(a)] == a and len(a) == int(bool(first))
            and len(b) == len(a) + int(final != first), "Lost first refusal")
    examples = []
    for i, row in enumerate(b):
        window = "dispatch" if i < len(a) else "review"
        costs = first if i < len(a) else final - first
        body = dict(row)
        seal = body.pop("seal")
        require(digest(body) == seal and type(row["order"]) is int and row["order"] == event["sequence"]
                and row["window"] == window and costs[row["reason"]], "Rebound gate evidence")
        origin = verify_roots(audit, row, event, sources)
        scalar = verify_question(audit, row)
        examples.append(dict(order=row["order"], window=window, reason=row["reason"], input=row["ref"],
                             origin=origin, scalar=scalar, reader=row["reader"], k=row["k"], n=row["n"],
                             d=row["d"], pigment=row["pigment"], batches=sum(costs.values())))
    return examples
