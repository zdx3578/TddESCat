"""Local interventions on a generated method, frozen before the next receipt.

A job may produce several incomparable programs. It owns one use of an
endpoint, even if many of its outputs agree. Proof jobs do not compete here.
The alternative search has its own learning state. Only the verifier of
canonical finite maps is shared. No speculative endpoint becomes a teacher.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from hashlib import sha256
from resource import RUSAGE_SELF, getrusage
from time import perf_counter_ns

from scripts.v22_failure_algebra import require


def proof(program):
    return dict(source=program.node, ancestors=program.ancestors, teachers=program.teachers,
                roots=program.origins, rules=tuple((r.fields, r.mapping) for r in program.rules))


def choice(offer):
    return None if offer is None else (offer.scope, offer.method, offer.program.origins)


def answer(before, offer):
    return before if offer is None else offer.endpoint


@dataclass(frozen=True)
class Run:
    kind: str
    programs: tuple
    rows: int
    queries: int


@dataclass(frozen=True)
class Trial:
    event: int
    scope: tuple
    primary: Run
    alternative: Run
    native: tuple

    @property
    def source(self):
        return self.event, self.scope, self.primary.kind


@dataclass(frozen=True)
class Pair:
    trial: Trial
    applicable: tuple
    reopened: tuple
    replacement: object
    singles: tuple
    owner: bool = False

    def seal(self, before):
        def branch(run, ready):
            endpoints = {o.program.node: sha256(o.endpoint).hexdigest() for o in ready}
            return dict(kind=run.kind, rows=run.rows, queries=run.queries,
                        outputs=[dict(**proof(p), endpoint=endpoints.get(p.node)) for p in run.programs])

        def without(offer):
            return dict(selected=choice(offer), answer=sha256(answer(before, offer)).hexdigest())

        return dict(source=self.trial.source, owner=self.owner, retained=branch(self.trial.primary, self.applicable),
                    displaced=branch(self.trial.alternative, self.reopened),
                    alternate_proofs=self.trial.native, without=without(self.replacement),
                    individual=[(node, without(offer)) for node, offer in self.singles])


def estimate(work, kind):
    costs = work[kind]
    return costs["rows"] / max(1, costs["runs"])


class Contributions:
    """Compare exactly one local decision at a time, holding other scopes fixed."""
    def __init__(self, profile=None, feedback=True, measured=False):
        self.measured = measured
        self.pending = {}
        self.costs = defaultdict(Counter)
        self.profile = profile
        self.feedback = feedback
        self.blocked = set()

    def run(self, event, scope, solver, promoted):
        agenda = solver.agenda
        if not agenda.jobs:
            return
        require(scope not in self.pending, "unpaid generation")
        require(set(agenda.jobs) <= {"rebind", "lift"}, "mixed job objectives")
        # Abstention is a real competitor after harm or repeated guard
        # failure. UCB can reopen the search, including after a suspension.
        if self.feedback and all(self.costs[k]["net"] < 0 or self.costs[k]["rejections"] >= 2
                                 for k in agenda.jobs):
            agenda.offer("defer", lambda *_: None)
        costs = {k: estimate(self.costs, k) for k in agenda.jobs} if self.feedback else None
        clone = solver.fork() if len(agenda.jobs) > 1 else None
        kept, jobs = agenda.take(costs=costs)
        if clone:
            del clone.agenda.jobs[kept]
            displaced, alternatives = clone.agenda.take(costs=costs)
        else:
            displaced, alternatives = "base", {}

        def execute(search, target, name, operations, actual):
            start = perf_counter_ns()
            count = len(target)
            meter = search.meter
            rows, queries = meter["checked_rows"], meter["queries"]
            for operation in operations:
                operation(search, target)
            run = Run(name, tuple(target[count:]), meter["checked_rows"] - rows,
                      meter["queries"] - queries)
            require(len({p.node for p in run.programs}) == len(run.programs),
                    "duplicate generated node")
            require(all(p.node[:3] == (event, scope, name) for p in run.programs), "unbound job")
            if self.profile:
                self.profile(dict(event=event, scope=scope, kind=name, retained=actual,
                                  elapsed_ns=perf_counter_ns()-start,
                                  process_peak_kib=getrusage(RUSAGE_SELF).ru_maxrss,
                                  rows=run.rows, queries=run.queries,
                                  created=[p.node for p in run.programs]))
            return run

        shadow = list(promoted)
        primary = execute(solver, promoted, kept, jobs[kept], True)
        alternative = (execute(clone, shadow, displaced, alternatives[displaced], False)
                       if clone else Run("base", (), 0, 0))
        trial = Trial(event, scope, primary, alternative, tuple(clone.native.new) if clone else ())
        self.pending[scope] = trial
        solver.meter["alternative_rows"] += alternative.rows
        solver.meter["alternative_jobs"] += int(clone is not None)
        solver.meter["trials_opened"] += 1
        if kept == "defer":
            self.blocked.add(scope)
        elif scope in self.blocked:
            self.blocked.remove(scope)
            solver.meter["reactivated"] += 1

    def freeze(self, scopes, live, offers, evaluate, select, selected, before):
        pairs = []
        for scope in scopes:
            trial = self.pending.pop(scope, None)
            if trial is None:
                continue
            source = live[scope]
            require(source.event == trial.event, "stale generation")
            ready = tuple(o for o in offers if o.scope == scope and o.program.node)
            alternate = tuple(evaluate(scope, source, trial.alternative.programs, Counter(), {}))
            # Materialize the valid substitute at the original scope position.
            # Preserve order even when the primary had no executable outputs.
            def withdraw(drop):
                survivors = [o for o in offers if o.program.node not in drop
                             and not any(parent in drop for parent in o.program.ancestors)]
                survivors.extend(o for o in alternate
                                 if not any(parent in drop for parent in o.program.ancestors))
                survivors.sort(key=lambda o: scopes.index(o.scope))
                index = select(survivors)
                return None if index is None else survivors[index]

            nodes = {p.node for p in trial.primary.programs}
            replacement = withdraw(nodes)
            # Individual sensitivity is diagnostic. Never pay one gain per sibling.
            singles = tuple((p.node, withdraw({p.node}) if len(nodes) > 1 else replacement)
                            for p in trial.primary.programs)
            pairs.append(Pair(trial, ready, alternate, replacement, singles))
        if pairs:
            def priority(pair):
                return (selected is not None and selected in pair.applicable,
                        answer(before, pair.replacement) != answer(before, selected),
                        bool(pair.applicable))
            owner = max(range(len(pairs)), key=lambda i: priority(pairs[i]))
            pairs[owner] = replace(pairs[owner], owner=True)
        return tuple(pairs)

    def settle(self, ticket, endpoint, novel, solver):
        pairs = ticket.pairs
        if not pairs:
            return ()
        selected = ticket.offers[ticket.selected] if ticket.selected is not None else None
        require(sum(pair.owner for pair in pairs) == 1, "unsigned endpoint ownership")
        meter, rows = solver.meter, []
        for pair in pairs:
            trial = pair.trial
            kind = trial.primary.kind
            other = answer(ticket.before, pair.replacement)
            used = selected is not None and selected in pair.applicable
            state = ("deferred" if kind == "defer" else "used" if used else
                     "unused" if pair.applicable else "inapplicable")
            correct, peer = ticket.answer == endpoint, other == endpoint
            net = int(correct) - int(peer)
            charged = novel and pair.owner
            meter["trials_settled"] += 1
            meter["child_interventions"] += len(pair.singles)
            meter["displaced_programs"] += len(trial.alternative.programs)
            meter["displaced_applicable"] += len(pair.reopened)
            meter["condition/" + state] += 1
            if novel:
                cost = self.costs[kind]
                cost["runs"] += 1
                cost["rows"] += trial.primary.rows
                cost["rejections"] = cost["rejections"] + 1 if state == "inapplicable" else 0
            if charged:
                meter["credited_pairs"] += 1
                meter["paired_gained"] += int(net > 0)
                meter["paired_lost"] += int(net < 0)
                meter["paired_changed"] += int(ticket.answer != other)
                meter["paired_hold"] += int(selected is None)
                meter["alternative_hold"] += int(pair.replacement is None)
                meter["displaced/" + trial.alternative.kind] += 1
                if self.feedback:
                    self.costs[kind]["net"] += net
                    # A zero-row deferral still consumes one scheduling decision.
                    # The comparison's displaced work is not the owner's cost.
                    work = 1 + trial.primary.rows if self.measured else 1
                    if self.measured:
                        meter["charged_work"] += work
                        meter["charged_verification_rows"] += trial.primary.rows
                    solver.agenda.pay(kind, net, work)
                    solver.router.pay("generator", trial.scope[0], net, work)
            rows.append(dict(source=trial.source, state=state, charged=charged,
                             correct=correct, alternate_correct=peer, net=net,
                             hold=selected is None, alternate_hold=pair.replacement is None,
                             displaced=trial.alternative.kind, same=ticket.answer == other,
                             individual=[(node, answer(ticket.before, o) == endpoint)
                                         for node, o in pair.singles]))
        return tuple(rows)
