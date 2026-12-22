"""Audit a three-way historical origin replay without updating the solver's prices."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from scripts.v19_source_capability import _STEPS
from scripts.v20_target_audit import require
from scripts.v21_origin_derivations import checked_calls
from scripts.v21_origin_prices import OriginPrices
from tests.bench.v14_computation_process import canonical


def audit(path, archives, version=2):
    with path.open("rb") as stream:
        totals = []
        for archive in archives:
            cases = []
            for source in sorted((archive/"checks").glob("*.json")):
                raw = source.read_bytes()
                record = json.loads(raw)
                if "source_independence" in record:
                    cases.append((source.name, sha256(raw).hexdigest(), record["source_independence"]))
            require(cases, "No recorded origin requests")
            for replica in range(1, 4):
                prices = OriginPrices(version)
                stats, costs = Counter(), {k: Counter() for k in ("priced", "legacy", "direct")}
                for file, digest, original in cases:
                    row = json.loads(next(stream))
                    require((row["archive"], row["replica"], row["check"], row["digest"]) ==
                            (str(archive), replica, file, digest), "Moved request or missing prefix")
                    service = row["record"]
                    for field in ("proofs", "event", "group"):
                        require(canonical(original[field]) == canonical(service[field]), "Changed source result")
                    require(service["requests"] == service["executions"] == len(original["proofs"]),
                            "A source set was read more than once")
                    stats.update(checked_calls(service, _STEPS, prices=prices))
                    if version == 3:
                        for item in service["derivations"]["pricing"]["graded"]:
                            stats["estimate_"+item["status"]] += 1
                            stats["baseline_ns"] += item["baseline_ns"]
                            stats["regret_ns"] += item["regret_ns"]
                            if item["status"] != "unknown":
                                stats["predicted"] += 1
                                for metric in ("absolute_twice_ns", "last_twice_ns", "selected_twice_ns", "outside", "upper"):
                                    stats[metric] += item[metric]
                    require(set(row["reports"]) == set(costs), "Missing cost comparator")
                    for policy, values in row["reports"].items():
                        require(set(values) == {"ns", "allocated", "gc_ns", "compile_ns"}
                                and all(type(v) is int and v >= 0 for v in values.values()), "Invalid price")
                        costs[policy].update(values)
                        costs[policy]["peak_call_ns"] = max(costs[policy]["peak_call_ns"], values["ns"])
                    require(service["service_ns"]+service["setup_ns"] <= row["reports"]["priced"]["ns"],
                            "Physical price omits charged calls")
                totals.append(dict(archive=str(archive), services=len(cases), replica=replica, stats=stats, costs=costs))
        require(next(stream, None) is None, "Extra price records")
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("archives", type=Path, nargs="+")
    parser.add_argument("--version", type=int, choices=[2, 3], default=2)
    args = parser.parse_args()
    print(json.dumps(audit(args.path, args.archives, args.version), sort_keys=True))
