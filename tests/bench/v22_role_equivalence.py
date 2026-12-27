"""Compare full fixed-prefix service inventories, including duplicate suppliers."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import argparse
import gzip
import json


def ordinary(row):
    """Subtract only the measured additional protocol work and variable id digits."""
    work = row["work"]
    calls = work.get("translation_calls", 0)
    wire = {}
    digits = work.get("transport_digits", 0)
    if type(calls) is not int or calls < 0 or calls > row["calls"] or type(digits) is not int or digits < 0:
        raise ValueError("invalid translated calls")
    for field in ("sent", "received"):
        extra = work.get("translation_"+field, 0)
        if type(extra) is not int or not calls <= extra <= row[field]-digits or not calls and extra:
            raise ValueError("invalid translated traffic")
        wire[field] = row[field]-extra-digits
    return dict(calls=row["calls"]-calls, **wire)


def compare(directory1, directory2):
    files = [directory1/"ledger.jsonl.gz", directory2/"ledger.jsonl.gz"]
    names = ("fresh" if directory1.name == "fresh" else "dense", "restricted")
    costs = [Counter(), Counter()]
    by_action = {kind: Counter() for kind in range(1, 8)}
    seen = set()
    with gzip.open(files[0]) as a, gzip.open(files[1]) as b:
        for x, y in zip(map(json.loads, a), map(json.loads, b), strict=True):
            key = x["game"], x["step"]
            if key in seen:
                raise ValueError(f"duplicate prefix {key}")
            seen.add(key)
            for field in ("game", "step", "action", "comparable", "matched_hits", "offers"):
                if x[field] != y[field]:
                    raise ValueError(f"{field} differs at {key}")
            if names[0] == "fresh":
                if ordinary(x) != ordinary(y):
                    raise ValueError(f"ordinary service traffic differs at {key}")
                for k in ("calls", "sent", "received"):
                    if x["work"].get("translation_"+k, 0) < y["work"].get("translation_"+k, 0):
                        raise ValueError(f"extra translated work at {key}")
            for cost, row in zip(costs, (x, y), strict=True):
                for k in ("elapsed_ns", "calls", "sent", "received"):
                    cost[k] += row[k]
                cost.update(row["work"])
            for offer in x["offers"]:
                by_action[offer["command"][0]].update(proposed=1, repeated=offer["repeated"],
                                                        moved=offer["translated"], refined=offer["refined"])
            if x["comparable"]:
                by_action[x["action"][0]].update(coinciding=len(x["matched_hits"]),
                                                  all_hit=sum(x["matched_hits"]))
    if len(seen) != 1250 or len({g for g, _ in seen}) != 25:
        raise ValueError("incomplete fixed replay")
    for path, folder, cost in zip(files, (directory1, directory2), costs, strict=True):
        stats = json.loads((folder/"summary.json").read_bytes())["totals"]
        if any(stats.get(k, 0) != v for k, v in cost.items()):
            raise ValueError("summary disagrees with prefix ledger")
        cost.update(compressed=path.stat().st_size)
    if names[0] == "fresh":
        full, delta = costs
        for key in ("calls", "sent", "received"):
            if delta[key] > full[key]:
                raise ValueError(f"more service traffic {key}")
        for key in ("projection_queries", "projection_coordinates", "fits", "preimages", "examples"):
            if full[key] != delta[key]:
                raise ValueError(f"changed response task {key}")
        for total, measured in (("projection_queries", "projection_executed"),
                                ("projection_coordinates", "projection_needed")):
            if not (full[total] == full[measured] > delta[measured] > 0):
                raise ValueError("no measured saving")
        if not (0 < delta["confirmed"] <= delta["predicted"] and delta["avoided"] > 0):
            raise ValueError("unverified prediction")
    return dict(prefixes=len(seen), services=by_action, costs=dict(zip(names, costs, strict=True)),
                sha256={name: sha256(path.read_bytes()).hexdigest() for name, path in zip(names, files, strict=True)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dense", type=Path)
    parser.add_argument("restricted", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.dense, args.restricted), indent=2))
