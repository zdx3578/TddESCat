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


def departure(frame, old, direction):
    u, v = direction
    source = colour(frame, old)
    return source - {(x + u, y + v) for x, y in source}


def departure_sample(frame, after, old, value):
    """Prove the preimage independently by translating the whole finite set."""
    source, target = colour(frame, old), colour(after, old)
    lost, gained = source - target, target - source
    sample = dict(loss=len(lost), gain=len(gained), other=None, members=None, moment=None,
                  tested=0, choices=[])
    if len(lost) != len(gained):
        return dict(sample, status="unbalanced")
    if not source:
        return {**sample, "members": 0, "status": "stationary"}
    if not lost:
        return dict(sample, status="unmoved_source")
    other = min(((x, y) for x, y in lost if after[y][x] != value), default=None)
    if other is not None:
        return {**sample, "other": list(other), "status": "mixed_target"}
    moment = [sum(p[k] for p in target) - sum(p[k] for p in source) for k in (0, 1)]
    sample["moment"] = moment
    if not any(moment):
        return dict(sample, status="zero_moment")
    n = len(source)
    sample["members"] = n
    if any(d % n for d in moment):
        return dict(sample, status="fractional")
    u, v = (d // n for d in moment)
    sample["tested"] = 1
    if {(x + u, y + v) for x, y in source} != target:
        return dict(sample, status="no_cover")
    return {**sample, "choices": [[u, v]], "status": "constrained"}


def rebuild_departure(rows, n, old, value, arrival):
    samples, origins = [], []
    direction = None
    sites = 0

    def decline(status):
        return dict(samples=samples, origins=[], good=[], costs=[], status=status, arrival=arrival)

    for j, (_, _, frame, frames) in enumerate(rows, 1):
        sample = departure_sample(frame, frames[n], old, value)
        samples.append(sample)
        if sample["status"] == "stationary":
            continue
        if sample["status"] != "constrained":
            return decline("departure_conflict")
        d, = sample["choices"]
        if direction is not None and direction != d:
            return decline("no_common_departure")
        direction = d
        sites += sample["members"]
        origins.append(j)
    if len(origins) < 2:
        return decline("unconfirmed_departure")
    return dict(samples=samples, origins=origins, good=[direction], costs=[dict(sites=sites)],
                status="candidate", arrival=arrival)


def reconstruct(rows, index, old, value, cache, version=1):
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
    base = dict(samples=samples, exclusions=exclusions, origins=origins, good=good, costs=costs, status=status)
    if version >= 2 and status == "projection_conflict" and len(live) == 1:
        direction, = live
        study = repair(rows, n, old, value, direction)
        base["refinement"] = study
        if study["status"] == "candidate":
            base.update(origins=study["origins"], good=[list(direction)], costs=[study["cost"]], status="candidate")
    if version in (3, 4, 5, 6) and base["status"] in ("no_common_transport", "projection_conflict"):
        prior = rebuild_departure(rows, n, old, value, base)
        if version >= 4:
            from scripts.v21_effect_motion import refine
            return refine(rows, n, old, value, prior, boundary=version >= 5)
        return prior
    return base


def frontier(frame, old, value, d, pull):
    from collections import Counter
    u, v = d
    x0, y0 = (-u, -v) if pull else (u, v)
    points_seen = ((x + x0, y + y0) for x, y in colour(frame, old if pull else value))
    return Counter(frame[y][x] if 0 <= y < len(frame) and 0 <= x < len(frame[0]) else -1
                   for x, y in points_seen)


def observe(field, h):
    n = h.get(field["colour"], 0)
    require(field["kind"] in ("presence", "count"), "Unknown guard reading")
    return int(n > 0) if field["kind"] == "presence" else n


def _min_hits(witnesses):
    import heapq
    # Unit-cost partial observations. Independent uniform-cost search.
    queue = [(0, ())]
    visited = {()}
    while queue:
        _, key = heapq.heappop(queue)
        missing = next((w["cut"] for w in witnesses if set(w["cut"]).isdisjoint(key)), None)
        if not missing:
            return list(key)
        for k in missing:
            chosen = tuple(sorted((*key, k)))
            if chosen not in visited:
                visited.add(chosen)
                heapq.heappush(queue, (len(chosen), chosen))
    raise ValueError("Inconsistent frontier cuts")


def separate_frontier(histograms, labels):
    fields, first_alias = [], None

    def conflict(selected):
        seen = {}
        for j, (vector, label) in enumerate(zip(vectors, labels, strict=True), 1):
            prior = seen.setdefault(tuple(vector[i - 1] for i in selected), j)
            if labels[prior - 1] != label:
                return [prior, j]
        return None

    for kind in ("presence", "count"):
        for c in sorted(set().union(*histograms)):
            field = dict(colour=c, kind=kind)
            if len({observe(field, h) for h in histograms}) > 1:
                fields.append(field)
        vectors = [[observe(field, h) for field in fields] for h in histograms]
        alias = conflict(range(1, 1 + len(fields)))
        if alias:
            if first_alias is not None:
                return dict(status="missing_observation", first_alias=first_alias, alias=alias)
            first_alias = alias
            continue
        witnesses = []
        while True:
            selected = _min_hits(witnesses)
            pair = conflict(selected)
            if pair is None:
                break
            a, b = pair
            cut = [i for i, (x, y) in enumerate(zip(vectors[a-1], vectors[b-1], strict=True), 1) if x != y]
            require(cut, "Unsatisfied guard with no remaining read")
            witnesses.append(dict(conflict=pair, selected=selected, cut=cut,
                                  deletion=[dict(omitted=1, assignment=[labels[a-1], labels[b-1]])]))
        groups = {}
        for j, (vector, label) in enumerate(zip(vectors, labels, strict=True), 1):
            if label:
                groups.setdefault(tuple(vector[i-1] for i in selected), []).append(j)
        if any(len(ids) < 2 for ids in groups.values()):
            return dict(status="sparse_guard")
        guards = [dict(g=[list(g)], origins=groups[g]) for g in sorted(groups)]
        return dict(status="candidate", fields=fields, readers=[fields[k-1] for k in selected],
                    selected=selected, guards=guards, witnesses=witnesses, first_alias=first_alias)
    return dict(status="missing_observation")


def repair(rows, n, old, value, d):
    active, labels, costs = [], [], dict(pull=0, scatter=0)
    for j, (_, _, frame, frames) in enumerate(rows, 1):
        prices = work(frame, old, value, d)
        for k, v in prices.items():
            costs[k] += v
        actual = colour(frame, old) & colour(frames[n], value)
        predicted = predict(frame, old, value, d)
        if not (actual or predicted):
            continue
        if actual and actual != predicted:
            return dict(status="partial_disagreement")
        active.append(j)
        labels.append(bool(actual))
    if sum(labels) < 2 or all(labels):
        return dict(status="insufficient_contrast")
    pull = costs["pull"] <= costs["scatter"]
    histograms = [frontier(rows[k-1][2], old, value, d, pull) for k in active]
    proof = separate_frontier(histograms, labels)
    if proof["status"] == "candidate":
        for g in proof["guards"]:
            g["origins"] = [active[k-1] for k in g["origins"]]
        proof.update(active=active, origins=[k for k, yes in zip(active, labels, strict=True) if yes], cost=costs)
    return proof
