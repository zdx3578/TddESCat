"""Validate experiments inside a repeated transient from earlier public observations."""
from collections import defaultdict

from scripts.v20_target_audit import require
from scripts.v21_receipt_dimensions import encoded
from scripts.v21_response_clocks import face, section, trace


def pulse_bounds(prior, response):
    """An intermediate value differs from the initial one iff its site changed at least once."""
    first = prior["frame"][-1]
    sites = {(x, y) for image in response["frame"] for y, row in enumerate(image)
             for x, v in enumerate(row) if first[y][x] != v}
    if sites:
        xs, ys = zip(*sites)
        return min(xs), min(ys), max(xs), max(ys)


def inside(bounds, x, y):
    return bounds and bounds[0] < x < bounds[2] and bounds[1] < y < bounds[3]


def pulse_probes(history):
    if len(history) < 2 or not history[-1][3].phases or history[-1][2].pixels != history[-1][3].pixels:
        return {}
    screen = history[-1][3]
    bounds = screen.pulse
    if not bounds:
        return {}
    group = [r for r in history if r[1][0] == 6 and r[2].pixels == screen.pixels]
    if len({row[1] for row in group}) < 2 or any(
            inside(bounds, *cmd[1:]) or b.pixels != screen.pixels or b.phases != screen.phases
            for _, cmd, _, b in group):
        return {}
    classes = defaultdict(list)
    for box in screen.boxes:
        x, y, w, h, ink = box
        if inside(bounds, x, y) and inside(bounds, x+w-1, y+h-1):
            classes[w, h, ink].append(box)
    largest = max(map(len, classes.values()), default=0)
    if largest < 2:
        return {}
    result = {}
    for peers in classes.values():
        if len(peers) == largest:
            for target in peers:
                x, y, w, h, _ = target
                point = x + (w-1)//2, y + (h-1)//2
                result[point] = dict(bounds=bounds, sources=[r[0] for r in group], peers=sorted(peers), target=target)
    return result


def _paint_and_tick(before, after, box, value):
    """Account for all changed sites. Return an empty tuple on unexplained residuals."""
    if box not in before.boxes or (*box[:4], value) not in after.boxes or value == box[-1]:
        return ()
    edits = {(x, y, v, after.pixels[y][x]) for y, row in enumerate(before.pixels)
             for x, v in enumerate(row) if v != after.pixels[y][x]}
    residual = edits - set(before.paint(box, value))
    if not residual:
        return (None,)
    matches = [(k, n, ink) for k, (n, ink) in trace(before, after).items()
               if set(before.paint(section(before.faces[k], k[0], n), ink)) == residual]
    return tuple(matches) if len(matches) == 1 else ()


def repaint_rule(history):
    """Require exact coverage of every observed edit since the first successful test."""
    for i in range(2, len(history)):
        _, cmd, old, new = history[i]
        if cmd[0] != 6 or old.pixels == new.pixels or history[i-1][1][0] != 6:
            continue
        probes = pulse_probes(history[:i])
        if not (experiment := probes.get(cmd[1:])):
            continue
        hit = experiment["target"]
        color = new.single(hit)
        if color is None or color == hit[-1]:
            continue
        remaining = {pt: p["target"] for pt, p in probes.items() if p["peers"] == experiment["peers"]}
        support = []
        tick = None
        for event, action, a, b in history[i:]:
            box = remaining.pop(action[1:], None) if action[0] == 6 else None
            if not box:
                if a.pixels != b.pixels:
                    return None
                continue
            if not (match := _paint_and_tick(a, b, box, color)):
                return None
            measured, = match
            if support and measured != tick:
                return None
            tick = measured
            support.append(event)
        if not remaining or not set(remaining.values()) <= set(history[-1][3].boxes):
            return None
        return remaining, experiment, dict(color=color, sources=support), tick


def repaint_probes(history):
    rule = repaint_rule(history)
    if not rule:
        return pulse_probes(history)
    remaining, experiment, transform, _ = rule
    return {pt: dict(experiment, target=box, transform=transform) for pt, box in remaining.items()}


