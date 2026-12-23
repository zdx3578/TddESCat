"""Audit independent receipt groups, handler induction and past-only admission."""
import argparse
from collections import Counter
import json
from pathlib import Path

from scripts.check_v13_process import check_command_binding, public_response
from scripts.v20_target_audit import require
from tests.bench.v21_handler_replay import CONDITIONS, decide, reference_reply
from tests.bench.v21_join_replay import digest
from tests.bench.v21_member_observer import average, cells, learn_fields, sources
from tests.bench.v21_member_transfer import guard_reference


def stamped(row, field="definition"):
    body = row.copy()
    uid = body.pop(field)
    require(digest(body) == uid, "Changed membership " + field)
    return uid


def handler(activity):
    seed = activity["seed"]
    stamped(seed, "seal")
    p = seed["program"]
    uid = stamped(p)
    require(p["version"] == 1 and p["conditions"] == [CONDITIONS[0]] and p["plan"] == dict(
        insert="union", remove="dependent", close="reopen", measure="distinct"), "Changed proof rules")
    for count in range(4):
        for phase in ("end", "read", "wake", "gap"):
            require(decide(p["code"], CONDITIONS[0], count, phase) == reference_reply(0, count, phase),
                    "Handler returns the wrong truth value")
    for failure in activity["rejected"]:
        row = failure["witness"]
        expected = reference_reply(0, row["n"], row["phase"])
        require(failure["actual"] == decide(failure["code"], row["c"], row["n"], row["phase"]) != expected
                and expected == row["reply"], "Changed synthesis failure")
    return uid


def observer(activity, rows):
    program = activity["program"]
    stamped(program)
    fields = learn_fields(rows)
    initial = rows[0]
    require(len({r["group"] for r in rows}) >= 2 and program["source"] == sources(rows)
            and program["fields"] == fields and program["cells"] == cells(rows, fields)
            and program["through"] == max(r["order"] for r in rows) and activity["old"] == average(rows)
            and all(program[k] == initial[k] for k in ("caller", "family", "handler")),
            "Missing or future observer inputs")
    return program


def admission(activity, program, rows, seed):
    approved = activity["approval"]
    stamped(approved)
    trained = [c["key"] for c in program["cells"] if c["ns"] > 0]
    verified = [c for c in cells(rows, program["fields"]) if c["ns"] > 0 and c["key"] in trained]
    require(verified and approved["approved"] == verified and approved["observer"] == program["definition"]
            and len({r["group"] for r in rows}) >= 2 and approved["source"] == sources(rows)
            and approved["roots"] == sources([seed]) and approved["through"] == max(r["order"] for r in rows)
            and all(r["order"] > program["through"] and r["group"] not in {s["group"] for s in program["source"]}
                    for r in rows), "Unverified membership permit")
    return approved


def inspect_use(choice, route, values, approval, program, group, seq):
    if approval is None:
        require(route == "direct" and choice != "demand", "Unlicensed route")
        return
    groups = {s["group"] for s in program["source"] + approval["source"] + approval["roots"]}
    eligible = group and group not in groups and seq > approval["through"]
    cell = next((c for c in approval["approved"] if c["key"] == values), None)
    require((choice == "demand") == bool(eligible and cell) and route == (
        "demand" if choice == "demand" else "direct"), "Route contradicts the frozen cell")


def compare(activity, trial, verdict, step):
    r = trial["price"]
    require(all(trial[k] == activity[k] for k in trial) and activity["demand_first"] == bool(step % 2)
            and r["equivalent"] and r["direct_ns"] == activity["direct"]["ns"]
            and r["demand_ns"] == activity["pull"]["ns"] and r["observe_ns"] >= 0
            and activity["ns"] >= r["direct_ns"] + r["demand_ns"]
            and activity["direct"]["result"]["verdict"] == activity["pull"]["result"]["verdict"] == verdict,
            "Paired comparison changed results, order or price")
    return r


