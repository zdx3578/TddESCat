"""Recompute each two-hop membership answer independently of the trial views."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

from scripts.v20_target_audit import require
from scripts.v21_membership import verify_pair_costs
from tests.bench.v21_handler_replay import check_code
from tests.bench.v21_recursive_references.reference import rebuild


def verify(public, source, learned, data):
    require(data["origin"] == learned["source"] == sha256(source.read_bytes()).hexdigest(), "Wrong input ledger")
    check_code(learned["evidence"])
    require(data["definition"] == learned["evidence"]["program"]["definition"], "Wrong handler")
    rows, query = iter(data["rows"]), iter(rebuild(public, source))
    counts = defaultdict(Counter)
    ordinal = 0
    require(type(data["reverse"]) is bool, "Missing counterbalance")
    for case_id, case in enumerate(json.loads(source.read_bytes())["cases"]):
        for i, step in enumerate(case["stages"]):
            receipt, keys = next(query)
            if not i:
                next(query)
            target = case["subject"]
            truth = "proven" if target in keys else "disproven" if receipt["complete"] else "unknown_truth"
            for state in ("cold", "retained"):
                row = next(rows)
                ordinal += 1
                projected_first = bool((case_id+i+int(state == "retained")) % 2) != data["reverse"]
                require(row["projected_first"] is projected_first, "Changed probe order")
                require(row["ordinal"] == ordinal and row["phase"] == state and row["event"] == case["event"]
                        and row["target"] == target and row["request"] == case["request"] == receipt["request"]
                        and row["stage"] == step["stage"] == receipt["stage"], "Trial rebound or reordered")
                demand, reference = row["pull"], row["direct"]
                require(truth == row["verdict"] == demand["result"]["verdict"] == reference["result"]["verdict"]
                        and demand["result"]["witness"] == row["witness"]
                        and (row["witness"] is None) == (truth == "unknown_truth"), "Incorrect projected verdict")
                work = demand["work"]["handler"]
                require(work["deliveries"] == 1 and work["waits"] == 0 and work["produced"] == int(truth == "proven")
                        and work["first"] == dict(name=f"adjacent-{case['connectivity']}", pattern=[target, None]),
                        "Changed position or duplicate response")
                # The external timer owns compilation of the whole trial,
                # just as prepare_member_comparison does in the live service.
                details = dict(row["costs"], compile_ns=row["view"]["compile_ns"])
                prices = verify_pair_costs(dict(cost=details, input={"rights": row["rights"]},
                                               direct=reference, pull=demand, **row["view"]))
                compiled = False
                for arm in ("standard", "view"):
                    for field in ("ns", "bytes", "compile_ns"):
                        v = row[arm][field]
                        require(type(v) is int and v >= (field != "compile_ns"), "Missing measurement")
                        prices[arm+"_"+field] = v
                    compiled |= row[arm]["compile_ns"] > 0
                for scope in (state, "all", "with_compilation" if compiled else "without_compilation",
                              "projected_first" if projected_first else "standard_first"):
                    counts[scope].update(prices)
                    counts[scope].update({"trials": 1, truth: 1, "rehash": int(row["first_changed"]),
                                          "first_row": int(work["examined"] == 1)})
    require(next(rows, None) is None and next(query, None) is None, "Unmatched receipt")
    return counts


def paired(first, other):
    require(first["reverse"] is False and other["reverse"] is True, "Missing opposite price order")
    for a, b in zip(first["rows"], other["rows"], strict=True):
        require(a["projected_first"] != b["projected_first"] and all(
            a[k] == b[k] for k in ("event", "stage", "request", "ordinal", "target", "phase", "rights",
                                   "features", "verdict", "witness")), "Input or answer changed across reorder")
        for arm in ("direct", "pull"):
            require(a[arm]["work"] == b[arm]["work"] and a[arm]["result"] == b[arm]["result"],
                    "Reordering changed physical execution")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("public", "source", "learned", "data"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--opposite", type=Path)
    args = parser.parse_args()
    learned = json.loads(args.learned.read_bytes())
    first = json.loads(args.data.read_bytes())
    report = [verify(args.public, args.source, learned, first)]
    if args.opposite:
        other = json.loads(args.opposite.read_bytes())
        report.append(verify(args.public, args.source, learned, other))
        paired(first, other)
    print(json.dumps(report, sort_keys=True, indent=2))
