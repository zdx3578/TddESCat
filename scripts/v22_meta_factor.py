"""Finite factor learning on actual computation traces. No task labels or target constants."""
from collections import Counter
from copy import copy, deepcopy
from dataclasses import dataclass, field
from math import log, sqrt
from random import Random

from scripts.v22_failure_algebra import Diagram, require
from scripts.v22_view_construction import project, subsets


@dataclass
class Evidence:
    tried: int = 0
    gain: int = 0
    work: int = 0


class Router:
    """Credit only executions. Exploration draws from currently feasible computations."""
    def __init__(self, seed):
        self.random = None if seed is None else Random(seed)
        self.evidence = {}
        self.log = []

    def choose(self, purpose, options, *, costs=None):
        require(options and len(options) == len(set(options)), "invalid route frontier")
        stats = [self.evidence.get((purpose, option), Evidence()) for option in options]
        total = sum(item.tried for item in stats)
        estimates = [item.gain / (1 + item.work) for item in stats]
        scores = [value + sqrt(2 * log(2 + total) / (1 + item.tried))
                  for value, item in zip(estimates, stats, strict=True)]
        pool = [index for index, score in enumerate(scores) if score == max(scores)]
        if costs:
            cheapest = min(costs.get(options[i], 0) for i in pool)
            pool = [i for i in pool if costs.get(options[i], 0) == cheapest]
        exploit = max(range(len(options)), key=estimates.__getitem__)
        if self.random is not None and len(options) > 1:
            exploratory = self.random.random() < 1 / sqrt(1 + total)
            index = self.random.randrange(len(options)) if exploratory else self.random.choice(pool)
        else:
            index = pool[0]
        self.log.append((purpose, tuple(options), tuple((s.tried, s.gain, s.work) for s in stats),
                         index, exploit))
        return options[index]

    def fork(self):
        # Do not inherit an ever growing trace. Credit and the PRNG are mutable.
        branch = Router(None)
        branch.evidence = {k: copy(v) for k, v in self.evidence.items()}
        branch.random = deepcopy(self.random)
        return branch

    def pay(self, purpose, option, gain, work):
        require(work > 0 and abs(gain) <= work, "unmeasured credit")
        item = self.evidence.setdefault((purpose, option), Evidence())
        item.tried += 1
        item.gain += gain
        item.work += work


def delta(left, right):
    return tuple(b - a for a, b in zip(left, right, strict=True))


def plus(left, right):
    return tuple(a + b for a, b in zip(left, right, strict=True))


@dataclass(frozen=True)
class Law:
    fields: tuple
    mapping: tuple

    def apply(self, table):
        translation = dict(self.mapping)
        result = []
        for role, point in table:
            change = translation.get(project(role, self.fields))
            if change is None:
                return None
            result.append((role, plus(point, change)))
        return tuple(result)


def minimal(candidates):
    return tuple(sorted(key for key in candidates
                        if not any(set(other) < set(key) for other in candidates)))


@dataclass
class Memory:
    # A learned failing pair is a proposal for a short proof, never itself a proof.
    probes: dict = field(default_factory=dict)
    recurrent: Counter = field(default_factory=Counter)
    compiled: dict = field(default_factory=dict)


class Agenda:
    """Mandatory correctness proofs run unconditionally. Compete only over additional work."""
    def __init__(self, router, meter):
        self.router, self.meter = router, meter
        self.cycle = None
        self.jobs = {}

    def offer(self, purpose, operation):
        self.jobs.setdefault(purpose, []).append(operation)

    def take(self, *, costs=None):
        """Detach the frontier before executing jobs which may enqueue other work."""
        require(self.jobs, "empty agenda")
        options = list(self.jobs)
        for item in options:
            self.meter["eligible/" + item] += 1
        if len(options) > 1:
            self.meter["competing"] += 1
        if self.cycle is None:
            selected = self.router.choose("advance", options, costs=costs)
        else:
            # Matched control. Cycle among the same executable operations.
            index = self.cycle[tuple(options)] % len(options)
            self.cycle[tuple(options)] += 1
            selected = options[index]
            self.router.log.append(("cycle", tuple(options), (), index, 0))
        self.meter["advanced/" + selected] += 1
        if selected != options[0]:
            self.meter["route_changed"] += 1
        jobs, self.jobs = self.jobs, {}
        return selected, jobs

    def advance(self):
        if not self.jobs:
            return None
        selected, jobs = self.take()
        for operation in jobs[selected]:
            operation()
        return selected

    def pay(self, kind, net, work):
        self.router.pay("advance", kind, net, work)
        self.meter["paid/" + kind] += 1
        self.meter["net/" + kind] += net


