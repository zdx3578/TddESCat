"""Frozen, outcome-free selection and pricing of whole-object SDK diagnostics.

The restricted native ballot remains separate. No physical observation made on
a branch is used to generate a demand, select a producer or define the target.
"""
from collections import Counter
from math import isqrt

import numpy as np

from scripts.v22_generated_outcomes import _demands, preparations
from scripts.v22_generated_reads import Prefix
from scripts.v22_generated_routes import rebuild_guards, RouteReview
from scripts.v22_operational import digest, require
from scripts.v22_phase_trials import opening
from tests.bench.v22_conditional_proof import completion
from tests.bench.v22_purpose_audit import cuts, joint_inputs, support
from tests.bench.v22_purpose_review import protected


def basis(frame, menu, budget):
    """Complete non-click menu plus a finite sample of distinct visible clicks."""
    require(type(budget) is int and budget >= 2, "a live two-action comparison requires two slots")
    commands = [[a, -1, -1] for a in sorted(set(menu).intersection(range(1, 6)))]
    if 6 in menu:
        commands += opening(frame, menu, isqrt(budget//2))["commands"]
    return sorted(commands)


def cycle(commands):
    """Ordered Euler tour through all pairs of complete commands, including loops."""
    nodes = sorted(map(tuple, commands))
    require(nodes and len(set(nodes)) == len(nodes), "repeated complete command")
    edges = {u: nodes.copy() for u in nodes}
    pending, done = [nodes[-1]], []
    while pending:
        if edges[pending[-1]]:
            pending.append(edges[pending[-1]].pop())
        else:
            done.append(pending.pop())
    return list(map(list, reversed(done[1:])))


def next_menu(previous, frame, menu, budget):
    active = sorted(set(menu).intersection(range(1, 7)))
    if not active:
        return None
    same = previous is not None and previous["active"] == active
    commands = previous["basis"] if same else basis(frame, active, budget)
    i = previous["index"]+1 if same else 0
    ring = cycle(commands)
    first = ring[i % len(ring)]
    return dict(active=active, basis=commands, index=i,
                commands=[first]+[c for c in commands if c != first])


def proposal(frame, caller, effect, wanted, held, existing):
    """A precondition can itself be the intended write. Only explicit holds are protected."""
    require(effect["phase"] == 0 and effect["prior"] != effect["value"], "not a terminal change")
    end = [[x, y, effect["value"]] for x, y in effect["members"]]
    holds = list(map(list, sorted(set(map(tuple, [*held, *existing])))))
    if (not wanted or all(frame[y, x] == v for x, y, v in end)
            or any(frame[y, x] != v for x, y, v in holds)
            or any(frame[y, x] == v for x, y, v in wanted)
            or len({(x, y) for x, y, _ in wanted+holds}) != len(wanted)+len(holds)):
        return None
    final = {(x, y): v for x, y, v in end}
    if any((x, y) in final and final[x, y] != v for x, y, v in existing):
        return None
    return dict(kind="prepare", program=effect["id"], goals=wanted, holds=holds, consumer=caller, output=end)


def gate(use, claim, paid, direct):
    require(use["consumer"] == claim["caller"], "substituted caller")
    return bool(not direct and paid and paid["goal"] and not paid["throughout"] and not paid["endpoint"]
                and claim["reason"] == "eligible" and claim["applicability"]["new"]["status"] == "natural")


def payments(ready, caller, fallback):
    require(not ready or caller is not None, "admitted an illegal continuation")
    return dict(control=fallback, rebind=caller if ready else fallback, physical=caller)


def qualification(samples, roles):
    """Each neutral command has a separate card and GUID, checked at the transport layer.

    These labels establish distinct controlled observations in this diagnostic,
    never a confirmation group signed by a production solver.
    """
    events = {s.event: dict(group=s.event, command=s.command) for s in samples}
    require(len(events) == len(samples), "repeated observation")
    return support(roles, events, set(events))


def adjacency(use, samples, frame, command, producers, callers):
    same, adverse = [], []
    width = frame.shape[1]
    inputs = use["goals"]+use["holds"]
    for a, b in zip(samples, samples[1:]):
        if command != a.command or use["consumer"] != b.command:
            continue
        if any(a.prior[x+y*width] != frame[y, x] for x, y, _ in inputs):
            continue
        if (any(f[x+y*width] != v for f in a.windows for x, y, v in use["holds"])
                or any(a.windows[-1][x+y*width] != v for x, y, v in use["goals"])
                or any(b.windows[-1][x+y*width] != v for x, y, v in use["output"])):
            adverse.append([a.event, b.event])
        elif a.event in producers and b.event in callers:
            same.append([a.event, b.event])
    return dict(same=same, adverse=adverse)


def packet(use, samples, roles, mode, command=None, proof=None):
    valid = qualification(samples, roles)
    if not valid:
        return None
    return dict(use=use, mode=mode, suggested=command, qualification=valid,
                cuts=cuts(valid), completion=proof)


def choose(samples, prior, commands, old, remaining):
    """Select one obligation. Require an admitted joint predecessor for active proposals.

    When none is known, keep the first independently evidenced unmet consumer
    for passive observation only. Adjacency is an audited stratum, not a vote.
    """
    counts = Counter()
    if remaining < 2 or not samples:
        return None, dict(counts)
    frame = np.asarray(prior["frame"][-1], dtype=np.uint8)
    protected_now = old["plan"]["holds"] if old and old["kind"] == "prepare" else []
    tracked = [dict(action=dict(id=a, x=x, y=y)) for a, x, y in commands]
    decision = dict(candidates=tracked, generated_route=dict(answered=[]))
    prefix = Prefix(samples, frame, commands[0])
    available = set(map(tuple, commands))
    projections = {}
    offers = preparations(RouteReview(), decision, frame, prior["available_actions"], samples, projections, prefix)
    counts["preparations"] = len(offers)
    chosen = None

    def evidence(e, caller):
        sites = [x+1+y*frame.shape[1] for x, y in e["members"]]
        _, witnesses, _ = rebuild_guards(frame, samples, caller, sites, e["prior"], e["value"])
        return [(caller, e["sources"])]+[(caller, [w["counterexample"]]) for w in witnesses], witnesses

    for p in offers:
        e, plan, cmd = p["effect"], p["plan"], p["command"]
        caller = plan["caller"]
        wanted = sorted([[x, y, e["prior"]] for x, y in e["members"] if frame[y, x] != e["prior"]])
        use = proposal(frame, caller, e, wanted, plan["holds"], protected_now)
        if not use:
            counts["held_or_met"] += 1
            continue
        projection = projections[tuple(cmd)]
        if not protected(projection, protected_now):
            counts["unprotected"] += 1
            continue
        roles, witnesses = evidence(e, caller)
        basis = None
        if p["safety"][0]:
            mode = "universal"
            first = joint_inputs(projection, wanted+plan["holds"])
        else:
            mode = "conditional"
            basis = completion(p, frame, projection, wanted, protected_now, samples, witnesses)
            if not basis:
                counts["unresolved"] += 1
                continue
            first = basis["supports"]
        current = packet(use, samples, [(cmd, first), *roles], mode, cmd, basis)
        if not current:
            counts["unsupported"] += 1
            continue
        counts[mode] += 1
        if chosen is None:
            chosen = current
            chosen["adjacency"] = adjacency(use, samples, frame, cmd, first, e["sources"])
            chosen["scope"] = p["scope"]
    if chosen is None:
        for caller, e, wanted, hold in _demands(available, frame, samples, prefix):
            counts["passive_exposed"] += 1
            use = proposal(frame, caller, e, wanted, hold, protected_now)
            if use:
                roles, _ = evidence(e, caller)
                current = packet(use, samples, roles, "passive")
                if current:
                    counts["passive"] += 1
                    if chosen is None:
                        chosen = current
                        chosen["scope"] = digest(["passive", use])
    return chosen, dict(counts)
