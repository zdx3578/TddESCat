"""Reconstruct candidate contacts from full public intermediate images."""
from collections import defaultdict
from itertools import pairwise

from scripts.v21_motion_frontier import motion_offer, role_probe


def _patch(a, b):
    edits = [(x, y, c, b[y][x]) for y, row in enumerate(a) for x, c in enumerate(row) if b[y][x] != c]
    if not edits or len({p[2:] for p in edits}) > 1:
        return
    xs, ys, _, _ = zip(*edits)
    w, h = max(xs)-min(xs)+1, max(ys)-min(ys)+1
    if w*h == len(edits):
        return min(xs), min(ys), w, h, *edits[0][2:]


def measure_sweep(before, frames, after):
    if len(frames) < 4:
        return
    segments = [_patch(a, b) for a, b in pairwise(frames[:-1])]
    edges = []
    for i, (p, q) in enumerate(pairwise(segments)):
        if p and q and p[2:] == q[2:]:
            dx, dy = q[0]-p[0], q[1]-p[1]
            if (abs(dx), abs(dy)) in {(p[2], 0), (0, p[3])}:
                edges.append((i, (dx, dy)))
    if not edges or len({delta for i, delta in edges}) != 1 or edges[-1][0]-edges[0][0]+1 != len(edges):
        return
    i, stride = edges[0]
    x, y, w, h, ink, paint = segments[i]
    u, v = segments[edges[-1][0]+1][:2]
    area = min(x, u), min(y, v), abs(u-x)+w, abs(v-y)+h
    if before.single(area) != ink or after.single(area) != ink:
        return
    track = dict(phase=i+2, count=len(edges)+1, patch=(x, y, w, h), stride=stride, area=area,
                 ink=ink, paint=paint)
    markers = {}
    for key in before.unique.keys() & after.unique.keys():
        box = before.unique[key]
        if box != after.unique[key]:
            continue
        pixels = before.cells(box)
        inks = {image[b][a] for image in (frames[0], frames[-2]) for a, b in pixels}
        if len(inks) == 1 and box[-1] not in inks:
            markers[key] = inks.pop()
    return track, markers


def _gap(area, box):
    x, y, w, h = area
    a, b, u, v = box[:4]
    return max(x-a-u+1, a-x-w+1, 0)+max(y-b-v+1, b-y-h+1, 0)


def sweep_probes(history, screen, candidates):
    ids = {p["action"]["id"] for p in candidates if motion_offer(p)}
    if not ids:
        return {}
    result = defaultdict(list)
    triggers = {cmd[0] for _, cmd, _, end in history if cmd[0] in range(1, 6) and end.sweep}
    for trigger in sorted(triggers):
        group = [r for r in history if r[1][0] == trigger]
        if len(group) < 2 or any(not r[3].sweep for r in group):
            continue
        track, markers = group[0][3].sweep
        if any(r[3].sweep[0] != track for r in group):
            continue
        for key in sorted(markers.keys() & screen.unique.keys()):
            if any(r[3].sweep[1].get(key) != markers[key] for r in group):
                continue
            if any(key not in a.unique or key not in b.unique for _, _, a, b in history):
                continue
            positions = [r[2].unique[key] for r in group]
            area = track["area"]
            if len(set(positions)) < 2 or any(not _gap(area, p) for p in positions):
                continue
            box = screen.unique[key]
            outside = screen.cells(area).keys() - screen.cells(box).keys()
            if any(screen.pixels[y][x] != track["ink"] for x, y in outside):
                continue
            gap = _gap(area, box)
            sources = [dict(event=r[0], origin=p[:2]) for r, p in zip(group, positions)]
            evidence = dict(trigger=trigger, track=track, box=box, flash=markers[key], gap=gap, sources=sources)
            if gap == 0:
                if trigger in ids:
                    result[trigger].append(dict(evidence, landing=None, remaining=0))
                continue
            for aid, landing in role_probe(history, screen, key, ids-{trigger}).items():
                remaining = _gap(area, (*landing["target"], *key))
                if remaining < gap:
                    result[aid].append(dict(evidence, landing=landing, remaining=remaining))
    return result


def verify_reconsideration(arb, check, event, prior, response, history):
    """Derive the release of a primitive from the original receipt, including its ordinary delay."""
    from scripts.v20_target_audit import require
    from scripts.v21_receipt_dimensions import encoded
    from scripts.v21_response_operator import Screen

    receipt = check.get("intervention_feedback") or {}
    schedule = receipt.get("schedule") or {}
    choice = arb.get("choice") or {}
    sweeps = choice.get("operator_probe", {}).get("sweeps", ())
    if not sweeps:
        require("reconsideration" not in schedule, "Released primitive lacks a directed proposal")
        if schedule:
            require(type(schedule.get("repeats")) is int and schedule["repeats"] >= 0
                    and schedule.get("eligible_at") == arb["service_index"]+1+2*(schedule["repeats"]+1)**2,
                    "Changed ordinary primitive delay")
        return
    require(choice in arb["candidates"] and receipt.get("action") == choice["action"] == event["action"]
            and receipt.get("before") == event["before_ref"] and receipt.get("event") == event["event_id"]
            and history and history[-1][0] == event["before_ref"] and receipt.get("probe") == "primitive",
            "Detached sweep receipt")
    ordinal = arb["service_index"]+1
    keys = ("guid", "game_id", "levels_completed", "state", "available_actions")
    aligned = prior["state"] == "NOT_FINISHED" and all(prior[k] == response[k] for k in keys)
    measured = []
    after = Screen(response["frame"][-1])
    if aligned and all(s["landing"] and 0 < s["remaining"] < s["gap"] for s in sweeps):
        for s in sweeps:
            here = after.unique.get(tuple(s["box"][2:]))
            if (not here or tuple(s["landing"]["target"]) != here[:2]
                    or _gap(s["track"]["area"], here) != s["remaining"]):
                measured = []
                break
            measured.append(dict(trigger=s["trigger"], origin=s["box"], observed=here,
                                 prior=s["gap"], gap=s["remaining"]))
    if measured and history[-1][2].available_actions == prior["available_actions"]:
        old = history[-1][2].pixels
        start = prior["frame"][-1]

        def distance(a, b):
            return sum(u != v for left, right in zip(a, b) for u, v in zip(left, right))

        if distance(old, after.pixels) < min(distance(old, start), distance(start, after.pixels)):
            measured = []
    if measured:
        expected = dict(outcome="new_observation", eligible_at=ordinal, repeats=0, earlier=None,
                        reconsideration=dict(ordinary=ordinal+2, question=choice["question"], measured=measured))
        require(encoded(schedule) == encoded(expected), "Unverified sweep progress or missing ordinary delay")
    else:
        require("reconsideration" not in schedule and type(schedule.get("repeats")) is int
                and schedule["repeats"] >= 0 and schedule.get("eligible_at") == ordinal+2*(schedule["repeats"]+1)**2,
                "Unsupported immediate sweep continuation")
