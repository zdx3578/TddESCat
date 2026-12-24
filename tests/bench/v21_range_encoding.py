"""Recompute range seals and compare measured executions on fixed public inputs."""

import argparse
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path
from statistics import median

from scripts.check_v13_process import public_response
from scripts.v20_target_audit import require
from tests.bench.v14_program_process import key
from tests.bench.v21_join_replay import digest, source_table
from tests.bench.v21_member_terms import verify


def observations(public):
    with (public / "learning/execution.jsonl").open() as stream:
        calls = [r["input"] for line in stream if '"member_activity"' in line
                 for r in json.loads(line)["member_activity"] if r["kind"] == "comparison"]

    @lru_cache(maxsize=64)
    def read(scope, d):
        event = json.loads((public / "events" / (scope[1]+".json")).read_bytes())
        require(event["event_id"] == scope[1] and event["completion"] == "confirmed", "Missing active record")
        frame = public_response(public, event)["frame"][-1]
        target, (edges, _), (colors, _) = source_table(frame, list(scope), d)
        return target, {f"adjacent-{d}": edges, f"color-{d}": colors}

    seen = set()
    role, color = ["RoleBefore", "before"], ["Color", "timeless"]
    for index, src in enumerate(calls, 1):
        scope = tuple(src["scope"])
        d, = [n for n in (4, 8) if set(src["rights"]) == {f"adjacent-{n}", f"color-{n}"}]
        target, atoms = read(scope, d)
        require(target == src["target"], "Unbound operand")
        for name in src["rights"]:
            for point in (None, target):
                uid = (scope, name, point)
                if uid in seen:
                    continue
                seen.add(uid)
                ordered = sorted([[list(r), v] for r, v in atoms[name].items()
                                  if point is None or r[0] == point], key=key)
                header = [role, color if name == f"color-{d}" else role]
                material = [header, True, True, True, ordered]
                yield dict(j=index, name=name, pattern=[point, None], digest=digest(material),
                           encodings=len(ordered), bytes=len(key(material).encode()))


def verify_encodings(source, trial):
    totals = Counter()
    for record, actual in zip(source, trial["records"], strict=True):
        require(digest(record) == digest({k: v for k, v in actual.items()
                                         if k not in ("comparisons", "comparison_bytes")}),
                "Range order, count, bytes or proof changed")
        require(all(type(actual[k]) is int and actual[k] >= 0 for k in ("comparisons", "comparison_bytes")),
                "Negative comparator work")
        require((actual["comparisons"] == actual["comparison_bytes"] == 0) if record["encodings"] < 2 else
                (actual["comparisons"] >= record["encodings"] and actual["comparison_bytes"] > 0),
                "Missing comparison price")
        totals["ranges"] += 1
        for k in ("encodings", "bytes", "comparisons", "comparison_bytes"):
            totals[k] += actual[k]
    require(totals["ranges"] > 0, "Missing original ranges")
    schedule = [(page, rep, fused) for page in (False, True) for rep in range(1, 7)
                for fused in ((False, True) if rep % 2 else (True, False))]
    prices = {}
    for factors, price in zip(schedule, trial["prices"], strict=True):
        page, rep, fused = factors
        require(digest([price[k] for k in ("materialize", "rep", "fused")]) == digest(factors)
                and type(price["rows"]) is int and price["rows"] == (totals["encodings"] if page else 0)
                and all(type(price[k]) is int and price[k] >= 0 for k in ("ns", "bytes", "compile_ns")),
                "Unpriced or reordered work")
        arm = ("page" if page else "digest") + ("_fused" if fused else "_reference")
        prices.setdefault(arm, []).append(price)
    summary = {arm: {k: median(p[k] for p in rows) for k in ("ns", "bytes", "compile_ns")}
               for arm, rows in prices.items()}
    return dict(counts=dict(totals), medians=summary,
                compiled=sum(p["compile_ns"] > 0 for p in trial["prices"]))


def compare_bindings(left, right):
    # Earlier receipts predate component proofs. Absence must agree on both
    # sides and must not compare equal to an explicit version.
    field = "component_key_version"
    require((field in left) == (field in right) and digest(left.get(field)) == digest(right.get(field)),
            "Different component proof version")
    for key_id in ("version", "job", "signature_hash", "library_hash", "definition",
                   "bindings", "contexts", "programs"):
        require(digest(left[key_id]) == digest(right[key_id]), "Different source or issued calls")
    results = {}
    for run in ("terms", "repeated"):
        costs = Counter()
        for uid in set(left["bindings"]):
            a, b = left[run][uid], right[run][uid]
            require((a["input_size"], a["first"]) == (b["input_size"], b["first"]), "Changed order or size")
            for side in ("direct", "pull"):
                for fact in ("result", "work"):
                    require(digest(a[side][fact]) == digest(b[side][fact]), "Changed answer, proof or physical reads")
                for leg, item in (("baseline", a), ("revised", b)):
                    for measure in ("ns", "bytes", "compile_ns"):
                        costs[f"{leg}_{side}_{measure}"] += item[side][measure]
            for leg, item in (("baseline", a), ("revised", b)):
                for measure in ("ns", "bytes", "compile_ns"):
                    costs[f"{leg}_pair_{measure}"] += item[measure]
            costs["distinct"] += 1
        results[run] = dict(costs)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("public", type=Path)
    parser.add_argument("ranges", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("revised", type=Path)
    args = parser.parse_args()
    a, b, c = (json.loads(f.read_bytes()) for f in (args.baseline, args.revised, args.ranges))
    for item in (a, b):
        verify(args.public, item)
    print(json.dumps(dict(additional_ranges=verify_encodings(observations(args.public), c),
                          paid_inputs=compare_bindings(a, b)), sort_keys=True))