def audit_session(public, report):
    game = json.loads((public / "arc-source.json").read_bytes())["game_id"]
    require(game == report["game"], "Changed source")
    items = iter(report["results"])
    previous = group = seed = uid = program = approval = None
    discovery, validation, audit = [], [], []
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
            d, q = item["decision"], item["query"]
            stamped(d, "seal")
            require(d["before"] == ref and d["sequence"] == item["sequence"] and d["handler"] == uid
                    and d["origin"] == (sources([seed])[0] if seed else None), "Publication has the wrong time")
            scope, pigment, target, verdict, roots, proof_sets = guard_reference(response["frame"][-1], ref)
            require((q["scope"], q["target"], q["pigment"]) == (scope, target, pigment), "Wrong pre-action input")
            require([o["hot"] for o in q["offers"]] == [False, True], "Missing use")
            count = Counter()
            for offer in q["offers"]:
                out = offer["result"]
                work = out["work"]["handler"]
                require(work["consumer"] == "effect_condition" and out["verdict"] == out["result"]["verdict"] == verdict
                        and out["ns"] >= out["total_ns"] >= out["checks_ns"] > 0, "Incorrect guard")
                inspect_use(work["choice"], out["route"], work["values"], approval, program, group, parent["sequence"])
                if out["route"] == "demand":
                    require(work["approval"] == approval["definition"] and work["observer"] == program["definition"]
                            and work["definition"] == uid and tuple(out["roots"]) in proof_sets
                            and (not roots or out["result"]["witness"] in roots), "Invalid handler evidence")
                count["route_" + out["route"]] += 1
                count["eligible"] += 1
                count["observation_ns"] += work["observation_ns"]
                count["execution_ns"] += work["execution_ns"]
            require(all(d["counters"][k] == v for k, v in count.items()), "Wrong consumer costs")
            trials = iter(d["trials"])
            for a in item["activity"]:
                if a["kind"] == "comparison":
                    r = compare(a, next(trials), verdict, observed["pairs"])
                    require(r["order"] == parent["sequence"] > seed["order"] and r["family"] == a["input"]["family"]
                            and r["handler"] == uid and r["group"] == group != seed["group"] and r["event"] == ref
                            and r["features"] == a["input"]["fields"], "Mismatched counterfactual")
                    phase = a["input"]["phase"]
                    if observed["pairs"]:
                        (discovery if phase == "discovery" else validation if phase == "validation" else audit).append(r)
                    observed["pairs"] += 1
                    if phase == "ready":
                        require(approval and r["order"] > approval["through"], "Future validation")
                        delta = r["direct_ns"] - r["demand_ns"] - r["observe_ns"]
                        count["missed"] += int(delta > 0 and a["route"] != "demand")
                        count["mistaken"] += int(delta <= 0 and a["route"] == "demand")
                        count["selected_saving_ns"] += delta if a["route"] == "demand" else 0
                elif a["kind"] == "generation":
                    require(seed is None and group and verdict != "unknown_truth", "Spurious handler generation")
                    seed, uid = a["seed"], handler(a)
                    require((seed["event"], seed["group"], seed["order"], seed["settlement"]) ==
                            (ref, group, parent["sequence"], event["event_id"]), "Changed handler source")
                elif a["kind"] == "observer":
                    program = observer(a, discovery)
                elif a["kind"] == "admission":
                    approval = admission(a, program, validation, seed)
                elif a["kind"] == "retired":
                    approval = None
                else:
                    require(a["kind"] == "settlement" and a["event"] == event["event_id"]
                            and a["sequence"] == event["sequence"], "Unknown activity")
            require(next(trials, None) is None and item["activity"][-1]["kind"] == "settlement", "Unsettled trial")
            require((item["restart"] is not None) == (len(points) == 5), "Wrong restart")
            observed.update(count)
            points.append(count)
            check = json.loads((public / "checks" / (item["id"] + ".json")).read_bytes())
            require(check["event_ref"] == event["event_id"], "Changed confirmation")
            group = (check.get("repeat_confirmation") or {}).get("group")
        else:
            group = None
        previous = (event, public_response(public, event))
    require(next(items, None) is None and observed["pairs"] == report["totals"].get("paid_pairs", 0)
            and observed["eligible"] == report["counts"]["member_request"] == 2 * len(points),
            "Missing or duplicate consumption")
    windows = []
    for i in range(0, len(points), 5):
        win = Counter()
        for point in points[i:i+5]:
            win.update(point)
        windows.append(dict(start=i+1, end=min(i+5, len(points)), **win))
    return dict(game=game, actions=len(points), discovery=len(discovery), validation=len(validation), audit=len(audit),
                totals=report["totals"], observed=observed, windows=windows)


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
