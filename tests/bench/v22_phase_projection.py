"""Precommitted diagnostic projection of a signed phase onto its complete member tuple.

The request set is fixed by the preceding reader. Missing time is an explicit
symbol during training. Neither a missing forecast nor an absent frame is ever
a correct payment. This module does not own an action or a control vote.
"""
import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT/"python/src"), str(ROOT/"scripts")]
from scripts.v22_forks import file_digest  # noqa: E402
from scripts.v22_generated_reads import Prefix  # noqa: E402
from scripts.v22_generated_routes import frozen_effects  # noqa: E402
from scripts.v22_operational import digest, require  # noqa: E402
from tests.bench.v22_generated_prefix import raw_samples  # noqa: E402
from tests.bench.v22_reversible_opportunities import audit  # noqa: E402

METHODS = ("raw", "candidate", "joint", "reference", "hold", "recent")
RULE = "project_declared_full_members_at_announced_phase_else_original/v1"


def commitments(prefix):
    """Rebuild the old claims with their old identities, including missing-time risks."""
    frame = prefix.current.reshape(-1, prefix.width)
    effects = frozen_effects(prefix.samples, frame, prefix.command, prefix=prefix)
    keys = ("id", "members", "phase", "prior", "value", "sources")
    return [{key: e[key] for key in keys} for e in effects.values() if e["phase"]]


def decision(old, projected):
    raw = projected["value"]
    require(old and ((raw is not None) == (projected["status"] == "known"))
            and (raw is None or len(raw) == len(old)), "partial generated tuple")
    return dict(raw=raw, candidate=old if raw is None else raw)


def emit(prefix, values, reference=False):
    status, path, active, _, obstruction = prefix.query(values, control=reference)
    answer = None
    if status == "known":
        require(active and len({values[j] for j in active}) == 1, "incomplete projection")
        value = values[active[0]]
        if value is None:
            status = "no_frame"
        else:
            answer = list(value)
    return dict(status=status, path=path, value=answer, obstruction=obstruction,
                active=[prefix.samples[j].event for j in active])


def generate(prefix, old):
    phase, members = old["phase"], old["members"]
    sites = [y*prefix.width+x for x, y in members]
    values, recent = [], None
    for row in prefix.samples:
        values.append(tuple(int(row.windows[phase-1][k]) for k in sites) if phase <= len(row.windows) else None)
        if row.command == prefix.command and all(row.prior[k] == old["prior"] for k in sites):
            recent = values[-1]
    projection, reference = emit(prefix, values), emit(prefix, values, True)
    previous = [old["value"]]*len(sites)
    selected = decision(previous, projection)
    identity = digest([RULE, prefix.command, phase, members, old["prior"],
                       projection["path"], projection["status"], projection["value"]])
    return dict(id=old["id"], phase=phase, members=members, sources=old["sources"],
                program=identity, old=previous, hold=[old["prior"]]*len(sites),
                recent=list(recent) if recent is not None else None,
                reference=reference["value"], projection=projection, competitor=reference,
                status=projection["status"], withdrawn=False,
                support=projection["active"] if selected["raw"] is not None else old["sources"],
                **selected)


def reconcile(rows):
    """The same stage cannot be declared twice. Different stages need a joint witness."""
    groups = defaultdict(list)
    seen = set()
    for r in rows:
        members = tuple(map(tuple, r["members"]))
        for site in members:
            key = (site, r["phase"])
            require(key not in seen, "overlap in signed stage obligations")
            seen.add(key)
        groups[members].append(r)
    for series in groups.values():
        common = sorted(set.intersection(*(set(r["support"]) for r in series)))
        for r in series:
            r.update(coherent=bool(common), joint_sources=common,
                     joint=r["candidate"] if common or r.get("withdrawn") else r["old"])


def stamp(plan):
    return dict(plan, seal=digest(plan))


def verify(plan):
    require(plan["rule"] == RULE and plan["seal"] == digest({k: v for k, v in plan.items() if k != "seal"}),
            "different projection or seal")


