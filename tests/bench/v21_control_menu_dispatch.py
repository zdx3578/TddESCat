"""Exhaust only pre-registered unmeasured points, with a full new official session for each point."""

import argparse
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import replace
from functools import lru_cache
from multiprocessing import get_context
import os
from pathlib import Path
import platform
import resource
import time
from uuid import uuid4

from tests.bench.v21_control_archive import load_game
from tests.bench.v21_control_cap_inputs import read, records, stamp, writer
from tests.bench.v21_control_menu_register import CHECKED, VERSION, Menus, drivers, remaining
from tests.bench.v21_control_protocol import Receipt, digest, eligible, identity, require, save, target_hits
from tests.bench.v21_control_register import environment
from tests.bench.v21_control_replay import Offline, execute_branch
from tests.bench.v21_control_review import prefix_windows, verified_result


def disposition(item, command, reply, status):
    if status != "ok":
        return "unverified"
    if not eligible(item.before, command, reply):
        return "boundary"
    if len(target_hits(item.target, reply)) == len(item.target):
        return "covered"
    return "continue"


@lru_cache(maxsize=3)
def archive(joint, game, budget):
    frames, actions = load_game(joint, game, budget)
    return frames, actions, prefix_windows(frames)


@lru_cache(maxsize=1)
def points():
    return Menus().contacts


def seek(joint, budget, record):
    frames, actions, windows = archive(joint, record["game"], budget)
    item = actions[record["step"]-1]
    require(item.index == record["length"] and frames[item.index-1].chain == record["prefix"]
            and item.comparable and item.baseline == tuple(record["baseline"])
            and item.target == tuple(map(tuple, record["target"])) and not target_hits(item.target, item.rival)
            and item.before.menu == record["menu"], "changed archived question")
    return frames, item, windows


def check_parts(folder, seal, registered, frames, item, windows, commands, observe=None):
    """Only sealed and fully checked chunks are eligible for resumption."""
    used, status = 0, "continue"
    costs = Counter()
    signature = stamp(registered)
    for attempt in sorted(folder.glob("part-*")):
        require(status == "continue" and attempt.name == f"part-{used:05d}", "noncontiguous attempts")
        header = read(attempt/"part.json")
        payload = attempt/"rows.jsonl.gz"
        require(header["first"] == used and header["seal"] == seal and header["question"] == signature
                and header["rows"] == digest(payload) and header["start"] == digest(attempt/"start.json"),
                "changed physical evidence")
        start = read(attempt/"start.json")
        require(start["seal"] == seal and start["question"] == signature and start["first"] == used
                and start["capacity"] >= header["end"] and start["started_ns"] <= header["ended_ns"],
                "unregistered physical chunk")
        sub = Counter()
        for row in records(payload):
            require(status == "continue" and used < len(commands) and row["order"] == used
                    and tuple(row["command"]) == commands[used], "repeated, unregistered or excessive contact")
            cmd = commands[used]
            data = verified_result(row, frames, item, cmd, windows)
            status = disposition(item, cmd, data["receipt"], data["status"])
            require(status == row["outcome"], "branch disposition drift")
            sub.update(data["costs"])
            if observe is not None:
                observe(cmd, data, status)
            used += 1
        require(header["first"] < used == header["end"] and header["status"] == status
                and Counter(header["costs"]) == sub, "wrong chunk accounting")
        costs.update(sub)
    if status == "continue" and used == len(commands):
        status = "exhausted"
    return used, status, costs


