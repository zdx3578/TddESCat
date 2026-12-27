"""Reopen the exact private ports and cuts from a completed read audit, for timing only."""
import json
from pathlib import Path
import sys

from scripts.v21_effect_invention import digest, require
from scripts.v21_read_generation import compare_read_use, read_cases, unedited


def capture(public, report):
    source = json.loads((public / "arc-source.json").read_bytes())["game_id"]
    require(report["game"] == source, "Foreign game")
    costs = report["read_generation_comparisons"]
    grants, seen = {}, set()
    requests = {u["event"]: u for u in costs["applications"]}
    require(len(requests) == len(costs["applications"]), "Repeated application")
    if not requests:
        require(costs["charged"] == 0, "Untraced uses")
        return
    for path in sorted((public / "checks").glob("*.json")):
        check = json.loads(path.read_bytes())
        generation = (check.get("effect_invention") or {}).get("generation") or {}
        packet = generation.get("read_generation")
        if not packet:
            continue
        event = check["event_ref"]
        require(event == packet["scope"]["events"][-1] and path.stem == event.split("-")[-1], "Wrong source")
        if packet["proof"] and packet["questions"]:
            use = requests.pop(event)
            grant = grants[packet["proof"]]
            require(event not in seen and grant["through"] < packet["order"], "Premature read grant")
            seen.add(event)
            parent = grants[grant["prior"]]["program"] if grant["prior"] else unedited()
            routes = []
            accepted = {row["definition"]: row["path"]["route"] for row in generation["accepted"]}
            for decision in generation["paths"]:
                route = accepted.get(decision.get("definition"), decision)
                if route.get("transport", {}).get("status") != "candidate":
                    routes.append(route)
            traces = []
            read_cases(grant["program"], packet["scope"], packet["order"], routes, traces=traces)
            require(use == compare_read_use(list(grants.values()), grant, packet, routes, traces),
                    "Different generator, task or budget")
            for pair, trace in zip(use["pairs"], traces, strict=True):
                require(pair["status"] != "incomplete", "Partial comparison")
                rounds = []
                for row, (q, _, _) in zip(pair["rounds"], trace, strict=True):
                    rounds.append(dict(q=q, **{k: row[k] for k in
                                              ("question", "parent", "child", "parent_limit", "child_limit")}))
                yield dict(game=source, event=event, grant=grant["definition"], order=packet["order"],
                           position=pair["position"], route=pair["route"], parent=parent, child=grant["program"],
                           trace=not packet["shared"], rounds=rounds)
        if packet["decision"]["status"] == "verified":
            grant = packet["decision"]["result"]["grant"]
            ref = grant["definition"]
            require(ref not in grants and grant["through"] == packet["order"] and
                    ref == digest({k: v for k, v in grant.items() if k != "definition"}), "Wrong grant")
            grants[ref] = grant
    require(not requests and list(grants) == report["read_generation"]["grants"], "Missing generator source")


def main(captures, reports, output):
    records = []
    for path in sorted(reports.glob("*.jsonl")):
        data = json.loads(path.read_bytes())
        panel = list(capture(captures / path.stem / path.stem / "public", data))
        require(len(panel) == data["read_generation_comparisons"]["charged"], "Wrong number of requests")
        records.extend(panel)
    require(records, "No observed applications")
    with output.open("x") as stream:
        json.dump(records, stream, ensure_ascii=False, separators=(",", ":"))
    print("read problems", len(records), "rounds", sum(len(r["rounds"]) for r in records))


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
