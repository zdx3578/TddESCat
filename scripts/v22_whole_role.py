"""Derive invariant and conditional edits using disjoint historical interventions only."""
from collections import Counter, defaultdict

import numpy as np

from scripts.v22_operational import digest, require
from scripts.v22_partial_roles import compile_roles
from scripts.v22_reader_branches import observed_roles
from scripts.v22_transfer_scope import resolve, apply, predict


def edits(before, after):
    a, b = np.asarray(before), np.asarray(after)
    require(a.shape == b.shape and a.ndim == 2, "different observation shape")
    y, x = np.nonzero(a != b)
    return [[u, v, int(a[v, u]), int(b[v, u])] for u, v in zip(x.tolist(), y.tolist(), strict=True)]


def shared(panels):
    roots, frames, common = [], [], []
    events = set()
    sites, subjects = defaultdict(set), defaultdict(set)
    for panel in panels:
        require(set(panel) == {"frame", "arms"} and all(set(a) == {"command", "frames"} for a in panel["arms"]),
                "unrequested historical input")
        before, names, commands, _ = observed_roles(panel)
        require(events.isdisjoint(names) and len(set(map(tuple, commands))) == len(names), "repeated arm")
        events.update(names)
        if len(names) < 2:
            continue
        frame = panel["frame"]
        observations = np.asarray([a["frames"][-1] for a in panel["arms"]])
        stable = np.where((observations == observations[0]).all(axis=0), observations[0], frame)
        changes = edits(frame, stable)
        for u, v, prior, after in changes:
            sites[prior].add((u, v))
            subjects[prior].add(before)
        roots.append(digest([before, names]))
        frames.append(frame)
        common.append(stable)
    result = []
    for prior in sorted(sites):
        if len(sites[prior]) < 2 or len(subjects[prior]) < 2:
            continue
        rows = []
        for j, (family, frame, output) in enumerate(zip(roots, frames, common, strict=True)):
            for y, row in enumerate(frame):
                for x, value in enumerate(row):
                    if value == prior:
                        rows.append((digest([family, [x, y]]), j, x, y, (int(output[y, x]),)))
        proof = resolve(((0, 0, prior),), rows, frames)
        result.append(dict(prior=prior, roots=roots, proof=proof, id=digest([prior, roots, proof])))
    return result


def project(rules, frame):
    missing, changes = [], []
    by = {r["prior"]: r["proof"] for r in rules}
    for y, row in enumerate(frame):
        for x, value in enumerate(row):
            if value not in by:
                continue
            answer = apply(by[value], frame, (x, y))["value"]
            if answer is None:
                missing.append([x, y])
            elif answer[0] != value:
                changes.append([x, y, value, answer[0]])
    return dict(edits=changes, missing=sorted(missing))


def sample(labels):
    buckets = {k: sorted([cmd for cmd, status in labels.items() if status == k], key=digest)
               for k in ("change", "hold")}
    n = min(map(len, buckets.values()))

    def take(start):
        return list(map(list, sorted(cmd for bucket in buckets.values() for cmd in bucket[start:n:2])))

    return dict(study=take(0), held=take(1), seal=digest(sorted(labels.items())), change=len(buckets["change"]),
                hold=len(buckets["hold"]), uncertain=sum(s == "uncertain" for s in labels.values()))


def combine(frame, common, claims, missing=()):
    outputs = defaultdict(set)
    gaps = set(map(tuple, missing))
    for x, y, before, after in common:
        require(frame[y][x] == before, "invalid precondition")
        outputs[x, y].add(after)
    for claim in claims:
        if claim["after"] is None:
            gaps.update(map(tuple, claim["members"]))
        else:
            for point, value in zip(claim["members"], claim["after"], strict=True):
                outputs[tuple(point)].add(value)
    conflict = sorted([x, y] for (x, y), values in outputs.items() if len(values) > 1)
    changes = None
    if not gaps and not conflict:
        changes = [[x, y, frame[y][x], next(iter(outputs[x, y]))]
                   for x, y in sorted(outputs, key=lambda p: p[::-1]) if frame[y][x] not in outputs[x, y]]
    return dict(edits=changes, missing=list(map(list, sorted(gaps))), conflicts=conflict)


