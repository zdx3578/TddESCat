"""Estimate an observation's influence while keeping all original input times.

This is an offline label-ablation test. It never revokes the physical event,
uses the same command from exactly the same frame, and changes no ballot.
"""

import numpy as np

from scripts.v22_generated_reads import Prefix, encoded
from scripts.v22_generated_routes import frozen_effects, render, use_key
from scripts.v22_operational import digest, require
from tests.bench.v22_handoff_arms import continuous
from tests.bench.v22_reversible_arms import learning


class Censored(Prefix):
    """Forget outcome labels for a subset of examples, not their elapsed time."""

    def __init__(self, samples, prior, command, retired):
        self.history = Prefix(samples, prior, command)
        ids = {s.event for s in samples}
        require(len(ids) == len(samples) and set(retired) <= ids, "unknown or duplicate training example")
        self.address = [i for i, s in enumerate(samples) if s.event not in retired] + [len(samples)]
        super().__init__([samples[i] for i in self.address[:-1]], prior, command)

    def value(self, i, port):
        if i == len(self.samples) and port == (0, 0):
            return encoded(self.command)
        return self.history.value(self.address[i], port)

    def ports(self, a, b):
        return self.history.ports(self.address[a], self.address[b])


def group_of(first, second):
    if not first or not second:
        return "unknown"
    return "shared" if first == second else "distinct"


def alignment(source, command, frame, table):
    """The original use key also binds the prior colour and all external guards."""
    if command != source["command"]:
        return "other_command"
    old = source["effect"]
    if any(frame[y, x] != old["prior"] for x, y in old["members"]):
        return "missing_input"
    if any(frame[y, x] != value for x, y, value in old["guards"]):
        return "missing_guard"
    active = [e for e in table.values() if e["phase"] == old["phase"]]
    if any(use_key(command, e) == source["key"] for e in active):
        return "same"
    if any(e["members"] == old["members"] for e in active):
        return "other_guard"
    sites = {tuple(point) for point in old["members"]}
    if any(not sites.isdisjoint(map(tuple, e["members"])) for e in active):
        return "regrouped"
    return "no_projection"


def same_members(source, command, table):
    """A diagnostic correspondence only. Different guards imply a different billed role."""
    if source["command"] != command:
        return None
    basis = source["effect"]
    same = [e for e in table.values() if all(e[k] == basis[k] for k in ("phase", "prior", "members"))]
    require(len(same) <= 1, "conflicting readers for the same members")
    return same[0] if same else None


def trace(source, command, table):
    found = same_members(source, command, table)
    if not found:
        return None
    support, = [row["sources"] for row in found["evidence"] if row["value"] == found["value"]]
    return dict(program=found["id"], key=use_key(command, found), guards=found["guards"],
                value=found["value"], proof=found["sources"], answer=support,
                cited=source["event"] in support, evidence=found["evidence"])


def scan(source, later, segment):
    """First paid event, first paid identical command and first paid matching use."""
    out = dict(first=None, same_command=None, same_members=None, same_role=None, status="pending")
    for row in later:
        if row["segment"] != segment or row["boundary"] != "continuous":
            out["status"] = "boundary"
            break
        if source.get("anchor") != row.get("anchor") or source["event"] not in row["reads"]:
            out["status"] = "withdrawn"
            break
        if not out["first"]:
            out["first"] = row["event"]
        if source["command"] == row["command"] and not out["same_command"]:
            out["same_command"] = row["event"]
        if out["same_members"] is None:
            bound = same_members(source, row["command"], row.get("expected", {}))
            if bound and use_key(row["command"], bound) in row["keys"]:
                out["same_members"] = row["event"]
        if source["key"] in row["keys"]:
            require(row["command"] == source["command"], "changed paid command")
            out.update(same_role=row["event"], status="reused")
            break
        if "available" in row and source["command"][0] not in row["available"]:
            out["status"] = "unavailable"
            break
    return out



def coverage(expected, trial, current, previous, updated, goal):
    """Report explicit endpoint answers separately from the render fallback."""
    actual = np.asarray(expected)

    def answered(effects):
        result = np.zeros_like(actual, dtype=bool)
        for e in effects:
            if e["phase"]:
                continue
            for x, y in e["members"]:
                require(not result[y, x], "ambiguous endpoint")
                result[y, x] = True
        return result

    members = np.zeros_like(actual, dtype=bool)
    for x, y, _ in goal:
        members[y, x] = True

    before, after = answered(previous), answered(updated)
    changed = trial != current
    old, new = actual != trial, actual != current

    def stats(mask):
        fixed = int((old & ~new & mask).sum())
        added = int((~old & new & mask).sum())
        return dict(sites=int(mask.sum()), changed=int((changed & mask).sum()),
                    previous=int((old & mask).sum()), updated=int((new & mask).sum()),
                    fixed=fixed, added=added, avoided=fixed-added)

    domains = dict(both=before & after, new_only=~before & after, lost=before & ~after, neither=~before & ~after)
    return {name: dict(all=stats(mask), goal=stats(mask & members)) for name, mask in domains.items()}


def reading(source, samples, prior, command, actual, groups, *, expected=None, together=None):
    """Remove only training labels. Uncovered output sites retain their input colour."""
    ids = {s.event for s in samples}
    event, effect = source["event"], source["effect"]
    require(event in ids and len(ids) == len(samples) and continuous(prior, actual)
            and use_key(source["command"], effect) == source["key"], "unavailable observation or role")
    frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
    table = frozen_effects(samples, frame, command)
    require(expected is None or expected == table, "different originally signed reader")
    image = render(frame, table.values())
    goal = [[x, y, effect["value"]] for x, y in effect["members"]]
    target = actual["frame"][-1]
    stamp = groups.get(event)
    memo = {}

    def ablate(retired):
        retired = frozenset(retired)
        if retired not in memo:
            view = Censored(samples, frame, command, retired)
            reduced = frozen_effects(view.samples, frame, command, prefix=view)
            trial = render(frame, reduced.values())
            memo[retired] = dict(status=alignment(source, command, frame, reduced), retired=sorted(retired),
                                 output=digest(trial.tolist()), table=digest(reduced),
                                 match=trace(source, command, reduced),
                                 loss=learning(trial, image, target, goal),
                                 coverage=coverage(target, trial, image, reduced.values(), table.values(), goal))
        return memo[retired]

    served = [e["id"] for e in table.values() if event in e["sources"]]
    current = trace(source, command, table)
    return dict(status=alignment(source, command, frame, table), command=command, group=stamp, match=current,
                equivalent=ablate(current["answer"]) if current else None,
                proof=ablate(current["proof"]) if current else None,
                sites=len(goal), issued=len(table), input=digest(frame.tolist()), output=digest(image.tolist()),
                actual=digest(target), table=digest(table), cited=sorted(served), single=ablate({event}),
                confirmation=ablate({e for e in ids if groups.get(e) == stamp}) if stamp else None,
                together=ablate(set(together) | {event}) if together is not None else None)
