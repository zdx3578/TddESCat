"""Replay additional commands only after independently binding the menu extension to the exact prefix."""

import argparse
from collections import Counter, defaultdict
from dataclasses import replace
import os
from pathlib import Path
import time
from uuid import uuid4

from tests.bench import v21_target_control_check as check
from tests.bench.v21_control_archive import load_game, planned_cost
from tests.bench.v21_control_cap_inputs import read, records, stamp
from tests.bench.v21_control_protocol import digest, identity, legal, require, save
from tests.bench.v21_control_register import environment
from tests.bench.v21_control_replay import Offline, run_attempt
from tests.bench.v21_control_review import verified_game
from tests.bench.v21_cross_control_dispatch import verified


def gate(frozen, queries, verification, expected):
    data = check.match_sources(frozen, queries)
    proof = read(verification)
    require(digest(verification) == expected and proof["source"] == check.sources()
            and proof["frozen"] == digest(frozen/"frozen.json") and proof["schema"] == data["schema"]
            and proof["counts"] == data["totals"] and proof["scope"] == data["scope"],
            "different intervention proof")
    return data


def group(frozen):
    tables = defaultdict(list)
    for row in records(frozen/"agenda.jsonl.gz"):
        tables[row["game"]].append(row)
    return tables


def plan_for(rows, frames, items):
    """The only permitted additions to an old offer are these already verified legal contacts."""
    plan = []
    for entry, item in zip(rows, items, strict=True):
        require((entry["game"], entry["step"], entry["prefix"]) ==
                (item.capture, item.step, frames[item.index-1].chain), "changed intervention prefix")
        added = {}
        seen = set()
        for trial in entry["branches"]:
            cmd = legal(trial["command"], item.before)
            require(cmd not in seen and 1 <= cmd[0] <= 6 and trial["roles"]
                    and trial["original"] == bool(item.target and cmd in item.commands),
                    "duplicate, unbound or unmeasured reference")
            seen.add(cmd)
            if not trial["original"]:
                require(cmd in item.commands or cmd[0] == 6, "new non-point button")
                added[cmd] = trial["roles"]
        if not added:
            continue
        menu = item.commands + tuple(c for c in added if c not in item.commands)
        plan.append((replace(item, commands=menu), None, added, stamp(entry)))
    return plan


def run(args):
    expected = args.verification_sha256
    data = gate(args.frozen, args.queries, args.verified, expected)
    registered = identity(args.joint)
    runtime = environment(args.bundle, registered)
    tables = group(args.frozen)
    require(list(tables) == registered["games"], "extra or missing game")
    remaining = [g for g in tables if data["scope"].get(g)]
    if args.games:
        require(set(args.games) <= set(remaining) and len(args.games) == len(set(args.games)), "outside cohort")
        remaining = [g for g in remaining if g in args.games]
    mode = "budget" if args.budget else "offline"
    args.output.mkdir(parents=True, exist_ok=True)
    run = args.output/"batches"/uuid4().hex
    run.mkdir(parents=True)
    save(run/"start.json", dict(verified=expected, runtime=runtime, games=remaining, mode=mode,
                                started_ns=time.time_ns()))
    sdk = None
    totals, costs, per_game = Counter(), Counter(), {}
    for name in remaining:
        root = args.output/"games"/name
        frames, items = load_game(args.joint, name, registered["ordinary_actions"])
        plan = plan_for(tables[name], frames, items)
        impact = Counter()
        for item, _, branches, _ in plan:
            impact.update(planned_cost(frames, item, len(branches)))
        require(impact["sessions"] == data["scope"][name], "different physical cost")
        costs.update(impact)
        per_game[name] = impact
        if args.budget:
            continue
        if (root/"complete.json").is_file():
            verified(root, name, expected, frames, plan)
            totals["verified_complete"] += 1
            continue
        require(digest(args.verified) == expected, "different proof")
        trial = root/("attempt-"+uuid4().hex)
        trial.mkdir(parents=True)
        if sdk is None:
            sdk = Offline(args.bundle, run/"sdk")
        run_attempt(trial, name, expected, frames, plan, sdk)
        result = verified_game(trial, name, expected, frames, plan)
        save(root/"complete.json", result)
        totals.update(result["costs"])
        print(name, result["sessions"], dict(result["outcomes"]), dict(result["costs"]), flush=True)
    require(gate(args.frozen, args.queries, args.verified, expected) == data, "changed plan")
    save(run/"finish.json", dict(verified=expected, costs=totals, budget=costs, groups=per_game,
                                 ended_ns=time.time_ns()))
    print(mode, costs, totals, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("joint", "queries", "frozen", "verified", "bundle", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--games", nargs="+")
    parser.add_argument("--budget", action="store_true")
    parser.add_argument("--verification-sha256", required=True)
    args = parser.parse_args()
    if args.budget:
        run(args)
    else:
        from tddesc_tools.resource_watch import watch_resources
        args.output.mkdir(parents=True, exist_ok=True)
        with watch_resources(args.output, os.getpid(), "target-control-sdk"):
            run(args)
