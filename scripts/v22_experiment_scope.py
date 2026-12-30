"""Rebuild terminal roles from the confirmed history without compressing time."""
import numpy as np

from scripts import v22_experiment_challenges as challenge
from scripts.v22_generated_reads import Prefix
from scripts.v22_operational import require


def basis(pool):
    samples = pool.samples
    origins = [pool.groups.get(s.event) for s in samples]
    dropped = [j for j, v in enumerate(origins, 1) if v is None]
    if not dropped:
        return None
    result = dict(origins=origins, dropped=dropped)
    prefix, _ = pool.domain
    kept = [s for s, group in zip(samples, origins, strict=True) if group is not None]
    if not kept:
        return dict(status="absent", **result)
    for j in dropped:
        s = samples[j-1]
        after = samples[j].prior if j < len(samples) else prefix.current
        if s.edits or not np.array_equal(s.prior, after):
            return dict(status="unverified", **result)
    # Recover the entire quotient from the public transitions. Its
    # chronological indices are not used for earlier-occurrence terms.
    projection = Prefix(kept, prefix.current.reshape(-1, prefix.width), None)
    valid = [m for m, _ in prefix.groups()] == [m for m, _ in projection.groups()]
    return dict(status="reconstructed" if valid else "unverified", **result)


def restrict(diagram, pool, ports, table, request, spec, row, remaining):
    if not diagram or diagram["status"] != "reconstructed":
        return None
    exact = spec["exact"]
    if not exact:
        return dict(status="no_command", spent=0)
    if any(row["origins"][i-1] is None for i in exact):
        return dict(status="missing", spent=0)
    n = len(request["answers"])
    cost = (n+1)*(len(ports)+n)
    if cost > remaining:
        return dict(status="incomplete", spent=0)
    k = row["sites"][0]-1
    keep = [(i, s) for i, s in enumerate(pool.samples, 1) if pool.groups.get(s.event) is not None
            and s.command[0] == pool.command[0] and s.prior[k] == row["prior"]]
    answers = [int(s.windows[-1][k]) for _, s in keep]
    same = [(i, int(s.windows[-1][k])) for i, s in keep if list(s.command) == pool.command]
    require(same == [(request["indices"][i-1], request["answers"][i-1]) for i in exact],
            "missing exact-command history")
    if [i for i, _ in keep] != request["indices"] or answers != request["answers"]:
        changed = dict(status="changed", spent=cost)
        if pool.mode == "no_opportunity" or len({v for _, v in same}) != 1:
            return changed
        constant = same[0][1]
        copies = [[k, int(col[-1])] for k, col in zip(ports, table.T, strict=True)
                  if all(col[i-1] == constant for i in exact)]
        values = sorted({constant, *(v for _, v in copies)})
        if len(values) == 1:
            return changed
        return dict(status="outside", spent=cost, exact=exact, constant=constant, copies=copies,
                    values=values, control=False)
    fields = {site: column.tolist() for site, column in zip(ports, table.T, strict=True)}
    for lag in range(1, n):
        fields[-lag] = [-1]*lag + answers[:n+1-lag]
    current = challenge.images(fields, answers, exact, [], [], True)
    programs = challenge.programs_for(current, fields, answers, exact)
    if not programs:
        return dict(status="unsupported", spent=cost)
    return dict(status="tested", spent=cost, exact=exact, values=current["values"], routes=current["routes"],
                programs=programs, control=False)


def separation(diagram, reads, event, boundary, groups):
    if not diagram or diagram["status"] != "reconstructed":
        return None
    origins = [groups.get(e) for e in reads[1:]]
    require(origins == diagram["origins"] and diagram["dropped"] == [i for i, r in enumerate(origins, 1) if r is None],
            "changed projected origins")
    if boundary != "continuous":
        return None
    group = groups.get(event)
    if group is None or not set(origins)-{None}:
        return "unknown"
    return "overlap" if any(groups.get(e) == group for e in reads) else "separate"


def measure(scope, labels, status, mode):
    if not scope or scope["status"] not in ("tested", "outside"):
        return None
    errors = [sum(y != v for y in labels) for v in scope["values"]] if labels else []
    survivor = None
    verdict = "unknown"
    if labels and status == "separate" and mode != "shadow":
        if 0 in errors:
            survivor = errors.index(0)+1
            verdict = "distinguished" if scope["status"] == "outside" else "supported"
        else:
            verdict = "mixed" if len(set(labels)) != 1 else "neither"
    return dict(separation=status, errors=errors, verdict=verdict, survivor=survivor, credit=False)
