"""Inspect all legal predecessors in order, before observing each outcome.

Only a positive ceiling may trigger an additional physical diagnostic.
A protective uncertainty is kept in the test and never grants control.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v22_forks import file_digest  # noqa: E402
from scripts.v22_generated_outcomes import preparations  # noqa: E402
from scripts.v22_generated_reads import Prefix  # noqa: E402
from scripts.v22_generated_routes import RouteReview  # noqa: E402
from scripts.v22_operational import action, digest, require  # noqa: E402
from tests.bench.v22_generated_utility import decision, inputs, menu  # noqa: E402
from tests.bench.v22_handoff_arms import collect_cases, sample  # noqa: E402
from tests.bench.v22_handoff_limits import potential  # noqa: E402
from tests.bench.v22_handoff_use import replay  # noqa: E402


def prospect(history, active, arb, reads):
    counts, rows, roles = Counter(), [], set()
    for p in active:
        effect, caller = p["effect"], p["plan"]["caller"]
        family = p["scope"]
        require(family not in roles, "duplicate opportunity")
        roles.add(family)
        counts["routes"] += 1
        end = [[x, y, effect["value"]] for x, y in effect["members"]]
        framed = history[-1]["response"]["frame"][-1]
        if all(framed[y][x] == v for x, y, v in end):
            counts["already_met"] += 1
            continue
        goals = sorted(g for g in effect["guards"] if framed[g[1]][g[0]] != g[2])
        item = dict(scope=family, kind="prepare", command=p["command"], program=effect["id"],
                    holds=p["plan"]["holds"], goals=goals, output=end, consumer=caller)
        proof = potential(history, item, reads, p.get("sources", effect["sources"]))
        require(proof["room"], "bound incorrectly excluded members")
        extra = [dict(question=v["question"], source=v["source"], ready=v["ready"], control=v["control"],
                      qualified=bool(v.get("control_use"))) for v in arb["candidates"]
                 if list(action(v["action"])) == caller]
        counts.update(positive=1, universal=int(p["safety"][0]), possible=int(p["safety"][1]),
                      unknown=int(p["safety"][2]), protected=int(bool(item["holds"])))
        rows.append(dict(item, bound=proof, safety=p["safety"], support=effect["sources"], sources=p.get("sources"), other=extra))
    return counts, rows, digest(sorted(roles))


def opportunities(seed, archive):
    history = seed["history"]
    journal, samples = RouteReview(), []
    totals, records, cases = Counter(), [], []
    for i in range(1, len(history)):
        current = decision(seed, i, archive)
        arb, issue = current["task_arbitration"], current["generated_route"]
        admitted = menu(current, handoffs=True)
        before = history[:i]
        last = before[-1]
        raw = last["response"]
        commands = admitted["commands"]
        require(issue["before"] == last["event"] and issue["version"] == 1,
                "reference requires an unfiltered initial route ledger")
        frame = np.asarray(raw["frame"][-1], dtype=np.uint8)
        allowed = raw["available_actions"]
        samples = journal.align(samples, current, last["event"])
        ready = admitted["remaining"] > 1
        active = []
        if ready and samples:
            prefix = Prefix(samples, frame, commands[0])
            projections = {}
            rows = preparations(journal, dict(current, generated_route=dict(answered=[])), frame,
                                allowed, samples, projections, prefix, audit=True)
            require(len({(tuple(p["plan"]["caller"]), p["effect"]["id"]) for p in rows}) == issue["plans"],
                    "different predecessor coverage")
            active = [p for p in rows if not p["withdrawn"]]
            totals["before_withdrawal"] += len(rows)
            totals["withdrawn"] += len(rows)-len(active)
        else:
            require(not issue["plans"], "late or unsupported preparation")
        counts, useful, stamp = prospect(before, active, arb, set(issue["reads"]))
        totals.update(counts)
        totals.update(prefixes=1, with_routes=int(bool(active)), with_room=int(bool(useful)))
        records.append(dict(step=i, before=last["event"], counts=counts, scopes=stamp, plans=issue["plans"]))
        if useful:
            require({a for a in allowed if 1 <= a <= 5} == {c[0] for c in commands}
                    and all(c[0] in range(1, 6) and c[1:] == [-1, -1] for c in commands)
                    and len({tuple(c) for c in commands}) == len(commands),
                    "incomplete intervention menu")
            old = issue["offer"]
            cases.append(dict(step=i, first=commands, uses=useful, original=issue["selected"],
                              served=issue["served"], active=old and dict(kind=old["kind"], command=old["command"],
                                                                        scope=old["scope"]),
                              prefix=history[i]["prefix"], changed=False))
        # Only now consume the originally executed transition.
        actual = history[i]
        samples.append(sample(raw, actual["response"], list(actual["action"]), actual["event"], last["event"]))
        failure = seed["issued"][i-1]["withdrawn"]
        if failure:
            journal.failed.add(failure)
    return dict(totals=totals, prefixes=records, cases=cases)


def examine(source, decisions, target, folder=None, *, collect=False):
    seed, archive = inputs(source, decisions)
    records = opportunities(seed, archive)
    replay(seed, archive, target)
    schedule = dict(schema=1, sources=[file_digest(p) for p in (source, decisions, target)], game=seed["game"],
                    authority="isolated_measurement", eligibility="positive_ceiling", **records)
    if folder is None:
        return schedule
    return collect_cases(seed, schedule, folder, collect)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("inspect", "collect", "review"))
    for key in ("source", "decisions", "target"):
        parser.add_argument(key, type=Path)
    parser.add_argument("folder", type=Path, nargs="?")
    args = parser.parse_args()
    require((args.mode == "inspect") == (args.folder is None), "supply a folder only for a physical study")
    print(json.dumps(examine(args.source, args.decisions, args.target, args.folder,
                             collect=args.mode == "collect"), sort_keys=True))
