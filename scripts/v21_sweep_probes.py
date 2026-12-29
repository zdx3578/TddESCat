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


def gates(before, frames, track, axis):
    """Find a restored connected region with one incident rectangular notch."""
    from tests.bench.v14_numeric_process import components

    shape = track["patch"][2:]
    other = 1-axis
    for ink, cells in components(before.pixels):
        if ink == track["ink"]:
            continue
        start = tuple(map(min, zip(*cells)))
        end = tuple(map(max, zip(*cells)))
        size = tuple(b-a+1 for a, b in zip(start, end))
        if size[0]*size[1] - len(cells) != shape[0]*shape[1]:
            continue
        area = (*start, *size)
        image = before.cells(area)
        missing = image.keys() - set(cells)
        hole = tuple(map(min, zip(*missing)))
        front = start[axis] if track["stride"][axis] > 0 else end[axis]+1-shape[axis]
        if (hole[axis] != front or hole[other] <= start[other] or hole[other]+shape[other] > end[other]
                or before.single((*hole, *shape)) != track["ink"]
                or any(frames[-1][y][x] != v for (x, y), v in image.items())):
            continue
        # Derive the first uniform replacement from successive images.
        for i, (old, new) in enumerate(pairwise(frames), 2):
            if (all(old[y][x] == ink for x, y in cells)
                    and len(replacement := {new[y][x] for x, y in cells}) == 1 and ink not in replacement):
                yield dict(box=(*area, ink), hole=hole, phase=i, flash=replacement.pop())
                break


def fork_constraint(receipt, track, box, flash):
    """Intersect the offsets implied by both measured flanks of a deflection."""
    event, _, before, after = receipt
    frames = getattr(after, "branch_frames", None)
    if not frames or len(frames) < 4:
        return
    if any(image[y][x] != flash for x, y in before.cells(box) for image in (frames[0], frames[-2])):
        return
    stride = track["stride"]
    axis = int(stride[0] == 0)
    other = 1-axis
    origin = track["patch"][:2]
    shape = track["patch"][2:]
    openings = list(gates(before, frames, track, axis))
    if len(openings) < 2:
        return

    def painted(point, phase):
        tile = (*point, *shape)
        cells = before.cells(tile)
        return (cells and 1 < phase < len(frames) and before.single(tile) == after.single(tile) == track["ink"]
                and all(frames[phase-2][y][x] == track["ink"] and frames[phase-1][y][x] == track["paint"]
                        for x, y in cells))

    # Follow the original incident ray to the face touching the role.
    tip = list(origin)
    phase = track["phase"]
    while phase < track["phase"] + track["count"] and painted(tip, phase):
        tip[axis] += stride[axis]
        phase += 1
    if phase == track["phase"] or not (box[axis] == tip[axis] if stride[axis] > 0
                                       else box[axis]+box[axis+2] == tip[axis]+shape[axis]):
        return
    if not box[other] <= tip[other] <= box[other]+box[other+2]-shape[other]:
        return
    tip[axis] -= stride[axis]
    sides = []
    offsets = set()
    for sign in (-1, 1):
        point, tick = tip.copy(), phase
        while box[other] <= point[other] < box[other]+box[other+2]:
            point[other] += sign*shape[other]
            if not painted(point, tick):
                return
            tick += 1
        if point[other] != (box[other]-shape[other] if sign < 0 else box[other]+box[other+2]):
            return
        corner = tuple(point)
        point[axis] += stride[axis]
        first = tick
        while painted(point, tick):
            tick += 1
            point[axis] += stride[axis]
        if tick - first < 2:
            return
        landed = [g for g in openings if g["hole"][axis] == point[axis] and tick <= g["phase"]
                  and g["box"][other] <= point[other] <= g["box"][other]+g["box"][other+2]-shape[other]]
        if len(landed) != 1:
            return
        gate, = landed
        offsets.add(gate["hole"][other]-point[other])
        sides.append(dict(corner=corner, first=first, count=tick-first, gate=gate))
    if len(offsets) != 1 or 0 in offsets or sides[0]["gate"] == sides[1]["gate"]:
        return
    target = list(box[:2])
    target[other] += offsets.pop()
    if not target[other] <= tip[other] <= target[other]+box[other+2]-shape[other]:
        return
    return dict(event=event, origin=box[:2], incident=tuple(tip), sides=sides, target=tuple(target))


def fork_offers(history, screen, trigger, group, ids, result):
    old, hit = group[:-1], group[-1]
    if len(old) < 2 or any(not r[3].sweep for r in old):
        return
    track, markers = old[0][3].sweep
    if any(r[3].sweep[0] != track for r in old):
        return
    axis = int(track["stride"][0] == 0)
    for key in sorted(markers.keys() & screen.unique.keys()):
        if any(r[3].sweep[1].get(key) != markers[key] for r in old):
            continue
        if any(key not in a.unique or key not in b.unique for _, _, a, b in history):
            continue
        positions = [r[2].unique[key] for r in old]
        contact = hit[2].unique[key]
        box = screen.unique[key]
        if (len(set(positions)) < 2 or any(not _gap(track["area"], p) for p in positions)
                or contact != hit[3].unique[key] or _gap(track["area"], contact) or _gap(track["area"], box)
                or box[axis] != contact[axis]):
            continue
        constraint = fork_constraint(hit, track, contact, markers[key])
        if not constraint or any(screen.cells(s["gate"]["box"]) != hit[2].cells(s["gate"]["box"])
                                 for s in constraint["sides"]):
            continue
        if any(screen.pixels[y][x] != track["ink"] for x, y in screen.cells(track["area"]).keys()
               - screen.cells(box).keys()):
            continue
        sources = [dict(event=r[0], origin=r[2].unique[key][:2]) for r in old]
        gap = abs(box[1-axis] - constraint["target"][1-axis])
        evidence = dict(trigger=trigger, track=track, box=box, flash=markers[key], gap=gap, sources=sources,
                        fork=constraint)
        if not gap and trigger in ids:
            result[trigger].append(dict(evidence, landing=None, remaining=0))
        if gap:
            for aid, landing in role_probe(history, screen, key, ids-{trigger}).items():
                if tuple(landing["target"]) == constraint["target"]:
                    result[aid].append(dict(evidence, landing=landing, remaining=0))


