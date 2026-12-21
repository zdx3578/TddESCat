"""Independent support, colour conservation and shifted command reconstruction."""
from collections import Counter, defaultdict
from itertools import pairwise
from math import atan2
import weakref

from scripts.v21_response_clocks import section, trace
from tests.bench.v14_numeric_process import components


def contour(points, moved):
    if len(moved) < 2:
        return ()
    xs, ys = (sorted(set(axis)) for axis in zip(*moved))
    if len(xs) == 1 or len(ys) == 1:
        axis = int(len(xs) == 1)
        line = sorted(p for p in points if p[1-axis] == next(iter(moved))[1-axis])
        if len(line) >= 3 and len({q[axis] - p[axis] for p, q in pairwise(line)}) == 1:
            return tuple(line)
        return ()
    a, b, c, d = xs[0], ys[0], xs[-1], ys[-1]
    if not {(a, b), (a, d), (c, b), (c, d)} <= points:
        return ()
    horizontal = [sorted(x for x, y in points if y == v and a <= x <= c) for v in (b, d)]
    vertical = [sorted(y for x, y in points if x == u and b <= y <= d) for u in (c, a)]
    if any(one != other or len({q-p for p, q in pairwise(one)}) != 1
           for one, other in (horizontal, vertical)):
        return ()
    xs, ys = horizontal[0], vertical[0]
    path = ([(x, b) for x in xs] + [(c, y) for y in ys[1:]]
            + [(x, d) for x in xs[-2::-1]] + [(a, y) for y in ys[-2:0:-1]])
    return tuple(path) if moved <= set(path) else ()


def lattice_contour(points, moved):
    """Independently order the boundary by angle about its centre of mass."""
    if len(moved) < 3:
        return ()

    def projected(x, y):
        return x, y, x+y, x-y

    bounds = [(min(axis), max(axis)) for axis in zip(*(projected(*p) for p in moved))]
    boundary = set()
    for point in points:
        coords = projected(*point)
        if (all(a <= k <= b for (a, b), k in zip(bounds, coords, strict=True))
                and any(k in pair for pair, k in zip(bounds, coords, strict=True))):
            boundary.add(point)
    if not moved <= boundary:
        return ()
    n = len(boundary)
    sx, sy = map(sum, zip(*boundary))
    ring = sorted(boundary, key=lambda p: atan2(n*p[1]-sy, n*p[0]-sx))
    start = min(range(n), key=lambda i: ring[i][::-1])
    ring = ring[start:] + ring[:start]
    edges = list(pairwise(ring + ring[:1]))
    steps = {abs(u-v) for p, q in edges for u, v in zip(p, q, strict=True) if u != v}
    if len(steps) != 1 or sum(x*b-y*a for (x, y), (a, b) in edges) <= 0:
        return ()
    return tuple(ring)


def parallel_orders(points, moved):
    """Group by transverse coordinate. Compose the lines or preserve each separately."""
    if len(moved) < 4:
        return
    for axis in (0, 1):
        lanes = Counter(p[1-axis] for p in moved)
        if len(lanes) < 2 or min(lanes.values()) < 2:
            continue
        groups = defaultdict(list)
        for p in sorted(points):
            groups[p[1-axis]].append(p)
        rows = [groups[v] for v in sorted(lanes)]
        offsets = {tuple(p[axis] for p in row) for row in rows}
        if len(offsets) != 1 or len(rows[0]) < 3:
            continue
        yield tuple(p for row in rows for p in row), 1
        yield tuple(p for cross in zip(*rows, strict=True) for p in cross), len(rows)


def chain_order(points, moved):
    if len(moved) < 3:
        return ()
    axes = [sorted({p[i] for p in points}) for i in (0, 1)]
    if min(map(len, axes)) < 2:
        return ()
    step = min(b-a for axis in axes for a, b in pairwise(axis))
    adjacent = {(x, y): points & {(x+step, y), (x-step, y), (x, y+step), (x, y-step)}
                for x, y in points}
    ends = [p for p in points if len(adjacent[p]) == 1]
    if len(ends) != 2 or any(len(near) not in (1, 2) for near in adjacent.values()):
        return ()
    path = [min(ends)]
    while path[-1] != max(ends):
        near = adjacent[path[-1]]
        if len(path) > 1:
            near.remove(path[-2])
        path.append(near.pop())
    return tuple(path) if len(path) == len(points) else ()


