"""Independent support, colour conservation and shifted command reconstruction."""
from collections import defaultdict
from itertools import pairwise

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


def hypotheses(old, new):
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
        if not ring:
            continue
        before, after = old.read(ring), new.read(ring)
        shifts = [i for i in range(1, len(ring)) if before[-i:] + before[:-i] == after]
        if not shifts:
            continue
        residual = edits.difference(w for p, c in zip(ring, after, strict=True) for w in old.paint(p+shape, c))
        tick = None
        if residual:
            matches = [(key, n, c) for key, (n, c) in trace(old, new).items()
                       if set(old.paint(section(old.faces[key], key[0], n), c)) == residual]
            if len(matches) != 1:
                continue
            tick, = matches
        found.append({(shape, ring, delta, tick) for delta in shifts})
    return found[0] if len(found) == 1 else set()


def witnessed(history, current):
    if not history:
        return None
    common = None
    for _, _, old, new in history:
        if not hasattr(new, "permutations"):
            new.permutations = hypotheses(old, new)
        common = new.permutations if common is None else common & new.permutations
        if not common:
            return None
    if len(common) != 1:
        return None
    rule, = common
    if {p + rule[0] for p in rule[1]} <= {b[:4] for b in current.boxes}:
        return rule
    return None


def matched(screen, point):
    for color, group in components(screen.pixels):
        if point in group:
            return color, frozenset((x-point[0], y-point[1]) for x, y in group)
    return None


def propose(history, current, command):
    if command[0] != 6:
        return None
    previous = defaultdict(list)
    for row in history:
        if row[1][0] == 6:
            previous[row[1]].append(row)
    if command in previous:
        rows = previous[command]
        rule = witnessed(rows, current)
        return (rule, [r[0] for r in rows], "exact") if rule else None
    stable = {b[:4] for b in current.boxes}
    predictions = defaultdict(list)
    for key, rows in sorted(previous.items()):
        rule = witnessed(rows, current)
        if not rule:
            continue
        size, ring, delta, tick = rule
        shifted = tuple((x + command[1]-key[1], y + command[2]-key[2]) for x, y in ring)
        if not {p+size for p in shifted} <= stable:
            continue
        target = matched(current, command[1:])
        if target and all(matched(old, key[1:]) == target for _, _, old, _ in rows):
            predictions[size, shifted, delta, tick].extend(r[0] for r in rows)
    if len(predictions) == 1:
        answer, = predictions
        return answer, predictions[answer], "translated"
    return None


def extend(parts, history, screen, command):
    if any(p["kind"] == "cycle" and p["mode"] == "copy" for p in parts):
        return None
    result = propose(history, screen, command)
    if not result:
        return None
    (shape, ring, delta, tick), sources, binding = result
    old = screen.read(ring)
    colors = old[-delta:] + old[:-delta]
    writes = [w for p, color in zip(ring, colors, strict=True) for w in screen.paint(p + shape, color)]
    replacement = [dict(kind="permutation", mode="copy", shape=shape, ring=ring, shift=delta, colors=colors,
                        sources=sources, binding=binding, writes=writes)]
    if tick:
        key, n, color = tick
        box = screen.faces.get(key)
        edge = key[0]
        if not box or box[2 + (edge > 2)] < n:
            return None
        replacement.append(dict(kind="strip", box=box, edge=edge, size=n, color=color, mode="advance",
                                writes=screen.paint(section(box, edge, n), color)))
    parts[:] = replacement
    return sources
