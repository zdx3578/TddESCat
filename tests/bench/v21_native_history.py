"""Check the native dispatch replay against the pre-integration freeze."""
import argparse
import json
from pathlib import Path

from scripts.v21_action_category import require


def checked(data, reference):
    rows = []
    costs = []
    for line in data.splitlines():
        if line.startswith("{"):
            rows.append(json.loads(line))
        elif line.startswith("action_cap "):
            costs.append(dict(field.split("=", 1) for field in line.split()[1:]))
        elif line.strip():
            raise ValueError("Unexpected native history record")
    require(len(rows) == 26 and len(costs) == 1, "Missing receipt rows or native cost")
    summary = rows.pop()
    require(summary.get("games") == len(rows) == 25 and all("game" in row for row in rows)
            and len({row["game"] for row in rows}) == 25,
            "Incomplete or duplicate game")
    require(all(r["forecasts"] == r["checked"] == 300 and r["rebuilt"] > 0 for r in rows)
            and summary["total"] == 7500, "Command or restoration count changed")
    for field in ("windows", "resets", "clicks", "isolated", "proposed_different"):
        require(sum(r[field] for r in rows) == summary[field], "Wrong public history count")
    require(sum(r["rebuilt"] for r in rows) == summary["restores"] and
            sum(r["restored_active"] for r in rows) == summary["restored_active"], "Wrong restore count")
    aggregate = summary["totals"]
    for row in rows:
        t = row["totals"]
        require(t.keys() == aggregate.keys() and all(type(c) is int and c >= 0 for c in t.values()) and
                t["hits"] + t["missed"] == t["changed"] and t["hits"] + t["wrong"] == t["predicted"]
                and t["exact_nonempty"] <= t["nonempty"] <= t["continuous"] <= row["checked"],
                "Inconsistent native game counts")
    for field, total in aggregate.items():
        require(total == sum(row["totals"][field] for row in rows), "Native counts disagree with game reports")
    old = reference["methods"]["generated"]
    aliases = {"predicted": "written", "exact_nonempty": "exact"}
    for field in ("continuous", "changed", "hits", "missed", "wrong", "nonempty", *aliases):
        require(aggregate[field] == old[aliases.get(field, field)], "Native totals differ from archived freeze")
    hits = aggregate["hits"]
    require(hits + aggregate["missed"] == aggregate["changed"] and
            hits + aggregate["wrong"] == aggregate["predicted"], "Inconsistent native edit costs")
    measures = {
        "recall": (hits, aggregate["changed"]),
        "precision": (hits, aggregate["predicted"]),
        "exact": (aggregate["exact_nonempty"], aggregate["nonempty"]),
    }
    require(all(den > 0 and 95*den <= 100*num <= 100*den for num, den in measures.values()),
            "A native batch missed the 95 percent gate")
    cap = costs[0]
    require(all(int(cap[key]) > 0 for key in (
        "distinct_covers", "distinct_equalizers", "native_quotients", "startup_ns", "bridge_ns")),
        "Missing original native work")
    for key, distinct in (("covers", "distinct_covers"), ("equalizers", "distinct_equalizers"),
                          ("quotient_blocks", "native_quotients")):
        require(int(cap[key]) >= int(cap[distinct]), "Invalid native operation multiplicity")
    return dict(counts=measures, rates={k: round(n*100/d, 5) for k, (n, d) in measures.items()}, cap=cap)


def review(logs, reference):
    results = {}
    for name in ("first", "second", "third", "joint"):
        results[name] = checked((logs / f"native-4-{name}.log").read_text(),
                                json.loads((reference / name / "review.json").read_bytes()))
    require(len({v["cap"]["versions"] for v in results.values()}) == 1, "Mixed native versions")
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", type=Path)
    parser.add_argument("reference", type=Path)
    args = parser.parse_args()
    print(json.dumps(review(args.logs, args.reference), indent=2, sort_keys=True))
