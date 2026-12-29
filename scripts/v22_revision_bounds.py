"""Independently derive pre-action count constraints and historical substitutes."""
from itertools import chain, combinations

from scripts.v22_operational import require


def replacement(item, query, lower, upper):
    from scripts.v22_generated_methods import table, project
    result = dict(kind="open", ports=[], inputs=[], expected=None, trials=0, candidates=[])
    if lower == upper:
        return dict(result, kind="forced", expected=lower)
    proposals = {}
    for j in range(len(item["ports"])):
        for p in range(1, len(query)):
            if p in item["ports"]:
                continue
            result["trials"] += 1
            cols = list(item["ports"])
            cols[j] = p
            mapping = table(item["rows"], item["target"], cols)
            guess = (mapping or {}).get(project(query, cols))
            if guess is not None and lower <= guess <= upper:
                proposals.setdefault(guess, cols)
    result["candidates"] = sorted(proposals)
    if len(proposals) == 1:
        value, cols = next(iter(proposals.items()))
        result.update(kind="projection", expected=value, ports=cols, inputs=list(project(query, cols)))
    return result


def intervals(capability):
    from tests.bench.v22_projection_limits import contribution, visible_shape
    program = capability["proof"]["program"]
    groups = {}
    for j, row in enumerate(program["domain"], 1):
        values = contribution(program, row) if j in program["observed"] else [0]*len(program["roots"])
        groups.setdefault(tuple(visible_shape(program, row)), []).append(values)
    weighted = [(p["weights"], groups[tuple(p["key"])]) for p in capability["plan"]["groups"]]

    def interval(subset):
        lo = hi = 0
        for weight, alternatives in weighted:
            vals = [sum(row[n-1] for n in subset) for row in alternatives]
            lo += weight*min(vals)
            hi += weight*max(vals)
        return lo, hi
    return interval


def joint(interval, admitted):
    ports = sorted(admitted)
    if len(ports) > 1:
        for requested in chain(combinations(ports, 2), (ports,) if len(ports) > 2 else ()):
            lo, hi = interval(requested)
            proposals = [admitted[n] for n in requested]
            if not lo <= sum(proposals) <= hi:
                return dict(reason="joint", subset=list(requested), proposals=proposals, lower=lo, upper=hi)
    return None


def screen(capability, calls, active, observe):
    raw = [(c, n) for c in calls if c["purpose"] == "aggregate" for n in c["members"]]
    if not raw:
        return calls, []
    interval = intervals(capability)
    blank = dict(kind="open", ports=[], inputs=[], expected=None, trials=0, candidates=[])
    rejected, admitted = {}, {}
    for c, n in raw:
        require(n not in rejected and n not in admitted, "duplicate count candidate")
        lo, hi = interval([n])
        if lo <= c["expected"] <= hi:
            admitted[n] = c["expected"]
            continue
        answer = (dict(blank, kind="forced", expected=lo) if lo == hi else
                  replacement(active[c["id"]], observe(c["id"], n), lo, hi))
        rejected[n] = dict(reason="single", subset=[n], proposals=[c["expected"]], lower=lo, upper=hi, answer=answer)
    while conflict := joint(interval, admitted):
        for n in conflict["subset"]:
            rejected[n] = dict(conflict, answer=blank)
            del admitted[n]
    for n, row in sorted(rejected.items()):
        answer = row["answer"]
        if answer["expected"] is not None:
            admitted[n] = answer["expected"]
            if joint(interval, admitted):
                del admitted[n]
                row["answer"] = dict(blank, trials=answer["trials"], candidates=answer["candidates"])
    keep = []
    for c in calls:
        if c["purpose"] != "aggregate":
            keep.append(c)
        else:
            sites = [n for n in c["members"] if n not in rejected]
            if sites:
                keep.append(dict(c, members=sites))
    return keep, [dict(c, members=[n], **rejected[n]) for c, n in raw if n in rejected]
