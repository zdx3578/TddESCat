"""Independent finite comparison of simultaneous visible translations."""

from collections import defaultdict

from tests.bench.v14_numeric_process import components, shape


NEIGHBORS = ((1, 0), (-1, 0), (0, 1), (0, -1))


def census(frame):
    groups = defaultdict(set)
    for color, cells in components(frame):
        anchor = min(x for x, _ in cells), min(y for _, y in cells)
        groups[shape(color, cells)].add(anchor)
    return groups


def changed(before, after):
    return dict(removed=list(map(list, sorted(before - after))), added=list(map(list, sorted(after - before))))


def support(template, origin):
    x, y = origin
    return sorted((x + u, y + v, color) for u, v, color in template)


def moved_supports(templates, origins, deltas):
    original = [support(t, origin) for t, origin in zip(templates, origins, strict=True)]
    moved = [support(t, (x + dx, y + dy))
             for t, (x, y), (dx, dy) in zip(templates, origins, deltas, strict=True)]
    return original, moved


def pixels(groups):
    return {(x, y) for group in groups for x, y, _ in group}


def visible(frame, point):
    x, y = point
    return 0 <= y < len(frame) and 0 <= x < len(frame[y])


def joint_palette(frame, original, moved):
    entering = pixels(moved) - pixels(original)
    if any(not visible(frame, p) for p in entering):
        return None
    return sorted({frame[y][x] for x, y in entering})


def vacancy_cover(answers):
    """Find the shortest lexicographic set that separates every pair of layouts."""
    requirements = [
        dict(source=[i+1, j+1], columns=[k for k, (a, b) in enumerate(zip(left, right, strict=True), 1) if a != b])
        for i, left in enumerate(answers) for j, right in enumerate(answers[i+1:], i+1)]
    if not requirements or any(not r["columns"] for r in requirements):
        return None
    clauses = sorted({tuple(r["columns"]) for r in requirements}, key=lambda c: (len(c), c))
    pending, visited, best = [frozenset()], set(), None
    while pending:
        chosen = pending.pop()
        if chosen in visited or best is not None and len(chosen) > len(best):
            continue
        visited.add(chosen)
        missing = next((c for c in clauses if chosen.isdisjoint(c)), None)
        if missing is None:
            candidate = sorted(chosen)
            if best is None or (len(candidate), candidate) < (len(best), best):
                best = candidate
        elif best is None or len(chosen) < len(best):
            pending.extend(chosen | {k} for k in reversed(missing))
    deletion = [dict(column=k, source=next(r["source"] for r in requirements
                                           if set(best).intersection(r["columns"]) == {k})) for k in best]
    return dict(status="covered", selected=best, requirements=requirements, deletion=deletion, unresolved=[])


def joint_vacancy_reader(premise, origins, frame):
    joint = premise["joint"]
    ports = joint["ports"]
    cohorts = [joint["cohorts"][p["cohort"]-1] for p in ports]
    templates = [c["template"] for c in cohorts]
    bindings, sites, moves = [], set(), []
    for x, y in origins:
        bound = [[x + p["offset"][0], y + p["offset"][1]] for p in ports]
        if bound[0] != [x, y] or len(set(map(tuple, bound))) != len(ports) or any(
                anchor not in c["anchors"] for anchor, c in zip(bound, cohorts, strict=True)):
            return None
        original, moved = moved_supports(templates, bound, [p["delta"] for p in ports])
        arriving = {(u, v): color for group in moved for u, v, color in group}
        if (len(arriving) != sum(map(len, moved)) or not all(visible(frame, p) for p in arriving)
                or joint_palette(frame, original, moved) != premise["entry_colors"]):
            return None
        for group in original:
            released = pixels([group]) - arriving.keys()
            if released:
                sites.add(min(released))
        bindings.append(bound)
        moves.append((pixels(original), arriving))
    points = sorted(sites)
    colors = [frame[y][x] for x, y in points]
    answers = [[at[point] != old if point in at else point in prior
                for point, old in zip(points, colors, strict=True)] for prior, at in moves]
    cover = vacancy_cover(answers)
    if cover is None:
        return None
    return dict(bindings=bindings, locations=list(map(list, points)), colors=colors, answers=answers, cover=cover)


