"""Replay every frozen producer command and its actually rebound consumer.

All observed outcomes are confined to an independent test. A readiness
measurement cannot be passed to a different producer's caller.
"""
import argparse
from collections import Counter
from contextlib import nullcontext
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v21_collect import plan, save  # noqa: E402
from scripts.v22_forks import capture_arm, digest, file_digest, official, read, read_arm  # noqa: E402
from scripts.v22_generated_reads import original  # noqa: E402
from scripts.v22_generated_routes import effect_binding, frozen_effects, render  # noqa: E402
from scripts.v22_operational import legal, require  # noqa: E402
from tests.bench.v21_quotient_live import verify_bundle  # noqa: E402
from tests.bench.v22_generated_utility import decision, inputs, menu  # noqa: E402
from tests.bench.v22_handoff_use import replay  # noqa: E402


def exterior(initial, received, goals):
    """Count positions and position-frame pairs on exactly the declared complement."""
    mask = np.ones_like(initial, dtype=bool)
    for x, y, _ in goals:
        mask[y, x] = False
    changes = (np.asarray(received) != initial) & mask
    return dict(outside=int(changes[-1].sum()), visits=int(changes.sum()),
                transient=int((changes.any(axis=0) & ~changes[-1]).sum()))


def during(item, start, first):
    source = start["frame"][-1]
    frames = first["frame"]
    violations = [[i, x, y, v, f[y][x]] for i, f in enumerate(frames, 1) for x, y, v in item["holds"]
                  if f[y][x] != v]
    hits = sum(frames[-1][y][x] == v for x, y, v in item["goals"])
    return dict(hits=hits, members=len(item["goals"]), protected=len(item["holds"])*len(frames),
                violations=violations, **exterior(source, frames, item["goals"]))


def continuous(start, after):
    return not after["full_reset"] and after["state"] == "NOT_FINISHED" and (
        start["levels_completed"] == after["levels_completed"]
        and all(np.shape(f) == np.shape(start["frame"][-1]) for f in after["frame"]))


def eligible(item, start, first, predictions):
    if not continuous(start, first):
        return dict(status="boundary")
    seen = during(item, start, first)
    if seen["violations"]:
        return dict(status="violated")
    if seen["hits"] < seen["members"]:
        return dict(status="refuted")
    if not legal(item["consumer"], np.asarray(first["frame"][-1]), first["available_actions"]):
        return dict(status="unavailable")
    values = {v for _, _, v in item["output"]}
    members = [[x, y] for x, y, _ in item["output"]]
    visible = {first["frame"][-1][y][x] for x, y in members}
    require(len(visible) == len(values) == 1, "divided consumer member input")
    required = dict(id=item["program"], members=members, phase=0, prior=visible.pop(), value=values.pop())
    return effect_binding(dict(effect=required), predictions)


def after_use(item, start, first, last):
    initial, middle, end = [s["frame"][-1] for s in (start, first, last)]
    goals = item["output"]
    def hits(field):
        return sum(field[y][x] == v for x, y, v in goals)
    initial_hits, ready_hits, achieved = map(hits, (initial, middle, end))
    require(ready_hits == 0, "consumer request had no change")
    outside = exterior(initial, [*first["frame"], *last["frame"]], goals)
    return dict(achieved=achieved, total=len(goals), complete=achieved == len(goals), prior=initial_hits,
                net=achieved-initial_hits, net_outside=outside["outside"], visits=outside["visits"],
                transient=outside["transient"], consumer_inputs_changed=sum(end[y][x] != v for x, y, v in item["holds"]),
                progress=last["levels_completed"]-start["levels_completed"],
                second=exterior(middle, last["frame"], goals))


def declarations(seed, archive, target, sources):
    study = replay(seed, archive, target)
    cases = []
    for row in study["opportunities"]:
        record = decision(seed, row["step"], archive)
        admitted = menu(record, handoffs=True)
        allowed = seed["history"][row["step"]-1]["response"]["available_actions"]
        commands = admitted["commands"]
        require(admitted["remaining"] > 1 and row["original"] in commands
                and all(row[side]["command"] in commands and row[side]["consumer"] in commands
                        for side in ("previous", "revised")), "not a complete admitted intervention")
        require(set(range(1, 6)).intersection(allowed) <= {c[0] for c in commands}
                and all(c[0] in range(1, 6) for c in commands), "requires a finite complete non-click menu")
        unique = {v["scope"]: v for v in (row["previous"], row["revised"])}
        require(len(unique) == 1 + row["changed"], "duplicate or absent transferred scope")
        cases.append(dict(step=row["step"], first=commands, uses=list(unique.values()),
                          original=row["original"], without=record["generated_route"]["without"],
                          changed=row["changed"], prefix=row["prefix"], ballot=row["ballot"]))
    return dict(schema=1, game=seed["game"], sources=[file_digest(s) for s in sources],
                authority="isolated_measurement", eligibility="complete_preparation_and_natural_consumer",
                study=study, cases=cases)


def sample(prior, after, command, event, before):
    return original(dict(event_id=event, before_ref=before), command,
                    np.asarray(prior["frame"][-1], dtype=np.uint8).ravel(),
                    [np.asarray(frame, dtype=np.uint8).ravel() for frame in after["frame"]])


