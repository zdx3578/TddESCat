"""Public prefix reference for clocks and transient responses."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import math


def face(b, k):
    x, y, w, h, c = b
    return k, ((x+w, y, h), (x, y, h), (y+h, x, w), (y, x, w))[k-1], c


def section(b, k, n):
    x, y, w, h, _ = b
    return [(x, y, n, h), (x+w-n, y, n, h), (x, y, w, n), (x, y+h-n, w, n)][k-1]


def trace(before, after):
    # Recover the exposed colour at a missing piece from the actual pixels.
    ticks = {}
    for key in before.faces.keys() & after.faces.keys():
        k = key[0]
        axis = 2 if k <= 2 else 3
        start, end = before.faces[key], after.faces[key]
        n = start[axis]-end[axis]
        if n > 0 and (c := after.single(section(start, k, n))) is not None and c != start[-1]:
            ticks[key] = n, c
    return ticks


def next_tick(loss):
    if len(loss) - Counter(loss)[0] < 2:
        return None
    n = len(loss)
    for p in range(1, n//2+1):
        if loss[:-p] == loss[p:]:
            return loss[-p], p, None
    # Brute-force integer numerators for each denominator. Every
    # cumulative observation must round to its own original total.
    total = sum(loss)
    for d in range(1, 2*n+1):
        lo = math.ceil(Fraction((2*total-1)*d, 2*n))
        for r in range(lo, math.ceil(Fraction((2*total+1)*d, 2*n))):
            seq = [(2*r*j+d)//(2*d) for j in range(n+2)]
            if [b-a for a, b in zip(seq, seq[1:-1])] == loss:
                return seq[-1]-total, None, (r, d)
    return None


def predict_clocks(history, screen, *, integral=False, rank_duration=False):
    predicted, seen = [], set()
    for _, _, before, after in reversed(history):
        ticks = after.ticks
        for key in sorted(ticks.keys() - seen):
            seen.add(key)
            if key not in screen.faces:
                continue
            k, _, _ = key
            color = ticks[key][1]
            last = screen.faces[key]
            loss = []
            axis = 2 if k <= 2 else 3
            for _, _, a, b in reversed(history):
                if b.faces.get(key) != last or key not in a.faces:
                    break
                old = a.faces[key]
                n = old[axis] - last[axis]
                if n < 0 or n and b.ticks.get(key) != (n, color):
                    break
                loss.append(n)
                last = old
            loss.reverse()
            extra = {}
            if integral:
                from scripts.v21_stroke_clocks import predict
                extent = len(screen.pixels) if k > 2 else len(screen.pixels[0])
                full = len(loss) == len(history) and last[axis] == extent
                result, extra["stroke"] = predict(loss, extent if full else None, rank_duration=rank_duration)
            else:
                result = next_tick(loss)
            if not result:
                continue
            n, period, rate = result
            box = screen.faces[key]
            if n <= box[axis]:
                predicted.append(dict(kind="clock", box=box, edge=k, size=n, color=color, loss=loss,
                                      period=period, rate=rate, start=history[-len(loss)][0],
                                      mode="advance" if n else "hold",
                                      writes=screen.paint(section(box, k, n), color) if n else [], **extra))
    return predicted


def only_clocks(row, clocks, *, exact=True):
    _, _, a, b = row
    if exact:
        expected = set()
        for p in clocks:
            k = p["edge"]
            key = face(p["box"], k)
            if key not in a.faces or key not in b.faces:
                return False
            start, end = a.faces[key], b.faces[key]
            axis = 2 if k <= 2 else 3
            n, color = b.ticks.get(key, (0, p["color"]))
            if color != p["color"] or start[axis] - end[axis] != n:
                return False
            x, y, w, h = section(start, k, n)
            expected.update((i, j, start[-1], color) for i in range(x, x+w) for j in range(y, y+h))
        observed = {(x, y, old, new) for y, pair in enumerate(zip(a.pixels, b.pixels, strict=True))
                    for x, (old, new) in enumerate(zip(*pair, strict=True)) if old != new}
        return expected == observed
    covered = 0
    for p in clocks:
        k = p["edge"]
        key = face(p["box"], k)
        n, color = b.ticks.get(key, (0, p["color"]))
        if color != p["color"]:
            return False
        covered += n*p["box"][3 if k <= 2 else 2]
    return sum(u != v for old, new in zip(a.pixels, b.pixels, strict=True)
               for u, v in zip(old, new, strict=True)) == covered


def phase_changes(prior, response, *, archive=None):
    earlier = prior["frame"][-1]
    changes = []
    for later in response["frame"]:
        raw = bytearray()
        for x, col in enumerate(zip(*earlier, strict=True)):
            for y, a in enumerate(col):
                if (b := later[y][x]) != a:
                    raw.extend((x, y, a, b))
        changes.append(dict(changes=len(raw)//4, sha256=sha256(raw).hexdigest()))
        if archive is not None:
            archive.append(bytes(raw))
        earlier = later
    return changes


def phase_prediction(history, screen, command, *, spatial=False):
    group = [row for row in history if row[1][0] == command[0] and row[2].pixels == screen.pixels]
    exact = [r for r in group if r[1] == command]
    if exact:
        group = exact
    elif command[0] != 6 or len({r[1] for r in group}) < 2:
        return None
    windows = group[-1][3].phases
    if (not windows or len(windows) < 2 or not any(w["changes"] for w in windows)
            or not all(b.pixels == screen.pixels and b.phases == windows for _, _, a, b in group)):
        return None
    if spatial and not exact:
        from scripts.v21_pulse_probes import inside
        bounds = group[-1][3].pulse
        if any(inside(bounds, *r[1][1:]) != inside(bounds, *command[1:]) for r in group):
            return None
    return dict(kind="return", sources=[r[0] for r in group], scope="exact" if exact else "distinct_contacts",
                phases=windows)


def extend(parts, history, screen, command, *, spatial=False, integral=False, rank_duration=False,
           legacy_scope=True, exact=True):
    if not 1 <= command[0] <= 6:
        return dict(scope=[], phase=None)
    for _, _, a, b in history:
        if b.ticks is None:
            b.ticks = trace(a, b)
    clocks = predict_clocks(history, screen, integral=integral, rank_duration=rank_duration)
    active = {face(p["box"], p["edge"]) for p in clocks}
    parts[:] = [p for p in parts if p["kind"] != "strip" or face(p["box"], p["edge"]) not in active]
    phase = phase_prediction(history, screen, command, spatial=spatial)
    scope = []
    if not parts and phase:
        parts.append(dict(kind="same_image", mode="hold", writes=[]))
        scope = phase["sources"]
    if legacy_scope and not parts and clocks and command[0] == 6:
        clicks = [r for r in history if r[1][0] == 6]
        if len({r[1] for r in clicks}) >= 2 and all(only_clocks(r, clocks, exact=exact) for r in clicks):
            scope = [r[0] for r in clicks]
    parts.extend(clocks)
    return dict(scope=scope, phase=phase)


def retained(screen, p):
    x, y, w, h, color = p["box"]
    k, n = p["edge"], p["size"]
    new_w, new_h = w-n*(k <= 2), h-n*(k > 2)
    return (new_w == 0 or new_h == 0 or
            screen.single((x+n*(k == 1), y+n*(k == 3), new_w, new_h)) == color)
