"""Independent reconstruction of transported colour fibres from public frames.

The producer follows disappearing sites until reaching an entering site.
Here, solve the binary flow equations in order of increasing projection.
"""

from math import gcd

from scripts.v21_effect_tasks import points, require


def colour(frame, value):
    return {(x, y) for x, y in points(frame) if frame[y][x] == value}


def flow(before, after, d):
    u, v = d
    require(d != (0, 0), "A transport needs a nonzero direction")
    shifted = set()
    mobile = set()
    for x, y in sorted(before | after, key=lambda p: p[0] * u + p[1] * v):
        z = (x, y)
        bit = int(z in shifted) + int(z in before) - int(z in after)
        if not 0 <= bit <= int(z in before):
            return None
        if bit:
            mobile.add(z)
            shifted.add((x + u, y + v))
    if shifted & (before - mobile) or shifted | (before - mobile) != after:
        return None
    return mobile


def fibre(frame, final, value):
    x = colour(frame, value)
    y = colour(final, value)
    loss, gain = len(x - y), len(y - x)
    if loss != gain or loss == 0:
        return dict(loss=loss, gain=gain, status="unbalanced" if loss != gain else "stationary",
                    moment=None, tested=0, choices=[])
    moment = [sum(p[i] for p in y) - sum(p[i] for p in x) for i in range(2)]
    h, w = len(frame), len(frame[0])
    choices = []
    tested = 0
    # Count trials from the image-size bound. Independently enumerate
    # feasible moved cardinalities instead of walking primitive offsets.
    g = gcd(*moment)
    if g:
        for n in range(loss, min(h * w - loss, g) + 1):
            if g % n:
                continue
            u, v = (a // n for a in moment)
            if abs(u) >= w or abs(v) >= h:
                continue
            tested += 1
            if n > len(x):
                continue
            members = flow(x, y, (u, v))
            if members and len(members) == n:
                choices.append([u, v])
    return dict(loss=loss, gain=gain, status="constrained" if choices else "no_ray", moment=moment,
                tested=tested, choices=sorted(choices))


def predict(frame, old, value, d):
    u, v = d
    return colour(frame, old) & {(x + u, y + v) for x, y in colour(frame, value)}


def work(frame, old, value, d):
    u, v = d
    w, h = len(frame[0]), len(frame)
    pull = sum(0 <= x - u < w and 0 <= y - v < h for x, y in colour(frame, old))
    scatter = sum(0 <= x + u < w and 0 <= y + v < h for x, y in colour(frame, value))
    return dict(pull=pull, scatter=scatter)


def reconstruct(rows, index, old, value, cache):
    n = -1 if index is None else index
    samples, exclusions, good, origins = [], [], [], []
    live = None
    for j, (_, _, frame, frames) in enumerate(rows):
        if (value, j) not in cache:
            cache[value, j] = fibre(frame, frames[n], value)
        sample = cache[value, j]
        samples.append(sample)
        if sample["status"] == "stationary":
            continue
        choices = set(map(tuple, sample["choices"]))
        live = choices if live is None else live & choices
        if not live:
            break
    for d in sorted(live or ()):
        events = []
        for j, (_, _, frame, frames) in enumerate(rows, 1):
            expected = colour(frame, old) & colour(frames[n], value)
            predicted = predict(frame, old, value, d)
            if predicted != expected:
                exclusions.append(dict(d=list(d), conflict=j, actual=len(expected), predicted=len(predicted),
                                       matched=len(expected & predicted)))
                break
            if expected:
                events.append(j)
        else:
            good.append(list(d))
            origins = events
    costs = []
    for d in good:
        paid = [work(frame, old, value, d) for _, _, frame, _ in rows]
        costs.append({k: sum(a[k] for a in paid) for k in ("pull", "scatter")})
    status = ("no_common_transport" if not live else "projection_conflict" if not good else
              "unconfirmed_transport" if len(origins) < 2 else
              "ambiguous_transport" if len(good) > 1 else "candidate")
    return dict(samples=samples, exclusions=exclusions, origins=origins, good=good, costs=costs, status=status)
