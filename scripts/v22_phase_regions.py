"""Rebuild ordered regional predictions from the original public frame prefix."""
from collections import defaultdict

import numpy as np

from scripts.v22_operational import digest, require


def comparison(sample, width, issue):
    """Find legacy contradictions on every port, including implicit identity."""
    paths = sample.windows
    declared = set()
    incompatible = []

    def check(row, phase, sites):
        reported = False
        for pos in sites:
            declared.add((pos, phase))
            expected = int(paths[phase-1][pos-1]) if phase <= len(paths) else None
            if row["value"] != expected and not reported:
                incompatible.append(dict(id=row["id"], phase=phase, site=pos, legacy=row["value"], expected=expected))
                reported = True

    for row in issue["rows"]:
        if row["status"] == "known":
            check(row, len(paths), row["sites"])
    for row in issue["phases"]:
        check(row, row["phase"], (y*width+x+1 for x, y in row["members"]))
    added = sum((p, k) not in declared for p, word in sample.words.items() for k, _, _ in word)
    return dict(added=added, conflicts=incompatible)


def projection(prefix, issue):
    """Only previously unknown coordinates on the same complete input qualify."""
    c = prefix.command
    if c[0] != 6 or c[1] >= prefix.width or c[2]*prefix.width >= prefix.current.size:
        return None
    scope = [s for s in prefix.samples if s.command[0] == c[0] and np.array_equal(s.prior, prefix.current)]
    if len(scope) < 2 or any(s.command == c for s in scope):
        return None
    groups = defaultdict(list)
    for j, sample in enumerate(scope):
        groups[tuple(f.tobytes() for f in sample.windows)].append(j)
    options = []
    for block, members in groups.items():
        exemplar = scope[members[0]]
        if len(block) < 2 or len(members) < 2 or not exemplar.words:
            continue
        xs, ys = zip(*(scope[j].command[1:] for j in members), strict=True)
        bounds = left, top, right, bottom = [min(xs), min(ys), max(xs), max(ys)]
        if not (left <= c[1] <= right and top <= c[2] <= bottom):
            continue
        active = set(members)
        if any(i not in active and left <= s.command[1] <= right and top <= s.command[2] <= bottom
               for i, s in enumerate(scope)):
            continue
        proof = set()
        kind = "product"
        for axis, value in enumerate(c[1:], 1):
            witnesses = {scope[i].command[axis]: i for i in reversed(members)}
            if value in witnesses:
                proof.add(witnesses[value])
            else:
                kind = "interval"
                proof.add(min(i for v, i in witnesses.items() if v < value))
                proof.add(min(i for v, i in witnesses.items() if v > value))
        options.append(dict(kind=kind, proof=[scope[i].event for i in sorted(proof)], bounds=bounds,
                            phases=len(block), words=[[p, list(map(list, w))] for p, w in sorted(exemplar.words.items())],
                            **comparison(exemplar, prefix.width, issue)))
    if not options:
        return None
    status = "issued" if len(options) == 1 and not options[0]["conflicts"] else "disputed"
    obj = dict(version=1, options=options, status=status, control=False)
    obj["id"] = "generated-read/phase/" + digest([issue["before"], c, issue["extent"], issue["image"], obj])
    return obj


def audit_region(prefix, issue, retired, *, strict):
    # The caller selects the historical contract before opening an issue.
    # Never derive the contract from the potentially missing field.
    require(type(strict) is bool, "unsigned ordered reading contract")
    if not strict:
        require("region" not in issue, "ordered response on an earlier build")
        return None
    expected = projection(prefix, issue)
    if expected and expected["id"] in retired:
        expected = None
    require(("region" in issue) == bool(expected) and (not expected or digest(issue["region"]) == digest(expected)),
            "foreign, changed or missing ordered response")
    return expected


def difference(option, sample):
    """Expand a compact word against the actual input, compare every phase."""
    length = len(sample.windows)
    prior = sample.prior.copy()
    updates = defaultdict(list)
    for position, word in option["words"]:
        for phase, old, new in word:
            updates[phase].append((position-1, old, new))
    for k in range(1, min(length, option["phases"])+1):
        for i, old, new in updates[k]:
            require(prior[i] == old, "ordered read changed its input")
            prior[i] = new
        actual = sample.windows[k-1]
        unequal = np.flatnonzero(prior != actual)
        if unequal.size:
            i = int(unequal[0])
            return dict(phase=k, site=i+1, expected=int(prior[i]), actual=int(actual[i]))
    if length != option["phases"]:
        return dict(phase=1+min(length, option["phases"]), site=0, expected=option["phases"], actual=length)
    return None


def settle_region(claim, sample):
    if sample is None:
        return dict(id=claim["id"], status="unknown", outcomes=[])
    outcomes = []
    for option in claim["options"]:
        mismatch = difference(option, sample)
        outcomes.append(dict(complete=mismatch is None, mismatch=mismatch))
    status = "disputed" if claim["status"] == "disputed" else "supported" if outcomes[0]["complete"] else "refuted"
    return dict(id=claim["id"], status=status, outcomes=outcomes)
