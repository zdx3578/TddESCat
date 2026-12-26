"""Execute only the prescribed contacts in independent public SDK sessions."""

import argparse
import os
from collections import Counter, defaultdict
from pathlib import Path
import time
from uuid import uuid4

from tests.bench import v21_cross_control_check as check
from tests.bench import v21_cross_control_freeze as freeze
from tests.bench.v21_control_archive import load_game
from tests.bench.v21_control_cap_inputs import read, records, stamp
from tests.bench.v21_control_protocol import digest, identity, require, save
from tests.bench.v21_control_register import environment
from tests.bench.v21_control_replay import Offline, run_attempt
from tests.bench.v21_control_review import verified_game


def gate(frozen, verified, expected):
    proof = read(verified)
    data = read(frozen/"frozen.json")
    require(digest(verified) == expected and proof["schema"] == data["schema"] == freeze.SCHEMA
            and proof["source"] == check.sources() and proof["frozen"] == digest(frozen/"frozen.json")
            and proof["scope"] == data["scope"] and proof["counts"] == data["totals"]
            and proof["preimages"] == data["atoms"] and data["rules"] == freeze.RULES
            and data["source"] == freeze.dependencies() and data["submitted"]["public"] == freeze.protocol.PUBLIC
            and data["output"] == {name: digest(frozen/name) for name in
                                   ("agenda.jsonl.gz", "readings.jsonl.gz", "preimages.json")},
            "unverified proposal or different execution environment")
    return data


def tables(frozen, registry):
    result = defaultdict(list)
    active = Counter()
    for row in records(frozen/"agenda.jsonl.gz"):
        result[row["game"]].append(row)
        require(bool(row["changed"]) == bool(row["branches"]), "different physical arm coverage")
        if row["changed"]:
            active[row["game"]] += 1
    require(active == registry["scope"], "unverified agenda")
    return result


def plan_for(rows, frames, opportunities):
    plan = []
    for registration, item in zip(rows, opportunities, strict=True):
        require((registration["game"], registration["step"], registration["prefix"], registration["target"]) ==
                (item.capture, item.step, frames[item.index-1].chain, stamp(item.target)), "unmatched opening")
        if not registration["changed"]:
            continue
        branches = {tuple(r["command"]): r["roles"] for r in registration["branches"]}
        require(item.target and item.action in branches and item.baseline in branches
                and len(branches) == len(registration["branches"])
                and all(1 <= cmd[0] <= 6 and cmd in item.commands for cmd in branches),
                "changed or isolated branch")
        plan.append((item, None, branches, stamp(registration)))
    return plan


def verified(root, game, expected, frames, plan, visit=None):
    complete = read(root/"complete.json")
    attempt = complete["attempt"]
    require(attempt.startswith("attempt-") and Path(attempt).name == attempt, "invalid run address")
    result = verified_game(root/attempt, game, expected, frames, plan, visit)
    require(result == complete, "different physical result")
    return result


def run(args):
    expected = args.verification_sha256
    data = gate(args.frozen, args.verified, expected)
    meta = identity(args.joint)
    runtime = environment(args.bundle, meta)
    grouped = tables(args.frozen, data)
    require(list(grouped) == meta["games"], "lost game order")
    active = [game for game in grouped if game in data["scope"]]
    if args.games:
        require(len(set(args.games)) == len(args.games) and set(args.games) <= set(active),
                "unregistered game")
        active = [g for g in active if g in args.games]
    args.output.mkdir(parents=True, exist_ok=True)
    run = args.output/"batches"/uuid4().hex
    run.mkdir(parents=True)
    save(run/"start.json", dict(verified=expected, runtime=runtime, games=active,
                                mode="offline", started_ns=time.time_ns()))
    sdk = None
    stats = Counter()
    for game in active:
        folder = args.output/"games"/game
        frames, openings = load_game(args.joint, game, meta["ordinary_actions"])
        plan = plan_for(grouped[game], frames, openings)
        if (folder/"complete.json").is_file():
            verified(folder, game, expected, frames, plan)
            stats["verified_complete"] += 1
            continue
        require(digest(args.verified) == expected, "control proof changed during dispatch")
        attempt = folder/("attempt-"+uuid4().hex)
        attempt.mkdir(parents=True)
        if sdk is None:
            sdk = Offline(args.bundle, run/"sdk")
        run_attempt(attempt, game, expected, frames, plan, sdk)
        report = verified_game(attempt, game, expected, frames, plan)
        save(folder/"complete.json", report)
        stats.update(report["costs"])
        print(game, report["sessions"], report["outcomes"], report["costs"], flush=True)
    require(gate(args.frozen, args.verified, expected) == data, "changed intervention schedule")
    save(run/"finish.json", dict(verified=expected, costs=stats, ended_ns=time.time_ns()))
    print("physical", stats, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("joint", "frozen", "verified", "bundle", "output"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--verification-sha256", required=True)
    parser.add_argument("--games", nargs="+")
    from tddesc_tools.resource_watch import watch_resources

    options = parser.parse_args()
    options.output.mkdir(parents=True, exist_ok=True)
    with watch_resources(options.output, os.getpid(), "cross-control-sdk"):
        run(options)