def hypotheses(old, new, *, lattice=False, parallel=False, chain=False):
    stable = {b[:4] for b in old.boxes} & {b[:4] for b in new.boxes}
    groups = defaultdict(set)
    for x, y, w, h in stable:
        groups[w, h].add((x, y))
    edits = {(x, y, a, b) for y, (lhs, rhs) in enumerate(zip(old.pixels, new.pixels, strict=True))
             for x, (a, b) in enumerate(zip(lhs, rhs, strict=True)) if a != b}
    if len(edits) < 2:
        return set()
    found = []
    for shape, points in groups.items():
        if len(points) < 3:
            continue
        moved = {(x, y) for x, y in points if old.pixels[y][x] != new.pixels[y][x]}
        ring = contour(points, moved)
        if not ring and lattice:
            ring = lattice_contour(points, moved)
        def rotations(sites, stride):
            before, after = old.read(sites), new.read(sites)
            return {(sites, i) for i in range(stride, len(sites), stride) if before[-i:]+before[:-i] == after}

        choices = rotations(ring, 1) if ring else set()
        if not choices and parallel:
            for sites, stride in parallel_orders(points, moved):
                choices.update(rotations(sites, stride))
        if not choices and chain and (path := chain_order(points, moved)):
            choices = rotations(path, 1)
        if not choices:
            continue
        residual = edits.difference(w for p in moved for w in old.paint(p+shape, new.pixels[p[1]][p[0]]))
        tick = None
        if residual:
            matches = [(key, n, c) for key, (n, c) in trace(old, new).items()
                       if set(old.paint(section(old.faces[key], key[0], n), c)) == residual]
            if len(matches) != 1:
                continue
            tick, = matches
        found.append({(shape, sites, delta, tick) for sites, delta in choices})
    return found[0] if len(found) == 1 else set()


def fitted(old, new, lattice, parallel=False, chain=False):
    key = ("parallel_" if parallel else "") + ("lattice_permutations" if lattice else "permutations")
    if chain:
        key = "chain_" + key
    cached = getattr(new, key, None)
    if cached is None or cached[0]() is not old:
        cached = (weakref.ref(old), hypotheses(old, new, lattice=lattice, parallel=parallel, chain=chain))
        setattr(new, key, cached)
    return cached[1]


def witnessed(history, current, *, independent=False, lattice=False, parallel=False, chain=False):
    if not history:
        return None
    common = None
    ticks = set()
    holds = []
    for _, _, old, new in history:
        proposals = fitted(old, new, lattice, parallel, chain)
        if lattice and independent:
            ticks.update((t[0], None, t[2]) for *_, t in proposals if t)
            if any(t is None for *_, t in proposals):
                holds.append((old, new))
            proposals = {(s, r, d, None) for s, r, d, _ in proposals}
        elif independent:
            proposals = {(s, r, d, (tick[0], None, tick[2]) if tick else None) for s, r, d, tick in proposals}
        common = proposals if common is None else common & proposals
        if not common:
            return None
    if len(common) != 1:
        return None
    rule, = common
    if ticks:
        if len(ticks) != 1:
            return None
        tick, = ticks
        key = tick[0]
        if any(key not in old.faces or old.faces[key] != new.faces.get(key) for old, new in holds):
            return None
        rule = (*rule[:3], tick)
    if {p + rule[0] for p in rule[1]} <= {b[:4] for b in current.boxes}:
        return rule
    return None


def matched(screen, point):
    for color, group in components(screen.pixels):
        if point in group:
            return color, frozenset((x-point[0], y-point[1]) for x, y in group)
    return None


def parallel_station(size, ring, delta, source, destination):
    dx, dy = destination[1]-source[1], destination[2]-source[2]
    mapping = dict(zip(ring, ring[delta:]+ring[:delta], strict=True))
    for cross in (0, 1):
        levels = [p[cross] for p in ring]
        if len(set(levels)) < 2 or 3*len(set(levels)) > len(ring):
            continue
        if list(ring) != sorted(ring, key=lambda p: (p[cross], p[1-cross])):
            continue
        for p, q in mapping.items():
            if 0 <= source[1+cross]-p[cross] < size[cross]:
                if mapping.get((p[0]+dx, p[1]+dy)) == (q[0]+dx, q[1]+dy):
                    return True
    return False


def propose(history, current, command, *, independent=False, lattice=False, parallel=False, chain=False):
    if command[0] != 6:
        return None
    previous = defaultdict(list)
    for row in history:
        if row[1][0] == 6:
            previous[row[1]].append(row)
    if command in previous:
        rows = previous[command]
        rule = witnessed(rows, current, independent=independent, lattice=lattice, parallel=parallel, chain=chain)
        return (rule, [r[0] for r in rows], "exact") if rule else None
    stable = {b[:4] for b in current.boxes}
    predictions = defaultdict(list)
    station = False
    for key, rows in sorted(previous.items()):
        rule = witnessed(rows, current, independent=independent, lattice=lattice, parallel=parallel, chain=chain)
        if not rule:
            continue
        size, ring, delta, tick = rule
        shifted = tuple((x + command[1]-key[1], y + command[2]-key[2]) for x, y in ring)
        translated = {p+size for p in shifted} <= stable
        if not translated and not (parallel and parallel_station(size, ring, delta, key, command)):
            continue
        target = matched(current, command[1:])
        if target and all(matched(old, key[1:]) == target for _, _, old, _ in rows):
            station |= not translated
            predictions[size, shifted if translated else ring, delta, tick].extend(r[0] for r in rows)
    if len(predictions) == 1:
        answer, = predictions
        return answer, predictions[answer], "parallel_station" if station else "translated"
    return None


