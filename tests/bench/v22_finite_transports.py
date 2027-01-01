"""Reference checker for finite interval translation of a complete observed support."""
from collections import Counter

from scripts.v22_operational import require
from tests.bench.v22_inverse_reads import legal


def points(indices, shape):
    h, w = shape
    require(indices == sorted(set(indices)) and all(type(i) is int and 1 <= i <= h*w for i in indices),
            "invalid row-major support")
    return frozenset(((i-1) % w, (i-1)//w) for i in indices)


def move(p, axis, m, d, origin):
    return tuple(origin + ((x-origin+d) % m) if j == axis else x for j, x in enumerate(p))


def shift(before, after):
    if not before or len(before) != len(after):
        return None
    x, y = min(before)
    u, v = min(after)
    dx, dy = u-x, v-y
    if all((a+dx, b+dy) in after for a, b in before):
        return [dx, dy]
    return None


def intervals(pairs, w, k):
    if any(Counter(p[1-k] for p in x) != Counter(p[1-k] for p in y) for x, y in pairs):
        return
    seen = {p[k] for r in pairs for s in r for p in s}
    lo, hi = min(seen), max(seen)
    before, after = min(pairs, key=lambda q: len(q[0]))
    ref = min(before)
    for m in range(max(2, hi-lo+1), w+1):
        # Compare the observed supports directly as sets of residues.
        # Once both sides lie in an interval no two points on the same
        # transverse line have equal residues.
        steps = {(p[k]-ref[k]) % m for p in after if p[1-k] == ref[1-k]}
        steps.discard(0)
        for x, y in pairs:
            image = {(p[k] % m, p[1-k]) for p in y}
            steps = {d for d in steps if all(((p[k]+d) % m, p[1-k]) in image for p in x)}
            if not steps:
                break
        for d in sorted(steps):
            yield [k+1, m, d, max(0, hi-m+1), min(lo, w-m)]


def advance(support, rules):
    result = None
    for axis, m, d, first, last in rules:
        current = None
        for start in range(first, last+1):
            if not all(start <= p[axis-1] < start+m for p in support):
                return "outside", None
            image = frozenset(move(p, axis-1, m, d, start) for p in support)
            if current is None:
                current = image
            if current != image and start != last:
                # Still check whether the last interval is even defined.
                if not all(last <= p[axis-1] < last+m for p in support):
                    return "outside", None
            if current != image:
                return "ambiguous", None
        if result is not None and result != current:
            return "ambiguous", None
        result = current
    return "defined", result


def derive(item):
    shape, rows = item["shape"], item["rows"]
    require(len(shape) == 2 and all(type(v) is int and 1 <= v <= 64 for v in shape)
            and rows and len({r["event"] for r in rows if r["event"]}) == len(rows)
            and legal(item["command"]) and type(item["mark"]) is int and 0 <= item["mark"] < 256,
            "unbound transport lesson")
    pairs = [(points(r["before"], shape), points(r["after"], shape)) for r in rows]
    supported = [(a, b) for a, b in pairs if a]
    rules, steps = [], []
    ordinary = None
    if any(len(a) != len(b) for a, b in pairs):
        status = "mass"
    elif not supported:
        status = "empty"
    else:
        d = shift(*supported[0])
        if d is not None and all(shift(a, b) == d for a, b in supported):
            status, ordinary = "plain", d
        else:
            rules = [r for k in range(2) for r in intervals(supported, shape[1-k], k)]
            status = "finite" if rules else "inconsistent"
    cycle = status
    start = active = pairs[-1][1]
    if rules:
        cycle = "empty"
        if active:
            for _ in range(max(shape)):
                verdict, active = advance(active, rules)
                if verdict != "defined":
                    cycle = verdict
                    break
                steps.append(sorted(1+x+y*shape[1] for x, y in active))
                if start == active:
                    cycle = "cycle"
                    break
            else:
                raise ValueError("finite orbit failed to close")
    return dict(id=item["id"], lesson=item["lesson"], latest=shift(*pairs[-1]), status=status, plain=ordinary,
                carriers=rules, cycle=cycle, steps=steps)
