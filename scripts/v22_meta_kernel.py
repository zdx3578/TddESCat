"""Prospective method learning on public transitions, with no dispatch authority.

The external objective is an exact endpoint. Only a settled transition can
create a training problem. Every execution used for credit was frozen on issue.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256

from scripts.v22_failure_algebra import require
from scripts.v22_meta_factor import FactorSearch, Law, Router
from scripts.v22_relational_learner import Descent
from scripts.v22_view_construction import Binding, contexts


def transition(before, after, grid):
    """Opaque before/after roles. Occurrence rank is a proposed correspondence only."""
    ranks = Counter()
    table = []
    for point, old, new in zip(grid.keys, before, after, strict=True):
        if old != new:
            role = (old, new)
            table.append(((*role, ranks[role]), point))
            ranks[role] += 1
    return tuple(sorted(table))


def surface(grid, before, predicted):
    writes = {}
    for (old, new, _), point in predicted:
        index = grid.indices.get(point)
        if index is None or before[index] != old or index in writes:
            return None
        writes[index] = new
    result = bytearray(before)
    for index, value in writes.items():
        result[index] = value
    return bytes(result)


def signature(table):
    return tuple(role for role, _ in table)


@dataclass(frozen=True)
class Program:
    # Each level predicts a replacement of the mapping consumed immediately below.
    rules: tuple
    origins: tuple

    def generate(self):
        compiled = self.rules[-1]
        for parent in reversed(self.rules[:-1]):
            result = compiled.apply(parent.mapping)
            require(result is not None, "unbound generated program")
            compiled = Law(parent.fields, result)
        return compiled

    @property
    def identity(self):
        return tuple(law.fields for law in self.rules)


@dataclass
class Source:
    event: int
    table: tuple
    programs: tuple


@dataclass(frozen=True)
class Offer:
    scope: tuple
    program: Program
    endpoint: bytes

    @property
    def method(self):
        return self.scope[0], self.program.identity


@dataclass(frozen=True)
class Ticket:
    event: int
    command: tuple
    before: bytes
    offers: tuple
    selected: int | None
    probe: int | None

    @property
    def answer(self):
        return self.before if self.selected is None else self.offers[self.selected].endpoint


def scopes(command):
    # The public protocol uses -1 for missing command arguments.
    return tuple((fields, keys) for fields, keys in contexts(command) if -1 not in keys)


def gain(guess, before, after):
    return int(guess == after) - int(before == after)


class Kernel:
    """One live episode. Counterfactual forecasts never dispatch an action."""
    def __init__(self, shape, initial, verify, *, seed=None, learn=True, recursive=True):
        self.grid = Binding(shape)
        require(type(initial) is bytes and len(initial) == len(self.grid.keys), "bad initial image")
        self.before = initial
        self.pending = None
        self.closed = False
        self.seen = set()
        self.event = 0
        self.native = Descent(verify)
        self.router = Router(seed)
        self.meter = Counter()
        self.solver = FactorSearch(self.native, self.router, self.meter, learn)
        self.recursive = recursive
        self.past = defaultdict(dict)
        self.live = {}
        self.credit = defaultdict(Counter)
        self.last_diagnosis = Counter()
        self.withdrawn = set()

    def ask(self, command):
        require(not self.closed and self.pending is None, "crossed request")
        require(type(command) is tuple and len(command) == 3 and all(type(x) is int for x in command)
                and 1 <= command[0] <= 7 and
                (all(0 <= x < 64 for x in command[1:]) if command[0] == 6
                 else command[1:] == (-1, -1)), "invalid issued command")
        self.event += 1
        self.router.log.clear()
        self.native.new.clear()
        offers, evaluated = [], {}
        for scope in scopes(command) if command[0] != 7 else ():
            source = self.live.get(scope)
            if source is None:
                continue
            for program in source.programs:
                require(program.origins[-1] < self.event, "future premise")
                self.meter["opportunities"] += 1
                law = program.generate()
                key = source.event, law
                if key not in evaluated:
                    table = law.apply(source.table)
                    require(table is not None, "lost role coverage")
                    evaluated[key] = surface(self.grid, self.before, table)
                else:
                    self.meter["shared_execution"] += 1
                answer = evaluated[key]
                if answer is None:
                    self.meter["guard_rejected"] += 1
                    continue
                offers.append(Offer(scope, program, answer))

        def score(index):
            offer = offers[index]
            credit = self.credit[offer.method]
            return (credit["gain"] / (credit["trials"] + 1),
                    credit["wins"], -len(offer.program.rules), -index)

        # Prediction and costly investigation are separate. Probe outcomes can
        # change future ordering, but uncertainty cannot license a game command.
        selected = max(range(len(offers)), key=score, default=None)
        if selected is not None and score(selected)[0] <= 0:
            selected = None
        probe = None
        if offers:
            options = {offer.method: index for index, offer in enumerate(offers)}
            probe = options[self.router.choose("experiment", list(options))]
            self.meter["probed"] += 1
            self.meter["different_probe"] += int(selected != probe)
        self.pending = Ticket(self.event, command, self.before, tuple(offers), selected, probe)
        return self.pending

    def generate(self, prior, target, deepen):
        laws, cuts = self.solver.solve(prior.table, target)
        self.meter["cores"] += len(cuts)
        self.meter["relations"] += len(laws)
        programs = [Program((law,), (prior.event, self.event)) for law in laws]
        # Pair comparable executions at the same level. A different carrier
        # requires fresh evidence. Never pad, extrapolate an absent key or
        # reinterpret an earlier payment as an independent confirmation.
        older = {program.identity: program for program in prior.programs}
        if self.recursive and deepen:
            for program in programs:
                old = older.get(program.identity)
                if old is None:
                    continue
                left, right = old.rules[-1].mapping, program.rules[-1].mapping
                if left == right or signature(left) != signature(right):
                    continue
                extensions, failures = self.solver.solve(left, right)
                self.meter["meta_cores"] += len(failures)
                for extension in extensions:
                    child = Program((*program.rules, extension),
                                    tuple(sorted(set(old.origins + program.origins))))
                    require(len(child.origins) > len(program.origins), "circular teaching")
                    programs.append(child)
                    self.meter["generated_methods"] += 1
        return tuple(programs)

    def learn(self, table, issued, missed, contradicted):
        if not table:
            for scope in scopes(issued.command):
                self.live.pop(scope, None)
            return
        carrier = signature(table)
        tasks = {}
        for scope in scopes(issued.command):
            prior = self.past[scope].get(carrier)
            if prior is not None:
                tasks[scope] = prior
        self.meter["new_problem"] += int(missed)
        self.meter["new_carrier"] += int(not tasks)
        # Group genuinely identical inputs only. Scope membership is still
        # recorded separately when a common construction succeeds.
        probe_scope = None if issued.probe is None else issued.offers[issued.probe].scope
        selected = None
        if tasks and self.recursive:
            choices = [scope for scope, prior in tasks.items() if prior.programs]
            if choices:
                selected = self.router.choose("generator", [scope[0] for scope in choices])
        shared = {}
        for scope in scopes(issued.command):
            prior = tasks.get(scope)
            programs = ()
            if prior is not None:
                self.meter["source_span"] = max(self.meter["source_span"], self.event - prior.event)
                # A successful grounded program can roll forward without search.
                # A failed speculative method can reopen its own derivation even
                # when the foreground answer is correct.
                paid = tuple(offer.program for offer in issued.offers if offer.scope == scope
                             and len(offer.program.rules) == 1
                             and offer.program.rules[0].apply(prior.table) == table)
                if not missed and paid and scope not in contradicted:
                    programs = tuple(Program(item.rules, (prior.event, self.event)) for item in paid)
                    self.meter["reuse"] += 1
                else:
                    deepen = scope[0] == selected or (scope == probe_scope and scope in contradicted)
                    key = (prior.event, prior.programs, deepen)
                    if key not in shared:
                        shared[key] = self.generate(prior, table, deepen)
                    programs = shared[key]
            source = Source(self.event, table, programs)
            self.past[scope][carrier] = self.live[scope] = source

    def pay(self, ticket, endpoint, *, windows=()):
        require(ticket is self.pending and ticket is not None, "unbound receipt")
        require(endpoint is None or (ticket.command[0] != 7 and type(endpoint) is bytes and
                len(endpoint) == len(self.before)), "unaligned or isolated receipt")
        if endpoint is None:
            self.closed = True
            self.pending = None
            return {"event": self.event, "status": "boundary"}
        require(not windows or (all(type(frame) is bytes and len(frame) == len(endpoint)
                                    for frame in windows) and windows[-1] == endpoint), "wrong endpoint")
        last = self.before
        ordered = []
        for frame in windows or (endpoint,):
            ordered.append(transition(last, frame, self.grid))
            last = frame
        table = ordered[0] if len(ordered) == 1 else transition(self.before, endpoint, self.grid)
        self.meter["window_edits"] += sum(map(len, ordered))
        self.meter["endpoint_edits"] += len(table)
        key = ticket.command, self.before
        novel = key not in self.seen
        self.seen.add(key)
        wrong = ticket.answer != endpoint
        self.meter["wrong"] += int(wrong)
        self.meter["issued"] += 1
        self.meter["used"] += int(ticket.selected is not None)
        contradicted = set()
        for index, offer in enumerate(ticket.offers):
            correct = offer.endpoint == endpoint
            score = gain(offer.endpoint, self.before, endpoint)
            if novel:
                credit = self.credit[offer.method]
                credit["gain"] += score
                credit["wins"] += int(correct)
                credit["trials"] += 1
                if index == ticket.probe:
                    self.router.pay("experiment", offer.method, score, 1)
                if len(offer.program.rules) > 1:
                    self.meter["method_retest"] += 1
                    self.meter["method_hit"] += int(correct)
                    self.router.pay("generator", offer.scope[0], score, 1)
            if not correct:
                contradicted.add(offer.scope)
                self.meter["withdrawn"] += 1
                self.withdrawn.add(offer.method)
            elif offer.method in self.withdrawn:
                self.meter["rebuilt_hit"] += 1
                self.withdrawn.remove(offer.method)
        self.learn(table, ticket, wrong, contradicted)
        self.before, self.pending = endpoint, None
        result = dict(event=self.event, status="wrong" if wrong else "right", novel=novel,
                      changed=len(table), routes=tuple(self.router.log),
                      outcome=sha256(endpoint).hexdigest())
        if self.event % 5 == 0:
            result["diagnosis"] = dict(self.meter - self.last_diagnosis)
            self.last_diagnosis = self.meter.copy()
        return result
