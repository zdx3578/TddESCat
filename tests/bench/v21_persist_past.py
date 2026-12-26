"""Rebuild empirical clock residues and possible track copies without Julia."""

from tests.bench import v21_advance_compare as c
from tests.bench import v21_advance_laws as laws
from tests.bench.v21_persist_roles import shift
from tests.bench.v21_unseen_protocol import require


def read_cycles(tape, item, old, root):
    original = c.fields(old["clocks"])
    updated = c.fields(root["clocks"])
    specs = c.fields(root["axes"])
    changes = {int(i): (int(n), int(p), int(k)) for i, n, p, k in c.fields(root["cycles"])}
    require(len(original) == len(updated) and len(changes) == len(c.fields(root["cycles"])), "incomplete cycle log")
    expected = {}
    for i, (previous, new) in enumerate(zip(original, updated, strict=True), 1):
        if previous == new:
            require(i not in changes, "spurious cycle")
            continue
        require(i in changes and previous[0] == new[0] == "always" and previous[2] == new[2],
                "altered clock support")
        n, p, k = changes.pop(i)
        spec = specs[i-1]
        (x, y, u, v, length, before, after), mode, origin, _ = c.track(spec)
        require(mode == "interval" and p > 1, "noninterval extension")
        indices = [(y+j*v)*item.width+x+j*u for j in range(length)]
        unit = int(spec[10])
        reference, recent, evidence = [], [], []
        last = last_segment = stop = -1
        connected = False
        for step in map(int, previous[2].split(":")):
            row = tape[c.public_source(item, step, tape)-1]
            a = laws.frontier(row.pixels, indices, before, after)
            b = laws.frontier(row.result, indices, before, after)
            if last+1 != step or last_segment != row.segment or stop != a:
                recent.clear()
                connected = a == 0
            last, last_segment, stop = step, row.segment, b
            if not connected:
                continue
            recent.append((b-a)//unit)
            if len(recent) > len(reference):
                reference.append(recent[-1])
                evidence.append(step)
            require(reference[len(recent)-1] == recent[-1], "inconsistent clock")
        m = len(reference)
        require(k == len(recent) >= p and 3*p <= m and last+1 == item.number and
                item.segment == last_segment and stop == origin, "broken clock suffix")
        first = next((i for i in range(1, p+1) if
                      all(r == reference[j % i] for j, r in enumerate(reference))), None)
        require(first == p, "unsupported primitive period")
        entries = list(map(int, new[1].split(":")))
        require(len(entries) == min(5, len(tape)-item.number+1)+1 and
                n < len(entries) and entries[:n] == list(map(int, previous[1].split(":"))), "changed old ticks")
        for j, v in enumerate(entries[1:]):
            response = reference[(k+j) % p]
            require(v == min(length, entries[j]+unit*response), "incorrect recurrence")
            if j+1 < n:
                continue
            residue = (k+j) % p
            key = f"cycle_{i}_{residue+1}"
            cases = [(event, 1+int(pos % p != residue), 1+reference[pos]) for pos, event in enumerate(evidence)]
            expected[key] = (cases, 1+response)
    require(not changes, "missing extension")
    return expected


class Copies:
    """Reconstruct only the unfinished path and the completed local paths."""

    def __init__(self, role):
        self.role = role
        self.paths, self.current = [], []
        self.home = role.observed[0][1].active
        self.latest = self.home
        prior = None
        hidden = set()
        for sample, before, after in role.observed:
            if prior and (sample.number != prior.number+1 or sample.pixels != prior.result):
                self.current.clear()
                self.paths.clear()
                self.latest = self.home
            require(before.active == self.latest, "trajectory gap")
            self.advance(after, sample.command)
            require(all(copies == set(after.others) for copies in self.project(after.active, 0)),
                    "unfunded copy period")
            if self.current:
                for period in role.periods:
                    partial = len(self.paths) % period
                    if partial and any(q[min(len(q), len(self.current))-1] == after.active
                                       for q in self.paths[-partial:]):
                        hidden.add(period)
            prior = sample
        self.overlap = set(role.periods) <= hidden

    def advance(self, pose, command):
        if command == self.role.reset:
            require(pose.active == self.home and not pose.others, "broken trajectory return")
            if self.current:
                self.paths.append(self.current)
                self.current = []
        elif pose.active != self.latest:
            require(command in self.role.motions and pose.active == shift(self.latest, self.role.motions[command]),
                    "unknown displacement")
            self.current.append(pose.active)
        self.latest = pose.active

    def project(self, active, advance):
        phase = len(self.current)+advance
        for period in self.role.periods:
            partial = len(self.paths) % period
            paths = self.paths[-partial:] if partial else []
            copies = {p[min(len(p), phase)-1] for p in paths} if phase else set()
            yield copies.difference((active,))

    def hypotheses(self, kind, pose, command, previous):
        if kind == "period_bound":
            self.advance(pose, previous)
            candidate = list(self.project(pose.active, 0))
        else:
            require(kind == "period_next", "unexpected trajectory phase")
            candidate = list(self.project(shift(pose.active, self.role.motions[command]), 1))
        return [(period, 1, 1+int(copies != candidate[0])) for period, copies in
                zip(self.role.periods, candidate, strict=True)]
