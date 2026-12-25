"""Validate a clock inferred from congruent moving boundaries using public observations."""
from math import gcd

import numpy as np

from scripts.v21_common_actions import require


def phases(extent, samples, lag, gated):
    """Enumerate durations after the first positive reading. Never assume a claimed rate."""
    phase = y = 0
    domain = None
    log = []
    for fresh, parameter, outside, reading in samples:
        if fresh:
            phase = y = 0
        active = not ((fresh and lag) or (gated and parameter and not outside))
        if not active and y != reading:
            return None
        phase += active
        if domain is None and reading:
            if not phase:
                return None
            # The earliest nonzero sample supplies the finite upper bound.
            domain = [d for d in range(phase, extent*phase+1)
                      if all(k*extent//d == v for k, v in log)]
        elif domain is not None and len(domain) == 1:
            duration = domain[0]
            if active and gated and parameter and phase*extent//duration < reading:
                phase = next((k for k in range(phase+1, duration+1)
                              if k*extent//duration == reading), None)
                if phase is None:
                    return None
        if domain is not None:
            domain = [d for d in domain if phase*extent//d == reading]
            if not domain:
                return None
        y = reading
        log.append((phase, y))
    if not domain or len(domain) != 1 or not 0 < phase < domain[0]:
        return None
    return domain[0], log


def resolve(extent, samples):
    for lag in (False, True):
        for gated in (False, True):
            result = phases(extent, samples, lag, gated)
            if result:
                return lag, gated, *result
    raise ValueError("no unique duration consistent with the readings")


def check_quantized(sweeps, available, before, command, prior, final, history, *, bindings=(), version=39):
    require(len(sweeps) >= 2 and "quantized" in sweeps[0]
            and all("quantized" not in row for row in sweeps[1:]), "missing or duplicated clock")
    leader = sweeps[0]
    proof = leader["quantized"]
    sources, readings = proof["sources"], proof["samples"]
    unit, q, delta = leader["stride"], leader["q"], leader["delta"]
    dx, dy, length, old, new = leader["axis"][2:]
    require(unit > 1 and 0 <= q < length and (q or version >= 41) and length % unit == q % unit == 0 and old != new
            and abs(dx)+abs(dy) == 1 and 0 <= delta <= length-q, "invalid clock progression")
    extent = length//unit
    members = []
    for row in sweeps:
        require(row["mode"] == "quantized" and row["axis"][2:] == leader["axis"][2:]
                and all(row[k] == leader[k] for k in ("q", "delta", "stride", "active", "distinct", "observations")),
                "inconsistent clock bindings")
        x, y = row["axis"][:2]
        members.extend((x+i*dx, y+i*dy) for i in range(length))
    support = set(members)
    height, width = before.shape
    require(len(support) == len(members) and all(0 <= x < width and 0 <= y < height for x, y in support),
            "overlapping or clipped bands")
    require(len(readings) == len(sources) == len(set(sources)) == leader["observations"]
            and set(sources) <= available and readings, "unbound clock evidence")
    x, y = np.asarray(members).T
    rank = np.arange(len(members)) % length
    require(np.array_equal(before[y, x], np.where(rank < q, new, old)), "wrong input clock")
    if history is not None:
        selected = set(sources)
        require([s for s in history if s in selected] == sources, "clock samples out of order")
    previous = 0
    series, advances, frontier = [], [], set()
    for i, (ref, sample) in enumerate(zip(sources, readings, strict=True)):
        fresh, parameter, outside, _, visible = sample
        require(all(type(v) is int for v in sample) and fresh in (0, 1) and parameter in (0, 1)
                and (i or fresh) and outside >= 0 and 0 <= visible <= extent, "bad clock sample")
        if fresh:
            previous = 0
        after = visible*unit
        require(previous <= after, "clock reversal")
        if history is not None:
            action, a, b = history[ref]
            require(1 <= action[0] <= 6 and (action[1] >= 0) == parameter and a.shape == b.shape == before.shape
                    and np.array_equal(a[y, x], np.where(rank < previous, new, old))
                    and np.array_equal(b[y, x], np.where(rank < after, new, old))
                    and np.count_nonzero(a != b) == outside + len(sweeps)*(after-previous),
                    "clock sample not witnessed on every member")
        if after > previous:
            advances.append(after-previous)
            frontier.add(previous)
        previous = after
        series.append((fresh, parameter, outside, visible))
    require(previous == q and len(advances) == leader["active"] >= 3 and len(frontier) == leader["distinct"]
            and gcd(*advances) == unit and any(r[1] for r in series), "clock has no common unit")
    lag, gated, duration, log = resolve(extent, series)
    require(proof["lag"] is lag and proof["gated"] is gated and proof["duration"] == duration
            and proof["phase"] == log[-1][0] and log == [tuple(r[-2:]) for r in readings],
            "unwitnessed duration or clock phase")
    external = any(e[:2] not in support for e in prior)
    trigger = proof.get("trigger")
    if version >= 41 and gated and not external:
        expected_trigger = next((i for i, claim in enumerate(bindings, 1)
                                 if claim["kind"] == "exchange" and claim["status"] == "issued"
                                 and claim["edits"] and all(tuple(e[1:]) in final for e in claim["edits"])), None)
        require(trigger == expected_trigger, "missing or substituted exchange trigger")
    if trigger is not None:
        require(version >= 41 and command[0] == 6 and not external and gated
                and type(trigger) is int and 1 <= trigger <= len(bindings),
                "invalid exchange trigger")
        claim = bindings[trigger-1]
        require(claim["kind"] == "exchange" and claim["status"] == "issued" and claim["edits"]
                and all(tuple(e[1:]) in final and tuple(e[1:3]) not in support for e in claim["edits"]),
                "uncommitted exchange trigger")
    active = not gated or command[1] < 0 or external or trigger is not None
    require(proof["external"] is external and (log[-1][0]+active)*extent//duration*unit == q+delta,
            "clock gate or emitted delta changed")
    expected = {(a, b, old, new) for i, (a, b) in enumerate(members) if q <= i % length < q+delta}
    require(expected == {e for e in final if e[:2] in support}, "clock did not reach final forecast")
    return extent, log, q//unit, int(active), duration, delta//unit