class FactorSearch:
    """Generate minimal sufficient projections. Re-check even a compiled plan."""
    def __init__(self, native, router, meter, learn=True):
        self.native, self.router, self.meter = native, router, meter
        self.memory = Memory()
        self.learn = learn
        self.agenda = Agenda(router, meter)

    def fork(self):
        """Isolate unchosen searches, including their proof memory and agenda."""
        native = copy(self.native)
        native.proofs = dict(self.native.proofs)
        native.new = []
        branch = FactorSearch(native, self.router.fork(), Counter(), self.learn)
        branch.memory = deepcopy(self.memory)
        branch.agenda.cycle = copy(self.agenda.cycle)
        branch.agenda.jobs = self.agenda.jobs.copy()
        return branch

    def quotient(self, roles, values, fields, indices):
        inputs = tuple(project(roles[i], fields) for i in indices)
        outputs = tuple(values[i] for i in indices)
        pair = self.native.check(inputs, outputs, self.meter)
        if pair is not None:
            return tuple(indices[i] for i in pair)
        return None

    def prove(self, roles, values, fields):
        domain = (len(roles[0]), fields)
        probes = self.memory.probes.get(domain, {})
        if probes and len(roles) > 2:
            options = ["scan", *sorted(probes)]
            chosen = self.router.choose(("witness", domain), options)
            if chosen != "scan":
                pair = probes[chosen]
                self.meter["probe_attempt"] += 1
                if max(pair) < len(roles) and self.quotient(roles, values, fields, pair):
                    self.router.pay(("witness", domain), chosen, len(roles)-2, len(roles))
                    self.meter["probe_hit"] += 1
                    self.agenda.pay("isolate", len(roles)-2, len(roles))
                    return pair
                self.router.pay(("witness", domain), chosen, -2, len(roles)+2)
                self.meter["probe_rejected"] += 1
                self.agenda.pay("isolate", -2, len(roles)+2)
            else:
                self.router.pay(("witness", domain), chosen, 0, len(roles))
        witness = self.quotient(roles, values, fields, range(len(roles)))
        if witness and self.learn:
            left, right = witness
            # A pair of row addresses is learned from this conflict.
            different = tuple(i for i, (a, b) in enumerate(zip(roles[left], roles[right], strict=True))
                              if a != b)
            if len(roles) > 2 and self.memory.probes.get(domain, {}).get(different) != witness:
                def retain():
                    self.memory.probes.setdefault(domain, {})[different] = witness
                self.agenda.offer("isolate", retain)
        return witness

    def solve(self, previous, current, *, deferred=False):
        require(previous and len(previous) == len(current) and
                all(old[0] == new[0] for old, new in zip(previous, current, strict=True)),
                "unbound carrier")
        roles = tuple(row[0] for row in previous)
        require(len(set(roles)) == len(roles) and all(len(row) == len(roles[0]) for row in roles),
                "ambiguous role")
        values = tuple(delta(old[1], new[1]) for old, new in zip(previous, current, strict=True))
        dimensions = len(roles[0])
        keys = list(subsets(dimensions))
        # Only equality matters for the precompiled order, never the values of the current target.
        shape = tuple(len(set(column)) for column in zip(*roles, strict=True))
        purpose = ("projection", shape)
        queue = list(self.memory.compiled.get(shape, ()))
        if queue:
            self.meter["compiled_used"] += 1
        successes, cuts, tried = [], [], []
        history = []
        skips = 0
        compiled = bool(queue)
        while keys:
            from_trace = bool(queue)
            fields = queue.pop(0) if from_trace else self.router.choose(purpose, keys)
            if fields not in keys:
                continue
            tried.append(fields)
            old = len(keys)
            conflict = self.prove(roles, values, fields)
            if conflict is None:
                successes.append(fields)
                keys = [key for key in keys if not set(fields) <= set(key)]
            else:
                left, right = conflict
                # The direct image gives exactly the dimensions lost by this failed projection.
                diagram = Diagram(tuple(zip(roles[left], roles[right], strict=True)))
                _, rows = diagram.evaluate(("image", ("minus", ("slot", 0), ("slot", 1))))
                require(rows and not any(rows >> i & 1 for i in fields), "invalid conflict")
                cuts.append((fields, conflict, rows))
                keys = [key for key in keys if any(rows >> i & 1 for i in key)]
            self.meter["queries"] += 1
            self.meter["pruned"] += old - len(keys) - 1
            if from_trace:
                skips += 1
            else:
                if (purpose, fields) in self.router.evidence:
                    # Rank decisions are credited on later queries, using the
                    # number of alternatives discharged by this actual proof.
                    self.agenda.pay("order", old - len(keys) - 1, old)
                history.append((purpose, fields, old - len(keys) - 1, old))
        # A reusable proof trace has to save actual calls compared to an exhaustive pass.
        best = minimal(successes)
        if compiled:
            # Count eliminated routing calls only. Proof checks still run.
            self.agenda.pay("materialize", skips, len(tried))
            self.meter["saved_selections"] += skips
        if self.learn:
            if history:
                def reorder():
                    for item in history:
                        self.router.pay(*item)
                self.agenda.offer("order", reorder)
            self.extract(shape, tried)
        if not deferred:
            self.agenda.advance()
        laws = []
        for fields in best:
            lookup = dict(zip((project(role, fields) for role in roles), values, strict=True))
            law = Law(fields, tuple(sorted(lookup.items())))
            require(law.apply(previous) == current, "factor does not reconstruct")
            laws.append(law)
        require(laws, "loss of full projection")
        return tuple(laws), tuple(cuts)

    def extract(self, shape, trace):
        plan = tuple(trace)
        identity = shape, plan
        self.memory.recurrent[identity] += 1
        reuse = self.memory.recurrent[identity] - 1
        avoided = reuse * ((1 << len(shape)) - len(plan))
        old = self.memory.compiled.get(shape)
        if avoided > len(plan) and (old is None or len(plan) < len(old)):
            def materialize():
                self.memory.compiled[shape] = plan
                self.meter["compiled_new"] += 1
            self.agenda.offer("materialize", materialize)
