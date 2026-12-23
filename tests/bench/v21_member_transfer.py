"""Verify actual guard calls, target bindings and prices on a separate game prefix."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v20_target_audit import require
from tests.bench.v14_construction_process import components
from tests.bench.v21_join_replay import digest, source_table
from tests.bench.v21_member_observer import proof_options


def decision_inputs(frame, ref):
    _, parts, _ = components(frame, False)
    color, area = min(parts, key=lambda p: (len(p[1]), min((y, x) for x, y in p[1])))
    support = sorted((x, y, color) for x, y in area)
    other = min((c for c, _ in parts if c != color), default=color)
    scope = ["visible-frame", ref, "components-exact", "color-support-"+digest(support), "before"]
    return scope, other


def guard_reference(frame, ref):
    scope, pigment = decision_inputs(frame, ref)
    target, edges, colors = source_table(frame, scope, 4)
    ends = {r for r, c in colors[0] if c == pigment}
    middles = {y for x, y in edges[0] if x == target}
    paths = [dict(nodes=(target, y, z), parents=(edges[0][target, y], edges[0][y, z], colors[0][z, pigment]))
             for y, z in edges[0] if y in middles and z in ends]
    if paths:
        verdict, roots = proof_options(dict(subject=target, pigment=pigment), dict(scope=scope, reads=paths),
                                       [target]*len(paths), None)
    else:
        verdict, roots = "disproven", set()
    parents = {tuple(sorted(set(p["parents"]))) for p in paths} if paths else {tuple(sorted((edges[1], colors[1])))}
    return scope, pigment, target, verdict, roots, parents


def inspect_game(public, report, model, swap):
    game = json.loads((public / "arc-source.json").read_bytes())["game_id"]
    require(game == report["game"], "Foreign public game")
    calls = iter(report["results"])
    previous = None
    log = []
    for f in sorted((public / "events").glob("*.json")):
        event = json.loads(f.read_bytes())
        require(event["before_ref"] == (previous[0]["event_id"] if previous else None), "Broken prefix")
        check_command_binding(public, event, game, previous=previous)
        if event["action"]["id"]:
            call = next(calls)
            parent, response = previous
            ref = parent["event_id"]
            if parent["action"]["id"]:
                check = json.loads((public / "checks" / (parent["command_ref"]+".json")).read_bytes())
                require(check["event_ref"] == ref, "Confirmation changed its owner")
                group = (check.get("repeat_confirmation") or {}).get("group")
            else:
                group = None
            require((call["before"], call["action"], call["id"], call["sequence"], call["group"])
                    == (ref, event["action"], event["command_ref"], event["sequence"], group), "Wrong command")
            scope, pigment, target, verdict, roots, parents = guard_reference(response["frame"][-1], ref)
            query = call["query"]
            require((query["scope"], query["target"], query["pigment"]) == (scope, target, pigment),
                    "Guard premise used the wrong component")
            require([x["hot"] for x in query["offers"]] == [False, True], "Missing guard arm")
            point = Counter()
            for offer in query["offers"]:
                hot, attempt, baseline = offer["hot"], offer["routed"], offer["direct"]
                require(offer["active"] == ((bool((len(log) + 1) % 2) != hot) != swap), "Guard order changed")
                work = attempt["work"]["handler"]
                require(work["consumer"] == "effect_condition" and baseline["route"] == "direct"
                        and all(v["verdict"] == v["result"]["verdict"] == verdict for v in (attempt, baseline)),
                        "Guard result differs from public reconstruction")
                if not group:
                    require(work["choice"] == "expired" and work["approval"] is None
                            and attempt["route"] == "direct", "Unknown group earned activation")
                    point["unconfirmed"] += 1
                else:
                    require(work["approval"] == model["approval"]["definition"]
                            and work["observer"] == model["program"]["definition"]
                            and work["values"] == [hot] and attempt["route"] == ("direct" if hot else "demand"),
                            "Unlicensed cross-frame reuse")
                if attempt["route"] == "demand":
                    physical = work["physical"]
                    require(physical["first"] == dict(name="adjacent-4", pattern=[target, None])
                            and physical["deliveries"] == 1 and attempt["result"]["witness"]
                            and (not roots or attempt["result"]["witness"] in roots), "Invalid guard proof")
                    require(tuple(attempt["roots"]) in parents, "Wrong or incomplete membership proof")
                    point["selected"] += 1
                    point["selected_direct_ns"] += baseline["ns"]
                    point["selected_route_ns"] += attempt["ns"]
                    point["slower"] += attempt["ns"] >= baseline["ns"]
                else:
                    require(baseline["result"] == attempt["result"], "Reference proof changed")
                point["calls"] += 1
                point[verdict] += 1
                point["observe_ns"] += work["observation_ns"]
                for arm, result in (("direct", baseline), ("routed", attempt)):
                    require(result["ns"] >= result["total_ns"] >= result["checks_ns"] > 0, "Wrong timing")
                    require(result["compile_ns"] >= result["recompile_ns"] >= 0, "Unpriced compilation")
                    point[arm+"_compile_ns"] += result["compile_ns"]
                    point[arm+"_ns"] += result["ns"]
                    point[arm+"_bytes"] += result["bytes"]
            log.append((group, point))
        previous = event, public_response(public, event)
    require(log and next(calls, None) is None, "Mismatched guard count")
    groups = defaultdict(list)
    for group, p in log:
        if group:
            groups[group].append(p["direct_ns"] - p["routed_ns"])
    values = [point for _, point in log]
    return dict(game=game, actions=len(log), windows=[sum(values[i:i+5], Counter()) for i in range(0, len(log), 5)],
                first=values[0], total=sum(values, Counter()), confirmation_groups=len(groups),
                ns_per_group=round(mean(mean(v) for v in groups.values())) if groups else None)


def verify(sources, ledger, data):
    permit = json.loads(ledger.read_bytes())["approval"]["full"]
    require(data["source"] == sha256(ledger.read_bytes()).hexdigest()
            and data["approval"] == permit["approval"]["definition"] and permit["program"]["fields"] == ["retained_term"],
            "Wrong observer")
    return [inspect_game(p, r, permit, data["swap"]) for p, r in zip(sources, data["result"], strict=True)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("result", type=Path)
    parser.add_argument("sources", nargs="+", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.sources, args.ledger, json.loads(args.result.read_bytes())), sort_keys=True))
