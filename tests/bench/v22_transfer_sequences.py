"""Independent level transfer on repeated directed changes. No control is inferred."""
from collections import defaultdict
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Observation:
    start: str
    event: str
    action: int
    u: int
    v: int
    members: tuple

    @property
    def role(self):
        x, y = self.members[0]
        return self.action == 6, tuple((i-x, j-y) for i, j in self.members)


@dataclass(frozen=True)
class Response:
    previous: Observation
    event: str
    displacement: tuple


def directed(before, after, start, event, command):
    """Recover all actual simultaneous arrows, without a connectivity or distance choice."""
    groups = defaultdict(list)
    for i, j in zip(*np.nonzero((before != after).T), strict=True):
        groups[int(before[j, i]), int(after[j, i])].append((int(i), int(j)))
    return {(u, v): Observation(start, event, command[0], u, v, tuple(members))
            for (u, v), members in groups.items() if (v, u) not in groups}


def movement(previous, current):
    if current is None or previous.role[1] != current.role[1]:
        return 0, 0
    x, y = previous.members[0]
    i, j = current.members[0]
    return i-x, j-y


def infer(witness, sources, local, frame):
    """Assign a single observed displacement or keep the concrete obstruction."""
    dx, dy = sources[0].displacement
    conflict = next((r for r in sources if r.displacement != (dx, dy)), None)
    peer = conflict.event if conflict else None
    peer_origin = conflict.previous.members[0] if conflict else None
    h, w = frame.shape
    u, v = witness.u, witness.v
    points = [(x+dx, y+dy) for x, y in witness.members]
    blockers = []
    if peer is not None:
        status = 3
    elif not (dx or dy):
        status = 4
    elif not all(0 <= x < w and 0 <= y < h and frame[y, x] == u for x, y in points):
        status = 8
    else:
        blockers = [r.event for r in local if r.displacement != (dx, dy)]
        status = 9 if blockers else 10 if local else 1
    changed = [(x, y, u, v) for x, y in points] if status == 1 else []
    n = len(points)
    game = dict(key=(int(witness.action == 6), n, dx, dy), status=2, wrong=6, blank=2, value=0,
                agreement=n, changes=[], blockers=[])
    level = dict(game, status=status, value=int(status == 1), changes=changed, blockers=blockers)
    reads = {witness.start, witness.event}
    for r in [*sources, *local]:
        reads.update((r.event, r.previous.start, r.previous.event))
    return dict(kind="continuation", start=witness.start, origin=witness.start, witness=witness.event,
                members=witness.members, u=u, v=v, game=game, level=level, dispute=False, changes=changed,
                providers=["level"] if changed else [], reads=sorted(reads), peer=peer, peer_origin=peer_origin,
                sources=[r.event for r in sources], origins=[r.previous.members[0] for r in sources],
                target_sources=[r.event for r in local])


class Sequences:
    def __init__(self):
        self.levels = defaultdict(lambda: defaultdict(list))
        self.boundary()

    def boundary(self):
        self.last = None
        self.previous = {}
        self.local = defaultdict(list)

    def observe(self, before, after, start, event, command, level):
        if self.last != start:
            self.boundary()
        self.last = event
        groups = directed(before, after, start, event, command)
        for role, old in self.previous.items():
            if old.event == start and old.action == command[0]:
                row = Response(old, event, movement(old, groups.get(role)))
                self.local[old.role, old.action, old.u, old.v].append(row)
                self.levels[level, before.shape][old.role].append(row)
        self.previous = groups

    def assignments(self, frame, event, command, level):
        prior = [k for k in sorted(self.levels) if k[0] < level]
        if not prior:
            return
        for old in self.previous.values():
            if old.action != command[0] or old.event != event:
                continue
            source = [r for k in prior for r in self.levels[k].get(old.role, ())]
            if source:
                if any(frame[y, x] != old.v for x, y in old.members):
                    raise ValueError("transfer: stale directed member")
                local = self.local.get((old.role, old.action, old.u, old.v), ())
                yield old, source, local, infer(old, source, local, frame)
