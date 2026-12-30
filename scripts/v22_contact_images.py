"""Reconstruct the two incidence equations using only pre-command inputs."""
from collections import defaultdict, deque

from scripts.v22_experiment_definitions import fibre
from scripts.v22_operational import require
from scripts.v22_placement_contexts import context


def inputs(frame, donors, delta, b, shift, width):
    return [k for k in donors if (t := shift(k, *delta, width, len(frame))) and frame[t-1] == b]


def preimages(prefix, pair, incident, active, index, selected, left, shift, parent):
    b, r = pair
    width, size = prefix.width, len(prefix.current)
    if (parent["status"] == "defined" and parent["context"]["state"] == "consistent"
            and "timing" not in parent["context"]):
        left[0] -= len(parent["targets"])
        if left[0] < 0:
            return None
        u, v = parent["offset"]
        pivots = [shift(t, -u, -v, width, size) for t in parent["targets"]]
        return parent["matched"], [((u, v), pivots)]
    if parent.get("continuation", {}).get("parent", parent["status"]) != "ambiguous":
        return parent["matched"], []
    events = incident[pair]

    def donors(i):
        return index.get((i, r), ())

    first, k = min(events, key=lambda s: len(donors(s[0])))
    y, x = divmod(k-1, width)
    left[0] -= len(events)+len(donors(first))
    if left[0] < 0:
        return None
    offsets = [(x-(j-1) % width, y-(j-1)//width) for j in donors(first)]
    for i, t in events:
        if not offsets:
            break
        left[0] -= len(offsets)
        if left[0] < 0:
            return None
        offsets = [(u, v) for u, v in offsets if (j := shift(t, -u, -v, width, size)) in active
                   and prefix.samples[i].prior[j-1] == r]
    found = []
    for delta in offsets:
        left[0] -= len(donors(None))
        if left[0] < 0:
            return None
        now = inputs(prefix.current, donors(None), delta, b, shift, width)
        if not now:
            continue
        claims = []
        for i in selected:
            left[0] -= len(donors(i))+1
            if left[0] < 0:
                return None
            row = inputs(prefix.samples[i].prior, donors(i), delta, b, shift, width)
            claims.extend((i, shift(j, *delta, width, size)) for j in row)
            if len(claims) > len(events):
                break
        if claims == events:
            guard = context(prefix, selected, index, events, b, r, delta, shift, left)
            if guard is None:
                return None
            if guard["state"] == "consistent":
                found.append((delta, now))
    return len(offsets), found


def image(frame, a, b, starts, delta, left, shift, width, *, outcome=None):
    size = len(frame)
    todo = deque(starts)
    visited = set(starts)
    while todo:
        left[0] -= 5
        if left[0] < 0:
            return None
        j = todo.popleft()
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            k = shift(j, dx, dy, width, size)
            if k and k not in visited and frame[k-1] == b:
                todo.append(k)
                visited.add(k)
                if outcome is not None:
                    t = shift(k, *delta, width, size)
                    if t and frame[t-1] == a and outcome[t-1] != b:
                        return False
    return sorted(t for k in visited.difference(starts)
                  if (t := shift(k, *delta, width, size)) and frame[t-1] == a)


def extend(prefix, fits, incident, selected, active, index, left, shift, repair, pairs, *, memo=None):
    def component(i, a, b, starts, delta):
        if memo is not None:
            left[0] -= 1 + len(starts)
            if left[0] < 0:
                return None
            key = i, a, b, tuple(delta), tuple(starts)
            if key in memo:
                return memo[key]
        row = None if i is None else prefix.samples[i]
        found = image(prefix.current if row is None else row.prior, a, b, starts, delta, left, shift, width,
                      outcome=row.windows[-1] if row is not None else None)
        if memo is not None and found is not None:
            memo[key] = found
        return found

    occurrences = {}
    by_row = defaultdict(lambda: defaultdict(list))
    by_start = defaultdict(list)
    width = prefix.width
    for pair, events in incident.items():
        left[0] -= len(events)+1
        if left[0] < 0:
            return False
        for i, k in events:
            by_row[pair][i].append(k)
        occurrences[pair] = list(by_row[pair])
        by_start[pair[0]].append(pair[1])
    cache = {}
    extra = []
    parents = {(f["prior"], f["value"]): f.copy() for f in fits}
    for f in fits:
        if (f["prior"], f["value"]) not in pairs:
            continue
        state = f["status"]
        live = (state == "defined" and f["context"]["state"] in ("consistent", "repaired")
                and "timing" not in f["context"])
        if not live and not (repair and state in ("missing", "ambiguous", "conflict", "conditional_ambiguity")):
            continue
        a, b = f["prior"], f["value"]
        search = dict(parent=state, state="unresolved", related=0, tried=0, verified=0)
        accepted = []
        for r in sorted(by_start[b]):
            if r == a or occurrences[b, r] != occurrences[a, b]:
                continue
            search["related"] += 1
            if (b, r) not in cache:
                cache[b, r] = preimages(prefix, (b, r), incident, active, index, selected, left, shift,
                                         parents[b, r])
            if cache[b, r] is None:
                return False
            count, valid = cache[b, r]
            search["tried"] += count
            for delta, pivots in valid:
                search["verified"] += 1
                if f["offset"] != list(delta):
                    covered = True
                    for i, k in incident[a, b]:
                        left[0] -= 1
                        if left[0] < 0:
                            return False
                        source = shift(k, -delta[0], -delta[1], width, len(prefix.current))
                        if not source or prefix.samples[i].prior[source-1] != b:
                            covered = False
                            break
                    if not covered:
                        continue
                target = component(None, a, b, pivots, delta)
                if target is None:
                    return False
                if not set(f["targets"]) < set(target):
                    continue
                u, v = delta
                for i in occurrences[a, b]:
                    frame = prefix.samples[i].prior
                    starts = [shift(t, -u, -v, width, len(frame)) for t in by_row[b, r][i]]
                    observed = component(i, a, b, starts, delta)
                    if observed is None:
                        return False
                    if observed != by_row[a, b][i]:
                        break
                else:
                    ctx = dict(state="contact", via=r, pivots=pivots, hits=[i+1 for i in occurrences[a, b]],
                               covered=f["targets"], misses=[], missing=[])
                    accepted.append(dict(f, offset=list(delta), context=ctx, targets=target,
                                         status="defined", contact=search))
                    if len(accepted) > 1:
                        break
            if len(accepted) > 1:
                break
        if len(accepted) == 1:
            search["state"] = "defined"
            if live:
                extra.append(accepted[0])
            else:
                f.update(accepted[0])
        elif search["related"]:
            if accepted:
                search["state"] = "ambiguous"
            f["contact"] = search
    fits.extend(extra)
    return True


def compile_program(prefix, solution, fit, left, shift):
    ctx = fit["context"]
    a, b = fit["prior"], fit["value"]
    u, v = fit["offset"]
    counts, keys, labels = [], [], []
    support, active = [], []
    sites = solution["active"]
    for i in solution["exact"]:
        row = prefix.samples[i]
        frame = row.prior
        donors = [j for j in sites if frame[j-1] == ctx["via"]]
        left[0] -= len(donors)
        if left[0] < 0:
            return None
        anchors = inputs(frame, donors, (u, v), b, shift, prefix.width)
        reached = image(frame, a, b, anchors, (u, v), left, shift, prefix.width)
        if reached is None:
            return None
        cohort = {j for j in sites if frame[j-1] == a}
        observed = {j for j in cohort if row.windows[-1][j-1] == b}
        require(set(reached) == observed, "changed anchored action")
        support.append((int(bool(anchors)),))
        active.append(int(bool(observed)))
        counts.append([len(cohort - observed), len(observed)])
        for bit, n in enumerate(counts[-1]):
            if n:
                keys.append((bit,))
                labels.append((b+1)*bit)
    gate = fibre(support, active, (1,), list(range(1, len(support)+1)))
    proof = fibre(keys, labels, (1,), list(range(1, len(keys)+1)))
    sources = [shift(k, -u, -v, prefix.width, len(prefix.current)) for k in fit["targets"]]
    require(gate["value"] == 1 and gate["eligible"] and proof["value"] == b+1 and
            all(k and prefix.current[k-1] == b for k in sources), "unsupported contact")
    return dict(sources=sources, counts=counts, proof=proof, condition=gate)


def invoke(prefix, solution, fit, old, program, left, shift):
    gate = old["test"]["body"]
    delta = old["offset"]
    b, r = old["value"], old["test"]["via"]
    donors = sorted(j for j in solution["active"] if prefix.current[j-1] == r)
    left[0] -= len(donors)
    if left[0] < 0:
        return None
    pivots = inputs(prefix.current, donors, delta, b, shift, prefix.width)
    require(r == fit["context"]["via"] and pivots == fit["context"]["pivots"] and
            gate["values"][gate["domain"].index([int(bool(pivots))])] == program["condition"]["value"] == 1,
            "invalid contact binding")
    targets = image(prefix.current, fit["prior"], b, pivots, delta, left, shift, prefix.width)
    if targets is None:
        return None
    require(targets == fit["targets"], "changed component image")
    return [shift(k, -delta[0], -delta[1], prefix.width, len(prefix.current)) for k in targets]


def removal(fits, programs):
    result = []
    for slot, law in enumerate(programs, 1):
        if law.get("context", {}).get("state") != "contact":
            continue
        domain = [f for f in fits if (f["prior"], f["value"]) == (law["prior"], law["value"])]
        compatible = [f for f in domain if f["targets"] == law["targets"]
                      and not f["context"]["missing"] and "timing" not in f["context"]]
        original = [f for f in compatible if f["context"]["state"] == "contact"
                    and f["context"]["via"] == law["context"]["via"] and f["offset"] == law["offset"]]
        result.append(dict(slot=slot, retained=bool(original) if domain else None,
                           alternative=len(original) < len(compatible) if domain else None))
    return result
