"""Independent projection of visible role extents onto public component intervals."""
from scripts.v14_public_validation import semantic_digest
from tests.bench.v14_numeric_process import components


def extent(points):
    xs, ys = zip(*points)
    return [min(xs), min(ys), max(xs), max(ys)]


def occupation(query, before, responses, phases, boundary):
    templates = [query["role"], *query["orientations"]]

    def bounds(binding):
        if binding is None:
            return None
        x, y = binding["point"]
        return extent((x + i, y + j) for i, j, _ in templates[binding["orientation"] - 1])

    start = bounds(query["binding"])
    sequence = [bounds(p["binding"]) for p in phases]
    end = sequence[-1]
    missing = [i for i, row in enumerate(sequence) if row is None]
    result = dict(origin=start, sequence=sequence, missing=missing, references=[])
    if boundary != "continuous":
        return dict(result, status="outside_extent")
    if end is None:
        return dict(result, status="unbound")
    axes = [a for a in (0, 1) if max(start[a], end[a]) - min(start[a+2], end[a+2]) > 1]
    if not axes:
        return dict(result, status="no_interval")

    def side(a, ref, role):
        return -1 if role[a+2] < ref[a] else int(role[a] > ref[a+2])

    screens = None
    for color, cells in components(before):
        box = extent(cells)
        for a in axes:
            b = 1 - a
            if side(a, box, start) * side(a, box, end) != -1:
                continue
            if max(start[b+2], end[b+2]) < box[b] or min(start[b], end[b]) > box[b+2]:
                continue
            if screens is None:
                screens = [set(components(frame)) for frame in responses]
            stationary = [(color, cells) in groups for groups in screens]
            sides = [side(a, box, role) if role and visible else None for role, visible in zip(sequence, stationary)]
            sampled = [k for k, s in enumerate(sides) if s == 0]
            margins = [max(box[b] - r[b+2], r[b] - box[b+2]) - 1 if s == 0 else None
                       for s, r in zip(sides, sequence)]
            window = ("changing_reference" if not all(stationary) else "missing_binding" if missing
                      else "sampled" if sampled else "unsampled")
            result["references"].append(dict(axis=a+1, box=box, entry=side(a, box, start),
                                             reference=semantic_digest(sorted((x, y, color) for x, y in cells)),
                                             stationary=stationary, sides=sides, across=sampled, clearance=margins,
                                             side_change="observed" if all(stationary) else "unknown", window=window))
    result["references"].sort(key=lambda r: (r["axis"], r["box"], r["reference"]))
    return dict(result, status="compared" if result["references"] else "no_reference")
