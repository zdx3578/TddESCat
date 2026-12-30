"""Executable image restrictions reconstructed from the public input only."""
from scripts.v22_operational import digest, require


def collision(keys, answers):
    first = {}
    for j, (k, y) in enumerate(zip(keys, answers, strict=True)):
        i = first.setdefault(k, j)
        if answers[i] != y:
            return [i+1, j+1]
    return None


def fibre(keys, answers, query, exact):
    conflict = collision(keys, answers)
    deletions = [collision([k[:j]+k[j+1:] for k in keys], answers) for j in range(len(query))]
    image = list(dict.fromkeys(keys))
    support = [j+1 for j, x in enumerate(keys) if x == query]
    reduced = {answers[j-1] for j in support}
    value = next(iter(reduced)) if len(reduced) == 1 else None
    status = "conflict" if conflict else "defined" if support else "outside"
    body = None
    if not conflict or value is not None:
        table = {x: y for x, y in zip(keys, answers, strict=True) if not conflict or x == query}
        require(table.get(query) == value, "changed factor value")
        body = dict(domain=[list(k) for k in table], values=list(table.values()), restricted=bool(conflict))
    return dict(status=status, conflict=conflict, deletions=deletions, keys=len(image),
                index=image.index(query)+1 if support else 0, support=support,
                eligible=[i for i in support if i in exact], value=None if conflict else value,
                local_value=value, body=body)


def temporal(answers, exact):
    # Enumerate suffixes of the earlier observations independently. There is
    # no output for the unobserved last slot in the resulting time series.
    n = len(answers)
    history, trace = [], []
    first = 0
    for depth in range(1, n+1):
        keys = [tuple(answers[i-j] if i >= j else -1 for j in range(1, depth+1)) for i in range(n+1)]
        current = keys.pop()
        known = [answers[j] for j, k in enumerate(keys) if k == current]
        conflict = collision(keys, answers)
        history.append(dict(conflict=conflict, hits=len(known)))
        local = first == 0 and len(set(known)) == 1
        if local:
            first = depth
        if local or not known or not conflict:
            trace.append(dict(depth=depth, proof=fibre(keys, answers, current, exact)))
        if not known or not conflict:
            break
    return dict(steps=["order", "pullback", "image", "difference", "inverse"] if n >= 2 else ["order", "inverse"],
                history=history, first_local=first, trace=trace)


def rebuild(samples, command, ports, table, request):
    indices, answers = request["indices"], request["answers"]
    exact = [j+1 for j, i in enumerate(indices) if list(samples[i-1].command) == list(command)]
    first = collision([()] * len(indices), answers)
    require(first and list(indices) == sorted(set(indices)), "missing finite counterexample")
    columns = {}
    for site, values in zip(ports, table.T, strict=True):
        columns.setdefault(bytes(values), []).append(site)
    inputs, rejected = [], []
    for col, sites in columns.items():
        conflict = collision(col[:-1], answers)
        if conflict:
            rejected.extend([s, *conflict] for s in sites)
        else:
            keys = [(x,) for x in col[:-1]]
            inputs.append(dict(sites=sites, proof=fibre(keys, answers, (col[-1],), exact)))
    return dict(trigger=dict(reason="conflict", wake="distinguishing_input"), conflict=first, exact=exact,
                ordered=temporal(answers, exact), inputs=inputs,
                rejected=dict(count=len(rejected), witness=rejected[0] if rejected else None, seal=digest(rejected)))


def operand_image(ports, data, trial, exact, answers):
    if not trial:
        return None
    columns = [ports.index(s) for s in trial["program"]["sites"]]
    rows = data[:, columns]
    support = [i+1 for i, v in enumerate(rows[:-1]) if (v == rows[-1]).all()]
    require(all(answers[i-1] == trial["value"] for i in support), "outcome inconsistent on observed input")
    return dict(support=support, eligible=[i for i in support if i in exact])
