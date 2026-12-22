"""Compare a fixed-prefix three-arm native result with timing projections.

This consumes an already verified launch comparison. It independently binds
each response and replays each timing proposal, never conferring a right.
"""
import argparse
import json
from pathlib import Path

from scripts.check_v13_process import public_response, require
from scripts.v21_receipt_dimensions import encoded
from tests.bench.v21_native_motion import compare, ROLES
from tests.bench.v21_timing_prefix import recheck


def witness(public, run, report, split):
    require(report["game"] == run["game"], "Cross-game timing comparison")
    rows = {x["event"]: x for x in report["rows"]}
    frozen = None
    prior = []
    packets = sorted((json.loads(p.read_bytes()) for p in (public / "events").glob("*.json")),
                     key=lambda x: x["sequence"])
    for event, entry in zip(packets, run["events"], strict=True):
        ref = event["event_id"]
        a = event["action"]
        command = [a["id"], a.get("x", -1), a.get("y", -1)]
        require(event["sequence"] == entry["seq"] and command == entry["command"]
                and entry["event"] == ref and entry["blob"] == event["response_blob"],
                "Changed launch source")
        observation = public_response(public, event)
        visible = {k: observation[k] for k in ("frame", "game_id", "levels_completed", "state",
                                               "available_actions", "win_levels", "full_reset")}
        if entry["seq"] < split:
            prior.append((command, visible))
        if entry["seq"] == split:
            result = rows[ref]
            require(result["contract"]["previous"] == prior[-1][0], "Changed previous full command")
            frozen = dict(command=command, prior=prior, visible=visible, ticket=result["contract"],
                          measurement=result["judgment"])
    require(frozen and frozen["measurement"]["status"] == "measured", "Unmeasured divergence")
    return frozen


def evaluate(arms):
    a, b, c = arms
    require(a["prior"] == b["prior"] == c["prior"] and a["visible"] == c["visible"]
            and a["command"] == c["command"] != b["command"], "Not a matched, restored intervention")

    def writes(ticket, name):
        m = ticket[name]
        return ticket["pool"][m["endpoint"]-1] if m["endpoint"] is not None else None

    models = {}
    for i, name in enumerate(("cadence", "direct", "lag")):
        predicted = [writes(x["ticket"], name) for x in arms]
        require(predicted[0] == predicted[2], "Restoration changed timing prediction")
        scores = [x["measurement"]["endpoint"]["scores"][i] for x in arms]
        available = None not in predicted
        exact = available and all(not s["extra"] and not s["missing"] for s in scores)
        models[name] = dict(measured=available, differed=available and predicted[0] != predicted[1],
                            full_endpoint=exact, scores=scores,
                            origins=[x["measurement"]["origins"][i] for x in arms],
                            kinds=[x["ticket"][name]["kind"] for x in arms])
    require(not models["cadence"]["differed"] and not models["lag"]["differed"],
            "Unissued command leaked into an earlier-only prediction")
    different = a["visible"]["frame"][-1] != b["visible"]["frame"][-1]
    # A deterministic full prediction using only this common history
    # cannot produce both endpoints. This does not eliminate a partial
    # clock, a delayed component, hidden state or stochastic explanations.
    return dict(previous=a["prior"][-1][0], actions=[x["command"] for x in arms], models=models,
                unequal_endpoints=different, common_history_alone_insufficient=different,
                comparable_prefixes=1, independent_replications=0, control=False)


def compare_timing(comparison, reports, paths):
    result = compare(comparison["runs"])
    require(encoded(result) == encoded(comparison["result"]) and result["status"] == "confirmed_command_effect"
            and result["commands_and_frames_restored"], "Invalid motion comparison")
    split = result["first_split"]["sequence"]
    arms = []
    for key, path, report in zip(ROLES, paths, reports, strict=True):
        recheck(path, report)
        arms.append(witness(path, comparison["runs"][key], report, split))
    return dict(split=split, **evaluate(arms))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("comparison", type=Path)
    parser.add_argument("projection", type=Path)
    parser.add_argument("public", nargs=3, type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = compare_timing(json.loads(args.comparison.read_bytes()), json.loads(args.projection.read_bytes()), args.public)
    with args.output.open("x") as out:
        json.dump(result, out, indent=2)
    print(result["split"], result["actions"], result["unequal_endpoints"], result["models"]["direct"]["full_endpoint"])
