"""Audit moving masks from public pixel correspondences, including overlaps."""
from collections import defaultdict


def at(screen, point):
    x, y = point
    if 0 <= y < len(screen.pixels) and 0 <= x < len(screen.pixels[y]):
        return screen.pixels[y][x]
    return -1


def adjacent(x, y):
    return ((x, y-1), (x, y+1), (x-1, y), (x+1, y))


def connected(screen, starts, base):
    group = set(starts)
    frontier = group.copy()
    while frontier:
        frontier = {q for p in frontier for q in adjacent(*p)
                    if q not in group and at(screen, q) not in (-1, base)}
        group.update(frontier)
    return group


def relative(pixels):
    left, top = map(min, zip(*pixels))
    return (left, top), tuple(sorted((x-left, y-top, color) for (x, y), color in pixels.items()))


def variants(pose):
    result = []
    for _ in range(4):
        if pose not in result:
            result.append(pose)
        _, pose = relative({(y, -x): c for x, y, c in pose})
    return tuple(result)


def infer(before, after):
    changes = defaultdict(set)
    for y, (a, b) in enumerate(zip(before.pixels, after.pixels, strict=True)):
        for x, (s, t) in enumerate(zip(a, b, strict=True)):
            if s != t:
                changes[s, t].add((x, y))
    for base in sorted({s for s, t in changes} & {t for s, t in changes}):
        out = set().union(*(points for (c, d), points in changes.items() if d == base))
        into = set().union(*(points for (c, d), points in changes.items() if c == base))
        if len(out) != len(into) or not any(at(before, p) == at(after, p) == base
                                          for cell in out for p in adjacent(*cell)):
            continue
        old = connected(before, out, base)
        new = connected(after, into, base)
        if len(old) != len(new) or any(at(after, p) != base for p in old-new) or any(
                at(before, p) != base for p in new-old):
            continue
        p, shape = relative({q: at(before, q) for q in old})
        q, target = relative({q: at(after, q) for q in new})
        xs, ys, colors = map(set, zip(*shape))
        if p == q or len(colors) == 1 and (max(xs)+1)*(max(ys)+1) == len(shape):
            continue
        if target in (orientations := variants(shape)):
            yield base, orientations, target, (q[0]-p[0], q[1]-p[1])


def locate(screen, base, orientations):
    if not hasattr(screen, "locations"):
        screen.locations = defaultdict(list)
        for y, row in enumerate(screen.pixels):
            for x, c in enumerate(row):
                screen.locations[c].append((x, y))
        screen.placements = {}
    key = base, orientations[0]
    if key in screen.placements:
        return screen.placements[key]
    screen.placements[key] = None
    placement = None
    for pattern in orientations:
        i, j, color = min(pattern, key=lambda c: len(screen.locations[c[2]]))
        for x, y in screen.locations[color]:
            dx, dy = x-i, y-j
            if not all(at(screen, (dx+u, dy+v)) == c for u, v, c in pattern):
                continue
            sites = {(dx+u, dy+v) for u, v, _ in pattern}
            if connected(screen, sites, base) != sites:
                continue
            if placement:
                return None
            placement = ((dx, dy), pattern)
    screen.placements[key] = placement
    return placement


def apply(screen, placement, base, target, shift):
    (x, y), pattern = placement
    cells = {(x+u, y+v): base for u, v, _ in pattern}
    goal = {(x+shift[0]+u, y+shift[1]+v): c for u, v, c in target}
    contacts = [at(screen, pt) for pt in goal if pt not in cells]
    return cells | goal, contacts


def predict(history, screen, rule):
    base, orientations, target, shift = rule
    if not (placement := locate(screen, base, orientations)):
        return
    cells, contacts = apply(screen, placement, base, target, shift)
    support, stopped, unknown = [], [], []
    evidence = set()
    for event, _, before, after in history:
        if not (old := locate(before, base, orientations)):
            unknown.append(event)
            continue
        expected, previous = apply(before, old, base, target, shift)
        if set(previous) <= {base} and all(at(after, pos) == c for pos, c in expected.items()):
            mode = "move"
            support.append(event)
        elif all(at(after, pos) == at(before, pos) for pos in expected):
            mode = "hold"
            stopped.append(event)
        else:
            mode = "unknown"
            unknown.append(event)
        if previous == contacts:
            evidence.add(mode)
    if not support:
        return
    mode = "unknown"
    if len(evidence) == 1:
        mode = next(iter(evidence))
    elif not (evidence or unknown or stopped or set(contacts)-{base}):
        mode = "move"
    writes = sorted((*p, at(screen, p), c) for p, c in cells.items()
                    if mode == "move" and at(screen, p) != c)
    return dict(kind="rigid", origin=placement[0], pose=placement[1], background=base, shift=shift,
                target=target, support=support, stopped=stopped, unknown=unknown, mode=mode, writes=writes)


