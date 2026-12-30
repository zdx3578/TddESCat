"""Reconstruct translations of successive arrival sets from public endpoints."""
from scripts.v22_experiment_definitions import fibre
from scripts.v22_operational import digest, require


def shape(points, width):
    x0, y0 = (points[0]-1) % width, (points[0]-1)//width
    return [[(k-1) % width - x0, (k-1)//width - y0] for k in points]


def extend(prefix, fits, exact, retained, groups, left, shift, *, history=None, repair=True, timing=False,
           projected=False):
    # Independently compare every occurrence to the first translated image.
    needed = {(r["prior"], r["value"]): {} for r in fits
              if repair and r["status"] in ("missing", "ambiguous", "conflict", "conditional_ambiguity")
              or timing and r["targets"] and r["context"]["state"] == "consistent"}
    if not needed:
        return True
    width, n = prefix.width, len(prefix.samples)
    kept = set(retained)
    if history is not None:
        for pair in needed:
            needed[pair] = history[pair]
    else:
        for i in sorted(kept):
            s = prefix.samples[i]
            left[0] -= 1 + len(s.edits)
            if left[0] < 0:
                return False
            for k in sorted(s.edits):
                pair = (int(s.prior[k-1]), int(s.windows[-1][k-1]))
                if pair in needed:
                    needed[pair].setdefault(i+1, []).append(k)
    for fit in fits:
        rows = needed.get((fit["prior"], fit["value"]))
        if rows is None:
            continue
        hits = sorted(rows)
        gap = hits[1]-hits[0] if len(hits) > 1 else None
        trace = dict(parent=fit["status"], state="need_successor", hits=hits, period=gap)
        competing = bool(fit["targets"])
        if not competing:
            fit["continuation"] = trace
        if gap is None:
            continue
        seed = hits[0]
        # Rejection needs only the row numbers. Do not read any
        # shapes when the deletion has already broken the chronology.
        if projected and not kept.issuperset(range(seed-1, n)):
            left[0] -= n-seed+1
            if left[0] < 0:
                return False
            trace["state"] = "broken_chain"
            continue
        left[0] -= n-seed+1+sum(map(len, rows.values()))
        if left[0] < 0:
            return False
        start, nxt = rows[seed], rows[hits[1]]
        dx = (nxt[0]-1) % width - (start[0]-1) % width
        dy = (nxt[0]-1)//width - (start[0]-1)//width
        if not kept.issuperset(range(seed-1, n)):
            trace["state"] = "broken_chain"
        elif groups is not None and any(g is None for g in groups[seed-1:]):
            trace["state"] = "unassigned"
        elif not dx and not dy:
            trace["state"] = "same_sites"
        else:
            for number, i in enumerate(hits[1:], 1):
                if seed+number*gap != i:
                    trace["state"] = "different_spacing"
                    break
                if len(start) != len(rows[i]):
                    trace["state"] = "different_extent"
                    break
                translated = [shift(k, number*dx, number*dy, width, len(prefix.current)) for k in start]
                if translated != rows[i]:
                    trace["state"] = "different_motion"
                    break
            else:
                commands = {j+1 for j in exact if j+1 > seed}
                predicted = [shift(k, len(hits)*dx, len(hits)*dy, width, len(prefix.current)) for k in start]
                if n+1 > hits[-1]+gap:
                    trace["state"] = "missed"
                elif commands.isdisjoint(rows):
                    trace["state"] = "no_command_hit"
                elif competing:
                    age = n+1-hits[-1]
                    if age < gap and [dx, dy] == fit["offset"] and predicted == fit["targets"]:
                        fit["context"]["timing"] = dict(hits=hits, period=gap, age=age, shape=shape(start, width))
                elif not commands.difference(rows):
                    trace["state"] = "no_command_contrast"
                elif n+1 < hits[-1]+gap:
                    trace["state"] = "waiting"
                elif any(not j or prefix.current[j-1] != fit["prior"] for j in predicted):
                    trace["state"] = "outside"
                else:
                    trace["state"] = "defined"
                    ctx = dict(state="successor", parent=fit["status"], hits=hits, period=gap,
                               shape=shape(start, width), misses=[], missing=[])
                    fit.update(context=ctx, status="defined", targets=predicted, offset=[dx, dy])
    return True


def timing_test(prefix, exact, ctx):
    hits, period, age = ctx["hits"], ctx["period"], ctx["age"]
    domain = range(hits[0]+1, len(prefix.samples)+1)
    intervals = [((i-hits[0]-1) % period+1,) for i in domain]
    labels = [int(i in hits) for i in domain]
    command = [j+1-hits[0] for j in exact if j+1 > hits[0]]
    gate = fibre(intervals, labels, (age,), command)
    require(age == len(prefix.samples)+1-hits[-1] < period and gate["support"]
            and gate["value"] == 0 and gate["deletions"][0], "missing disagreement support")
    return gate


def compile_program(prefix, solution, fit):
    ctx = fit["context"]
    hits, period = ctx["hits"], ctx["period"]
    steps = range(hits[0]+1, len(prefix.samples)+1)
    exact = [i+1-hits[0] for i in solution["exact"] if i+1 > hits[0]]
    ages = [((i-hits[0]-1) % period+1,) for i in steps]
    marks = set(hits)
    bits = [int(i in marks) for i in steps]
    gate = fibre(ages, bits, (period,), exact)
    labels = [bit*(fit["value"]+1) for bit in bits]
    action = fibre([(bit,) for bit in bits], labels, (1,), exact)
    require(gate["value"] == 1 and gate["eligible"] and gate["deletions"][0] and
            action["value"] == fit["value"]+1, "invalid successor projection")
    row = prefix.samples[hits[-1]-1]
    src = [k for k in sorted(row.edits) if row.prior[k-1] == fit["prior"]
           and row.windows[-1][k-1] == fit["value"]]
    return dict(sources=src, condition=gate, proof=action)


def identity(base, ctx):
    return digest([base, "successor", ctx["period"], ctx["shape"]])


def invoke(prefix, fit, old, program, shift):
    test = old["test"]
    ctx = fit["context"]
    i = ctx["hits"][-1]
    age = len(prefix.samples)+1-i
    row = prefix.samples[i-1]
    sites = [k for k in sorted(row.edits)
             if row.prior[k-1] == fit["prior"] and row.windows[-1][k-1] == old["value"]]
    guard = test["body"]
    require(age == test["period"] == ctx["period"] and
            guard["values"][guard["domain"].index([age])] == program["condition"]["value"] == 1 and
            shape(sites, prefix.width) == test["shape"] == ctx["shape"] and
            [shift(k, *old["offset"], prefix.width, len(prefix.current)) for k in sites] == fit["targets"],
            "old successor does not apply")
    return sites
