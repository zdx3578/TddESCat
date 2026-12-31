"""Independent finite support audit using aligned arrays in public pixel order."""
from hashlib import sha256

import numpy as np

from scripts.v22_member_quotients import solve
from scripts.v22_operational import digest, require


def extremes(frame, symbol, axis):
    positions = np.nonzero(frame == symbol)[1 - axis]
    return (int(positions.min()), int(positions.max())) if positions.size else (float("inf"), float("-inf"))


def candidates(before, after, alphabet, axis):
    ends = [(extremes(before, c, axis), extremes(after, c, axis)) for c in alphabet]
    starts, stops = set(), set()
    for (lo, hi), (tlo, thi) in ends:
        if not np.isfinite(lo):
            continue
        for (alo, ahi), (blo, bhi) in ends:
            if not np.isfinite(blo):
                continue
            if lo <= alo and blo <= tlo:
                starts.add(blo - lo)
            if hi >= ahi and bhi >= thi:
                stops.add(bhi - hi)
    return sorted(starts & stops)


def member_equations(before, after, event=""):
    before, after = np.asarray(before), np.asarray(after)
    require(before.shape == after.shape and before.ndim == 2 and before.size > 0, "alignment domain")
    h, w = before.shape
    alphabet = list(map(int, np.union1d(before, after)))
    width = len(alphabet) + 1
    dx, dy = (candidates(before, after, alphabet, axis) for axis in (0, 1))
    steps = [(x, y) for x in dx for y in dy if x or y]
    if not steps:
        return []
    hashes = [sha256(np.ascontiguousarray(f, dtype=np.uint8).tobytes()).hexdigest() for f in (before, after)]
    origin = digest([event, [h, w], *hashes, alphabet])
    source, target = (np.r_[width, np.searchsorted(alphabet, f.ravel()) + 1] for f in (before, after))
    sites = np.arange(1, h * w + 1, dtype=np.int64).reshape(h, w)
    records = []
    for x, y in steps:
        # Compare every old site to the pulled-back result. Then append
        # target sites with no source. A single zero slot denotes exterior.
        old, new = (slice(max(0, -y), min(h, h - y)), slice(max(0, -x), min(w, w - x))), (
            slice(max(0, y), min(h, h + y)), slice(max(0, x), min(w, w + x)))
        pulled = np.zeros_like(sites)
        pulled[old] = sites[new]
        rest = sites.copy()
        rest[new] = 0
        rest = rest[rest != 0]
        left = np.r_[sites.ravel(), np.zeros_like(rest)]
        right = np.r_[pulled.ravel(), rest]
        a, b = source[left], target[right]
        token = np.minimum(a, b) * (width + 1) + np.maximum(a, b)
        unique, first, counts = np.unique(token, return_index=True, return_counts=True)
        pairs = [divmod(int(v), width + 1) for v in unique]
        occurrences = [(int(left[i]), int(right[i]), int(n)) for i, n in zip(first, counts, strict=True)]
        q = solve(width, pairs, [width])
        classes = [[c for i, c in enumerate(alphabet) if q["projection"][i] == code] for code in q["allowed"]]
        ref = digest([origin, (x, y), pairs, occurrences, q])
        records.append(dict(step=(x, y), alphabet=alphabet, request=dict(width=width, pairs=pairs, excluded=[width]),
                            occurrences=occurrences, proof=q, classes=classes, ref=ref))
    return records


def member_origin(r, method, colors):
    q = r["proof"]
    classes = sorted({q["projection"][r["alphabet"].index(c)] for c in colors})
    require(set(classes) <= set(q["allowed"]), "selected excluded class")
    tree = [(i, *r["occurrences"][i - 1]) for i in q["forest"]
            if q["projection"][r["request"]["pairs"][i - 1][0] - 1] in classes]
    require(len(colors) == len(tree) + len(classes), "absent generating path")
    return dict(method=method, step=r["step"], ref=r["ref"], classes=classes, tree=tree)