def subsumed(screen, candidate, p, body):
    if candidate["kind"] != "translation":
        return False
    points = set(screen.cells(candidate["box"]))
    if points <= body:
        return True
    if candidate["box"][-1] != p["background"] or candidate["shift"] != p["shift"]:
        return False
    return all(q in body or q in points for cell in points for q in adjacent(*cell))


def member_relation(screen, p, q, parent):
    if p["mode"] == "unknown":
        return "unresolved"
    if q["mode"] == "unknown":
        return "unread_member"
    if not set(map(tuple, q["writes"])) <= parent:
        return "competing"
    goal = {(x, y): c for x, y, _, c in parent}
    dx, dy = (0, 0) if q["mode"] == "hold" else q["shift"]
    for x, y in screen.cells(q["box"]):
        end = x+dx, y+dy
        if goal.get(end, at(screen, end)) != q["box"][-1]:
            return "competing"
    return "covered"


def challenge(history, screen, rule, p, q):
    events = set(p["stopped"] if p["mode"] == "hold" else p["support"])
    envelope = set(apply(screen, (p["origin"], p["pose"]), p["background"], p["target"], p["shift"])[0])
    source = set(screen.cells(q["box"]))
    dx, dy = q["shift"] if q["mode"] == "move" else (0, 0)
    dest = {(u+dx, v+dy) for u, v in source}
    envelope.update(source | dest)
    required = {(x, y): c for x, y, _, c in q["writes"]}
    required.update({pt: q["box"][-1] for pt in dest})
    for event, _, before, after in history:
        if event not in events:
            continue
        placement = locate(before, rule[0], rule[1])
        if not placement or placement[1] != p["pose"]:
            continue
        u, v = (i-j for i, j in zip(placement[0], p["origin"], strict=True))
        if all(at(screen, (x, y)) == at(before, (x+u, y+v)) >= 0 for x, y in envelope):
            if any(at(after, (x+u, y+v)) != c for (x, y), c in required.items()):
                return event
    return None


def member_results(part, after, actual, whole):
    results = []
    for m in part["members"]:
        q = m["hypothesis"]
        if actual is None or q["mode"] == "unknown":
            results.append(dict(status="boundary" if actual is None else "undecided", correct=None, reopen=False))
            continue
        x, y, w, h, ink = q["box"]
        dx, dy = q["shift"] if q["mode"] == "move" else (0, 0)
        expected = set(map(tuple, q["writes"]))
        ok = expected <= actual and after.single((x+dx, y+dy, w, h)) == ink
        results.append(dict(status="supported" if ok else "refuted", correct=len(expected & actual),
                            reopen=ok and whole == "refuted"))
    return results


def extend(parts, history, screen, command, *, member_evidence=False):
    if not 1 <= command[0] <= 5:
        return
    rows = [row for row in history if row[1] == command]
    local = [(i, q) for i, q in enumerate(parts) if q["kind"] == "translation"]
    nested, pending = set(), set()
    seen = set()
    for _, _, before, after in reversed(rows):
        if not hasattr(after, "masks"):
            after.masks = tuple(infer(before, after))
        for rule in after.masks:
            key = rule[0], rule[2], rule[3]
            if key in seen:
                continue
            seen.add(key)
            if not (p := predict(rows, screen, rule)):
                continue
            a, b = p["origin"]
            body = {(a+u, b+v) for u, v, c in p["pose"]}
            evidence = []
            parent = set(map(tuple, p["writes"])) if local else set()
            for i, q in local:
                if not subsumed(screen, q, p, body):
                    continue
                if not member_evidence:
                    nested.add(i)
                    continue
                relation = member_relation(screen, p, q, parent)
                role = "body" if set(screen.cells(q["box"])) <= body else "hole"
                counter = challenge(rows, screen, rule, p, q) if relation == "competing" else None
                keep = relation == "unresolved" or (relation == "competing" and counter is None)
                evidence.append(dict(role=role, relation=relation, hypothesis=q, counterexample=counter, independent=keep))
                (pending if keep else nested).add(i)
            if evidence:
                p["members"] = evidence
            parts.append(p)
    if removed := nested - pending:
        parts[:] = [p for i, p in enumerate(parts) if i not in removed]


def retained(after, part):
    x, y = part["origin"]
    pose = part["pose"]
    if part["mode"] != "hold":
        x += part["shift"][0]
        y += part["shift"][1]
        pose = part["target"]
    return all(at(after, (x+u, y+v)) == c for u, v, c in pose)