def guide_projection(screen, peers, bounds):
    """Learn a shared palette from other complete grids, with the active grid held out."""
    from itertools import product

    xs, ys = (sorted({box[i] for box in peers}) for i in (0, 1))
    nx, ny = len(xs), len(ys)
    if min(nx, ny) < 2 or len(peers) != nx * ny - 1:
        return
    w, h = peers[0][2:4]
    dx, dy = xs[1]-xs[0], ys[1]-ys[0]
    if (w % nx or h % ny or dx < w or dy < h or any(b[2:4] != (w, h) for b in peers)
            or xs != list(range(xs[0], xs[-1]+1, dx)) or ys != list(range(ys[0], ys[-1]+1, dy))):
        return
    cells = [(xs.index(x), ys.index(y)) for x, y, *_ in peers]
    holes = set(product(range(nx), range(ny))) - set(cells)
    if len(holes) != 1:
        return
    hole, = holes

    def guide(x, y):
        sx, sy = w//nx, h//ny
        return tuple(screen.single((x+hole[0]*dx+i*sx, y+hole[1]*dy+j*sy, sx, sy)) for i, j in cells)

    query = guide(xs[0], ys[0])
    if None in query or len(set(query)) < 2:
        return
    surfaces = {(x, y): c for x, y, bw, bh, c in screen.boxes if (bw, bh) == (w, h)}
    a, b, c, d = bounds
    width, height = (nx-1)*dx+w, (ny-1)*dy+h
    references = {}
    for u, v in surfaces:
        x, y = u-dx*cells[0][0], v-dy*cells[0][1]
        if not (x+width <= a or y+height <= b or x > c or y > d):
            continue
        colors = tuple(surfaces.get((x+dx*i, y+dy*j)) for i, j in cells)
        if None in colors or len(set(colors)) < 2:
            continue
        signal = guide(x, y)
        if None in signal or len(set(signal)) < 2:
            continue
        if any(abs(x-p) < width and abs(y-q) < height for p, q in references):
            return
        references[x, y] = signal, colors
    if len({g for g, _ in references.values()}) < 2:
        return
    answers = {}
    for swap, left, up in product((0, 1), repeat=3):
        if swap and nx != ny:
            continue

        def move(i, j):
            i, j = (j, i) if swap else (i, j)
            return (nx-1-i if left else i, ny-1-j if up else j)

        if move(*hole) != hole:
            continue
        take = [cells.index(move(*pt)) for pt in cells]
        relations = {(g[src], values[k]) for g, values in references.values() for k, src in enumerate(take)}
        palette = dict(relations)
        if len(palette) != len(relations) or not set(query) <= palette.keys():
            continue
        if any(len({g for g, _ in references.values() if shade in g}) < 2 for shade in query):
            return
        answer = tuple(palette[query[i]] for i in take)
        answers.setdefault(answer, []).append((swap, left, up))
    if len(answers) == 1:
        colors, = answers
        return dict(version=1, shape=(nx, ny), pitch=(dx, dy), hole=hole, examples=sorted(references),
                    guide=query, symmetries=answers[colors], colors=colors)


def guided_probes(history):
    probes = repaint_probes(history)
    cache = {}
    selected = {}
    for pt, probe in probes.items():
        key = tuple(probe["peers"])
        if key not in cache:
            cache[key] = guide_projection(history[-1][3], key, probe["bounds"])
        projection = cache[key]
        if projection is None:
            selected[pt] = probe
            continue
        goal = projection["colors"][key.index(probe["target"])]
        if goal != probe["target"][-1] and ("transform" not in probe or goal == probe["transform"]["color"]):
            selected[pt] = dict(probe, projection=projection)
    return selected


