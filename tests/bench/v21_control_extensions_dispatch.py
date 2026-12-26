"""Enforce the verified set of fresh point-contact interventions on the official SDK."""

import argparse
from collections import Counter
import os
from pathlib import Path
import time
from uuid import uuid4

from tests.bench import v21_control_extensions_check as check
from tests.bench import v21_target_control_dispatch as previous
from tests.bench.v21_control_archive import load_game, planned_cost
from tests.bench.v21_control_cap_inputs import read, stamp
from tests.bench.v21_control_protocol import digest, identity, require, save
from tests.bench.v21_control_register import environment
from tests.bench.v21_control_replay import Offline, run_attempt
from tests.bench.v21_control_review import verified_game
from tests.bench.v21_cross_control_dispatch import verified


def gate(folder, certificate, pin):
    data = check.guard(folder)
    checked = read(certificate)
    require(digest(certificate) == pin and checked["source"] == check.sources()
            and checked["frozen"] == digest(folder/"frozen.json") and checked["counts"] == data["costs"]
            and sum(checked["scope"].values()) == data["costs"]["sessions"], "unverified extra commands")
    return checked


def plan_for(rows, frames, items):
    # The old dispatcher expects explicit "original" flags and uses the row hash for branch identity.
    eligible = []
    for row, item in zip(rows, items, strict=True):
        require(row["target"] == stamp(item.target), "moved question")
        required = []
        for b in row["branches"]:
            command = tuple(b["command"])
            require(command not in item.commands and command[0] == 6 and item.target, "unauthorized command")
            if not b["reused"]:
                required.append(dict(b, original=False))
        eligible.append(dict(row, frozen=stamp(row), branches=required))
    return previous.plan_for(eligible, frames, items)


def run(args):
    pin = args.verification_sha256
    proof = gate(args.frozen, args.verified, pin)
    spec = identity(args.joint)
    env = environment(args.bundle, spec)
    tables = previous.group(args.frozen)
    require(list(tables) == spec["games"], "missing games")
    games = [g for g in tables if proof["scope"].get(g)]
    mode = "budget" if args.budget else "offline"
    run = args.output/"batches"/uuid4().hex
    run.mkdir(parents=True)
    save(run/"start.json", dict(verified=pin, runtime=env, games=games, mode=mode, started_ns=time.time_ns()))
    sdk = None
    costs, budget, resumed = Counter(), Counter(), []
    for game in games:
        frames, items = load_game(args.joint, game, spec["ordinary_actions"])
        root = args.output/"games"/game
        plan = plan_for(tables[game], frames, items)
        quote = Counter()
        for item, _, branches, _ in plan:
            quote.update(planned_cost(frames, item, len(branches)))
        require(quote["sessions"] == proof["scope"][game], "unplanned physical cost")
        budget.update(quote)
        if args.budget:
            continue
        if (root/"complete.json").is_file():
            verified(root, game, pin, frames, plan)
            resumed.append(game)
            continue
        require(digest(args.verified) == pin, "changed authority")
        trial = root/("attempt-"+uuid4().hex)
        trial.mkdir(parents=True)
        if sdk is None:
            sdk = Offline(args.bundle, run/"sdk")
        run_attempt(trial, game, pin, frames, plan, sdk)
        result = verified_game(trial, game, pin, frames, plan)
        save(root/"complete.json", result)
        costs.update(result["costs"])
        print(game, result["sessions"], result["outcomes"], flush=True)
    require(gate(args.frozen, args.verified, pin) == proof, "changed scope")
    save(run/"finish.json", dict(verified=pin, costs=costs, budget=budget, resumed=resumed, ended_ns=time.time_ns()))
    print(mode, budget, costs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("joint", "frozen", "verified", "bundle", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--budget", action="store_true")
    parser.add_argument("--verification-sha256", required=True)
    options = parser.parse_args()
    if options.budget:
        run(options)
    else:
        from tddesc_tools.resource_watch import watch_resources
        options.output.mkdir(parents=True, exist_ok=True)
        with watch_resources(options.output, os.getpid(), "common-source-sdk"):
            run(options)
