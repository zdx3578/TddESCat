"""Solve the incidence equations on raw command and colour arrays."""
from collections import defaultdict
from scripts.v22_experiment_definitions import fibre
from scripts.v22_operational import require
from scripts import v22_reciprocal_images as reciprocal
from scripts import v22_contact_images as contact, v22_incidence_deletions as reduced
from scripts import v22_placement_contexts as conditions, v22_arrival_successors as successor


LIMIT = 8 * 65536


def shift(k, dx, dy, width, size):
    x = (k-1) % width + dx
    target = k + dx + width*dy
    return target if 0 <= x < width and 0 < target <= size else None


def solve(prefix, command, kept, budget, *, contextual=False, repair=True, ordered=False, groups=None,
          focus=None, basis=None, publish=False, timing=False, contacts=False, indexed=False, projection=None, removed=None,
          invert=False, endpoint=None):
    selected, active = [], set()
    pairs = defaultdict(list)
    incident = defaultdict(list) if contacts and focus is not None else pairs
    history = defaultdict(lambda: defaultdict(list)) if ordered and (repair or timing) and focus is not None else None
    if projection is not None:
        result = projection.subset(removed, set(kept), pairs, incident, focus, budget)
        if result is None:
            return None
        selected, active, history = result
    else:
        for i in kept:
            s = prefix.samples[i]
            budget[0] -= 1 + len(s.edits)
            if budget[0] < 0:
                return None
            active.update(s.edits)
            exact = list(s.command) == command
            if exact:
                selected.append(i)
            if not exact and history is None:
                continue
            for k in sorted(s.edits):
                a, b = int(s.prior[k-1]), int(s.windows[-1][k-1])
                require(a != b, "empty public transition")
                if focus is not None and a not in focus:
                    if exact and contacts:
                        incident[a, b].append((i, k))
                elif exact:
                    pairs[a, b].append((i, k))
                if history is not None:
                    history[a, b][i+1].append(k)
    width = prefix.width
    size = len(prefix.current)
    inputs = {i: prefix.samples[i].prior for i in selected}
    inputs[None] = prefix.current
    index = defaultdict(list)
    colours = {v for _, v in pairs}
    if incident is not pairs:
        def support(events):
            return tuple(dict.fromkeys(i for i, _ in events))

        needed = {(b, support(rows)) for (_, b), rows in pairs.items()}
        incident = {p: rows for p, rows in incident.items() if (p[0], support(rows)) in needed}
        incident.update(pairs)
        colours.update(b for _, b in incident)
    if basis is not None:
        # The retained active set is a subset. A full row can be
        # reused verbatim only if no position disappeared.
        count, raw = basis[:2]
        if len(active) == count:
            index = raw
        else:
            for i in inputs:
                for b in colours:
                    points = raw.get((i, b), ())
                    budget[0] -= len(points)
                    if budget[0] < 0:
                        return None
                    index[i, b] = [k for k in points if k in active]
        budget[0] -= len(inputs)*len(colours)
        if budget[0] < 0:
            return None
    else:
        budget[0] -= len(inputs)*len(active)
        if budget[0] < 0:
            return None
        sites = sorted(active)
        for i, ink in inputs.items():
            for k in sites:
                v = int(ink[k-1])
                if v in colours:
                    index[i, v].append(k)
    recorded = {}
    fits = []
    for (a, b), changed in sorted(incident.items()):
        first, k = min(changed, key=lambda p: len(index[p[0], b]))
        y, x = divmod(k-1, width)
        initial = len(index[first, b])
        previous = basis[2][a, b] if projection is not None else None
        shared = previous is not None and len(changed) == previous[0]
        if shared:
            # Losing sources cannot create an additional positive offset.
            candidates = previous[1]
            budget[0] -= len(candidates) + 1
        else:
            candidates = [(x-(j-1) % width, y-(j-1)//width) for j in index[first, b]]
            budget[0] -= initial
        if budget[0] < 0:
            return None
        if shared and len(active) != count:
            candidates = projection.relevant((a, b), candidates, changed, removed, prefix, budget, shift)
            if candidates is None:
                return None
        for i, target in (() if shared else changed):
            if not candidates:
                break
            budget[0] -= len(candidates)
            if budget[0] < 0:
                return None
            candidates = [(u, v) for u, v in candidates
                          if (j := shift(target, -u, -v, width, size)) in active and inputs[i][j-1] == b]
        if publish and indexed:
            recorded[a, b] = len(changed), candidates
        if projection is not None:
            live = sorted({i for i, _ in changed})
            silent = sorted(set(selected).difference(live))
            opts = reduced.project(prefix, (live, silent), (a, b), candidates, active, raw,
                                   projection, budget, shift)
            if opts is None:
                return None
            viable, valid = opts
        elif focus is not None:
            # Once the image contains all observed arrivals, a further hit
            # on a positive row refutes even the all-or-nothing guard.
            valid, viable = [], []
            expected = set(changed)
            live = sorted({i for i, _ in changed})
            silent = sorted(set(selected).difference(live))
            for u, v in candidates:
                extra = False
                for i in live:
                    for j in index[i, b]:
                        budget[0] -= 1
                        if budget[0] < 0:
                            return None
                        k = shift(j, u, v, width, size)
                        if k and inputs[i][k-1] == a and (i, k) not in expected:
                            extra = True
                            break
                    if extra:
                        break
                if extra:
                    continue
                viable.append((u, v))
                for i in silent:
                    for j in index[i, b]:
                        budget[0] -= 1
                        if budget[0] < 0:
                            return None
                        k = shift(j, u, v, width, size)
                        if k and inputs[i][k-1] == a:
                            extra = True
                            break
                    if extra:
                        break
                if not extra:
                    valid.append((u, v))
                    if len(valid) == 2:
                        break
        else:
            viable = candidates
            # Check actual index sets, independently of the producer's
            # inclusion test and count of unmatched predictions.
            valid = []
            for u, v in candidates:
                found = set()
                for i in selected:
                    budget[0] -= len(index[i, b])
                    if budget[0] < 0:
                        return None
                    for j in index[i, b]:
                        k = shift(j, u, v, width, size)
                        if k and inputs[i][k-1] == a:
                            found.add((i, k))
                    if len(found) > len(changed):
                        break
                if found == set(changed):
                    valid.append((u, v))
                    if len(valid) == 2:
                        break
        targets = []
        offset = ctx = None
        status = "ambiguous" if valid else "conflict" if candidates else "missing"

        def inspect(delta, start=tuple(changed), x=a, y=b):
            return conditions.context(prefix, selected, index, start, x, y, delta, shift, budget)

        if contextual and repair and (a, b) in pairs and not valid:
            recovered = []
            for delta in viable:
                alternative = inspect(delta)
                if alternative is None:
                    return None
                if alternative:
                    require(alternative["misses"], "unneeded placement repair")
                    recovered.append((delta, alternative))
                    if len(recovered) > 1:
                        status = "conditional_ambiguity"
                        break
            if len(recovered) == 1:
                delta, ctx = recovered[0]
                offset = list(delta)
                status = ctx["state"]
                if status == "repaired":
                    valid.append(delta)
        if len(valid) == 1:
            u, v = valid[0]
            offset = [u, v]
            budget[0] -= len(index[None, b])
            if budget[0] < 0:
                return None
            targets = [j for t in index[None, b]
                       if (j := shift(t, u, v, width, size)) and prefix.current[j-1] == a]
            status = "defined" if targets else "outside"
            if contextual and targets and not ctx:
                ctx = inspect(offset)
                if ctx is None:
                    return None
                require(ctx, "inconsistent projected image")
        row = dict(prior=a, value=b, offset=offset, targets=targets, initial=initial,
                   arrivals=len(changed), matched=len(candidates), status=status)
        if contextual:
            row["context"] = ctx
        fits.append(row)
    schedules = [f for f in fits if (f["prior"], f["value"]) in pairs or f["targets"]]
    if ordered and (repair or timing) and not successor.extend(
            prefix, schedules, selected, kept, groups, budget, shift, history=history, repair=repair, timing=timing,
            projected=projection is not None):
        return None
    if contacts:
        if not contact.extend(prefix, fits, incident, selected, active, index, budget, shift, repair, pairs,
                              memo=projection.components if projection is not None else None):
            return None
        if invert and repair and not reciprocal.extend(prefix, fits, pairs, incident, active, budget, shift, endpoint):
            return None
        fits = [f for f in fits if (f["prior"], f["value"]) in pairs]
    result = dict(fits=fits, active=active, exact=selected)
    if publish:
        result['basis'] = (len(active), index, recorded) if indexed else (len(active), index)
    return result


def program(prefix, result, fit, left=None):
    if (fit.get("context") or {}).get("state") == "contact":
        return contact.compile_program(prefix, result, fit, left if left is not None else [LIMIT], shift)
    if (fit.get("context") or {}).get("state") == "successor":
        return successor.compile_program(prefix, result, fit)
    a, b = fit["prior"], fit["value"]
    u, v = fit["offset"]
    keys, outputs, counts = [], [], []
    active = result["active"]

    inverse = (fit.get("context") or {}).get("state") == "reciprocal"

    def eligible(k):
        return k is not None if inverse else k in active

    def earlier(k):
        return shift(k, -u, -v, prefix.width, len(prefix.current))

    for i in result["exact"]:
        row = prefix.samples[i]
        matched = [k for k in active if row.prior[k-1] == a]
        actual = {k for k in matched if row.windows[-1][k-1] == b}
        expected = {k for k in matched if eligible(j := earlier(k)) and row.prior[j-1] == b}
        if i+1 in fit.get("context", {}).get("misses", ()):
            expected.clear()
        require(actual == expected, "unobserved placement")
        counts.append([len(matched)-len(actual), len(actual)])
        for bit, n in enumerate(counts[-1]):
            if n:
                keys.append((bit,))
                outputs.append(b+1 if bit else 0)
    proof = fibre(keys, outputs, (1,), list(range(1, len(keys)+1)))
    sources = [earlier(k) for k in fit["targets"]]
    require(proof["value"] == b+1 and all(eligible(j) and prefix.current[j-1] == b for j in sources),
            "placement outside observed support")
    exact = result["exact"]
    result = dict(sources=sources, counts=counts, proof=proof)
    if "timing" in fit.get("context", {}):
        result["alternative"] = successor.timing_test(prefix, exact, fit["context"]["timing"])
    if "context" in fit:
        result["condition"] = conditions.proof(fit["context"])
    return result


def alternatives(fits):
    labels = defaultdict(set)
    for r in fits:
        for k in r["targets"]:
            labels[k].add(r["value"])
    return {k: next(iter(y)) for k, y in labels.items() if len(y) == 1}


def remove_origins(prefix, command, origins, rows, *, focused=False, programs=(), **flags):
    masks, left = [], [LIMIT]
    if rows:
        if focused:
            flags["focus"] = {int(prefix.current[k-1]) for p in rows for k in p["sites"]}
        groups = [k for k in dict.fromkeys(origins) if k is not None]
        if flags.get("indexed") and flags.get("basis") is not None and len(groups) > 1:
            flags["projection"] = reduced.Projection(prefix, command, origins, left)
        for group in groups:
            kept = [j for j, v in enumerate(origins) if v != group]
            left[0] -= sum(len(p["sites"]) for p in rows)
            if left[0] < 0:
                break
            solution = solve(prefix, command, kept, left, removed=group, **flags)
            if solution is None:
                break
            other = alternatives(solution["fits"])
            replies = []
            for p in rows:
                found = {other.get(k) for k in p["sites"]}
                replies.append(next(iter(found)) if len(found) == 1 else None)
            entry = dict(origin=group, answers=replies)
            if flags.get("contextual"):
                common = alternatives([r for r in solution["fits"] if r["targets"]
                                       and not r["context"]["missing"] and "timing" not in r["context"]
                                       and r["context"].get("guard", True)])
                entry["admitted"] = [all(other.get(k) == p["value"] == common.get(k) for k in p["sites"]) for p in rows]
            contrasts = []
            for slot, law in enumerate(programs, 1):
                if "timing" not in law.get("context", {}):
                    continue
                same = next((fit for fit in solution["fits"] if all(fit[k] == law[k]
                             for k in ("prior", "value", "targets"))), None)
                contrasts.append(dict(slot=slot, retained=None if same is None else "timing" in same["context"]))
            if contrasts:
                entry["contrast"] = contrasts
            if flags.get("contacts"):
                contacts = contact.removal(solution["fits"], programs)
                if contacts:
                    entry["contacts"] = contacts
            masks.append(entry)
    return dict(masks=masks, mask_cost=LIMIT-max(left[0], 0), complete=left[0] >= 0)
