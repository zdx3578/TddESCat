"""Re-solve on observed prefixes. No dependency on the learner's reverse index."""
from collections import Counter

from scripts.v22_generated_reads import Prefix
from scripts.v22_operational import require

NEW = ("new_domain", "new_result", "decidable")


def code(command):
    return (command[0]*65+command[1]+1)*65+command[2]+1


def trigger(failed, reach, mode):
    opportunity = reach["kind"] in NEW
    if failed and (mode != "no_failure" or not opportunity):
        return "failure"
    return "opportunity" if opportunity else "exploration"


def motivation(basis, command, conflict, mode):
    reach = basis.evaluate(command)
    return dict(trigger=trigger(bool(conflict), reach, mode),
                legacy_trigger="failure" if conflict else "opportunity", reach=reach)


class Scope:
    def __init__(self, cursors, groups):
        self.cursors = cursors
        self.groups = groups
        self.views = {}

    def snapshot(self, prefix, sites, prior, command, rows, answers):
        for earlier in reversed(self.cursors):
            if code(command) not in earlier["eligible"]:
                continue
            cut = earlier["slot"]-1
            samples = prefix.samples
            require(0 <= cut < len(samples) and samples[cut].event == earlier["event"]
                    and samples[cut].before == earlier["before"], "unbound earlier reachability")
            if int(samples[cut].prior[sites[0]-1]) != prior:
                continue
            if cut not in self.views:
                previous = Prefix(samples[:cut], samples[cut].prior.reshape(-1, prefix.width), None)
                self.views[cut] = ({tuple(m) for m, _ in previous.groups()}, {s.event for s in samples[:cut]})
            members, sources = self.views[cut]
            if tuple(sites) not in members:
                return None
            n = sum(r.event in sources for r in rows)
            if not any(a != prior for a in answers[:n]):
                return None
            return earlier, members, n
        return None


def read(row, port, width):
    return int(row.prior[port-1 if port else row.command[2]*width+row.command[1]])


class Basis:
    def __init__(self, scope, prefix, fixed, sites, prior, rows, answers, ports):
        self.scope = scope
        self.binding = prefix, sites, prior
        self.fixed, self.rows, self.answers, self.ports = fixed, rows, answers, ports.copy()
        self.views = {}

    def evaluate(self, command):
        found = self.scope.snapshot(*self.binding, command, self.rows, self.answers)
        if not found:
            return dict(kind="unknown")
        slot = found[0]["slot"]
        if slot not in self.views:
            self.views[slot] = Alternatives(found, self.scope, self.binding[0], self.fixed, command[0],
                                            self.rows, self.answers, self.ports)
        return self.views[slot].evaluate(command)


class Alternatives:
    def __init__(self, found, scope, prefix, fixed, button, rows, answers, ports):
        self.earlier, members, self.n = found
        self.ports, self.prefix = ports.copy(), prefix
        points = [int(k)+1 for k in fixed]
        if button == 6:
            points.append(0)
        target = answers[:self.n]
        # Forward interpreter: actually apply every admissible projection to
        # the earlier frame sequence. It includes the old, non-leading aliases.
        old_roles = {group[0] for group in members} | {0}
        visible = {p for group in members for p in group} | {0}
        self.less = {p for p in points if all(read(sample, p, prefix.width) == a
                     for sample, a in zip(rows[:self.n], target, strict=True))}
        self.base = self.less & old_roles
        self.without = self.less & visible
        self.stable = set(ports) & visible
        self.new = sorted(set(ports) - visible)
        self.support = []
        origins = {scope.groups.get(r.event) for r in rows[:self.n]}
        if None not in origins:
            for r in rows[self.n:]:
                group = scope.groups.get(r.event)
                if group is not None and group not in origins:
                    self.support.append(r.event)
                    origins.add(group)

    def evaluate(self, c):
        def value(p):
            return int(self.prefix.current[p-1 if p else c[2]*self.prefix.width+c[1]])

        def image(ports):
            return sorted({value(p) for p in ports})

        before, now = image(self.base), image(self.ports)
        masked, without_all = image(self.stable), image(self.without)
        added = sorted(set(now).difference(before, masked, without_all))
        if added:
            kind = "new_domain" if not before and not without_all else "new_result"
        elif len(now) == 1 and len(before) > 1 and len(without_all) > 1:
            kind = "decidable"
        else:
            kind = "equivalent"
        if kind == "decidable" and not self.support:
            kind = "unconfirmed"
        counts = Counter(map(value, self.ports))
        alternatives = []
        for k in self.new:
            appeared = next(s.event for s in self.prefix.samples if k in s.edits)
            other = next((p for p in self.ports if k != p and value(p) == value(k)), None)
            alternatives.append(dict(port=k, value=value(k), appeared=appeared, other=other))
        previous = {k:self.earlier[k] for k in ("before", "event", "slot", "seal")}
        return dict(kind=kind, before=before, current=now, without_inputs=masked, without_all=without_all,
                    added=added, replaceable=sum(counts[value(p)] > 1 for p in self.new),
                    previous=previous, opened=self.new, alternatives=alternatives, without_rows=image(self.less),
                    support=self.support,
                    previous_rows=self.n, paths=len(self.ports))
