"""Independent conservation checks for each recorded producer and review delivery."""
from collections import Counter
import json

from scripts.v14_public_prefix import read_public_file


def require(value, detail):
    if not value:
        raise ValueError(detail)


def check_group(group):
    costs = {name: n for name, n in group.items() if name != "largest"}
    require(set(costs) == set("scopes requests first same eligible reused compared declined unlicensed "
                              "unbound invalidations executions".split())
            and all(type(n) is int and n >= 0 for n in costs.values()), "Invalid reuse units")
    repeated = costs["requests"] - costs["first"] - costs["unbound"]
    legal = repeated - costs["unlicensed"]
    avoided = legal - costs["declined"] - costs["compared"]
    require(costs["requests"] and costs["scopes"] > costs["invalidations"] and
            (repeated, legal, avoided) == (costs["same"], costs["eligible"], costs["reused"]) and
            costs["executions"] + avoided == costs["requests"], "Incorrect saved work")
    largest = group["largest"]
    if repeated:
        require(costs["first"] and isinstance(largest, dict) and
                sorted(largest) == ["last_use", "scope", "source", "uses"]
                and all(type(n) is int and n >= 1 for n in largest.values())
                and largest["scope"] <= costs["scopes"] and largest["last_use"] <= costs["requests"]
                and 1 <= largest["uses"]-1 <= repeated <= costs["first"]*(largest["uses"]-1)
                and largest["source"] + largest["uses"] - 1 <= largest["last_use"], "Missing repeated input")
    else:
        require(largest is None, "Group without repetition")
    pending = "unresolved_binding" if costs["unbound"] else "no_witness_in_scope"
    if costs["declined"]:
        pending = "eligible_repeated_execution"
    diagnosis = dict(avoidable=costs["declined"], executed=costs["requests"]-avoided, saved_calls=avoided,
                     protected=repeated-legal, controls=costs["compared"], unknown=costs["unbound"],
                     gap=pending, saved_ns=None)
    return costs, diagnosis


def audit_reuse(public, ledger, enabled, *, node_witness=False):
    from scripts.v22_producer_nodes import check_nodes
    physical = {}
    rows = [r for r in ledger if r["kind"] == "reuse_analysis"]
    if not enabled:
        require(not node_witness and not rows and "reuse_version" not in ledger[0], "Unversioned reuse analysis")
        return None
    require(type(ledger[0].get("reuse_version")) is int and ledger[0]["reuse_version"] == 1,
            "Missing reuse monitor")
    operations = dict(program_root="rank_without_click_cursor", numeric_term="term_within_one_operand_binding",
                      method_cover="cover_result_within_one_generator_call",
                      goal_producer="effect_and_preconditions_on_one_action_and_model",
                      guard_components="owner_and_groups_within_one_ranked_frame",
                      mechanism_identity="version_and_meaning_within_frozen_program_offers")
    trace = read_public_file(public, "learning/execution.jsonl")[0]
    earlier, summaries, index = {}, {}, 0
    for line in trace.splitlines():
        current = json.loads(line)
        gen = current["generation"]
        old = earlier.get(gen)
        earlier[gen] = current
        work = current.get("reuse")
        require(type(current.get("reuse_version")) is int and current["reuse_version"] == 1
                and isinstance(work, dict) and work.keys() <= operations.keys(), "Unknown producer or protocol")
        if node_witness:
            nodes = current.get("reuse_nodes")
            require(type(current.get("reuse_nodes_version")) is int and current["reuse_nodes_version"] == 1
                    and type(nodes) is dict and nodes.keys() == work.keys(), "Missing native producer nodes")
        else:
            require("reuse_nodes" not in current and "reuse_nodes_version" not in current,
                    "Unregistered consumer witness")
        if old is None:
            require(not work and current["stage"] == "startup", "Work before startup")
            continue
        costs = Counter(current["counters"])
        numeric = Counter(work.get("numeric_term", {}))
        root = Counter(work.get("program_root", {}))
        require(numeric["requests"] == costs["numeric_read_requests"]
                and root["requests"] == sum(costs["program_root_"+field] for field in
                                             ("rankings_computed", "rankings_reused", "cursor_dependent"))
                and root["unbound"] == costs["program_root_cursor_dependent"]
                and root["reused"] == costs["program_root_rankings_reused"]
                and root["first"] == costs["program_root_rankings_computed"] <= 1,
                "Inconsistent physical request binding")
        producer = work.get("goal_producer", {})
        require(producer.get("requests", 0) == costs["goal_producer_applications"] and
                producer.get("reused", 0) == costs["goal_producer_applications"] - costs["goal_producer_evaluations"],
                "Mismatched goal producer cost")
        for operation, group in sorted(work.items()):
            counts, diagnosis = check_group(group)
            if operation == "mechanism_identity":
                require(old["stage"] == "programs" and counts["first"] > 0
                        and counts["unlicensed"] == counts["unbound"] == 0,
                        "Mechanism identity outside its frozen program decision")
            if operation == "goal_producer":
                largest = group["largest"]
                require(counts["scopes"] == counts["first"] and counts["unbound"] ==
                        counts["unlicensed"] == counts["invalidations"] == 0 and
                        (not largest or largest["source"] == 1 and largest["last_use"] == largest["uses"]),
                        "Goal producer changed action or model")
            if operation == "guard_components":
                largest = group["largest"]
                require(counts["scopes"] == counts["first"] == counts["executions"]
                        and counts["invalidations"] == 0 and (not largest or
                        largest["source"] == 1 and largest["last_use"] == largest["uses"]),
                        "Component lookup left the candidate frame")
            require(index < len(rows), "Missing reuse review")
            item = rows[index]
            index += 1
            expected = {key: old[key] for key in ("generation", "command", "before", "sequence", "stage")}
            expected.update(operation=operation, body=operations[operation], accounting=group, diagnosis=diagnosis)
            if node_witness:
                digest, actual = check_nodes(nodes[operation], group)
                expected["nodes_sha256"] = digest
                physical.setdefault(operation, Counter()).update(actual)
            reported = {k: v for k, v in item.items() if k not in ("elapsed_seconds", "time_ns", "kind")}
            require(json.dumps(expected, sort_keys=True) == json.dumps(reported, sort_keys=True),
                    "Changed reuse source or conclusion")
            summaries.setdefault(operation, Counter()).update(counts)
    require(index == len(rows), "Spurious reuse review")
    return dict(reviews=index, by_operation=summaries, saved_ns=None,
                **({"consumer_graphs": physical} if node_witness else {}))
