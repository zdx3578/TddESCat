"""Audit independent receipt groups, handler induction and past-only admission."""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v20_target_audit import require
from scripts.v21_membership import MembershipAudit
from scripts.v21_membership_refinement import check_input_header
from tests.bench.v21_join_replay import source_table
from tests.bench.v21_member_transfer import decision_inputs, guard_reference


def count_reference(frame, ref, contact=False):
    scope, pigment = decision_inputs(frame, ref)
    subject, (edges, a), (colors, b) = source_table(frame, scope, 4)
    valid = {r for r, _ in colors}
    require(all(u in valid and v in valid for u, v in edges), "Foreign key outside declared component range")
    if contact:
        adjacent = {v for u, v in edges if u == subject}
        own, = (c for u, c in colors if u == subject)
        pigment = min((c for u, c in colors if u in adjacent), default=own)
    members = {v: (uid, colors[v, pigment]) for (u, v), uid in edges.items()
               if u == subject and (v, pigment) in colors}
    targets = {uid for (u, _), uid in colors.items() if u == subject}
    require(len(targets) == 1, "Expected the original monochrome support")
    expected = "proven" if len(members) == 1 else "disproven"
    return scope, pigment, subject, expected, ({a, b}, targets, members)


def verify_count_proof(result, obligations):
    closure, domain, members = obligations
    roots = set(result["roots"])
    counts = result["work"]["handler"]["physical"]["counts"]
    require(counts["open"] == 0 and counts["duplicates"] == 0 and bool(result["result"]["witness"]),
            "Missing count or completion evidence")
    # Even zero requires an independent witness for the requested
    # group as well as both complete sources.
    # The first match is final only at exhaustion. A second different
    # member is already a decisive reason to reject exact cardinality one.
    used = [pair for pair in members.values() if set(pair) <= roots]
    require(len(used) == min(2, len(members)) == counts["distinct"]
            and len(result["roots"]) == len(roots) and roots == closure | domain | {r for pair in used for r in pair}
            and counts["exceeded"] == int(len(members) > 1) and counts["outputs"] == int(len(members) == 1),
            "Incorrect early stop or lost count proof")


def audit_session(public, report):
    game = json.loads((public / "arc-source.json").read_bytes())["game_id"]
    require(game == report["game"], "Changed source")
    items = iter(report["results"])
    previous = group = None
    review = report.get("review", 0)
    revision = report.get("revision", 0)
    count_query = report.get("exact_count", 0)
    keys = report.get("component_key_version", 0)
    contact = report.get("contact", 0)
    require(type(contact) is int and contact in (0, 1) and (not contact or keys == 1),
            "Invalid contact-colour experiment")
    require(type(count_query) is int and count_query in (0, 1) and (not keys or count_query)
            and (not count_query or review == revision == 1), "Unsupported count probe")
    ledger = MembershipAudit(dict(member_observer_version=1, confirmation_source_version=2,
                                  member_review_version=review, member_revision_version=revision,
                                  member_checkpoint_version=revision, member_pair_version=revision,
                                  component_key_version=keys), public if count_query else None)
    observed = Counter()
    points = []
    for path in sorted((public / "events").glob("*.json")):
        event = json.loads(path.read_bytes())
        check_command_binding(public, event, game, previous=previous)
        if event["action"]["id"]:
            parent, response = previous
            ref = parent["event_id"]
            item = next(items)
            require((item["before"], item["action"], item["sequence"], item["id"], item["group"])
                    == (ref, event["action"], event["sequence"], event["command_ref"], group), "Wrong command")
            original, q = item["decision"], item["query"]
            if review:
                require(bool(original["uses"]) if count_query else not original["uses"] and not original["trials"],
                        "Wrong timing of guard measurement")
                settlement, = (a for a in item["activity"] if a["kind"] == "settlement")
                d, _ = ledger.checked_window(event, original, settlement)
            else:
                d = original
            if count_query:
                scope, pigment, target, verdict, obligations = count_reference(response["frame"][-1], ref, contact)
            else:
                scope, pigment, target, verdict, roots, proof_sets = guard_reference(response["frame"][-1], ref)
            require((q["scope"], q["target"], q["pigment"]) == (scope, target, pigment), "Wrong pre-action input")
            require([o["hot"] for o in q["offers"]] == [False, True], "Missing use")
            count = Counter()
            for offer in q["offers"]:
                out = offer["result"]
                work = out["work"]["handler"]
                require(work["consumer"] == "effect_condition" and out["verdict"] == out["result"]["verdict"] == verdict
                        and out["ns"] >= out["total_ns"] >= out["checks_ns"] > 0, "Incorrect guard")
                require(any(u["route"] == out["route"] and u["choice"] == work["choice"]
                            and u["observer"] == work["observer"] and u["approval"] == work["approval"]
                            and u["definition"] == work["definition"] for u in d["uses"]), "Lost handler definition")
                if out["route"] == "demand" and count_query:
                    verify_count_proof(out, obligations)
                elif out["route"] == "demand":
                    require(tuple(out["roots"]) in proof_sets
                            and (not roots or out["result"]["witness"] in roots), "Invalid handler evidence")
                count["route_" + out["route"]] += 1
                count["eligible"] += 1
                count["observation_ns"] += work["observation_ns"]
                count["execution_ns"] += work["execution_ns"]
            require(all(d["counters"][k] == v for k, v in count.items()), "Wrong consumer costs")
            for a in item["activity"]:
                if a["kind"] == "comparison":
                    require(a["direct"]["result"]["verdict"] == verdict, "Wrong comparison truth")
                    if revision:
                        require(a["input"]["rights"] == ["adjacent-4", "color-4"] and a["input"]["scope"] == scope
                                and check_input_header(public, ledger.header_cache, a["input"]),
                                "Missing or changed numerical input header")
                    observed["pairs"] += 1
                if a["kind"] == "generation":
                    require(a["seed"]["event"] == ref and group and verdict != "unknown_truth",
                            "Wrong first public observation")
            for u in d["uses"]:
                require(u["event"] == ref and u["target"] == target and u["scope"] == scope
                        and u["observed"] == verdict, "First consumer cannot be reconstructed")
            expected = {(o["result"]["route"], o["result"]["work"]["handler"]["choice"],
                         i if keys and o["result"]["route"] == "demand" else None)
                        for i, o in enumerate(q["offers"])}
            require(len(d["uses"]) == len(expected), "Unrecorded route")
            require((item["restart"] is not None) == (len(points) == 5), "Wrong restart")
            observed.update(count)
            points.append(count)
            check = json.loads((public / "checks" / (item["id"] + ".json")).read_bytes())
            require(check["event_ref"] == event["event_id"], "Changed confirmation")
            ledger.verify(event, original, group, parent, activity=item["activity"])
            group = (check.get("repeat_confirmation") or {}).get("group")
        else:
            group = None
        previous = (event, public_response(public, event))
    require(next(items, None) is None and observed["pairs"] == report["totals"].get("paid_pairs", 0)
            and observed["eligible"] == report["counts"]["member_request"] == 2 * len(points),
            "Missing or duplicate consumption")
    result = ledger.report()
    require(result["counts"]["eligible"] == observed["eligible"], "Wrong command-level ledger")
    if review:
        require(result["counts"]["review_eligible"] == (0 if count_query else observed["eligible"])
                and result["counts"]["review_demand"] == (0 if count_query else observed["route_demand"]),
                "Changed receipt consumption")
    if keys:
        for side in ("trial", "served"):
            name = f"component_{side}_"
            counts = result["counts"]
            require(counts.get(name+"rebound", 0) == counts.get(name+"inclusions", 0)
                    and not counts.get(name+"unverified", 0), "Missing independent source reconstruction")
    return dict(game=game, **result)


