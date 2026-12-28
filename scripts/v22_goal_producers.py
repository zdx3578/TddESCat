"""Public, unindexed inverse images for observed roles and already frozen planning goals."""
from collections import Counter, defaultdict

import numpy as np

from scripts.v21_goal_producers import verify_batch
from scripts.v22_health import identity, require
from scripts.v22_operational import (exposure_rows, features, legal, match, members,
                                     projection, response_frontier, unique_site)


def _jobs(history, before, menu, version):
    """Recover visible structural bindings before consulting the returned programs."""
    for pattern, locations in members(history, version).items():
        fixed = [site for site in locations if match(before, pattern, site)]
        moved = None if fixed else unique_site(before, pattern)
        if not fixed and moved is None:
            continue
        # A new location can disprove a translation but cannot license one.
        rows, change = [], set()
        sites = sorted(locations)
        for row in history:
            for site in sites:
                if not match(row["prior"], pattern, site):
                    continue
                rows.append((row, site))
                if row["command"][0] in menu and len(change) < 2:
                    u, v = site
                    change.add(any(row["after"][v+y, u+x] != old for x, y, old in pattern))
        if len(change) != 2:
            continue
        if moved is not None:
            exposed = exposure_rows(history, pattern, moved)
            if exposed:
                rows.extend((row, moved) for row in history if row["event"] in exposed)
                index = {r["event"]: i for i, r in enumerate(history)}
                rows.sort(key=lambda pair: (index[pair[0]["event"]], pair[1]))
        yield pattern, rows, fixed or [moved], moved


def _commands(pattern, examples, answers, inputs, axes, origin, moved, menu, frame):
    """For a pointer, every possible click must realize the entire tied nearest word."""
    generated = any("generated" in names for names in axes)
    seen = set()
    for (row, site), out, values in zip(examples, answers, inputs, strict=True):
        code, x, y = row["command"]
        if out is None or code not in menu:
            continue
        hold = all(a[2] == b for a, b in zip(pattern, out, strict=True))
        if site == moved and not hold:
            continue
        if code != 6:
            candidates = [(code, -1, -1)]
        elif hold or generated:
            candidates = [(code, x+origin[0]-site[0], y+origin[1]-site[1])]
        else:
            word = values["offsets"]
            key = ("word", word)
            if key in seen:
                continue
            seen.add(key)
            dx, dy = word[0]
            candidates = ((code, u+origin[0]+dx, v+origin[1]+dy) for u, v, _ in pattern)
        for cmd in candidates:
            if (not hold and cmd in seen) or not legal(cmd, frame, menu):
                continue
            if code == 6 and not generated and not hold and values["offsets"] != ((0, 0),):
                if features(pattern, origin, cmd, 0)["offsets"] != values["offsets"]:
                    continue
            if not hold:
                seen.add(cmd)
            yield hold, cmd, values


def independent_roles(history, before, menu, version, previous, *, holds=None):
    """Exhaust observed command fibres only. No supplied candidate, count or answer is an input."""
    prior = {r["event"]: r for r in history}
    targets, writers = {}, defaultdict(set)
    for pattern, rows, locations, moved in _jobs(history, before, menu, version):
        inputs, answers, _, _, axes = response_frontier(pattern, rows, prior)
        if not axes or not set(axes[0]) & {"command", "radius", "offsets", "generated"}:
            continue
        baseline = tuple(p[2] for p in pattern)
        tables = [{projection(v, key): result for v, result in zip(inputs, answers, strict=True)}
                  for key in axes]
        positives = {(projection(v, axes[0]), v["command"]) for v, result in zip(inputs, answers, strict=True)
                     if result is not None and result != baseline}
        contact = defaultdict(set)
        if holds is not None:
            for row, (u, v) in rows:
                a, x, y = row["command"]
                if a == 6:
                    kept = all(row["after"][v+dy, u+dx] == old for dx, dy, old in pattern)
                    contact[int(row["prior"][y, x])].add(bool(kept))
            if any(len(answers_at) != 1 for answers_at in contact.values()):
                contact.clear()
        for origin in locations:
            rivals, feasible = set(), {}
            for hold, cmd, values in _commands(pattern, rows, answers, inputs, axes, origin, moved, menu, before):
                # All alternatives must agree after rebinding the current history and origin.
                current = dict(values, binding=origin, preceding=previous)
                group = projection(current, axes[0])
                answer = tables[0].get(group)
                if answer is None or any(table.get(projection(current, key)) != answer
                                         for key, table in zip(axes[1:], tables[1:], strict=True)):
                    continue
                if hold:
                    if answer == baseline and group == projection(values, axes[0]):
                        rivals.add(cmd)
                elif answer != baseline and (group, cmd[0]) in positives:
                    feasible[cmd] = answer
            if not rivals:
                continue
            computed = {}
            for cmd, answer in feasible.items():
                if answer not in computed:
                    points = tuple((x+origin[0], y+origin[1], old, new)
                                   for (x, y, old), new in zip(pattern, answer, strict=True))
                    computed[answer] = identity(points)
                    targets[computed[answer]] = points
                writers[computed[answer]].add(cmd)
                if cmd[0] == 6 and contact.get(int(before[cmd[2], cmd[1]])) == {True}:
                    holds.update((cmd, x, y, old) for x, y, old, _ in targets[computed[answer]])
    return targets, writers


