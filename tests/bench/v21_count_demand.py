"""Verify a closed distinct-count check using only the original pigments and edges."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from scripts.check_v13_process import public_response
from scripts.v20_target_audit import require
from tests.bench.v21_handler_replay import check_code
from tests.bench.v21_join_replay import source_table
from tests.bench.v21_recursive_references.reference import rebuild


def cardinality(target, pigment, edges, colors):
    target_witness, = [ref for (x, _), ref in colors[0].items() if x == target]
    required = {target_witness, edges[1], colors[1]}
    eligible = {y: ref for (y, color), ref in colors[0].items() if pigment is None or color == pigment}
    members = {y: {ref, eligible[y]} for (x, y), ref in edges[0].items() if x == target and y in eligible}
    return required, members


def verify_count(arm, k, required, members, complete, pull_first):
    reply = ("yes" if len(members) == k else "no") if complete else "unknown"
    require(arm["candidate_first"] is pull_first and arm["reply"] == reply, "Wrong predicate or arm order")
    roots = set(arm["roots"])
    pull = arm["pull"]
    counts = pull["counts"]
    require(all(type(v) is int and v >= 0 for v in counts.values()) and pull["deliveries"] == 1
            and pull["waits"] == 0 and pull["produced"] == int(reply == "yes")
            and pull["ns"] > 0 and arm["full"]["ns"] > 0, "Incorrect metering")
    require(arm["roots"] == sorted(roots) and counts["open"] == int(not complete), "Wrong closure")
    if not complete:
        require(not roots and not any(v for key, v in counts.items() if key != "open") and pull["positions"] == 3 and pull["first"] is None,
                "Unclosed count yielded evidence or opened an input")
        return reply
    # A witness for n > k consists of k + 1 distinct edge-pigment pairs.
    # The worker is free to stop at any such subset. A zero or exact n
    # requires all the matching members and both domain certificates.
    supported = [leaf for leaf in members.values() if leaf <= roots]
    extent = min(len(members), k+1)
    require(len(supported) == extent == counts["distinct"] == counts["inputs"]
            and counts["domains"] == 1 and counts["duplicates"] == 0
            and counts["exceeded"] == int(len(members) > k) and counts["outputs"] == int(len(members) == k)
            and roots == required.union(*supported), "Missing, unrelated or excessive count evidence")
    return reply


def verify(public, path, learned, result):
    require(result["source"] == learned["source"] == sha256(path.read_bytes()).hexdigest()
            and result["definition"] == learned["evidence"]["program"]["definition"], "Unbound reader")
    check_code(learned["evidence"])
    cases = json.loads(path.read_bytes())["cases"]
    inputs = iter(rebuild(public, path))
    stats = Counter()
    prices = Counter()
    origins = set()
    opportunities = set()
    subjects = set()
    for i, (case, record) in enumerate(zip(cases, result["results"], strict=True)):
        event = json.loads((public / "events" / (case["event"] + ".json")).read_bytes())
        frame = public_response(public, event)["frame"][-1]
        conn = case["connectivity"]
        target, edges, colors = source_table(frame, case["scope"], conn)
        require(record["event"] == event["event_id"] == case["event"] and record["request"] == case["request"]
                and record["target"] == target == case["subject"], "Count question was rebound")
        origins.add(record["event"])
        opportunities.add((record["event"], conn, target, case["pigment"]))
        anchor = record["event"], conn, target
        filters = [case["pigment"]] + ([] if anchor in subjects else [None])
        subjects.add(anchor)
        stages = []
        for j in range(8):
            receipt, _ = next(inputs)
            if j == 0:
                next(inputs)  # Bounded consumer prefix excluded from this producer comparison.
            require(receipt["request"] == record["request"], "Different request")
            stages.append(receipt)
        require([(r["pigment"], r["expected"]) for r in record["records"]] == [(p, k) for p in filters for k in (0, 1)]
                and len({r["family"] for r in record["records"]}) == len(filters)
                and all(len({r["family"] for r in record["records"] if r["pigment"] == p}) == 1 for p in filters),
                "Missing arm or leaked value")
        for item in record["records"]:
            k = item["expected"]
            required, members = cardinality(target, item["pigment"], edges, colors)
            for j, (rec, r) in enumerate(zip(stages, item["observations"], strict=True)):
                require(r["stage"] == rec["stage"], "Wrong input cut")
                for arm in ("cold", "hot"):
                    pull_first = ((i + j + k) % 2 == 1) == (arm == "cold")
                    outcome = verify_count(r[arm], k, required, members, rec["complete"], pull_first)
                    if rec["complete"]:
                        counts = r[arm]["pull"]["counts"]
                        require(counts["domain_rows"] == len(colors[0]) and counts["key_rows"] == len(edges[0])
                                and not counts["rechecks"], "Declared group coverage was not charged")
                    name = "initial" if not i and not j and not k and arm == "cold" else arm
                    for method in ("pull", "full"):
                        cost = r[arm][method]
                        prices[f"{name}_{method}_ns"] += cost["ns"]
                        prices[f"{name}_{method}_bytes"] += cost["bytes"]
                cold = r["cold"]["pull"]
                require(r["cold"]["roots"] == r["hot"]["roots"] and
                        r["resumed"] == (cold["probes"] + 15) // 17, "Wrong restart")
                stats[outcome] += 1
                stats["resumed"] += r["resumed"]
                stats["over_bound"] += cold["counts"]["exceeded"]
                stats["distinct"] += cold["counts"]["distinct"]
                if rec["complete"]:
                    stats["domain_rows"] += cold["counts"]["domain_rows"]
                    stats["key_rows"] += cold["counts"]["key_rows"]
                    stats["not_requested"] += max(0, len(members)-k-1)
    require(next(inputs, None) is None, "Missing public case")
    return dict(total=stats, prices=prices, events=len(origins), queries=len(cases),
                subjects=len(subjects), distinct=len(opportunities))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("public", "cases", "handler", "audit"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.public, args.cases, json.loads(args.handler.read_bytes()),
                            json.loads(args.audit.read_bytes())), sort_keys=True))
