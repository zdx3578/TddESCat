"""A click supplies a destination. Infer the uncovered pattern from earlier actual moves."""
from scripts.v21_response_clocks import face, section, trace


def point_status(pixels, x, y):
    if type(x) is not int or type(y) is not int or not (0 <= x < 64 and 0 <= y < 64):
        return "invalid_screen_point"
    return "readable" if y < len(pixels) and x < len(pixels[y]) else "outside_frame"


def read_status(left, right, x, y):
    if len(left) != len(right) or any(len(a) != len(b) for a, b in zip(left, right)):
        return "frame_change"
    return point_status(left, x, y)


def center(box):
    x, y, w, h = box[:4]
    return x + (w-1)//2, y + (h-1)//2


def residual(left, right, footprint):
    rest = {(x, y, value, right.pixels[y][x]) for y, row in enumerate(left.pixels)
            for x, value in enumerate(row) if (x, y) not in footprint and value != right.pixels[y][x]}
    if not rest:
        return None
    matches = [(key, n, ink) for key, (n, ink) in trace(left, right).items()
               if rest == set(left.paint(section(left.faces[key], key[0], n), ink))]
    return matches[0] if len(matches) == 1 else False


def learn(history, marker):
    active = None
    moves, observations, evidence, prices = set(), {}, [], []
    for event, (aid, u, v), left, right in history:
        if aid == 6 and read_status(left.pixels, right.pixels, u, v) != "readable":
            return
        if aid != 6 or left.pixels[v][u] != marker:
            if active and active not in right.boxes:
                return
            continue
        placed = [b for b in right.boxes if center(b) == (u, v)]
        if len(placed) != 1 or placed[0][-1] == marker or placed[0] in left.boxes:
            return
        target, = placed
        evidence.append(event)
        if active:
            if active[2:] != target[2:] or active not in left.boxes or active in right.boxes:
                return
            moves.add((target[0] - active[0], target[1] - active[1]))
            # Each of the two frames may show only part of the uncovered
            # pattern. Check every visible pixel, including retained ones.
            old, new = right.cells(active), left.cells(target)
            for box, shown, hidden in ((active, old, new), (target, new, old)):
                for x, y in shown.keys() - hidden.keys():
                    key = (x-box[0], y-box[1])
                    value = shown[x, y]
                    if value == box[-1] or observations.setdefault(key, value) != value:
                        return
            charge = residual(left, right, old.keys() | new.keys())
            if charge is False or prices and prices[0] != charge:
                return
            prices.append(charge)
        active = target
    if len(moves) >= 2 and len(observations) == active[2]*active[3]:
        return active, observations, evidence, prices[0]


def placement(parts, history, screen, command, *, model=None):
    if command[0] != 6 or len(history) < 3 or any(p["kind"] not in ("clock", "strip") for p in parts):
        return
    _, u, v = command
    if point_status(screen.pixels, u, v) != "readable":
        return
    if model is None:
        model = learn(history, screen.pixels[v][u])
    if not model:
        return
    origin, pattern, sources, tick = model
    x, y, w, h, ink = origin
    target = (u-(w-1)//2, v-(h-1)//2, w, h, ink)
    if origin not in screen.boxes or not (landing := screen.cells(target)):
        return
    restored = {(x+i, y+j): c for (i, j), c in pattern.items()}
    if any(landing[a, b] != pattern[a-target[0], b-target[1]] for a, b in landing.keys()-restored.keys()):
        return
    desired = restored | dict.fromkeys(landing, ink)
    writes = sorted((a, b, screen.pixels[b][a], c) for (a, b), c in desired.items() if c != screen.pixels[b][a])
    result = [dict(kind="placement", mode="move", box=origin, destination=target, sources=sources,
                   writes=writes, underlay=[pattern[k] for k in sorted(pattern)])]
    if tick:
        key, n, value = tick
        edge, box = key[0], screen.faces.get(key)
        if not box or n > box[2 if edge <= 2 else 3]:
            return
        strip = screen.paint(section(box, edge, n), value)
        result.append(dict(kind="strip", mode="advance", box=box, edge=edge, size=n, color=value, writes=strip))
    if parts:
        if len(parts) != 1 or not tick:
            return
        p, = parts
        if face(p["box"], p["edge"]) != key or p["writes"] != strip:
            return
        result[-1] = p
    parts[:] = result
    return sources