def prepare(prefix, declared):
    """Only the paid prefix and old request identities are allowed before observation."""
    labels = list(prefix.samples)
    for i, row in enumerate(labels):
        following = labels[i+1] if i+1 < len(labels) else None
        target = prefix.current if following is None else following.prior
        require(row.windows and np.array_equal(row.windows[-1], target)
                and (following is None or following.before == row.event), "different public chronology")
    refs = ([labels[0].before] if labels else []) + [s.event for s in labels]
    require(len(refs) == len(set(refs)), "duplicate public chronology")
    require(sorted(commitments(prefix), key=lambda r: r["id"]) == sorted(declared, key=lambda r: r["id"]),
            "different or incomplete signed phases")
    rows = [generate(prefix, c) for c in declared]
    reconcile(rows)

    def fingerprint(v):
        return sha256(np.asarray(v, dtype=np.uint8).tobytes()).hexdigest()

    sources = [[r.before, r.event, r.command, fingerprint(r.prior), list(map(fingerprint, r.windows))]
               for r in labels]
    return stamp(dict(rule=RULE, authority="observer", command=prefix.command, reads=refs,
                      history=digest(sources), image=fingerprint(prefix.current),
                      extent=[len(prefix.current)//prefix.width, prefix.width], rows=rows))


def restrict(plan, *, events=(), programs=()):
    """Apply external withdrawals. A source loss requires a new, contiguous reissue."""
    verify(plan)
    ticket = deepcopy(plan)
    ticket.pop("seal")
    lost = sorted(set(events).intersection(ticket["reads"]))
    for row in ticket["rows"]:
        if lost or row["id"] in programs:
            row.update(withdrawn=True, status="withdrawn", support=[], raw=None, candidate=None)
        elif row["program"] in programs and not row["withdrawn"]:
            row.update(status="retired", raw=None, candidate=row["old"], support=row["sources"])
    reconcile(ticket["rows"])
    return stamp(dict(ticket, lost=lost, retired=sorted(set(programs))))


def statuses(old, proposal, observation):
    if observation is None:
        return "unknown"

    def paid(answer):
        return "missing" if answer is None else "right" if answer == observation else "wrong"

    return paid(old)+"_"+paid(proposal)


def settle(plan, frames, *, continuous=True):
    """Record every old and new miss, abstention, unobservable phase and withdrawal."""
    verify(plan)
    require(not continuous or (len(frames) and all(list(np.shape(f)) == plan["extent"] for f in frames)),
            "different observation extent")
    counts, reasons = Counter(), Counter()
    cells = {name: Counter() for name in METHODS}
    groups = {name: Counter() for name in METHODS}
    evidence = []
    for row in plan["rows"]:
        n, t = len(row["members"]), row["phase"]
        counts.update(announced=n, requests=1)
        reasons[row["status"]] += n
        if row["withdrawn"] or not continuous:
            status = "withdrawn" if row["withdrawn"] else "boundary"
            counts[status] += n
            for key in METHODS:
                cells[key][status] += n
                groups[key][status] += 1
            continue
        counts.update(fallback=n if row["raw"] is None else 0,
                      differs=n if row["old"] != row["candidate"] else 0,
                      unsupported=n if not row["coherent"] else 0)
        actual = [int(frames[t-1][y][x]) for x, y in row["members"]] if t <= len(frames) else None
        counts["comparable" if actual is not None else "unavailable"] += n
        for key in METHODS:
            result = row[key]
            groups[key][statuses(row["old"], result, actual)] += 1
            for j, old in enumerate(row["old"]):
                cells[key][statuses(old, None if result is None else result[j],
                                    None if actual is None else actual[j])] += 1
        if row["old"] != row["candidate"] or not row["coherent"]:
            evidence.append(dict(id=row["id"], program=row["program"], phase=t, observed=actual,
                                 before=row["old"], after=row["candidate"], coherent=row["coherent"]))
    for key in METHODS:
        require(sum(cells[key].values()) == counts["announced"] == sum(reasons.values())
                and sum(groups[key].values()) == counts["requests"], "unaccounted stage")
    return dict(seal=plan["seal"], counts=counts, reasons=reasons, cells=cells, groups=groups, evidence=evidence)

def summarize(steps):
    summary = dict(steps=len(steps), with_phase=sum(bool(r["counts"]["announced"]) for r in steps),
                   counts=Counter(), reasons=Counter())
    for name in ("cells", "groups"):
        summary[name] = {k: Counter() for k in METHODS}
    for event in steps:
        for name in ("counts", "reasons"):
            summary[name].update(event[name])
        for key in METHODS:
            for name in ("groups", "cells"):
                summary[name][key].update(event[name][key])
    return summary


def replay(source):
    """Replay one sealed event archive without a vote, including all non-reset decisions."""
    summary, histories = audit(source)
    records = defaultdict(list)
    with gzip.open(source) as sequence:
        for raw in sequence:
            body = json.loads(raw)
            game, n = body["game"], body["step"]
            if not n:
                continue
            history = histories[game]
            contract = json.loads(body["decision"]).get("generated_reads")
            if not contract:
                records[game].append(dict(step=n, omitted="no_old_request", counts=Counter(), reasons={},
                                     cells={k: {} for k in METHODS}, groups={k: {} for k in METHODS}))
                continue
            prefix = history[n-len(contract["reads"]):n]
            require([h["event"] for h in prefix] == contract["reads"], "different training prefix")
            current = np.asarray(prefix[-1]["response"]["frame"][-1], dtype=np.uint8)
            request = Prefix(raw_samples(prefix), current, contract["command"])
            plan = prepare(request, contract["phases"])
            frames = history[n]["response"]["frame"]
            active = body["check"]["generated_reads"]["status"] == "settled"
            report = settle(plan, frames, continuous=active)
            records[game].append(dict(step=n, prefix=history[n]["prefix"], command=contract["command"],
                                      event=history[n]["event"], plan=plan, **report))
    require(file_digest(source) == summary["source"], "changed source archive")
    return dict(source=summary["source"], rule=RULE, observer=True,
                games={g: dict(summary=summarize(rows), rows=rows) for g, rows in records.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    print(json.dumps(replay(args.archive), sort_keys=True))
