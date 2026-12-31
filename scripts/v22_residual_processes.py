"""Independent public-prefix replay of an external endpoint request.

Recover omissions from the original arrays, not the solver's changes or
cached paths. All sites in the exchange format are one-based, row-major.
The ordered frames remain with the source; this contract is terminal only.
"""
from hashlib import sha256
from itertools import accumulate
from math import isqrt

import numpy as np

from scripts.v22_operational import digest, require

MODES = ("rate", "period", "consensus", "removed", "rebuilt")


def clocks(lengths, mode):
    """Count every (denominator, rate, phase), including non-reduced forms."""
    n = len(lengths)
    require(n and min(lengths) >= 0, "invalid time prefix")
    total = sum(lengths)
    timeline = list(enumerate(accumulate(lengths, initial=0)))
    classes = {}
    checked = least = shortest = 0

    def bucket(value):
        return classes.setdefault(value, dict(count=value, rate=None, period=None))

    for d in range(1, 2*n+1):
        # Enumerate numerators from an independent neighbourhood of the
        # end-to-end slope. Exclude impossible terminal cells up front.
        centre = total*d//n
        margin = (d+n-1)//n
        for r in range(max(0, centre-margin), centre+margin+1):
            if r*n//d > total or (r*n+d-1)//d < total:
                continue
            checked += 1
            residues = [count*d-t*r for t, count in timeline]
            lower, upper = max(residues), min(residues)+d
            if lower >= upper:
                continue
            least = least or d
            for phase in range(lower, upper):
                row = bucket(((n+1)*r+phase)//d-total)
                count, *witness = row["rate"] or [0, d, r, phase]
                row["rate"] = [count+1, *witness]
    for size in range(1, n//2+1):
        if (lengths[:size]*((n+size-1)//size))[:n] == lengths:
            shortest = shortest or size
            row = bucket(lengths[n % size])
            count, witness = row["period"] or [0, size]
            row["period"] = [count+1, witness]
    alternatives = [classes[k] for k in sorted(classes)]
    votes = [row["count"] for row in alternatives if
             mode == "consensus" or
             mode == "rate" and row["rate"] and row["rate"][1] == least or
             mode == "period" and row["period"] and row["period"][1] == shortest]
    proof = dict(limit=2*n, checked=checked, least=least, shortest=shortest, disagreement=len(classes) > 1)
    status = "defined" if len(votes) == 1 else "disagreement" if votes else "unresolved_time"
    return dict(proof=proof, alternatives=alternatives, status=status, count=votes[0] if len(votes) == 1 else None)


def image(frame, extent=None):
    frame = np.asarray(frame)
    require(frame.size and frame.dtype.kind in "iu" and frame.min() >= 0 and frame.max() <= 255, "invalid frame")
    if frame.ndim == 1:
        if extent is None:
            side = isqrt(frame.size)
            require(side*side == frame.size, "missing dimensions")
            extent = (side, side)
        frame = frame.reshape(extent)
    require(frame.ndim == 2 and (extent is None or tuple(extent) == frame.shape), "wrong frame dimensions")
    return frame.astype(np.uint8, copy=False)


def blocked(plan, invalid):
    return (plan["method"] in invalid or plan["binding"] in invalid or
            "ref" in plan and plan["ref"] in invalid or any(e in invalid for e in plan["sources"]))


def context(samples, frame, colors, start, mode):
    group = sorted(set(map(int, colors)))
    require(mode in MODES and start >= 1 and group and min(group) >= 0 and max(group) <= 255, "invalid scope")
    sources = []
    for i in range(start-1, len(samples)):
        sample = samples[i]
        button, x, y = sample.command
        require(1 <= button <= 5 and x == y == -1 or button == 6 and 0 <= x < 64 and 0 <= y < 64,
                "invalid command")
        require(sample.event and sample.event != samples[0].before and len(sample.windows) and
                (i == 0 or sample.before == samples[i-1].event), "broken residual prefix")
        actual = sample.windows[-1].reshape(-1)
        bound = samples[i+1].prior if i+1 < len(samples) else frame
        require(sample.prior.size == frame.size and np.array_equal(actual, bound.reshape(-1)),
                "unbound residual endpoint")
        sources.append(sample.event)
    require(len(set(sources)) == len(sources), "duplicate residual source")
    method = digest(["external-endpoint", 1, mode])
    binding = digest([method, group, sources[0] if sources else None])
    return dict(version=1, authority=False, mode=mode, method=method, binding=binding, group=group,
                start=start, sources=sources, extent=list(frame.shape), prior=sha256(frame.tobytes()).hexdigest())


def exterior(before, after, group, width):
    before = before.reshape(-1)
    after = after.reshape(-1)
    changes = []
    for i in np.flatnonzero(before != after).tolist():
        a, b = int(before[i]), int(after[i])
        if a not in group and b not in group:
            changes.append((i % width, i//width, a, b))
    return changes


def path(blocks):
    points = sorted((x, y) for block in blocks for x, y, _, _ in block)
    if len(points) < 2:
        return "insufficient_path", None
    dx, dy = (b-a for a, b in zip(*points[:2]))
    x, y = points[0]
    for i, point in enumerate(points[1:], 1):
        if point == points[i-1]:
            return "repeated_site", None
        if point != (x+dx*i, y+dy*i):
            return "irregular_path", None
    directions = []
    for order in (points, list(reversed(points))):
        offset = 0
        for block in blocks:
            if set(order[offset:offset+len(block)]) != {(x, y) for x, y, _, _ in block}:
                break
            offset += len(block)
        else:
            x, y = order[-1]
            directions.append([x, y, x-order[-2][0], y-order[-2][1]])
    return ("defined", directions) if directions else ("interleaved_path", None)


def extend_path(frame, directions, paint, count):
    h, w = frame.shape
    predictions = set()
    refusals = []
    for tail_x, tail_y, dx, dy in directions:
        writes = []
        for step in range(1, count+1):
            x, y = tail_x+step*dx, tail_y+step*dy
            if not (0 <= x < w and 0 <= y < h):
                refusals.append("outside")
                break
            if frame[y, x] != paint[0]:
                refusals.append("source_changed")
                break
            writes.append((y*w+x+1, paint[1]))
        else:
            predictions.add(tuple(sorted(writes)))
    if not predictions:
        return refusals[0], []
    if len(predictions) > 1:
        return "direction_disagreement", []
    return "defined", [list(w) for w in predictions.pop()]


def regenerate(rebuild, frame, group, blocks, finish):
    if rebuild is None:
        return finish("missing_generator")
    result = rebuild(blocks, extent=frame.shape, frame=frame)
    state = result["state"]
    require(result["authority"] is False and state in {"solved", "pending", "unknown", "conflict"},
            "invalid primitive reconstruction")
    proof = dict(state=state, certificate=result["certificate"])
    if state != "solved":
        return finish(state, proof)
    writes = {}
    h, w = frame.shape
    for x, y, old, new in result["edits"]:
        p = y*w+x+1
        if (p in writes or not (0 <= x < w and 0 <= y < h and frame[y, x] == old and old != new and
                                0 <= new <= 255 and old not in group and new not in group)):
            return finish("invalid_reconstruction", proof)
        writes[p] = new
    return finish("defined", proof, writes=[[p, writes[p]] for p in sorted(writes)])


def propose(samples, frame, colors, start, invalid, mode="rate", *, rebuild=None, extent=None):
    frame = image(frame, extent)
    ctx = context(samples, frame, colors, start, mode)
    trigger = paint = None

    def finish(status, proof=None, alternatives=None, writes=None):
        body = dict(ctx, trigger=trigger, status=status, proof=proof, alternatives=alternatives or [],
                    writes=writes or [])
        ref = digest(body)
        if ref in invalid:
            body.update(status="withdrawn", writes=[])
            ref = digest(body)
        return dict(body, ref=ref)

    if blocked(ctx, invalid):
        return finish("withdrawn")
    if not ctx["sources"]:
        return finish("empty")
    blocks = []
    for slot, sample in enumerate(samples[start-1:], start):
        block = exterior(sample.prior, sample.windows[-1], ctx["group"], frame.shape[1])
        blocks.append(block)
        for x, y, old, new in block:
            if trigger is None:
                trigger = dict(slot=slot, x=x, y=y, old=old, new=new)
                if mode == "removed":
                    return finish("removed")
                paint = [old, new]
            if mode != "rebuilt" and [old, new] != paint:
                return finish("mixed_transform", dict(slot=slot, x=x, y=y, old=old, new=new))
    if trigger is None:
        return finish("no_failure")
    if mode == "rebuilt":
        return regenerate(rebuild, frame, ctx["group"], blocks, finish)
    state, directions = path(blocks)
    proof = dict(lengths=list(map(len, blocks)), paint=paint, directions=directions)
    if state != "defined":
        return finish(state, proof)
    clock = clocks(proof["lengths"], mode)
    proof.update(clock=clock["proof"], count=clock["count"])
    if clock["status"] != "defined":
        return finish(clock["status"], proof, clock["alternatives"])
    status, writes = extend_path(frame, directions, paint, clock["count"])
    return finish(status, proof, clock["alternatives"], writes)


def verify(plan, samples, frame, colors, start, invalid, mode="rate", **kwargs):
    expected = propose(samples, frame, colors, start, invalid, mode, **kwargs)
    require(digest(expected) == digest(plan), "residual certificate or prefix changed")
    return expected


def sealed(plan):
    return plan["ref"] == digest({k: v for k, v in plan.items() if k != "ref"})


def protect(plan, claimed, *, invalid=(), frame=None):
    return (plan["status"] == "defined" and not blocked(plan, invalid) and sealed(plan) and
            (frame is None or sha256(image(frame, plan["extent"]).tobytes()).hexdigest() == plan["prior"]) and
            all(p not in claimed for p, _ in plan["writes"]))


def measure(plan, colors, before, after, *, claimed=(), invalid=()):
    before, after = (image(f, plan["extent"]) for f in (before, after))
    require(sealed(plan) and sha256(before.tobytes()).hexdigest() == plan["prior"] and
            sorted(set(map(int, colors))) == plan["group"], "external payment outside frozen scope")
    status = "withdrawn" if blocked(plan, invalid) else plan["status"]
    if status == "defined" and not protect(plan, claimed):
        status = "protected"
    if status != "defined":
        return dict(status=status, correct=None, missed=[], wrong=[], extra=[])
    actual = {y*before.shape[1]+x+1: new for x, y, _, new in
              exterior(before, after, plan["group"], before.shape[1])}
    writes = dict(plan["writes"])
    return dict(status=status, correct=writes == actual, missed=sorted(actual.keys()-writes.keys()),
                wrong=sorted(i for i in actual.keys() & writes.keys() if actual[i] != writes[i]),
                extra=sorted(writes.keys()-actual.keys()))
