"""Identify the first route divergence on the same already issued guard queries."""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.v20_target_audit import require
from tests.bench.v21_member_session import audit_session


def issue_prices(record):
    out = {}
    for item in record["results"]:
        pairs = [r for r in item["activity"] if r["kind"] == "comparison"]
        source = item["query"]
        for offer in source["offers"]:
            actual = offer["result"]
            work = actual["work"]["handler"]
            prediction = work["estimate_ns"]
            event = item["sequence"]
            target = (event, offer["hot"])
            require(target not in out, "Repeated temperature or order")
            cost = work["observation_ns"]
            candidates = [r for r in pairs if r["price"]["route_ns"] == cost and r["route"] == actual["route"]
                          and r["choice"] == work["choice"] and r["input"]["target"] == source["target"]]
            # Ties in a timer are not evidence of a binding. Use the ordered
            # offers to require a unique mate in both directions.
            unique = len(candidates) == 1 and sum(
                s["result"]["work"]["handler"]["observation_ns"] == cost and
                s["result"]["route"] == actual["route"] for s in source["offers"]) == 1
            pair = candidates[0] if unique else None
            paid = pair["price"] if pair is not None else None
            net = paid["direct_ns"]-paid["demand_ns"]-paid["observe_ns"] if paid else None
            out[target] = dict(sequence=event, hot=offer["hot"], scope=source["scope"], action=item["action"],
                               before=item["before"], target=source["target"], pigment=source["pigment"],
                               route=actual["route"], result=actual["result"], roots=actual["roots"],
                               estimate_ns=prediction, observer=work["observer"], choice=work["choice"],
                               observation_ns=cost, net_ns=net, total_ns=actual["total_ns"])
    return out


def summary(report, ledger, issues):
    used = [r for r in issues.values() if r["route"] == "demand"]
    paired = [r for r in used if r["net_ns"] is not None]
    approved = [r for r in issues.values() if r["observer"] is not None]
    fields = ("sequence", "hot", "route", "observation_ns", "estimate_ns", "net_ns")
    require(len(used) == ledger["counts"].get("route_demand", 0), "Lost a delivered result")
    actual = sum(r["total_ns"] for r in issues.values())
    return dict(ns=report["ns"], compile_ns=report["compile_ns"], allocated=report["bytes"],
                calls=len(issues), true_calls=sum(r["result"]["verdict"] == "proven" for r in issues.values()),
                request_ns=actual, authorized=len(approved), served=len(used), incomparable=len(used)-len(paired),
                adverse=sum(r["net_ns"] < 0 for r in paired), local_ns=ledger["paired_local_ns"],
                check_ns=ledger["paid_check_ns"], paid_pairs=ledger["counts"].get("paid_pairs", 0),
                served_inclusions=ledger["counts"].get("component_served_inclusions", 0),
                first_use={k: used[0][k] for k in fields} if used else None)


def compare(public, original, edited):
    require(original.get("contact", 0) == edited.get("contact", 0), "Different probe selectors")
    require(original.get("component_key_version") == edited.get("component_key_version") == 1
            and original.get("exact_count") == edited.get("exact_count") == 1, "Different membership experiment")
    left, right = (audit_session(public, record) for record in (original, edited))
    old, new = map(issue_prices, (original, edited))
    require(list(old) == list(new), "Changed query order")
    same = ("action", "before", "scope", "target", "pigment")
    first = None
    changes = Counter()
    for key, a in old.items():
        b = new[key]
        require(all(a[k] == b[k] for k in same) and a["result"]["verdict"] == b["result"]["verdict"],
                "Rebound question or changed answer")
        if a["route"] == b["route"]:
            require((a["roots"], a["result"]) == (b["roots"], b["result"]), "Unstable support on identical route")
            changes["same"] += 1
        else:
            changes[a["route"]+"_to_"+b["route"]] += 1
            if first is None:
                first = dict(sequence=key[0], hot=key[1], original=a["choice"], edited=b["choice"])
    return dict(game=original["game"], contact=original.get("contact", 0), changes=changes, first_change=first,
                original=summary(original, left, old), edited=summary(edited, right, new))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("original", type=Path)
    parser.add_argument("edited", type=Path)
    parser.add_argument("public", nargs="+", type=Path)
    args = parser.parse_args()
    a, b = (json.loads(p.read_bytes()) for p in (args.original, args.edited))
    require(a["version"] == b["version"] == 1 and a["pair_version"] == b["pair_version"], "Protocol mismatch")
    for path, x, y in zip(args.public, a["results"], b["results"], strict=True):
        print(json.dumps(compare(path, x, y), sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
