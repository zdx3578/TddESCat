"""Test one changed round decision at a time in fresh official HTTP sessions."""
import argparse
import json
from pathlib import Path

from scripts.v14_public_prefix import ordered_event_paths, public_blob
from scripts.v14_public_validation import read_diagnostic_report
from scripts.v18_public_pair import installed_source, selected_public
from scripts.v20_target_audit import load, require
from scripts.v21_native_report import visual_response
from scripts.v21_public25 import SUITE, inspect_case
from scripts.v21_round_probe import probe
from tddesc_tools.run import read_task, runtime_paths
from tests.bench.check_public25 import source_manifest
from tests.bench.v19_spatial_probe import digest, episode, projection

ROOT = SUITE.parents[2]


def source_hashes():
    return {str(path.relative_to(ROOT)): digest(path.read_bytes()) for path in (
        Path(__file__).resolve(), ROOT / "scripts/v21_round_probe.py", ROOT / "tests/bench/v19_spatial_probe.py")}


def dispatch(execute, before, action, decision):
    number = action["id"]
    require(type(number) is int and 1 <= number <= 7 and before["state"] == "NOT_FINISHED"
            and number in before["available_actions"], "Unavailable command in fresh session")
    require(set(action) == ({"id", "x", "y"} if number == 6 else {"id"}), "Invalid command parameters")
    point = {k: action[k] for k in ("x", "y")} if number == 6 else None
    return execute(number, decision, coordinates=point)


def check_prefix(raw, expected):
    require(projection(raw) == projection(expected), "Public replay diverged before the intervention")


def pixel_changes(before, after):
    if len(before) != len(after) or any(len(a) != len(b) for a, b in zip(before, after)):
        return None
    return sum(x != y for a, b in zip(before, after) for x, y in zip(a, b))


def one_arm(runtime, games, path, game, prefix, target, action, decision, *, original):
    with episode(runtime, games, path, game) as (raw, execute):
        check_prefix(raw, prefix[0][1])
        first = json.loads(raw)["frame"][-1]
        for event, expected in prefix[1:]:
            raw = dispatch(execute, json.loads(raw), event["action"], event["dispatch"]["decision_sha256"])
            check_prefix(raw, expected)
        before = json.loads(raw)
        raw = dispatch(execute, before, action, decision)
        if original:
            require(projection(raw) == projection(target), "Original command result did not reproduce")
        after = json.loads(raw)
    return dict(command=action, decision_sha256=decision,
                requests_sha256=digest((path / "public/requests.jsonl").read_bytes()),
                response_sha256=digest(raw), frames=len(after["frame"]), state=after["state"],
                frames_sha256=digest(json.dumps(after["frame"], separators=(",", ":")).encode()),
                pixels_from_previous=pixel_changes(before["frame"][-1], after["frame"][-1]),
                pixels_from_reset=pixel_changes(first, after["frame"][-1]),
                levels=after["levels_completed"], gain=after["levels_completed"] - before["levels_completed"],
                visual=visual_response(dict(action=action), before, after)), after


def compare_results(a, b):
    return dict(same_frames=a["frame"] == b["frame"], same_final=a["frame"][-1] == b["frame"][-1],
                same_menu=sorted(a["available_actions"]) == sorted(b["available_actions"]),
                same_state=a["state"] == b["state"], level_difference=b["levels_completed"] - a["levels_completed"])


def run(capture, bundle, output):
    runner = source_hashes()
    suite = read_task(SUITE)
    games = bundle / "environment_files"
    official = source_manifest(bundle / "offline_public_games_manifest.json", games, suite["game_ids"])
    identity = load(capture / "identity.json")
    game = identity["game"]
    require(game in official["games"], "Game is outside the public suite")
    source = installed_source(official, game)
    report = inspect_case(capture, game)
    public = selected_public(capture, identity, read_diagnostic_report(capture)["environment_run"])
    require(load(public / "arc-source.json") == source, "Different official source or toolkit")
    require(not output.is_relative_to(capture) and not output.is_relative_to(bundle), "Use a separate output")
    ranking = probe(public)
    changed = [item for item in ranking["comparisons"] if item["changed"]]
    events = [load(path) for path in ordered_event_paths(public)]
    require(events[0]["action"] == {"id": 0} and all(e["action"]["id"] for e in events[1:])
            and len(events) == report["actions"] + 1, "Expected a single uninterrupted episode")
    output.mkdir(parents=True)
    runtime = runtime_paths(ROOT)
    comparisons = []
    # Use only verified public receipts. Each arm gets its own server and scorecard.
    receipts = []
    for row in changed:
        step = row["step"]
        target = events[step]
        require(row["event"] == target["event_id"] and row["actual"]["action"] == target["action"]
                and row["decision_sha256"] == target["dispatch"]["decision_sha256"]
                and row["selected_added"] and row["hypothetical"]["reason"] == "probe_blocked_query",
                "Wrong intervention or action identity")
        while len(receipts) <= step:
            event = events[len(receipts)]
            receipts.append((event, public_blob(public, event["response_blob"])))
        frozen = json.dumps(row, sort_keys=True).encode()
        (output / f"{step}-comparison.json").write_bytes(frozen)
        args = (game, receipts[:step], receipts[step][1])
        baseline, a = one_arm(runtime, games, output / f"{step}-actual", *args,
                              target["action"], row["decision_sha256"], original=True)
        intervention, b = one_arm(runtime, games, output / f"{step}-alternative", *args,
                                  row["hypothetical"]["action"], digest(frozen), original=False)
        comparisons.append(dict(event=row["event"], step=step, matched_prefix_actions=step - 1,
                                actual=baseline, alternative=intervention, **compare_results(a, b)))
    require(source_hashes() == runner, "Intervention sources changed during execution")
    result = dict(scope="fresh_official_single_step_interventions_only", source=source,
                  capture_commit=report["commit"], event_chain_sha256=report["event_chain_sha256"],
                  runner_sources=runner, replayed_arms=2 * len(comparisons),
                  ordinary_including_replays=2 * sum(r["step"] for r in comparisons), comparisons=comparisons)
    (output / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.capture.resolve(), args.bundle.resolve(), args.output.resolve()), indent=2))