def candidates(models, rules, request):
    # Build the inverse images with translated arrays. The native engine
    # instead grows outgoing commands from individual binding origins.
    frame, excluded = request["frame"], set(map(tuple, request["exclude"]))
    grid = np.asarray(frame)
    height, width = grid.shape
    possible = set()
    for model in models:
        for chart in model["charts"]:
            valid = np.ones(grid.shape, dtype=bool)
            for dx, dy, value in chart["shape"]:
                test = np.roll(grid, (-dy, -dx), axis=(0, 1))
                if dx > 0:
                    valid[:, -dx:] = False
                elif dx < 0:
                    valid[:, :-dx] = False
                if dy > 0:
                    valid[-dy:, :] = False
                elif dy < 0:
                    valid[:-dy, :] = False
                valid &= test == value
            y, x = np.nonzero(valid)
            for reading in chart["readings"]:
                code, dx, dy = reading["key"]
                if code not in request["menu"]:
                    continue
                possible.update((code, u, v) for u, v in zip((x+dx).tolist(), (y+dy).tolist(), strict=True)
                                if 0 <= u < width and 0 <= v < height)
    query = dict(frame=frame, menu=request["menu"], commands=list(map(list, sorted(possible-excluded))))
    rows = defaultdict(list)
    for claim in predict(models, rules, query):
        rows[tuple(claim["command"])].append(claim)
    outcome = {k: combine(frame, [], claims)["edits"] for k, claims in rows.items()}
    return {k: "uncertain" if edit is None else "change" if edit else "hold" for k, edit in outcome.items()}


def discover(panels, request):
    require(set(request) in ({"frame", "menu", "commands"}, {"frame", "menu", "exclude"}),
            "unexpected proposed question")
    models, rules = compile_roles(panels, application=request if 'commands' in request else None)
    invariants = shared(panels)
    frame = request["frame"]
    common = project(invariants, frame)
    prior = {tuple(a["command"]) for p in panels for a in p["arms"]}
    if "exclude" in request:
        require(prior <= set(map(tuple, request["exclude"])), "missed historical command")
        proposal = sample(candidates(models, rules, request))
        commands = proposal["study"] + proposal["held"]
    else:
        proposal, commands = None, request["commands"]
    require(len(commands) == len(set(map(tuple, commands))) and prior.isdisjoint(map(tuple, commands)),
            "training leakage or reused command")
    claims = predict(models, rules, dict(frame=frame, menu=request["menu"], commands=commands))
    index = defaultdict(list)
    for row in claims:
        index[tuple(row["command"])].append(row)
    forecasts = []
    for cmd in commands:
        rows = index[tuple(cmd)]
        result = combine(frame, common["edits"], rows, common["missing"])
        forecasts.append(dict(command=cmd, roles=len(rows), **result))
    return dict(models=list(map(digest, models)), rules=rules, invariants=invariants,
                proposal=proposal, common=common, claims=claims, forecasts=forecasts)


def compare(request, forecasts, images):
    counts = Counter(issued=0, unknown=0, withheld=0, exact=0, errors=0, charged=0, actual=0,
                     predicted=0, hits=0, missed=0, outside=0, false_change=0, wrong_value=0)
    require(request["commands"] == [row["command"] for row in forecasts] == list(map(list, images)),
            "different command order")
    for row in forecasts:
        counts["issued"] += 1
        frame = images[tuple(row["command"])]
        if frame is None:
            counts["unknown"] += 1
            continue
        expected = row["edits"]
        if expected is None:
            counts["withheld"] += 1
            continue
        actual = {(x, y): a for x, y, b, a in edits(request["frame"], frame)}
        forecast = {(x, y): a for x, y, b, a in expected}
        require(len(forecast) == len(expected) and all(request["frame"][y][x] == b != a for x, y, b, a in expected),
                "wrong forecast input or duplicate site")
        hit = sum(actual.get(k) == v for k, v in forecast.items())
        wrong = len(actual.keys() & forecast.keys())-hit
        counts.update(charged=sum(map(len, frame)), actual=len(actual), predicted=len(forecast), hits=hit,
                      missed=len(actual)-hit, outside=len(forecast)-hit, false_change=len(forecast.keys()-actual.keys()),
                      wrong_value=wrong, errors=len(actual.keys() | forecast.keys())-hit, exact=actual == forecast)
    return dict(counts)
