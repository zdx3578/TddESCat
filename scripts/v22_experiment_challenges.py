"""Independent comparison on a fixed query using the maximal supported projection."""
from scripts.v22_operational import require
from scripts.v22_experiment_definitions import fibre


def feasible(row, answers):
    if row["final"] is None:
        return False
    a = row["application"]
    peers = {row["prior"], row["reference"], row["latest"], answers[-1]}
    choices = [a["use"]["value"]] if a["use"] else a["values"]
    return any(v not in peers and set(row["final"]) != {v} for v in choices)


def images(fields, answers, exact, rows, hidden, witness):
    n = len(answers)
    live = [j for j in range(1, n+1) if j not in rows]
    allowed = {k: col for k, col in fields.items() if k not in hidden and
               (k >= 0 or all(i+k not in rows for i in live+[n+1]))}
    routes, rejected = [], []
    for j in exact:
        if j not in live or any(r["value"] == answers[j-1] for r in routes):
            continue
        other = [i for i in live if answers[i-1] != answers[j-1]]
        # A larger matching tuple can only shrink its fibre. Compare all
        # permissible components, before reconstructing the small proof.
        candidates = {k: {i for i in other if col[i-1] != col[-1]}
                      for k, col in allowed.items() if col[j-1] == col[-1]}
        collision = set(other).difference(*candidates.values())
        if collision:
            rejected.append([j, min(collision)])
            continue
        left, used = set(other), []
        for k, separated in candidates.items():
            if left & separated:
                left -= separated
                used.append(k)
        require(not left, "incomplete witness of a supported image")
        for k in reversed(used.copy()):
            if not set(other).difference(*(candidates[p] for p in used if p != k)):
                used.remove(k)
        drop = [min(set(other).difference(*(candidates[p] for p in used if p != k))) for k in used]
        routes.append(dict(row=j, value=answers[j-1], inputs=used, deletions=drop if witness else []))
    routes.sort(key=lambda r: r["value"])
    return dict(rows=rows, hidden=hidden, values=[r["value"] for r in routes], routes=routes, rejected=rejected)


def interventions(pool, ports, indices, row, roots):
    plans = [("current", 0, [], [])]
    revisit = row["application"]["revisit"]
    if revisit is None:
        return plans
    first = row["sources"].index(revisit)
    admitted = indices[first]
    outputs = list(range(first+1, len(indices)+1))
    old = {0}
    active = {k: set() for k in ports if k}
    for i, sample in enumerate(pool.samples, 1):
        for k in sample.edits.keys() & active.keys():
            active[k].add(roots[i-1])
            if i < admitted:
                old.add(k)
    require(all(active.values()), "unbound image projection")
    opened = sorted(set(ports)-old)
    plans += [("before", 0, outputs, opened), ("without_inputs", 0, [], opened),
              ("without_outputs", 0, outputs, [])]
    born = {roots[j-1] for j in indices[first:]}
    born.update(v for k in opened for v in active[k])
    for group in [0, *sorted(born)]:
        mask = {group} if group else born
        rows = [j for j, slot in enumerate(indices, 1) if roots[slot-1] in mask]
        hidden = sorted(k for k, values in active.items() if values <= mask)
        plans.append(("single" if group else "joint", group, rows, hidden))
    return plans


def solve(pool, ports, table, request, spec, row, left):
    answers, exact = request["answers"], spec["exact"]
    if not feasible(row, answers):
        return None
    incomplete = dict(status="incomplete", spent=0)
    n = len(answers)
    cost = (n+1)*(len(ports)+n)
    if cost > left:
        return incomplete
    origins = [pool.groups.get(s.event) for s in pool.samples]
    roots = [origins.index(v)+1 if v is not None else j for j, v in enumerate(origins, 1)]
    plans = interventions(pool, ports, request["indices"], row, roots)
    worlds = list(dict.fromkeys((tuple(x), tuple(y)) for _, _, x, y in plans))
    cost *= len(worlds)
    if cost > left:
        return incomplete
    fields = {k: col.tolist() for k, col in zip(ports, table.T, strict=True)}
    for k in range(1, n):
        fields[-k] = [-1]*k+answers[:n+1-k]
    cases = [images(fields, answers, exact, list(u), list(v), i == 0)
             for i, (u, v) in enumerate(worlds)]
    tests = [dict(kind=t, root=g, case=worlds.index((tuple(x), tuple(y)))+1) for t, g, x, y in plans]
    current = cases[0]
    app = row["application"]
    eligible = {app["use"]["value"]} if app["use"] else set(app["values"])
    require(eligible <= set(current["values"]), "lost a supported program")
    programs = programs_for(current, fields, answers, exact)
    addition = set(current["values"]) if app["revisit"] else set()
    for test in tests:
        if test["kind"] in ("before", "joint"):
            addition.difference_update(cases[test["case"]-1]["values"])
    m = len(current["values"])
    return dict(status="checked", spent=cost, origins=None not in origins, raw="incomparable",
                tests=tests, cases=cases, programs=programs, addition=sorted(addition), pairs=m*(m-1)//2,
                control=False)


def programs_for(current, fields, answers, exact):
    n = len(answers)
    programs = []
    for r in current["routes"]:
        keys = [tuple(fields[k][i] for k in r["inputs"]) for i in range(n+1)]
        target = keys.pop()
        proof = fibre(keys, answers, target, exact)
        require(r["row"] in proof["eligible"] and proof["local_value"] == r["value"],
                "unconfirmed local factor")
        body = dict(domain=[list(target)], values=[r["value"]], restricted=True)
        programs.append(dict(program=dict(kind="product", input=r["inputs"], body=body), support=proof["eligible"]))
    return programs


def measure(test, labels, separation, mode):
    if not test or test["status"] != "checked":
        return None
    errors = [sum(x != y for x in labels) for y in test["cases"][0]["values"]] if labels else []
    known = bool(labels and test["origins"] and separation == "separate" and mode != "shadow")
    survivor = errors.index(0)+1 if known and 0 in errors else None
    verdict = "unknown" if not known else "supported" if survivor else "neither" if len(set(labels)) == 1 else "mixed"
    return dict(errors=errors, verdict=verdict, survivor=survivor, broken=test["pairs"] if known else None,
                control=False)
