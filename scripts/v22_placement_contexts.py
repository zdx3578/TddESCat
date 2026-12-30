"""Reconstruct simultaneous input conditions from raw before/after images."""
from collections import defaultdict
from scripts.v22_operational import digest, require
from scripts.v22_trial_domains import minimal_union
from scripts.v22_experiment_definitions import fibre


def context(prefix, selected, index, changed, a, b, delta, shift, left):
    expected = defaultdict(set)
    for i, k in changed:
        expected[i].add(k)
    rows, false_positives = {}, {}
    visible = set()
    for i in [*selected, None]:
        before = prefix.samples[i].prior if i is not None else prefix.current
        donors = index[i, b]
        left[0] -= len(donors)+1
        if left[0] < 0:
            return None
        projected = {k for j in donors if (k := shift(j, *delta, prefix.width, len(before)))}
        inputs = {int(before[t-1]) for t in projected} - {a, b}
        if i is None:
            visible = inputs
            continue
        active = {t for t in projected if int(before[t-1]) == a}
        if not active:
            require(i not in expected, "missing positive witness")
        elif not expected[i]:
            false_positives[i+1] = inputs
        elif active != expected[i]:
            return False
        else:
            after = prefix.samples[i].windows[-1]
            rows[i+1] = {int(before[t-1]) for t in projected if after[t-1] == b} - {a, b}
    require(rows, "empty relative condition")
    common = set.intersection(*rows.values())
    left[0] -= len(false_positives)**2*(len(common)+1)
    if left[0] < 0:
        return None
    edges = [common-v for v in false_positives.values()]
    if any(not e for e in edges):
        return False
    needed = minimal_union(edges) if edges else common
    absent = needed-visible
    if not edges:
        state = "distinguish" if absent else "consistent"
    elif not absent:
        state = "repaired"
    else:
        state = "excluded" if any(not e & visible for e in edges) else "undecided"
    return dict(state=state, hits=list(rows), misses=list(false_positives), common=sorted(common),
                required=sorted(needed), available=sorted(visible), missing=sorted(absent),
                exclusions=list(map(sorted, edges)))


def forecast_edits(before, command, signed, rows):
    refs, edits = [], {}
    for p in rows:
        if not p["use"]:
            continue
        result = p["execution"]
        require(p["path"] == "reuse" and result and result["value"] == p["value"]
                and signed == (p["final"] is not None), "unqualified placement forecast")
        refs.append(p["binding"])
        if signed:
            for k, v in zip(p["sites"], p["final"], strict=True):
                require(k not in edits, "duplicate forecast position")
                edits[k] = [k, v, result["value"]]
    if refs:
        changes = [edits[k] for k in sorted(edits) if edits[k][1] != edits[k][2]]
        state = "unsigned" if not signed else "changed" if changes else "same"
        return dict(state=state, refs=refs, edits=changes, seal=digest([before, command, state, refs, changes]))


def proof(record):
    if not record["misses"]:
        return None
    required = record["required"]
    query = tuple(int(j in record["available"]) for j in required)
    n = len(record["hits"])
    rows = [(1,)*len(required)]*n
    rows.extend(tuple(int(j not in negative) for j in required) for negative in record["exclusions"])
    labels = [1]*n + [0]*len(record["misses"])
    require(record["state"] == "repaired" and all(query) and list(map(all, rows)) == labels,
            "unfounded simultaneous condition")
    return fibre(rows, labels, query, list(range(1, len(rows)+1)))
