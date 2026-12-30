"""Independently derive experiments from the observed loss of an intermediate state."""
from collections import Counter, defaultdict
from dataclasses import replace
from itertools import pairwise

import numpy as np

from scripts.v22_generated_reads import Prefix
from scripts.v22_operational import digest, require
from scripts.v22_phase_availability import audit_availability
from scripts.v22_phase_projection import audit_projection
from scripts.v22_phase_regions import audit_region, projection


def hidden(witness):
    start, end = witness.prior, witness.windows[-1]
    return next((dict(event=witness.event, site=p, phase=k, observed=value, prior=int(start[p-1]),
                      endpoint=int(end[p-1])) for p, w in sorted(witness.words.items())
                 for k, _, value in w if value not in (start[p-1], end[p-1])), None)


def unpaired(samples, image):
    classes = defaultdict(list)
    for row in samples:
        if row.command[0] == 6 and np.array_equal(row.prior, image.ravel()):
            classes[tuple(f.tobytes() for f in row.windows)].append(row)
    for rows in classes.values():
        first = rows[0]
        loss = hidden(first)
        if loss and all(row.command == first.command for row in rows):
            return dict(event=first.event, command=first.command, loss=loss)
    return None


def discover(samples, image, paid, seeds, *, balanced=False):
    """Use raw ordered screens as equivalence keys, never the proposed program."""
    here = image.ravel()
    rows = [s for s in samples if s.command[0] == 6 and np.array_equal(s.prior, here)]
    groups = defaultdict(list)
    for i, sample in enumerate(rows):
        groups[tuple(f.tobytes() for f in sample.windows)].append(i)
    choices, joins = {}, set()
    if balanced:
        ports = {tuple(r.command) for r in rows}
        axes = [Counter(c[i] for c in ports) for i in (1, 2)]
    for frames, indices in groups.items():
        if len(indices) < 2 or len(frames) < 2:
            continue
        witness = rows[indices[0]]
        loss = hidden(witness)
        if not loss:
            continue
        first = {tuple(rows[i].command[1:]): i for i in reversed(indices)}
        xs, ys = map(set, zip(*first, strict=True))
        members = set(indices)
        x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)
        if any(i not in members and x1 <= s.command[1] <= x2 and y1 <= s.command[2] <= y2
               for i, s in enumerate(rows)):
            continue
        orders = [sorted(first), sorted(first, key=lambda p: p[::-1])]
        for order in orders:
            for p, q in pairwise(order):
                i, j = sorted((first[p], first[q]))
                if (i, j) in joins:
                    continue
                joins.add((i, j))
                parents = [rows[i].event, rows[j].event]
                fresh = sum(e not in seeds for e in parents)
                span = abs(p[0]-q[0])+abs(p[1]-q[1])
                x, y = (sum(axis)//2 for axis in zip(p, q, strict=True))
                trials = {(p[0], q[1]), (q[0], p[1]), (p[0], y), (q[0], y), (x, p[1]), (x, q[1]), (x, y)}
                for a, b in trials:
                    cmd = 6, a, b
                    if cmd in paid:
                        continue
                    gap = a not in xs or b not in ys
                    rank = -fresh, int(gap), span, cmd, i, j
                    extra = {}
                    if balanced:
                        counts = [axes[0][a], axes[1][b]]
                        rank = len(first), max(counts), sum(counts), *rank
                        extra["demand"] = dict(classes=len(groups), addresses=len(first), axes=counts)
                    if cmd not in choices or choices[cmd][0] > rank:
                        choices[cmd] = rank, dict(command=list(cmd), kind="interval" if gap else "product",
                                                  parents=parents, loss=loss, **extra)
    if not choices:
        return None
    _, item = min(choices.values(), key=lambda q: q[0])
    proposal = dict(version=2 if balanced else 1, before=samples[-1].event, **item, pool=len(choices),
                    pairs=len(joins), control=False)
    return dict(**proposal, id=digest(proposal))


def verify_cut(prefix, plan, root, next_plan, *, strict_projection=True, strict_availability=True):
    """The immediate follower refers to the withdrawn predecessor too."""
    index = next(i for i, r in enumerate(prefix.samples) if r.event == root)
    if index == len(prefix.samples)-1:
        require(next_plan is None, "issued against a removed current frame")
        return "closed"
    suffix = prefix.samples[index+2:]
    ids = [s.before for s in suffix]+[plan["before"]]
    require(next_plan and next_plan["reads"] == ids and next_plan["anchor"] == ids[0] and root not in ids and
            all(plan[k] == next_plan[k] for k in ("image", "extent", "before", "command", "version")) and
            next_plan["seal"] == digest({k: v for k, v in next_plan.items() if k != "seal"}),
            "rebound an earlier or unauthorized phase source")
    remaining = Prefix(suffix, prefix.current.reshape(plan["extent"]), plan["command"])
    remaining.verify_rows(next_plan, Counter())
    claim = plan["region"]
    other = audit_region(remaining, next_plan, [claim["id"]], strict=True)
    audit_projection(remaining, next_plan, [claim["id"]], strict=strict_projection)
    audit_availability(remaining, next_plan, [], [claim["id"]], strict=strict_availability)
    if not other:
        return "closed"
    if other["status"] == "disputed":
        return "disputed"
    same = any(o["phases"] == q["phases"] and o["words"] == q["words"] and o["kind"] == q["kind"]
               for o in claim["options"] for q in other["options"])
    return "rebound" if same else "different"


def challenge_group(prefix, plan, seeds, proof, totals, *, strict_projection=True, strict_availability=True):
    claim = plan["region"]
    classes = set()
    rows = {s.event: s for s in prefix.samples}

    def path(s):
        return tuple(f.tobytes() for f in s.windows)

    for option in claim["options"]:
        classes.add(path(rows[option["proof"][0]]))
    refs = [s.event for s in rows.values() if s.command[0] == prefix.command[0] and
            np.array_equal(s.prior, prefix.current) and path(s) in classes]
    deleted = set(refs)
    masked = [replace(s, windows=[], words={}) if s.event in deleted else s for s in rows.values()]
    masked = Prefix(masked, prefix.current.reshape(plan["extent"]), plan["command"])
    require(proof["masked"] == projection(masked, plan), "unauthorized answer after class masking")
    totals["masked_closed" if not proof["masked"] else "masked_alternative"] += 1
    outcomes = {}
    for name, removed in (("all", refs), ("initial", [r for r in refs if r in seeds])):
        cut = proof[name]
        if not removed:
            require(cut is None, "fabricated initial removal")
            outcomes[name] = "no_opportunity"
        else:
            require(cut and cut["refs"] == removed and cut["retired"] == claim["id"], "incomplete class removal")
            outcomes[name] = verify_cut(prefix, plan, removed[-1], cut["restored"],
                                        strict_projection=strict_projection, strict_availability=strict_availability)
            totals[name+"_withdrawn"] += len(removed)
        totals[name+"_"+outcomes[name]] += 1
    return outcomes