def repeated_repaint(history, screen, point, clocks=(), *, multicolor=False, precedent=None):
    """Reconstruct all witnessed edges. Earlier contracts permit two pigments only."""
    def center(box):
        x, y, w, h = box[:4]
        return x+(w-1)//2, y+(h-1)//2

    if len(history) < 2:
        return
    first = history[0][2]
    target = next((b for b in first.boxes if center(b) == point), None)
    if not target:
        return
    family = {center(b): b for b in first.boxes if b[2:] == target[2:]}
    if len(family) < 2:
        return
    witnessed = set()
    events, tick = [], None
    residuals = []
    varying = False
    outcomes = defaultdict(list)
    colors = {target[-1]}
    edges = defaultdict(set)
    for event, cmd, a, b in history:
        pt = cmd[1:]
        if cmd[0] != 6 or pt not in family:
            if a.pixels != b.pixels:
                return
            residuals.append(None)
            continue
        box = family[pt]
        value = b.single(box)
        new = (*box[:4], value)
        if not (match := _paint_and_tick(a, b, box, value)):
            return
        colors.add(value)
        edges[box[-1]].add(value)
        if len(edges[box[-1]]) != 1 or (not multicolor and len(colors) > 2):
            return
        effect, = match
        varying |= bool(events) and tick != effect
        residuals.append(effect)
        tick = effect
        witnessed.add(pt)
        family[pt] = new
        events.append(event)
        outcomes[box[-1]].append(event)
    current = family[point]
    if len(witnessed) < 2 or not set(family.values()) <= set(screen.boxes):
        return
    if current[-1] in outcomes:
        color, = edges[current[-1]]
        transform = dict(color=color, sources=outcomes[current[-1]])
    elif point in witnessed and target[-1] != current[-1] and precedent is not None:
        from scripts.v21_repaint_transfer import transfer_repaint
        old = transfer_repaint(precedent, target[-1], current, set(family.values()), screen.boxes)
        if not old:
            return
        transform = dict(color=old["color"], sources=[old["advance"]], precedent=old)
    else:
        return
    clock = None
    if varying:
        compatible = []
        for p in clocks:
            if p["kind"] != "clock" or p["start"] != history[0][0]:
                continue
            key = face(p["box"], p["edge"])
            expected = [(key, n, p["color"]) if n else None for n in p["loss"]]
            if None in residuals and expected == residuals:
                compatible.append(p)
        if len(compatible) != 1:
            return
        clock, = compatible
    return current, transform, tick, events, clock


def repaint_response(parts, history, screen, command, *, fresh=True, repeat=False, variable=False, multicolor=False,
                     precedent=None):
    if command[0] != 6 or any(p["kind"] not in {"strip", "clock", "same_image"} for p in parts):
        return
    rule = repaint_rule(history) if fresh else None
    clock = None
    if rule and command[1:] in rule[0]:
        remaining, experiment, transform, tick = rule
        if (target := remaining.get(command[1:])) not in screen.boxes:
            return
        scope = [*experiment["sources"], *transform["sources"]]
    elif repeat and (effect := repeated_repaint(history, screen, command[1:], parts if variable else (),
                                                multicolor=multicolor, precedent=None if fresh else precedent)):
        target, transform, tick, scope, clock = effect
    else:
        return
    program = [dict(kind="recolor", mode="replace", box=target, writes=screen.paint(target, transform["color"]),
                    **transform)]
    if clock:
        program.append(clock)
    elif tick:
        key, n, ink = tick
        k = key[0]
        b = screen.faces.get(key)
        if b is None or b[2 if k <= 2 else 3] < n:
            return
        program.append(dict(kind="strip", mode="advance", box=b, edge=k, size=n, color=ink,
                            writes=screen.paint(section(b, k, n), ink)))
    parts[:] = program
    return scope


def verify_pulse_probes(session, decision, prior, history, guides=()):
    enabled = (session.get("response_operator_version", 0) >= 4 and not session["frozen"]
               and 6 in prior["available_actions"] and prior["state"] == "NOT_FINISHED" and "query_batch" in decision)
    version = session.get("response_operator_version", 0)
    recover = guided_probes if version >= 22 else repaint_probes if version >= 20 else pulse_probes
    probes = recover(history) if enabled else {}
    if enabled and version >= 25 and guides:
        from scripts.v21_guide_transfer import transfer_probes
        from scripts.v21_response_operator import Screen

        eligible = [t for t in guides if t["game"] == prior["game_id"] and t["guid"] == prior["guid"]
                    and t["level"] < prior["levels_completed"]]
        if eligible:
            probes = transfer_probes(eligible, Screen(prior["frame"][-1]), same_command=version >= 28,
                                     shared_slots=version >= 33, history=history, palettes=version >= 38) | probes
    for offer in (decision.get("task_arbitration") or {}).get("candidates", ()):
        cmd = offer["action"]
        allowed = (offer["source"] == "intervention" and offer["reason"] == "probe_visible_object"
                   and cmd["id"] == 6 and not offer["control"])
        row = probes.get((cmd.get("x"), cmd.get("y"))) if allowed else None
        require(("pulse_probe" in offer) == bool(row) and encoded(row) == encoded(offer.get("pulse_probe")),
                "Changed pulse contacts, shape class or source events")
