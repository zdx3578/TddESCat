"""Reissue both sides of every projection-induced change from a verified SDK prefix."""
import argparse
from collections import Counter
import gzip
from importlib.metadata import version
import json
import logging
from pathlib import Path
import sys
import tomllib

from arc_agi import Arcade, OperationMode
import numpy as np


def verify_conflicts(native, reference, games, mode):
    # Online native captures use the one-based suite position. Offline replay
    # records the archival name. No other field may change, including order.
    with native.open() as original, reference.open() as local:
        if next(original) != next(local):
            raise ValueError("conflict schema mismatch")
        counts = 0
        for record in original:
            identity, rest = record.split("\t", 1)
            if mode == "live":
                index = int(identity)
                if not 1 <= index <= len(games):
                    raise ValueError("unknown ordinal")
                identity = games[index - 1]
            if next(local, None) != identity + "\t" + rest:
                raise ValueError("native / independent conflict mismatch")
            counts += 1
        if not counts or next(local, None) is not None:
            raise ValueError("empty or truncated conflict log")
        return counts


def select_trials(data, inputs, stream, game, steps, mode, stats):
    from v21_cap_routes import read_routes, events
    from v21_adjacent_interventions import require

    prior = None
    cases = []
    sequence = 0
    for event in events(data):
        if event["kind"] == "receipt":
            prior = event["value"]["frame"][-1]
        if event["kind"] != "dispatch":
            continue
        sequence += 1
        require(sequence == event["number"], "non-contiguous source commands")
        dispatch = event["value"]
        captured = dispatch["route"]
        menu = list(map(tuple, captured["commands"]))
        choices = read_routes(stream, game, sequence, menu, prior)
        full, target, scores = choices["full"]
        if mode == "live":
            require(full == tuple(dispatch["action"]) and target == list(map(tuple, captured["target"]))
                    and scores == list(map(tuple, captured["scores"])), "frozen choice differs from live")
        stats["issued"] += 1
        for key in ("no_revision", "no_frame", "veto_only"):
            command, goals, ranks = choices[key]
            stats[key + "_command_changes"] += command != full
            stats[key + "_goal_changes"] += goals != target
            stats[key + "_rank_changes"] += ranks != scores
        alternate, other_targets, control_scores = choices["veto_only"]
        if full != alternate:
            require(set((full, alternate)) <= set(menu), "missing candidate")
            cases.append(dict(game=game, step=sequence, source_sha256=inputs[game],
                              full=full, veto_only=alternate, issued=dispatch["action"], menu=menu,
                              targets=target, full_scores=scores, veto_only_scores=control_scores,
                              veto_only_targets=other_targets))
    require(sequence == steps, "source ended unexpectedly")
    return cases


def run_case(arcade, case, rows, position, costs, ledger):
    from v21_adjacent_interventions import issue, replay, archive, outcome, require

    step, game, targets = case["step"], case["game"], case["targets"]
    require(position and rows[position]["action"] == case["issued"], "source step mismatch")
    # Commit the full choice, control choice and common targets together, before
    # starting either session. The SDK will replay the entire prefix twice.
    archive(ledger, "commit", **case, prefix_receipts=position)
    hits = {}
    for side in ("full", "veto_only"):
        environment, matched, mismatch = replay(arcade, game, rows, position, side, costs)
        if mismatch is not None:
            archive(ledger, "divergence", game=game, step=step, side=side, matched=matched, mismatch=mismatch)
            return "divergence", hits
        command = case[side]
        header, images = issue(environment, command, costs, side)
        if list(command) == case["issued"]:
            require(header == rows[position]["header"] and np.array_equal(images, rows[position]["images"]),
                    "issued command did not reproduce its receipt")
        hits[side] = outcome(rows[position - 1], command, header, images, targets) if targets else None
        archive(ledger, "receipt", game=game, step=step, side=side, command=command,
                matched=matched, header=header, frame=images.tolist(), hits=hits[side])
    if not targets:
        return "no_full_target", hits
    if None in hits.values():
        return "boundary", hits
    if hits["full"] == len(targets):
        return ("both" if hits["veto_only"] == len(targets) else "full_only"), hits
    return ("control_only" if hits["veto_only"] == len(targets) else "neither"), hits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("capture", "routes", "native", "bundle", "output"):
        parser.add_argument("--" + key, required=True, type=Path)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--mode", choices=("live", "historical"), required=True)
    args = parser.parse_args()
    sys.path[:0] = [str(Path(__file__).resolve().parent), str(args.root / "tests/bench"), str(args.root / "scripts")]
    from v21_cap_routes import digest
    from v21_adjacent_interventions import load, archive, observations, require

    identity = load(args.capture / "identity.json")
    games = identity["games"]
    config = args.root / "config/acceptance/arc_public25.toml"
    require(games == tomllib.loads(config.read_text())["game_ids"] and len(set(games)) == 25,
            "unexpected public suite")
    require(digest(args.bundle / "offline_public_games_manifest.json") == identity["catalog_sha256"],
            "different public catalog")
    require({package: version(package) for package in identity["sdk"]} == identity["sdk"], "SDK mismatch")
    frozen = args.routes / "frozen.tsv"
    questions = verify_conflicts(args.native, args.routes / "conflicts.tsv", games, args.mode)
    inputs = {}
    plans = {}
    stats = Counter()
    with frozen.open() as stream:
        for game in games:
            data = args.capture / (game + ".jsonl.gz")
            inputs[game] = digest(data)
            cases = select_trials(data, inputs, stream, game, identity["ordinary_actions"], args.mode, stats)
            if cases:
                plans[game] = cases
        require(next(stream, None) is None, "unmatched route")
    args.output.mkdir(exist_ok=False)
    ledger_path = args.output / "projection.jsonl.gz"
    outcomes, costs = Counter(), Counter()
    results = []
    with gzip.open(ledger_path, "xt", encoding="utf-8") as ledger:
        archive(ledger, "start", mode=args.mode, inputs=inputs, frozen_sha256=digest(frozen),
                native_sha256=digest(args.native), conflict_questions=questions, stats=stats)
        for game, cases in plans.items():
            path = args.capture / (game + ".jsonl.gz")
            require(digest(path) == inputs[game], "source changed")
            rows = observations(path)
            positions = {row["number"]: index for index, row in enumerate(rows) if row["action"][0]}
            arcade = Arcade(operation_mode=OperationMode.OFFLINE,
                            environments_dir=str(args.bundle / "environment_files"),
                            recordings_dir=str(args.output / "sdk" / game), logger=logging.getLogger("projection"))
            require(arcade.operation_mode == OperationMode.OFFLINE, "offline public SDK required")
            for case in cases:
                status, hits = run_case(arcade, case, rows, positions[case["step"]], costs, ledger)
                outcomes[status] += 1
                result = dict(game=game, step=case["step"], status=status, hits=hits, targets=len(case["targets"]),
                              full=case["full"], veto_only=case["veto_only"], issued=case["issued"])
                results.append(result)
                archive(ledger, "result", **result)
    require(sum(outcomes.values()) == stats["veto_only_command_changes"], "missing paired experiment")
    summary = dict(mode=args.mode, routes=stats, outcomes=outcomes, costs=costs, results=results,
                   inputs=inputs, native_sha256=digest(args.native), frozen_sha256=digest(frozen),
                   projection_sha256=digest(ledger_path), conflict_questions=questions)
    (args.output / "projection.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(dict(routes=stats, outcomes=outcomes, costs=costs, results=results), indent=2))


if __name__ == "__main__":
    main()