def exposure(history, screen, key, color, *, lattice=False, rank_duration=False, parallel=False, chain=False):
    from scripts.v21_stroke_clocks import predict

    edge = key[0]
    axis = 2 + (edge > 2)
    current = box = screen.faces[key]
    trace_rows = []
    for ref, _, old, new in reversed(history):
        if new.faces.get(key) != current:
            break
        if old.pixels == new.pixels:
            continue
        measurements = {law[-1] for law in fitted(old, new, lattice, parallel, chain)}
        if lattice and measurements == {None} and old.faces.get(key) == current:
            trace_rows.append((ref, 0))
            continue
        if len(measurements) != 1 or None in measurements or key not in old.faces:
            break
        d = old.faces[key][axis]-current[axis]
        if measurements != {(key, d, color)}:
            break
        trace_rows.append((ref, d))
        current = old.faces[key]
    trace_rows.reverse()
    sources = [r for r, _ in trace_rows]
    loss = [d for _, d in trace_rows]
    size = len(screen.pixels) if edge > 2 else len(screen.pixels[0])
    simple, stroke = predict(loss, size if size == current[axis] else None, rank_duration=rank_duration)
    signal = dict(zip(("next", "period", "rate"), simple, strict=True)) if simple else None
    n = loss[0] if len(loss) == 1 else simple[0] if simple else None
    if n is not None and n > box[axis]:
        n = None
    return n, dict(sources=sources, loss=loss, signal=signal, stroke=stroke)


def shared_exposure(history, screen, shape, sources, *, lattice, rank_duration, parallel, chain=False):
    # Derive the common paid sequence independently from the public suffix.
    pending = []
    tick = None
    for row in reversed(history):
        ref, cmd, old, new = row
        if old.pixels == new.pixels:
            continue
        if cmd[0] != 6:
            break
        laws = fitted(old, new, lattice, parallel, chain)
        if {law[0] for law in laws} != {shape}:
            break
        residuals = {(law[-1][0], law[-1][2]) for law in laws if law[-1]}
        if residuals:
            if len(residuals) != 1 or tick and tick not in residuals:
                break
            tick, = residuals
        pending.append(row)
    if len(pending) < 3 or not tick or tick[0] not in screen.faces:
        return
    k, color = tick
    n, record = exposure(pending[::-1], screen, k, color, lattice=lattice,
                         rank_duration=rank_duration, parallel=parallel, chain=chain)
    loss = record["loss"]
    if len(loss) < 3 or not set(sources) <= set(record["sources"]) or not any(loss) or 0 not in loss:
        return
    for p in range(1, len(loss)):
        if loss[:-p] != loss[p:]:
            continue
        target = loss[-p]
        if not target or n not in (None, target) or target > screen.faces[k][2 + (k[0] > 2)]:
            return
        record["shared"] = dict(period=p, prior=0, next=target, complete=2*p <= len(loss))
        return (k, target, color), record


def extend(parts, history, screen, command, *, independent=False, lattice=False, rank_duration=False, parallel=False,
           shared_clock=False, chain=False):
    if any(p["kind"] == "cycle" and p["mode"] == "copy" for p in parts):
        return None
    result = propose(history, screen, command, independent=independent, lattice=lattice, parallel=parallel, chain=chain)
    if not result:
        return None
    (shape, ring, delta, tick), sources, binding = result
    old = screen.read(ring)
    colors = old[-delta:] + old[:-delta]
    writes = [w for p, color in zip(ring, colors, strict=True) for w in screen.paint(p + shape, color)]
    replacement = [dict(kind="permutation", mode="copy", shape=shape, ring=ring, shift=delta, colors=colors,
                        sources=sources, binding=binding, writes=writes)]
    shared = None
    if not tick and shared_clock and binding == "exact":
        shared = shared_exposure(history, screen, shape, sources, lattice=lattice, rank_duration=rank_duration,
                                 parallel=parallel, chain=chain)
        if shared:
            tick = shared[0]
    if tick:
        key, n, color = tick
        box = screen.faces.get(key)
        edge = key[0]
        if not box or (not independent and box[2 + (edge > 2)] < n):
            return None
        extra = {}
        if shared:
            extra["exposure"] = shared[1]
        elif independent:
            n, extra["exposure"] = exposure(history, screen, key, color, lattice=lattice, rank_duration=rank_duration,
                                            parallel=parallel, chain=chain)
        mode = "unknown" if n is None else "advance" if n else "hold"
        replacement.append(dict(kind="strip", box=box, edge=edge, size=n, color=color, mode=mode,
                                writes=screen.paint(section(box, edge, n), color) if n else [], **extra))
    parts[:] = replacement
    return sources
