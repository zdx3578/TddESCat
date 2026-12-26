"""Rebuild local and common motion from a public pre-action prefix."""
from collections import Counter

import numpy as np

from scripts.v21_action_category import require
from scripts.v21_ordered import net_edits


def origin(image, form):
    """Intersect positions compatible with every occurrence, retaining ties."""
    options = None
    for u, v, c in form:
        ys, xs = np.nonzero(image == c)
        sites = set(zip(xs-u, ys-v, strict=True))
        options = sites if options is None else options & sites
    require(options is not None and len(options) == 1, "ambiguous actor binding")
    return tuple(map(int, options.pop()))


def erase(image, pose, mask):
    background = image.copy()
    x, y = pose["origin"]
    h, w = image.shape
    for u, v, c in pose["form"]:
        require(0 <= x+u < w and 0 <= y+v < h and not mask[y+v, x+u]
                and background[y+v, x+u] == c, "invalid actor extent")
        background[y+v, x+u] = pose["background"]
    return background


def paint(image, pose, pulse, shift, mask):
    changed = image.copy()
    ox, oy = pose["origin"]
    dx, dy = shift
    h, w = image.shape
    for x, y, c in pulse:
        i, j = oy+dy+y, ox+dx+x
        require(0 <= i < h and 0 <= j < w and not mask[i, j]
                and changed[i, j] == pose["background"] and 0 <= c <= 255, "unbound course member")
        changed[i, j] = c
    return changed


def sample(history, key, pose, mask, command, n):
    require(key in history, "unsettled course")
    cmd, before, frames = history[key]
    require(tuple(cmd) == tuple(command) and before.shape == mask.shape and len(frames) >= n > 0
            and all(np.array_equal(f[mask], frames[-1][mask]) for f in frames), "unrelated course")
    x, y = origin(before, pose["form"])
    source = dict(pose, origin=[x, y])
    clean = erase(before, source, mask)
    pulses = []
    for f in frames[:n]:
        ys, xs = np.nonzero(~mask & (clean != f))
        require(len(xs) and np.all(clean[ys, xs] == pose["background"]), "changed pulse background")
        pulses.append(sorted([int(j-x), int(i-y), int(f[i, j])] for i, j in zip(ys, xs, strict=True)))
    return before, frames, source, pulses


def timeline(before, pose, mask, pulse, loop, fixed):
    """Use cumulative slices of one cleaned reference, separately from Julia's adjacent shifts."""
    from scripts.v21_viewport_audit import overlap

    clean = erase(before, pose, mask)
    for x, y, b, a in fixed:
        require(mask[y, x] and clean[y, x] == b and a != b, "moving screen layer")
        clean[y, x] = a
    full = np.ones_like(mask)
    result = [(paint(clean, pose, basis, [0, 0], mask), full) for basis in pulse]
    if loop is None:
        return result
    dx, dy = loop["step"]
    tx, ty = loop["net"]
    require(bool(dx) != bool(dy) and abs(tx) < before.shape[1] and abs(ty) < before.shape[0],
            "bad transverse motion")
    n = (tx or ty)//(dx or dy)
    require(0 < n and (n*dx, n*dy) == (tx, ty), "unreachable phase")
    for k in range(1, n):
        result.append((paint(clean, pose, pulse[-1], (-k*dx, -k*dy), mask), full))
    u, v = pose["step"]
    stage = paint(clean, pose, pose["output"], (u-tx, v-ty), mask)
    result.append((stage, full))
    for k in range(1, n+1):
        a, b = overlap(mask.shape, [k*dx, k*dy])
        require(not np.any(mask[a] & ~mask[b]), "transported screen site")
        pixels = np.zeros_like(stage)
        known = mask.copy()
        known[b] = True
        pixels[b] = stage[a]
        pixels[mask] = clean[mask]
        result.append((pixels, known))
    result.extend([result[-1]] * loop["tail"])
    return result


