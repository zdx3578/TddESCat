"""Audit independent receipt groups, handler induction and past-only admission."""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v20_target_audit import require
from scripts.v21_membership import MembershipAudit
from scripts.v21_membership_refinement import check_input_header
from tests.bench.v21_member_transfer import guard_reference


def audit_session(public, report):
    game = json.loads((public / "arc-source.json").read_bytes())["game_id"]
    require(game == report["game"], "Changed source")
    items = iter(report["results"])
    previous = group = None
    review = report.get("review", 0)
    revision = report.get("revision", 0)
    ledger = MembershipAudit(dict(member_observer_version=1, confirmation_source_version=2,
                                  member_review_version=review, member_revision_version=revision,
                                  member_checkpoint_version=revision, member_pair_version=revision))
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
                require(not original["uses"] and not original["trials"], "Premature review")
                settlement, = (a for a in item["activity"] if a["kind"] == "settlement")
                d, _ = ledger.checked_window(event, original, settlement)
            else:
                d = original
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
                if out["route"] == "demand":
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
            require(len(d["uses"]) == len({(o["result"]["route"], o["result"]["work"]["handler"]["choice"])
                                          for o in q["offers"]}), "Unrecorded route")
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
        require(result["counts"]["review_eligible"] == observed["eligible"]
                and result["counts"]["review_demand"] == observed["route_demand"], "Missing receipt-only use")
    return dict(game=game, **result)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("report", type=Path)
    p.add_argument("public", nargs="+", type=Path)
    args = p.parse_args()
    report = json.loads(args.report.read_bytes())
    require(report["version"] == 1, "Unknown session")
    results = [audit_session(public, game) for public, game in zip(args.public, report["results"], strict=True)]
    print(json.dumps(results, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
