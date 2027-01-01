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
    producer: str = 'relation'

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
        return self.scope[0], self.program.producer, self.program.identity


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


def obligation(ticket, endpoint, edits):
    """Distinguish selection, absent local answers and incompatible commitments.

    Return only witnesses from the paid computation. They never enter the
    language of the next forecast as constants.
    """
    forecasts = tuple(dict.fromkeys((ticket.before, *(offer.endpoint for offer in ticket.offers))))
    if endpoint in forecasts:
        return dict(cause="selection", alternatives=len(forecasts))
    if len(forecasts) == 1:
        return dict(cause="uncovered", missing=len(edits))
    # Keep one row per distinct support. Other positions agreeing with all
    # candidates cannot cause a conflict. Zero support and joint obstruction
    # may coexist, so continue through the full domain.
    universe = (1 << len(forecasts)) - 1
    remaining, missing, witness = universe, 0, []
    for site, values in enumerate(zip(endpoint, *forecasts, strict=True)):
        if values.count(values[0]) == len(values):
            continue
        support = sum(1 << index for index, value in enumerate(values[1:]) if value == values[0])
        if not support:
            missing += 1
        elif remaining & support != remaining:
            witness.append((site, support))
            remaining &= support
    require(missing or not remaining, "unexplained forecast failure")
    return dict(cause=("both" if not remaining else "uncovered") if missing else "joint",
                missing=missing, intersection=() if remaining else tuple(witness))