def forecast(samples, before, command):
    frame = np.asarray(before["frame"][-1], dtype=np.uint8)
    table = frozen_effects(samples, frame, command)
    return table, render(frame, table.values())


def study(source, decisions, target, folder, collect):
    seed, archive = inputs(source, decisions)
    schedule = declarations(seed, archive, target, (source, decisions, target))
    return collect_cases(seed, schedule, folder, collect)


def collect_cases(seed, schedule, folder, collect):
    game, history = seed["game"], seed["history"]
    require(schedule["cases"], "no comparable candidate")
    if collect:
        games, bundle = plan()
        verify_bundle(bundle, games)
        require(game in games, "unlisted game")
        folder.mkdir()
        save(folder/"commit.json", schedule)
    require(read(folder/"commit.json") == schedule, "changed prospectively frozen requests")
    seal = file_digest(folder/"commit.json")
    agent = official(bundle, folder) if collect else nullcontext(None)
    identities, outcomes = set(), []
    stats = Counter()
    with agent as base:
        def take(name, commands, cmd, stamp):
            require(file_digest(folder/"commit.json") == seal, "changed eligibility")
            wire = folder/(name+".jsonl.gz")
            if base:
                capture_arm(base, game, commands, cmd, wire, stamp)
            arm, reply = read_arm(game, commands, cmd, wire, stamp)
            require(arm["verified"] == len(commands) and arm["status"] in ("aligned", "boundary"),
                    "not a repeatable command prefix")
            for k in ("card", "guid"):
                require(arm[k] and arm[k] not in identities, "repeated physical arm")
                identities.add(arm[k])
            return arm, reply

        for case in schedule["cases"]:
            n = case["step"]
            origin = history[:n]
            require(history[n]["prefix"] == case["prefix"], "changed prefix")
            stats.update(opportunities=1, changed=int(case["changed"]))
            prior = origin[-1]["response"]
            samples = [sample(a["response"], b["response"], list(b["action"]), b["event"], a["event"])
                       for a, b in zip(origin, origin[1:])]
            for i, command in enumerate(case["first"]):
                name = f"step-{n}-first-{i}"
                _, predicted = forecast(samples, prior, command)
                physical, first = take(name, origin, command, seal)
                if command == case["original"]:
                    require(first == history[n]["response"], "original trajectory not reproduced")
                    stats.update(replicated=1)
                result = dict(step=n, command=command, evidence=physical, changed=case["changed"],
                              progress=first["levels_completed"]-prior["levels_completed"],
                              errors=int((predicted != first["frame"][-1]).sum()) if continuous(prior, first) else None,
                              readings=[], payments=[])
                stats.update(first=1)
                ref = "separate/"+digest([physical["sha256"], command])
                crossed = [*origin, dict(action=tuple(command), response=first)]
                confirmed = ([*samples, sample(prior, first, command, ref, origin[-1]["event"])]
                             if continuous(prior, first) else None)
                callers = {}
                for item in case["uses"]:
                    caller = item["consumer"]
                    table, _ = (forecast(confirmed, first, caller)
                                if continuous(prior, first) and caller[0] in first["available_actions"] else ({}, None))
                    status = eligible(item, prior, first, table)
                    stats[status["status"]] += 1
                    measurement = during(item, prior, first) if continuous(prior, first) else None
                    result["readings"].append(dict(scope=item["scope"], binding=status, measurement=measurement))
                    if status["status"] == "natural":
                        callers.setdefault(tuple(caller), []).append(item)
                # This second request is committed only after its own prefix has
                # been observed, and before its new caller response is obtained.
                commitment = folder/(name+".json")
                continuation = dict(seal=seal, command=command, evidence=physical, readings=result["readings"],
                                    calls=[list(c) for c in callers])
                if collect:
                    save(commitment, continuation)
                require(read(commitment) == continuation, "changed post-receipt eligibility")
                stamp = file_digest(commitment)
                for j, (caller, uses) in enumerate(callers.items()):
                    _, next_frame = forecast(confirmed, first, list(caller))
                    receipt, answer = take(f"{name}-second-{j}", crossed, list(caller), stamp)
                    valid = continuous(first, answer)
                    stats.update(second=1, invalidated=int(not valid))
                    details = []
                    for item in uses:
                        paid = after_use(item, prior, first, answer) if valid else None
                        stats["complete" if paid and paid["complete"] else "failure"] += 1
                        details.append(dict(scope=item["scope"], use=paid))
                    result["payments"].append(dict(caller=list(caller), evidence=receipt, outcomes=details,
                                                   errors=int((next_frame != answer["frame"][-1]).sum()) if valid else None,
                                                   progress=answer["levels_completed"]-prior["levels_completed"]))
                    require(file_digest(commitment) == stamp, "altered continuation order")
                outcomes.append(result)
    report = dict(seal=seal, stats=stats, identifiers=len(identities), results=outcomes)
    if collect:
        save(folder/"summary.json", report)
    require(file_digest(folder/"commit.json") == seal and read(folder/"summary.json") == report,
            "changed outcomes or schedule")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("collect", "review"))
    for key in ("source", "decisions", "target", "folder"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    result = study(args.source, args.decisions, args.target, args.folder, args.operation == "collect")
    print(json.dumps(result, sort_keys=True))