def contact_offers(history, screen, ids, result, evidence, origin):
    """A fresh straight track offers one contact test, with a measured inverse.

    An identical exposure by itself says nothing about the track off its
    observed origin. Require a new reachable intersection and, separately,
    the actual landing before allowing another trigger.
    """
    exposure = evidence["sources"][-1]["event"]
    trigger, box = evidence["trigger"], evidence["box"]
    key = box[2:]
    event, command, before, _ = history[-1]
    if evidence["gap"]:
        if event != exposure or box != origin:
            return
        for aid, step in role_probe(history, screen, key, ids-{trigger}).items():
            if not step["visited"] and not _gap(evidence["track"]["area"], (*step["target"], *key)):
                result[aid].append(dict(evidence, landing=step, remaining=0,
                                        contact=dict(exposure=exposure, arrival=None)))
    elif (trigger in ids and history[-2][0] == exposure and command[0] in range(1, 6)
          and command[0] != trigger and before.unique[key] == origin):
        step = role_probe(history[:-1], before, key, {command[0]}).get(command[0])
        if step and not step["visited"] and step["target"] == box[:2]:
            arrival = dict(event_id=event, id=command[0], approach=step)
            result[trigger].append(dict(evidence, landing=None, remaining=0,
                                        contact=dict(exposure=exposure, arrival=arrival)))


def sweep_probes(history, screen, candidates, *, forks=False, contacts=False):
    ids = {p["action"]["id"] for p in candidates if motion_offer(p)}
    if not ids:
        return {}
    result = defaultdict(list)
    triggers = {cmd[0] for _, cmd, _, end in history if cmd[0] in range(1, 6) and end.sweep}
    for trigger in sorted(triggers):
        group = [r for r in history if r[1][0] == trigger]
        if len(group) < 2 or not group[0][3].sweep:
            continue
        track, markers = group[0][3].sweep
        if any(not r[3].sweep or r[3].sweep[0] != track for r in group):
            if forks:
                fork_offers(history, screen, trigger, group, ids, result)
            continue
        for key in sorted(markers.keys() & screen.unique.keys()):
            if any(r[3].sweep[1].get(key) != markers[key] for r in group):
                continue
            if any(key not in a.unique or key not in b.unique for _, _, a, b in history):
                continue
            positions = [r[2].unique[key] for r in group]
            area = track["area"]
            if any(not _gap(area, p) for p in positions):
                continue
            box = screen.unique[key]
            outside = screen.cells(area).keys() - screen.cells(box).keys()
            if any(screen.pixels[y][x] != track["ink"] for x, y in outside):
                continue
            gap = _gap(area, box)
            sources = [dict(event=r[0], origin=p[:2]) for r, p in zip(group, positions)]
            evidence = dict(trigger=trigger, track=track, box=box, flash=markers[key], gap=gap, sources=sources)
            if len(set(positions)) == 1:
                if contacts:
                    contact_offers(history, screen, ids, result, evidence, positions[0])
                continue
            if gap == 0:
                if trigger in ids:
                    result[trigger].append(dict(evidence, landing=None, remaining=0))
                continue
            for aid, landing in role_probe(history, screen, key, ids-{trigger}).items():
                remaining = _gap(area, (*landing["target"], *key))
                if remaining < gap:
                    result[aid].append(dict(evidence, landing=landing, remaining=remaining))
    return result


def verify_reconsideration(arb, check, event, prior, response, history, *, adaptive=False):
    """Derive the release of a primitive from the original receipt, including its ordinary delay."""
    from scripts.v20_target_audit import require
    from scripts.v21_receipt_dimensions import encoded
    from scripts.v21_response_operator import Screen

    receipt = check.get("intervention_feedback") or {}
    schedule = receipt.get("schedule") or {}
    choice = arb.get("choice") or {}
    sweeps = choice.get("operator_probe", {}).get("sweeps", ())
    def release(repeats):
        ordinal = arb["service_index"] + 1
        return ordinal if adaptive else ordinal + 2 * (repeats + 1) ** 2

    if not sweeps:
        require("reconsideration" not in schedule, "Released primitive lacks a directed proposal")
        if schedule:
            require(type(schedule.get("repeats")) is int and schedule["repeats"] >= 0
                    and schedule.get("eligible_at") == release(schedule["repeats"]),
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
                and schedule["repeats"] >= 0 and schedule.get("eligible_at") == release(schedule["repeats"]),
                "Unsupported immediate sweep continuation")
