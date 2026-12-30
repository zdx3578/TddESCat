"""Re-solve on observed prefixes. No dependency on the learner's reverse index."""
from collections import Counter

from scripts.v22_generated_reads import Prefix
from scripts.v22_operational import digest, require

NEW = ("new_domain", "new_result", "decidable")


def code(command):
    return (command[0]*65+command[1]+1)*65+command[2]+1


def trigger(failed, reach, mode):
    opportunity = reach["kind"] in NEW
    if failed and (mode != "no_failure" or not opportunity):
        return "failure"
    return "opportunity" if opportunity else "exploration"


def image_guard(basis, command, mode, problem):
    prefix = basis.binding[0]
    exact = [j for j, s in enumerate(basis.rows) if tuple(s.command) == tuple(command)]
    observed = sorted({basis.answers[i] for i in exact})
    image = sorted(set(basis.answers))
    constant = image[0] if len(image) == 1 else None
    emissions = {}
    for k in sorted(basis.ports):
        at = k-1 if k else command[2]*prefix.width + command[1]
        emissions.setdefault(int(prefix.current[at]), []).append(k)
    outside = sorted(set(emissions) - set(image))
    inside = sorted(set(observed).intersection(emissions))
    guard = dict(image=image, observed=observed, inside=inside, outside=outside,
                 unsupported=sorted(set(emissions)-set(inside)-set(outside)),
                 role="observed" if exact else "transport", constant=constant)
    if constant is None or not outside:
        return guard, None
    experiments = []
    for value in outside:
        key = digest([problem, list(command), constant, value])
        prior = basis.scope.tests.get(key)
        experiments.append(dict(key=key, value=value, ports=emissions[value], previous=prior))
    fresh = bool(exact) and any(e["previous"] is None for e in experiments)
    test = dict(constant=constant, outside=outside, experiments=experiments, fresh=fresh,
                support=[basis.rows[j].event for j in exact], pairs=len(outside)*(len(outside)+1)//2,
                masked=mode == "no_discovery" or (mode == "no_opportunity" and fresh), authority=False)
    return guard, test


def motivation(basis, command, conflict, mode, problem):
    reach = basis.evaluate(command)
    legacy = "failure" if conflict else "opportunity"
    if basis.scope.tests is None:
        return dict(trigger=trigger(bool(conflict), reach, mode), legacy_trigger=legacy, reach=reach)
    guard, test = image_guard(basis, command, mode, problem)
    if reach["kind"] in NEW:
        added = reach["current" if reach["kind"] == "decidable" else "added"]
        admitted = sorted(set(added).intersection(guard["inside"]))
        kind = reach["kind"] if admitted else "outside" if guard["observed"] else "transport"
        reach = dict(reach, kind=kind, projection=reach["kind"], admitted=admitted)
    reason = "opportunity" if test and test["fresh"] else trigger(bool(conflict), reach, mode)
    return dict(trigger=reason, legacy_trigger=legacy, reach=reach, guard=guard, test=test)


def observe_extensions(order, groups, event, image):
    group = groups.get(event)
    overlap = group is not None and any(groups.get(s) == group for s in order["reads"])
    trials = []
    for t in order["frontier"]["extensions"]:
        if list(t["command"]) != list(order["selected"]) or t["masked"]:
            continue
        require(set(t["support"]).issubset(order["reads"]) and not t["authority"] and t["outside"],
                "detached extension comparison")
        role = "passive"
        if order["served"] and order["choice"]["problem"] == t["problem"]:
            role = "ballot"
        elif any(r["problem"] == t["problem"] for r in order.get("predictions", {}).get("rows", ())):
            role = "prediction"
        verdict = "unobserved"
        separation = None
        errors, actual = [], []
        if image is not None:
            missing = group is None or any(groups.get(s) is None for s in t["sources"])
            separation = "overlap" if overlap else "unknown" if missing else "separate"
            actual = [int(image[k-1]) for k in t["sites"]]
            errors = [sum(y != v for y in actual) for v in [t["constant"], *t["outside"]]]
            verdict = "constant" if not errors[0] else "copy" if 0 in errors else "neither" if len(set(actual)) == 1 else "split"
        trials.append(dict(problem=t["problem"], role=role, separation=separation, actual=actual, errors=errors,
                           verdict=verdict, credit=False))
    return trials


class Scope:
    def __init__(self, cursors, groups, tests=None):
        self.tests = tests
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
