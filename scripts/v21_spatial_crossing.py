"""Independent frozen side and sampled clearance checks on public support cells."""

from bisect import bisect_left
from collections import defaultdict

from scripts.v14_public_validation import semantic_digest, spatial_role_binding
from scripts.v21_phase_occupation import extent
from tests.bench.v14_numeric_process import components


def rotations(query):
    forms = set()
    for shape in [query["role"], *query["orientations"]]:
        role = tuple(sorted(map(tuple, shape)))
        for _ in range(4):
            if role in forms:
                break
            forms.add(role)
            h = max(y for _, y, _ in role)
            role = tuple(sorted((h-y, x, c) for x, y, c in role))
    return sorted(forms)


def full_appearance(frame, binding, forms):
    if binding is None:
        return False
    status, match = spatial_role_binding(frame, forms)
    if status != "observed" or match["point"] != binding["point"]:
        return False
    x, y = match["point"]
    support = {(x+u, y+v) for u, v, _ in forms[match["orientation"]-1]}
    return all(not support.intersection(cells) or cells <= support for _, cells in components(frame))


def side(axis, role, ref):
    return -1 if role[axis+2] < ref[axis] else int(role[axis] > ref[axis+2])


def side_targets(query, before):
    binding, forecast = query["binding"], query["forecast"]
    forms = rotations(query)
    declared = [query["role"], *query["orientations"]]
    x, y = binding["point"]
    start = extent((x+i, y+j) for i, j, _ in declared[binding["orientation"]-1])
    x, y = forecast["destination"]
    orientation = forecast["orientation"]
    if orientation is not None and not 1 <= orientation <= len(declared):
        return [], {}
    possible = forms if orientation is None else [declared[orientation-1]]
    ends = [extent((x+i, y+j) for i, j, _ in shape) for shape in possible]
    if (not full_appearance(before, binding, forms) or
            any(not (0 <= a <= c < len(before[0]) and 0 <= b <= d < len(before)) for a, b, c, d in ends)):
        return [], {}
    targets, support = [], {}
    for color, cells in components(before):
        box = extent(cells)
        for axis in (0, 1):
            other = 1-axis
            entry = side(axis, start, box)
            if not entry or any(side(axis, end, box) != -entry or
                                max(start[other+2], end[other+2]) < box[other] or
                                min(start[other], end[other]) > box[other+2] for end in ends):
                continue
            key = semantic_digest(sorted((x, y, color) for x, y in cells))
            targets.append(dict(axis=axis+1, box=box, entry=entry, expected=-entry, reference=key))
            support[key] = (color, cells)
    targets.sort(key=lambda r: (r["axis"], r["box"], r["reference"]))
    return targets, support


def gap_on_lines(cells, axis, form, origin):
    lines = defaultdict(list)
    for cell in cells:
        lines[cell[axis]].append(cell[1-axis])
    for offsets in lines.values():
        offsets.sort()
    gaps = []
    for p in form:
        line = lines.get(p[axis]+origin[axis])
        if line:
            position = p[1-axis]+origin[1-axis]
            index = bisect_left(line, position)
            gaps.extend(abs(position-point)-1 for point in line[max(0, index-1):index+1])
    return min(gaps, default=None)


def checked_crossing(query, before, response, observed):
    responses = response["frame"]
    targets, support = side_targets(query, before)
    if not targets or semantic_digest(query["side_forecast"]) != semantic_digest(dict(version=1, references=targets)):
        raise ValueError("Changed frozen spatial crossing reference or direction")
    continuous = (observed["boundary"] == "continuous" and query["action"]["id"] != 7
                  and response["state"] == "NOT_FINISHED"
                  and all((len(f), len(f[0])) == (len(before), len(before[0])) for f in responses))
    forms = rotations(query)
    phases = observed["phases"]
    bound = ([full_appearance(frame, phase["binding"], forms) for frame, phase in zip(responses, phases, strict=True)]
             if continuous else [])
    occupation = observed["occupation"]
    known = {(row["axis"], row["reference"]): row for row in occupation["references"]}
    stationary = set(support.values())
    if continuous and bound[-1]:
        for frame in responses:
            stationary.intersection_update(components(frame))
    answers = []
    for target in targets:
        key, axis = target["reference"], target["axis"]-1
        row = known.get((axis+1, key))
        fixed = support[key] in stationary
        value = (side(axis, occupation["sequence"][-1], target["box"])
                 if continuous and bound[-1] and fixed else None)
        window = ("outside_extent" if not continuous else "unbound" if not bound[-1] else
                  "changing_reference" if not fixed else "missing_binding" if not all(bound) else
                  "not_compared" if row is None else row["window"])
        samples = []
        if window == "sampled":
            for phase in row["across"]:
                binding = phases[phase]["binding"]
                form = [query["role"], *query["orientations"]][binding["orientation"]-1]
                gap = gap_on_lines(support[key][1], axis, form, binding["point"])
                samples.append(dict(phase=phase, gap=gap))
        status = "unknown" if value is None else "supported" if value == target["expected"] else "refuted"
        answers.append(dict(axis=axis+1, reference=key, side=value, status=status, window=window, samples=samples))
    return answers