def part(directory, session, question, seal, frames, item, commands, first, limit):
    scratch = directory/("attempt-"+uuid4().hex)
    scratch.mkdir()
    save(scratch/"start.json", dict(question=question, first=first, capacity=limit, seal=seal,
                                    host=platform.node(), pid=os.getpid(), started_ns=time.time_ns()))
    costs, status, used = Counter(), "continue", first
    output = scratch/"rows.jsonl.gz"
    with writer(output) as emit:
        while used < limit and status == "continue":
            command = commands[used]
            offered = replace(item, commands=(*item.commands, command))
            raw = execute_branch(session, frames, offered, command)
            reply = Receipt.unpack(raw["receipt"]) if raw["status"] == "ok" else None
            status = disposition(item, command, reply, raw["status"])
            emit(dict(raw, command=command, order=used, outcome=status), flush=True)
            costs.update(raw["costs"])
            used += 1
    header = dict(question=question, first=first, end=used, seal=seal, start=digest(scratch/"start.json"),
                  rows=digest(output), costs=costs, status=status, ended_ns=time.time_ns(),
                  rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    save(scratch/"part.json", header)
    scratch.rename(directory/f"part-{first:05d}")
    return used, status


def worker(args, job, budget):
    rank, record = job
    folder = args.output/"groups"/f"{rank:04d}"
    folder.mkdir(parents=True, exist_ok=True)
    frames, item, windows = seek(args.joint, budget, record)
    commands = remaining(record, points())
    check = (folder, args.pin, record, frames, item, windows, commands)
    initial, status, _ = check_parts(*check)
    used = initial
    stop = min(len(commands), args.sample) if args.mode == "pilot" else len(commands)
    if used < stop and status == "continue":
        sdk = Offline(args.bundle, folder/"sdk")
        while used < stop and status == "continue":
            used, status = part(folder, sdk, stamp(record), args.pin, frames, item, commands, used,
                                min(stop, used+args.chunk))
            print("block", rank, used, status, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, flush=True)
    measured, verified, total = check_parts(*check)
    require(used == measured and (status == verified or verified == "exhausted"), "unsettled block")
    return dict(rank=rank, processed=used-initial, count=used, disposition=verified, costs=total)


def slots(lower, upper, threshold):
    return max(0, min(upper-threshold+1, threshold-lower))


def run(args):
    registration = read(args.register)
    archive_info = identity(args.joint)
    schema = Menus().schema
    schema["controls"] = {str(k): v for k, v in schema["controls"].items()}
    require(registration["schema"] == VERSION and registration["registration"] == CHECKED
            and registration["runtime"] == environment(args.bundle, archive_info)
            and digest(args.register) == args.pin and registration["code"] == drivers()
            and registration["menu"] == schema, "different SDK, run or registration")
    args.sample = registration["sample"]
    args.output.mkdir(parents=True, exist_ok=True)
    first = args.output/"session.json"
    if not first.exists():
        save(first, dict(seal=args.pin, host=platform.node(), started_ns=time.time_ns()))
    require(read(first)["seal"] == args.pin, "wrong earlier batch")
    batch = args.output/"batches"/uuid4().hex
    batch.mkdir(parents=True)
    save(batch/"start.json", dict(seal=args.pin, mode=args.mode, jobs=args.jobs, chunk=args.chunk,
                                  started_ns=time.time_ns(), host=platform.node()))
    lower, upper, threshold = [registration[k] for k in ("lower", "optimistic", "threshold")]
    queue = registration["groups"]
    bound = registration["deficit"] if args.mode == "pilot" else len(queue)
    next_index = 0
    results, active = {}, {}
    from tddesc_tools.resource_watch import watch_resources
    with (watch_resources(batch, os.getpid(), "menu-"+args.mode),
          ProcessPoolExecutor(args.jobs, mp_context=get_context("spawn")) as pool,
          writer(batch/"progress.jsonl.gz") as emit):
        while True:
            while next_index < bound and len(active) < min(args.jobs, slots(lower, upper, threshold)):
                job = (next_index, queue[next_index])
                task = pool.submit(worker, args, job, archive_info["ordinary_actions"])
                active[task] = next_index
                next_index += 1
            if not active:
                break
            for done in wait(active, return_when=FIRST_COMPLETED).done:
                rank = active.pop(done)
                result = done.result()
                require(rank == result["rank"] and rank not in results, "duplicated group")
                results[rank] = result
                status = result["disposition"]
                upper -= int(status == "exhausted")
                lower += int(status == "covered")
                emit(dict(result, lower=lower, upper=upper, time_ns=time.time_ns()), flush=True)
                print("group", rank, status, result["count"], lower, upper, flush=True)
    require(set(results) == set(range(next_index)) and drivers() == registration["code"]
            and digest(args.register) == args.pin, "changed registry or missing group")
    counts = Counter(r["disposition"] for r in results.values())
    final = dict(seal=args.pin, summaries=stamp(results), counts=counts, lower=lower, upper=upper,
                 completed=len(results), intervened=sum(r["processed"] for r in results.values()),
                 measured=sum(r["count"] for r in results.values()), ended_ns=time.time_ns())
    save(batch/"finish.json", final)
    print(final, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("register", "joint", "bundle", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--pin", required=True)
    parser.add_argument("--mode", choices=("pilot", "extend"), required=True)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument("--chunk", type=int, default=128)
    options = parser.parse_args()
    require(options.jobs > 0 and options.chunk > 0, "nonpositive resource allocation")
    run(options)