def separate(frame, original, moved, tracked):
    vacated = pixels(original)
    occupied = {}
    for port, group in enumerate(moved):
        for x, y, pigment in group:
            if (x, y) in occupied or not visible(frame, (x, y)):
                return False
            if (x, y) not in vacated and ((x, y) in tracked or frame[y][x] == pigment):
                return False
            occupied[x, y] = port, pigment
    for (x, y), (port, pigment) in occupied.items():
        for u, v in ((x + dx, y + dy) for dx, dy in NEIGHBORS):
            neighbor = occupied.get((u, v))
            if neighbor is not None:
                if neighbor[0] != port and neighbor[1] == pigment:
                    return False
            elif (u, v) not in vacated and visible(frame, (u, v)) and frame[v][u] == pigment:
                return False
    return True


def checked_training(frame, following, evidence):
    if (len(frame), len(frame[0])) != (len(following), len(following[0])):
        raise ValueError("Joint-role training changed its visible extent")
    before, after = census(frame), census(following)
    moves = []
    for template in sorted(before.keys() & after.keys()):
        old, new = before[template], after[template]
        origins, destinations = old - new, new - old
        if len(old) == len(new) and len(origins) == len(destinations) == 1:
            origin, destination = next(iter(origins)), next(iter(destinations))
            delta = tuple(b - a for a, b in zip(origin, destination, strict=True))
            moves.append((template, origin, delta))
    if len(moves) < 2 or not evidence.get("complete") or evidence.get("live_meters") != []:
        raise ValueError("Joint-role source does not witness multiple whole translations")
    templates, origins, deltas = zip(*moves, strict=True)
    original, moved = moved_supports(templates, origins, deltas)
    reported = [(e["family"], e["before"], e["after"], e["values"]) for e in evidence["effects"]]
    expected = [("translation", list(map(list, a)), list(map(list, b)), list(delta))
                for a, b, delta in zip(original, moved, deltas, strict=True)]
    if reported != expected:
        raise ValueError("Joint-role source changed a witnessed motion port")
    return templates, origins, deltas, joint_palette(frame, original, moved)


def checked_joint_cases(premise, frame, training_before, training_after, evidence):
    templates, origins, deltas, palette = checked_training(training_before, training_after, evidence)
    if palette is None or premise["entry_colors"] != palette:
        raise ValueError("Joint-role source changed its entry colors")
    registered = list(dict.fromkeys(templates))
    cohorts = census(frame)
    ports = [dict(cohort=registered.index(t) + 1, offset=[x - origins[0][0], y - origins[0][1]],
                  source=[x, y], delta=list(delta))
             for t, (x, y), delta in zip(templates, origins, deltas, strict=True)]
    expected = dict(ports=ports, cohorts=[
        dict(template=list(map(list, t)), anchors=list(map(list, sorted(cohorts[t])))) for t in registered])
    if premise["joint"] != expected:
        raise ValueError("Joint-role proposal changed its port list or visible cohorts")
    tracked = pixels(support(t, a) for t in registered for a in cohorts[t])
    cases = []
    for x, y in sorted(cohorts[templates[0]]):
        bound = [(x + p["offset"][0], y + p["offset"][1]) for p in ports]
        if len(set(bound)) != len(bound) or any(a not in cohorts[t] for a, t in zip(bound, templates, strict=True)):
            continue
        original, moved = moved_supports(templates, bound, deltas)
        entry = joint_palette(frame, original, moved)
        forecast, changes = "unread", None
        if entry is not None and separate(frame, original, moved, tracked):
            if entry != palette:
                forecast = "outside_entry_scope"
            else:
                after = {t: cohorts[t].copy() for t in registered}
                for t, a in zip(templates, bound, strict=True):
                    after[t].remove(a)
                for t, (u, v), (dx, dy) in zip(templates, bound, deltas, strict=True):
                    after[t].add((u + dx, v + dy))
                difference = [changed(cohorts[t], after[t]) for t in registered]
                if sum(len(d["removed"]) for d in difference) == len(ports):
                    forecast, changes = "predicted", difference
        cases.append(dict(origin=[x, y], forecast=forecast, changes=changes))
    identity = tuple((t, tuple(p["offset"]), delta) for t, p, delta in zip(templates, ports, deltas, strict=True))
    return cases, (identity, tuple(palette))


def joint_census_changes(joint, following):
    observed = census(following)
    after, differences = [], []
    for cohort in joint["cohorts"]:
        current = observed[tuple(map(tuple, cohort["template"]))]
        after.append(list(map(list, sorted(current))))
        differences.append(changed(set(map(tuple, cohort["anchors"])), current))
    return after, differences


def joint_projected_census(joint, case):
    return [
        list(map(list, sorted((set(map(tuple, cohort["anchors"])) - set(map(tuple, d["removed"])))
                              | set(map(tuple, d["added"])))))
        for cohort, d in zip(joint["cohorts"], case["changes"], strict=True)
    ]