def joint_solutions(targets, writers, *, holds=()):
    """One command must meet all obligations even when overlapping writers disagree."""
    claims = defaultdict(dict)
    conflicts = defaultdict(set)
    for cmd, x, y, old in holds:
        claims[cmd][x, y] = old
    for goal, commands in writers.items():
        for cmd in commands:
            for x, y, _, value in targets[goal]:
                if claims[cmd].setdefault((x, y), value) != value:
                    conflicts[cmd].add((x, y))
    result = {}
    for goal, commands in writers.items():
        forbidden = {p[:2] for p in targets[goal]}
        result[goal] = {cmd for cmd in commands if not conflicts[cmd] & forbidden}
    return result


def reconstructed_goals(report, history, prior, before, current, claims, arbitration):
    """Group the physical rows back by whole goal; preserve lost and rejected candidates."""
    if not report or report["stamp"]["locked"]:
        return [], Counter(locked=1) if report else Counter(no_domain=1)
    ids = report["events"]
    require(current not in ids and len(ids) == len(set(ids)) and set(ids) <= history.keys(),
            "goal history contains a future or duplicate receipt")
    previous = history[before]["command"][0] if before in ids else 0
    frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
    joint = report.get("joint") or {}
    holds = set() if joint.get("version") == 2 else None
    targets, writers = independent_roles([history[k] for k in ids], frame, prior["available_actions"],
                                         report.get("member_version", 1), previous, holds=holds)
    offers = report["offers"]
    prepared, retained, consumed, issued = (defaultdict(set) for _ in range(4))
    readers = {c["operational_probe"]["supplier"] for c in arbitration["candidates"]
               if c["source"] == "operational" and c["ready"]}
    for row in (*offers, *joint.get("rejected", [])):
        goal = row["target"]
        cmd = tuple(row["command"])
        require(cmd not in prepared[goal], "duplicate producer at the same goal")
        prepared[goal].add(cmd)
        if "supplier" in row:
            retained[goal].add(cmd)
            if row["admitted"] and row["supplier"] in readers:
                consumed[goal].add(cmd)
    for claim in claims:
        if claim["kind"] == "operational":
            issued[claim["target"]].add(tuple(claim["command"]))
    # Keep the existing GAP proof and independently computed set apart.
    cores = {}
    for proof in joint.get("proofs", ()):
        index = joint["order"][proof["anchor"]-1]
        anchor = offers[index-1] if index > 0 else joint["rejected"][-index-1]
        require(anchor["target"] not in cores, "repeated joint proof")
        cores[anchor["target"]] = proof["core"]
    solutions = joint_solutions(targets, writers, holds=holds or ())
    records, totals = [], Counter()
    for goal in sorted(writers.keys() | prepared.keys()):
        possible, selected = writers[goal], solutions.get(goal, set())
        found, approved = prepared[goal], retained[goal]
        missed, extra = possible-found, found-possible
        valid = bool(selected and approved == selected and goal in cores and not cores[goal])
        no_solution = bool(possible and not selected)
        recorded = bool(goal in cores and possible and not missed and not extra and approved == selected
                        and bool(cores[goal]) == no_solution)
        error = ("producer" if missed or extra else "joint_filter" if not recorded
                 else "issue_rewrite" if issued[goal]-consumed[goal] else None)
        totals.update(feasible_producers=len(possible), recalled_producers=len(possible & found),
                      erroneous_exclusions=len(missed), unverified_producers=len(extra),
                      joint_questions=int(bool(possible)), joint_unsatisfied=int(no_solution),
                      joint_verified=int(recorded), solvable=int(bool(selected)),
                      adopted=int(valid and bool(issued[goal] & consumed[goal] & selected)),
                      admitted_goals=int(bool(consumed[goal])), issued_goals=int(bool(issued[goal])))
        records.append(dict(problem=goal, producers=len(possible), recalled=len(possible & found),
                            feasible=len(selected), accepted=len(approved), read=len(consumed[goal]),
                            issued=bool(issued[goal]), core=cores.get(goal), error=error,
                            first_missing=list(min(missed)) if missed else None,
                            first_extra=list(min(extra)) if extra else None))
    return records, totals


def planning_goals(decision, prior, before, history, limit):
    """Check the independent write profiles. A retained capacity is never a proof of feasibility."""
    batch = decision.get("goal_batch")
    if not batch:
        return [], Counter(planning_unavailable=1)
    arb = decision["task_arbitration"]
    result = verify_batch(batch, prior, before, arb["choice"], history, limit, arb)
    counts = Counter({"planning_"+k: v for k, v in result.items()})
    rows = []
    for index in batch.get("pending", []):
        goal = batch["inputs"][index-1]
        bound = []
        for t in batch["evaluations"]:
            if any(r["target"] == index for r in t["bindings"]):
                bound.append([t["contract"]["rule"], t["contract"]["version"], t["command"]])
        consumers = [v["question"] for p in batch["programs"] if p["target"] == index and p["producer"]
                     for v in p["votes"] if v["served"]]
        rows.append(dict(problem=identity(goal["query"]), index=index, bound=bound, consumed=consumers,
                         rejected=[dict(rule=r["rule"], **e) for r in batch["rules"]
                                   for e in batch["profiles"][r["profile"]]["exclusions"] if e["target"] == index]))
    counts.update(planning_goals=len(rows), planning_used=sum(bool(r["consumed"]) for r in rows))
    return rows, counts