def compare_count_sessions(public, old, new):
    require(old.get("component_key_version") == 0 and new.get("component_key_version") == 1
            and old.get("exact_count") == new.get("exact_count") == 1, "Different count tasks")
    baseline, candidate = [audit_session(public, g) for g in (old, new)]
    stats = Counter()
    for row, changed in zip(old["results"], new["results"], strict=True):
        for key in ("action", "id", "sequence", "before"):
            require(row[key] == changed[key], "Changed input order")
        for a, b in zip(row["query"]["offers"], changed["query"]["offers"], strict=True):
            left, right = a["result"], b["result"]
            require(a["hot"] is b["hot"] and left["verdict"] == right["verdict"], "Unequal result")
            stats["calls"] += 1
            if left["route"] == right["route"]:
                require(left["result"] == right["result"] and left["roots"] == right["roots"],
                        "Inclusion changed proof or evidence")
                stats["identical_evidence"] += 1
            else:
                stats["different_route"] += 1
        groups = [[e for e in r["activity"] if e["kind"] == "comparison"] for r in (row, changed)]
        by_key = []
        for group, name in zip(groups, ("reference", "candidate"), strict=True):
            inputs = {}
            for entry in group:
                x = entry["input"]
                key = (x["event"], x["term"], tuple(x["scope"]), x["target"], x["caller"], tuple(x["rights"]))
                inputs.setdefault(key, []).append(entry)
                stats[name+"_paid"] += 1
                stats[name+"_examined"] += entry["pull"]["work"]["handler"]["examined"]
            by_key.append(inputs)
        for key in by_key[0].keys() & by_key[1].keys():
            for a, b in zip(by_key[0][key], by_key[1][key]):
                require(all(a[k]["result"] == b[k]["result"] for k in ("direct", "pull")),
                        "Rebuilt comparison changed evidence")
                stats["common_paid"] += 1
    return dict(game=old["game"], compare=stats, baseline=baseline, candidate=candidate)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--compare-count", type=Path)
    p.add_argument("report", type=Path)
    p.add_argument("public", nargs="+", type=Path)
    args = p.parse_args()
    report = json.loads(args.report.read_bytes())
    require(report["version"] == 1, "Unknown session")
    if args.compare_count:
        old = json.loads(args.compare_count.read_bytes())
        require(old["version"] == report["version"] and old["pair_version"] == report["pair_version"],
                "Incompatible comparison arms")
        results = [compare_count_sessions(public, base, game)
                   for public, base, game in zip(args.public, old["results"], report["results"], strict=True)]
    else:
        results = [audit_session(public, game) for public, game in zip(args.public, report["results"], strict=True)]
    print(json.dumps(results, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
