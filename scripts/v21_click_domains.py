"""Rebuild colour runs and enumerate the five-column projection lattice independently."""
from itertools import combinations

from scripts.v21_operator_monitor import contact_residual


def readings(screen, command):
    _, x, y = command
    pixels = screen.pixels
    if not (0 <= y < len(pixels) and 0 <= x < len(pixels[y])):
        return None
    colour = pixels[y][x]
    runs = [pixels[y][x+1:], reversed(pixels[y][:x]),
            (line[x] for line in pixels[y+1:]), (line[x] for line in reversed(pixels[:y]))]

    def count(run):
        n = 0
        for c in run:
            if c != colour:
                break
            n += 1
        return n
    return (colour, *map(count, runs))


def minimal_keys(rows, quiet):
    # Check projection sufficiency with a table, independently of Julia's
    # conflict-driven search. Enumerate columns only, never row subsets.
    result = []
    for width in range(1, 6):
        for key in combinations(range(5), width):
            if any(set(k).issubset(key) for k in result):
                continue
            answers = {}
            for r, target in zip(rows, quiet, strict=True):
                projection = tuple(r[k] for k in key)
                if answers.setdefault(projection, target) != target:
                    break
            else:
                result.append(key)
    return sorted(result)


def separation_proof(rows, flags, keys):
    """Independent opposite-pair witnesses in the original row order."""
    def clash(retained):
        blocks = {}
        for i, (row, target) in enumerate(zip(rows, flags, strict=True), 1):
            projection = tuple(row[k] for k in retained)
            blocks.setdefault(projection, {}).setdefault(int(target), i)
        a, b = min(sorted(hit.values()) for hit in blocks.values() if len(hit) == 2)
        return dict(core=[a, b], restored=[dict(row=a, answers=[int(flags[b-1])]),
                                           dict(row=b, answers=[int(flags[a-1])])])

    certificates = []
    for key in keys:
        remove = [dict(column=k+1, **clash([idx for idx in key if idx != k])) for k in key]
        certificates.append(dict(key=[k+1 for k in key], remove=remove))
    return dict(conflict=clash([] if keys else range(len(rows[0]))), deletions=certificates)


def click_domain(history, current, command, clocks, *, excluded=(), proofs=False):
    # The excluded receipt still advances time. Never compact before indexing.
    samples = [(len(history)-i, *row) for i, row in enumerate(history)
               if row[1][0] == 6 and row[0] not in excluded]
    if len(samples) < 2:
        return None
    flags = [contact_residual(a, b, clocks, offset) == (0, 0) for offset, _, _, a, b in samples]
    if len({r[2] for r, valid in zip(samples, flags, strict=True) if valid}) < 2:
        return None
    base = dict(events=[r[1] for r in samples], quiet=flags)
    if all(flags):
        last, prev, old, after = history[-1]
        if last not in excluded and prev[0] == 6 and old.pixels == after.pixels == current.pixels:
            a, b = readings(current, prev), readings(current, command)
            if (a and b and a[0] == b[0] and a != b
                    and all(readings(s, k) != b for _, _, k, s, _ in samples)):
                return dict(base, reason="new_form", minimal=[], matches=[])
        return dict(base, reason="uniform", minimal=[[]], matches=[list(range(1, len(samples)+1))])
    rows = [readings(a, k) for _, _, k, a, _ in samples]
    query = readings(current, command)
    if query is None or None in rows:
        return None
    keys = minimal_keys(rows, flags)
    matches = [[i for i, row in enumerate(rows, 1) if all(row[k] == query[k] for k in key)] for key in keys]
    reason = ("inseparable" if not keys else "unbound" if [] in matches else
              "consistent" if all(flags[i-1] for block in matches for i in block) else "contradicted")
    if proofs:
        base["separation"] = separation_proof(rows, flags, keys)
    return dict(base, reason=reason, minimal=[[k+1 for k in key] for key in keys], matches=matches)


def domain_sources(domain):
    if not domain or domain["reason"] not in ("uniform", "consistent"):
        return []
    indices = {i for block in domain["matches"] for i in block}
    return [e for i, e in enumerate(domain["events"], 1) if i in indices]