class Kernel:
    """One live episode. Counterfactual forecasts never dispatch an action."""
    def __init__(self, shape, initial, verify, *, seed=None, learn=True, recursive=True,
                 fixed=False, rebind=True, lift=True, coupled=False, require_use=True):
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
        self.lift, self.rebind = lift, rebind
        self.coupled, self.require_use = coupled, require_use
        self.support = {}
        if fixed:
            self.solver.agenda.cycle = Counter()
        self.successors = defaultdict(dict)
        self.past = defaultdict(dict)
        self.live = {}
        self.credit = defaultdict(Counter)
        self.local_credit = defaultdict(Counter)
        self.last_diagnosis = Counter()
        self.withdrawn = {}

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
            local = self.local_credit[offer.scope, offer.method]
            # Learn at both the projected command and the shared signature.
            # Never add the same opportunity to itself as independent evidence.
            sampled = local if local["trials"] else credit
            return (sampled["gain"] / (sampled["trials"] + 1),
                    sampled["wins"], -len(offer.program.rules), -index)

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

    def generate(self, prior, target, scope, deepen):
        solver = self.solver
        agenda = solver.agenda
        laws, cuts = solver.solve(prior.table, target, deferred=True)
        self.meter["cores"] += len(cuts)
        self.meter["relations"] += len(laws)
        base = [Program((law,), (prior.event, self.event)) for law in laws]
        # A proof optimization cannot discharge an endpoint obligation.
        # Clear the already earned computational jobs before scheduling
        # hypotheses. The coupled comparison reproduces the original contest.
        if not self.coupled:
            agenda.advance()
        if not self.recursive:
            agenda.advance()
            return tuple(base)
        # Only comparable levels can provide a generator training pair.
        older = {program.identity: program for program in prior.programs
                 if program.producer != "rebind"}
        promoted = list(base)
        def extend(parent, left, right, origins, kind):
            extensions, failures = solver.solve(left, right)
            self.meter["meta_cores"] += len(failures)
            for extension in extensions:
                child = Program((*parent.rules, extension), origins, kind)
                require(set(parent.origins) < set(origins), "circular teaching")
                promoted.append(child)
                self.meter["generated_methods"] += 1

        def lift():
            for parent in promoted:
                old = older.get(parent.identity)
                if old is None:
                    continue
                if self.require_use and len(old.rules) > 1:
                    # A child proposed after an error must itself have passed
                    # a later prediction before becoming a teacher.
                    evidence = self.support.get((scope, old.identity))
                    if evidence is None or evidence[0] != old:
                        self.meter["unpaid_teacher"] += 1
                        continue
                left, right = old.rules[-1].mapping, parent.rules[-1].mapping
                if left != right and signature(left) == signature(right):
                    origins = tuple(sorted(set(old.origins + parent.origins)))
                    extend(parent, left, right, origins, "lift")

        if self.lift and deepen and any(item.identity in older and
                          older[item.identity].rules[-1].mapping != item.rules[-1].mapping and
                          signature(older[item.identity].rules[-1].mapping) == signature(item.rules[-1].mapping)
                          for item in base):
            agenda.offer("lift", lift)

        # An observed law is itself a possible source. A repeated antecedent
        # with conflicting successors blocks the proposed higher function.
        for item in base if self.rebind else ():
            law = item.rules[0]
            old = older.get(item.identity)
            if old is None:
                continue
            predecessor = old.rules[0]
            if signature(predecessor.mapping) != signature(law.mapping):
                continue
            archive = self.successors[scope, predecessor]
            archive[law] = tuple(sorted(set(old.origins + item.origins)))
            support = self.successors.get((scope, law), {})
            if len(support) > 1:
                self.meter["ambiguous_successor"] += 1
            if len(support) != 1 or law in support:
                continue
            future, evidence = next(iter(support.items()))
            roots = tuple(sorted(set(evidence + item.origins)))
            if not set(item.origins) < set(roots):
                continue
            def rebind(parent=item, left=law.mapping, right=future.mapping, origins=roots):
                extend(parent, left, right, origins, "rebind")
            agenda.offer("rebind", rebind)
        agenda.advance()
        return tuple(promoted)

    def learn(self, table, issued, missed, contradicted):
        self.meter["new_problem"] += int(missed)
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
        self.meter["new_carrier"] += int(not tasks)
        # Shared predictions have already been evaluated once. The histories
        # of distinct scopes can support different successor operations.
        probe_scope = None if issued.probe is None else issued.offers[issued.probe].scope
        selected = None
        if tasks and self.recursive:
            choices = [scope for scope, prior in tasks.items() if prior.programs]
            if choices:
                selected = self.router.choose("generator", [scope[0] for scope in choices])
        for scope in scopes(issued.command):
            prior = tasks.get(scope)
            programs = ()
            if prior is not None:
                self.meter["source_span"] = max(self.meter["source_span"], self.event - prior.event)
                # A successful grounded program can roll forward without search.
                # A failed speculative method can reopen its own derivation even
                # when the foreground answer is correct.
                paid = tuple(offer.program for offer in issued.offers if offer.scope == scope
                             and offer.program.origins[-1] == prior.event
                             and len(offer.program.rules) == 1
                             and offer.program.rules[0].apply(prior.table) == table)
                if not missed and paid and scope not in contradicted:
                    programs = tuple(Program(item.rules, (prior.event, self.event)) for item in paid)
                    self.meter["reuse"] += 1
                else:
                    deepen = scope[0] == selected or (scope == probe_scope and scope in contradicted)
                    programs = self.generate(prior, table, scope, deepen)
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
        need = obligation(ticket, endpoint, table) if wrong else None
        if need:
            self.meter["demand/" + need["cause"]] += 1
        self.meter["wrong"] += int(wrong)
        self.meter["issued"] += 1
        self.meter["used"] += int(ticket.selected is not None)
        contradicted = set()
        for index, offer in enumerate(ticket.offers):
            correct = offer.endpoint == endpoint
            score = gain(offer.endpoint, self.before, endpoint)
            if novel:
                for credit in (self.credit[offer.method], self.local_credit[offer.scope, offer.method]):
                    credit["gain"] += score
                    credit["wins"] += int(correct)
                    credit["trials"] += 1
                if index == ticket.probe:
                    self.router.pay("experiment", offer.method, score, 1)
                if len(offer.program.rules) > 1:
                    self.meter["method_retest"] += 1
                    self.meter["method_hit"] += int(correct)
                    if offer.program.producer == "lift":
                        source = offer.scope, offer.program.identity
                        if correct:
                            self.support[source] = offer.program, self.event
                        else:
                            self.support.pop(source, None)
                    self.router.pay("generator", offer.scope[0], score, 1)
                    base = any(item.endpoint == endpoint and len(item.program.rules) == 1
                               for item in ticket.offers)
                    net = int(correct) - int(base or not table)
                    self.solver.agenda.pay(offer.program.producer, net, 1)
            if not correct:
                contradicted.add(offer.scope)
                self.meter["withdrawn"] += 1
                self.withdrawn[offer.scope, offer.method] = self.event
            else:
                failed = self.withdrawn.get((offer.scope, offer.method))
                if failed is not None and novel and max(offer.program.origins) >= failed:
                    self.meter["rebuilt_hit"] += 1
                    del self.withdrawn[offer.scope, offer.method]
        self.learn(table, ticket, wrong, contradicted)
        self.before, self.pending = endpoint, None
        result = dict(event=self.event, status="wrong" if wrong else "right", novel=novel,
                      changed=len(table), demand=need, routes=tuple(self.router.log),
                      outcome=sha256(endpoint).hexdigest())
        if self.event % 5 == 0:
            result["diagnosis"] = {name: count - self.last_diagnosis[name]
                                   for name, count in self.meter.items() if count != self.last_diagnosis[name]}
            self.last_diagnosis = self.meter.copy()
        return result
