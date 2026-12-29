"""Evaluate both issued and replacement uses under the identical original holds.

Read only already collected arms. Endpoint commitments from the *original*
forecast are an explicit comparator. A different command would obtain its
own forecast, so this comparison cannot establish its authorization.
"""
import argparse
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v22_forks import file_digest, read, read_arm  # noqa: E402
from scripts.v22_operational import require  # noqa: E402
from scripts.v22_route_scope import bound  # noqa: E402
from tests.bench.v22_generated_utility import decision, inputs  # noqa: E402
from tests.bench.v22_handoff_arms import exterior, study  # noqa: E402


def feasible(commands, arms, scope, goal):
    """Intersect full command preimages, find an inclusion-minimal obstruction."""
    require(commands and len(commands) == len(arms) == len(set(map(tuple, commands)))
            and all(len(fs) for fs in arms), "incomplete physical command relation")
    require(scope["throughout"] == goal["holds"], "different protected domain")
    choices = (1 << len(commands))-1

    def names(mask):
        return [c for i, c in enumerate(commands) if mask >> i & 1]

    def intersection(masks):
        result = choices
        for hits in masks:
            result &= hits
        return result

    endpoints = {(x, y): old for x, y, old in scope["endpoint"]}
    conflicts = [[x, y, v, endpoints[x, y]] for x, y, v in goal["goals"]
                 if (x, y) in endpoints and endpoints[x, y] != v]
    rows = {}
    partial = {}
    for kind, cells in (("target", goal["goals"]), ("throughout", scope["throughout"]),
                        ("endpoint", scope["endpoint"])):
        for x, y, value in cells:
            hits = sum(1 << i for i, frames in enumerate(arms)
                       if all(f[y][x] == value for f in (frames if kind == "throughout" else frames[-1:])))
            rows.setdefault(hits, dict(kind=kind, point=[x, y], value=value))
        partial[kind] = names(intersection(rows))
    core = []
    if not partial["endpoint"]:
        # Duplicate support sets add no constraint. Keep only irreducible
        # clauses and give an actual command for each single deletion.
        for key in reversed(list(rows)):
            if not intersection(r for r in rows if r != key):
                del rows[key]
        for key, atom in rows.items():
            witnesses = names(intersection(r for r in rows if r != key))
            require(witnesses, "redundant obstruction")
            core.append(dict(atom, witness=witnesses[0]))
    return dict(reachable=partial["target"], with_continuous=partial["throughout"],
                joint=partial["endpoint"], conflicts=conflicts, core=core)


def consequence(scope, before, first, second, goal):
    """Check the first deadline even if the second command restores everything."""
    def prior(x, y, v):
        return before[y][x] == v
    mid, final = first[-1], second[-1]
    target = goal["output"]
    lost = [[x, y, v, mid[y][x]] for x, y, v in scope["endpoint"] if mid[y][x] != v]
    changed = [[i, x, y, v, f[y][x]] for i, f in enumerate(first, 1)
               for x, y, v in scope["throughout"] if f[y][x] != v]
    hits = sum(final[y][x] == v for x, y, v in target)
    prepared = all(mid[y][x] == v for x, y, v in goal["goals"])
    outside = exterior(before, [*first, *second], target)
    return dict(complete=prepared and hits == len(target),
                compatible=prepared and hits == len(target) and not lost and not changed,
                lost_at_deadline=lost, continuous_violations=changed, achieved=hits,
                recovered=sum(final[y][x] == v for x, y, v, _ in lost),
                restored=sum(prior(x, y, v) and mid[y][x] != v == final[y][x] for x, y, v in target),
                net=hits-sum(prior(*g) for g in target), net_outside=outside["outside"],
                visits=outside["visits"], transient=outside["transient"])


def review(source, archive, target, folder):
    raw = study(source, archive, target, folder, False)
    seed, records = inputs(source, archive)
    game, history = seed["game"], seed["history"]
    schedule = read(folder/"commit.json")
    plans = {p["step"]: p for p in seed["plans"]}
    result = []
    for item in schedule["cases"]:
        n = item["step"]
        d = decision(seed, n, records)
        start = history[n-1]["response"]["frame"][-1]
        before = history[:n]
        require(plans[n]["family"] == item["uses"][0]["scope"], "different original purpose")
        scope = bound(d, plans[n], start)
        ticket = d["adjacent_effect"]["generation"]["programs"]
        by_source = {r["event"]: list(r["action"]) for r in before}
        support = [dict(kind=p["kind"], n=len(p["held"]), events=p["support"],
                        actions=[by_source[r] for r in p["support"]])
                   for p in ticket["bindings"] if p["status"] == "issued" and p.get("held")]
        arms, complete, final = [], [], []
        rows = [r for r in raw["results"] if r["step"] == n]
        for i, (cmd, record) in enumerate(zip(item["first"], rows, strict=True)):
            base = folder/f"step-{n}-first-{i}"
            arm, reply = read_arm(game, before, cmd, base.with_suffix(".jsonl.gz"), raw["seal"])
            require(arm == record["evidence"] and arm["status"] == "aligned", "unaligned arm")
            first = reply["frame"]
            arms.append(first)
            suffix = [*before, dict(action=tuple(cmd), response=reply)]
            seal = file_digest(base.with_suffix(".json"))
            commits = read(base.with_suffix(".json"))
            for j, (caller, paid) in enumerate(zip(commits["calls"], record["payments"], strict=True)):
                delivery, answer = read_arm(game, suffix, caller, Path(str(base)+f"-second-{j}.jsonl.gz"), seal)
                require(delivery == paid["evidence"] and delivery["status"] == "aligned", "different caller trial")
                cells = [consequence(scope, start, first, answer["frame"], goal) for goal in item["uses"]]
                complete.append(dict(producer=cmd, consumer=caller, payments=cells,
                                     measured=[p["scope"] for p in paid["outcomes"]]))
                final.append(np.asarray(answer["frame"][-1]))
        differences = [dict(left=i, right=j, positions=int(np.count_nonzero(a != b)))
                       for i, a in enumerate(final) for j, b in enumerate(final) if i < j]
        goals = [feasible(item["first"], arms, scope, goal) for goal in item["uses"]]
        identities = [dict(command=cmd, lost=[[x, y, v, fs[-1][y][x]] for x, y, v in scope["endpoint"]
                                              if fs[-1][y][x] != v]) for cmd, fs in zip(item["first"], arms, strict=True)]
        result.append(dict(step=n, signed=history[n]["decision"], baseline=item["original"], offered=item["changed"],
                           bound=scope, support=support, first=identities, goals=goals, complete=complete,
                           final_differences=differences))
    require(file_digest(folder/"commit.json") == raw["seal"], "changed obligations")
    return dict(seal=raw["seal"], responses=file_digest(folder/"summary.json"), report=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for key in ("source", "decisions", "target", "folder"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    print(json.dumps(review(args.source, args.decisions, args.target, args.folder), sort_keys=True))
