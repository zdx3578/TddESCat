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