def supported(prediction, actual, closed):
    require(len(actual) == len(prediction) if closed else len(actual) >= len(prediction),
            "existing length counterexample")
    for (f, known), raw in zip(prediction, actual):
        require(np.all((raw == f) | ~known), "existing phase counterexample")


def verify_course(before, local, projected, command, pose, mask, proof, history, reads):
    from scripts.v21_viewport_audit import motion, strongest, transverse

    course = proof["course"]
    require(set(course) == {"seed", "fixed", "pulses", "loop", "duration"}, "bad course")
    fixed, seed, loop = course["fixed"], course["seed"], course["loop"]
    n = len(course["pulses"])
    require(n and seed in reads and fixed == sorted(
        list(row) for row in net_edits(before, local) if mask[row[1], row[0]]), "unbound lead")
    _, short, _, small = sample(history, seed, pose, mask, command, n)
    require(len(short) == n and np.array_equal(timeline(before, pose, mask, small, None, fixed)[-1][0], local),
            "wrong short endpoint")
    sources = [proof["anchor"], seed]
    if loop is None:
        pulses = small
        require(course["duration"] is None, "premature termination")
    else:
        event = loop["source"]
        sources.append(event)
        require(event in reads, "unread motion")
        a, frames, previous, pulses = sample(history, event, pose, mask, command, n)
        shift = strongest(a, frames[-1])
        require(shift is not None and transverse(a, previous) == list(shift), "unproved reference shift")
        run = motion(a, frames, shift)
        i, j, step = run["start"], run["stop"], run["shift"]
        offsets = [[k*d for d in step] for k in range(1, j-i+2)]
        syntax = [["measure_phase", [2]], ["scale", [1, 7]], ["equal_offset", [3, 8]], ["arrows", [4, 1]]]
        require(i-1-n == j-i+1 and loop == dict(source=event, step=step, offsets=offsets,
                net=proof["shift"], tail=len(frames)-j, syntax=syntax), "bad phase program")
        screen = [r for r in net_edits(a, frames[-1]) if mask[r[1], r[0]]]
        trial = timeline(a, previous, mask, pulses, dict(loop, net=shift), screen)
        supported(trial, frames, True)
    require(pulses == course["pulses"] and all(set(map(tuple, x)) <= set(map(tuple, y))
            for x, y in zip(small, pulses, strict=True)), "lost pulse members")
    prediction = timeline(before, pose, mask, pulses, loop, fixed)
    if loop:
        require(course["duration"] == len(prediction), "bad duration")
        supported([prediction[-1]], [projected], True)
    for cmd, prior, frames in history.values():
        if tuple(cmd) == tuple(command) and np.array_equal(prior, before):
            supported(prediction, frames, loop is not None)
    left, right = sum(map(len, small)), sum(map(len, pulses))
    chart = dict(common=left, equal=left, residual=0, entered=right-left, lost=0, classes=right,
                 blocks=(right+15)//16 if proof["native"] else 0)
    return chart, list(dict.fromkeys(sources))


def recount(before, frames, pose, mask, course):
    rows = timeline(before, pose, mask, course["pulses"], course["loop"], course["fixed"])
    previous, visible = before, np.ones_like(mask)
    counts, first_error = Counter(), None
    for t, (pred, known) in enumerate(rows):
        edits = known & visible & (previous != pred)
        counts["writes"] += int(edits.sum())
        counts["known"] += int(known.sum())
        counts["complete"] += int(known.all())
        if t < len(frames):
            actual = frames[t]
            start = before if not t else frames[t-1]
            good = known & (actual == pred)
            counts["hits"] += int(np.count_nonzero(good & edits & (previous == start)))
            counts["correct"] += int(good.sum())
            counts["exact"] += int(good.all())
            wrong = not np.array_equal(good, known)
        else:
            wrong = True
        if wrong and first_error is None:
            first_error = t+1
        previous, visible = pred, known
    stopped = None if course["duration"] is None else len(frames) == course["duration"]
    return dict(predicted=len(rows), actual=len(frames), first_error=first_error, stopped=stopped,
                **{k: counts[k] for k in ("known", "correct", "complete", "exact", "hits", "writes")})
