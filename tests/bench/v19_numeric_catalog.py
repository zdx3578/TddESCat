"""Inventory the numerical grammar at each sealed pre-action dispatch.

Counts are per model and per frontier, not independent observations or new
allocations. The two tables are separate views. Do not sum them across time.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.v14_public_prefix import live_cognitive_progress, public_blob
from scripts.v18_numeric_dispatch import DispatchGraph
from tests.bench.v14_numeric_process import digest


def claim_count(block):
    if block[0] == "dict":
        return len(block[2])
    if (block[0] != "scalar_claims" or len(block) not in (6, 7)
            or len(block[4]) != len(block[5]) or len(block[4]) < 32):
        raise ValueError("Invalid factored scalar table")
    return len(block[4])


def work_count(graph, ref):
    block = graph.node(ref)
    if block[0] == "scalar_work":
        if (len(block) != 2 or len(block[1]) < 32
                or any(not isinstance(row, list) or len(row) != 2 for row in block[1])):
            raise ValueError("Invalid scalar work list")
        return len(block[1])
    return len(graph.vector(ref))


def inventory(graph, mechanisms):
    counts = Counter(models=0, numeric=0, terms=0, predicates=0, operands=0, candidates=0,
                     work=0, largest_frontier=0, role_columns=0)
    for active in mechanisms:
        counts["models"] += 1
        rule = graph.struct(graph.struct(active, "ActiveMechanism", 5)[0], "JointMechanism", 11)
        for effect in graph.vector(rule[2]):
            ref = graph.struct(effect, "EffectModel", 11)[9]
            if ref is None:
                continue
            frontier = graph.struct(ref, "ScalarFrontier", 15)
            counts["numeric"] += 1
            for i, name in ((6, "terms"), (7, "predicates"), (8, "operands")):
                counts[name] += len(graph.vector(frontier[i]))
            counts["work"] += work_count(graph, frontier[10])
            counts["role_columns"] += len(graph.mapping(frontier[14]))
            n = claim_count(graph.node(frontier[9]))
            counts["candidates"] += n
            counts["largest_frontier"] = max(n, counts["largest_frontier"])
    return dict(counts)


def snapshot(public, action):
    evidence = action["evidence"]
    epoch = json.loads(public_blob(public, evidence["dispatch"]))
    if (epoch["event"] != action["before"] or epoch["changes"]["phase"] != "dispatch"
            or epoch["response"] != evidence["seal"]["before_response"]):
        raise ValueError("Grammar came from a different public observation")
    v = DispatchGraph(epoch["graph"], lambda key: public_blob(public, key))
    v.forecasts(dict(before_ref=action["before"], action=evidence["action"]), evidence["decision_sha256"])
    state = v.named(v.named(v.named(v.root)["run"])["state"])
    kn = v.struct(state["knowledge"], "OnlineKnowledge", 25)
    language = v.value(kn[20])
    shapes = [digest(x["template"]) for x in language.values() if x.get("template")]
    return dict(event=action["event"], before=action["before"], manifest=evidence["dispatch"],
                decision=evidence["decision_sha256"], role_names=len(language), with_shape=len(shapes),
                unique_shapes=len(set(shapes)), active=inventory(v, v.vector(kn[1])),
                observed=inventory(v, v.mapping(kn[2]).values()))


def census(public):
    progress = live_cognitive_progress(public, verify_receipts=True)
    actions = progress["confirmed_actions"]
    if (not actions or not progress["committed_counts_match"]
            or any(row["source"] != "committed_verdict" for row in actions)):
        raise ValueError("Expected a settled run")
    return [dict(step=i, **snapshot(public, action)) for i, action in enumerate(actions, 1)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("public", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = census(args.public)
    args.output.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    for row in rows:
        print(row["step"], row["role_names"], row["unique_shapes"], row["active"]["candidates"],
              row["observed"]["candidates"])


if __name__ == "__main__":
    main()
